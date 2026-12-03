"""
trenchwise.gui - desktop app (tkinter) / デスクトップ版

Open a folder and TrenchWise detects trenches, reads the scale bar, measures widths and matches
pre/post-irradiation images automatically. Start with `trenchwise-gui`, `python -m trenchwise.gui`
or TrenchWise.pyw (no console window).
"""
from __future__ import annotations

import ctypes
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2
import numpy as np
from PIL import Image, ImageTk

from trenchwise import ASSETS, __version__
from trenchwise.i18n import get_lang, msg_text, set_lang, t, warn_text
from trenchwise.overlay import draw_pair, draw_result
from trenchwise.session import Session

APP_ID = "TrenchWiseMeasure.Desktop"
ICON = ASSETS / "icon.ico"
FONT = ("Yu Gothic UI", 10)
METHODS = ("midlevel", "otsu")


def _fmt(v, nd=3):
    try:
        return "" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v:.{nd}f}"
    except (TypeError, ValueError):
        return str(v)


# ──────────────────────────────────────────────
# Image viewer: wheel = zoom, drag = pan, double-click = fit, optional line-drawing mode
# 画像ビューア（ホイールで拡大縮小・ドラッグで移動・ダブルクリックで全体・バーを手で引くモード）
# ──────────────────────────────────────────────
class ImageViewer(tk.Canvas):
    def __init__(self, master, **kw):
        super().__init__(master, background="#1b1f27", highlightthickness=0, **kw)
        self._img: Image.Image | None = None
        self._tk = None
        self.scale = 1.0
        self.ox = self.oy = 0.0
        self._drag = None
        self._line_cb = None
        self._line_start = None
        self.bind("<Configure>", lambda e: self._render())
        self.bind("<MouseWheel>", self._wheel)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._move)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Double-Button-1>", lambda e: self.fit())

    def set_image(self, bgr: np.ndarray | None, keep_view: bool = False) -> None:
        self._img = None if bgr is None else Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        if keep_view:
            self._render()
        else:
            self.fit()

    def fit(self) -> None:
        if self._img is None:
            self._render()
            return
        w, h = max(self.winfo_width(), 50), max(self.winfo_height(), 50)
        self.scale = min(w / self._img.width, h / self._img.height)
        self.ox = (w - self._img.width * self.scale) / 2
        self.oy = (h - self._img.height * self.scale) / 2
        self._render()

    def start_line(self, callback) -> None:
        self._line_cb = callback
        self.configure(cursor="crosshair")

    def to_image(self, x: float, y: float) -> tuple[float, float]:
        return (x - self.ox) / self.scale, (y - self.oy) / self.scale

    def _press(self, e):
        if self._line_cb:
            self._line_start = (e.x, e.y)
        else:
            self._drag = (e.x, e.y, self.ox, self.oy)

    def _release(self, e):
        if self._line_cb and self._line_start:
            (x0, y0), cb = self._line_start, self._line_cb
            self._line_cb = self._line_start = None
            self.configure(cursor="")
            self.delete("line")
            if abs(e.x - x0) + abs(e.y - y0) > 5:
                cb(self.to_image(x0, y0), self.to_image(e.x, e.y))

    def _wheel(self, e):
        if self._img is None:
            return
        f = 1.25 if e.delta > 0 else 0.8
        new = min(max(self.scale * f, 0.05), 20)
        f = new / self.scale
        self.ox = e.x - (e.x - self.ox) * f
        self.oy = e.y - (e.y - self.oy) * f
        self.scale = new
        self._render()

    def _move(self, e):
        if self._line_cb and self._line_start:
            self.delete("line")
            self.create_line(*self._line_start, e.x, e.y, fill="#ffd400", width=3, tags="line")
            return
        if self._drag:
            x0, y0, ox, oy = self._drag
            self.ox, self.oy = ox + e.x - x0, oy + e.y - y0
            self._render()

    def _render(self):
        self.delete("all")
        if self._img is None:
            self.create_text(self.winfo_width() // 2, self.winfo_height() // 2, fill="#8a93a6",
                             text=t("viewer.empty"), font=FONT)
            return
        w, h = self.winfo_width(), self.winfo_height()
        # crop only the visible part before resizing (fast even when zoomed in) / 見えている範囲だけ拡大
        x0 = max(0, int(-self.ox / self.scale))
        y0 = max(0, int(-self.oy / self.scale))
        x1 = min(self._img.width, int((w - self.ox) / self.scale) + 1)
        y1 = min(self._img.height, int((h - self.oy) / self.scale) + 1)
        if x1 <= x0 or y1 <= y0:
            return
        crop = self._img.crop((x0, y0, x1, y1))
        size = (max(1, int((x1 - x0) * self.scale)), max(1, int((y1 - y0) * self.scale)))
        resample = Image.NEAREST if self.scale >= 2 else Image.BILINEAR
        self._tk = ImageTk.PhotoImage(crop.resize(size, resample))
        self.create_image(self.ox + x0 * self.scale, self.oy + y0 * self.scale, image=self._tk, anchor="nw")


# ──────────────────────────────────────────────
# Main window / メイン画面
# ──────────────────────────────────────────────
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{t('app.title')} {__version__}")
        self.geometry("1500x930")
        self.minsize(1100, 700)
        if ICON.exists():
            try:
                self.iconbitmap(str(ICON))
            except tk.TclError:
                pass
        self.option_add("*Font", FONT)
        style = ttk.Style(self)
        style.configure("Treeview", rowheight=24, font=FONT)
        style.configure("Treeview.Heading", font=(FONT[0], 10, "bold"))

        self.s = Session()
        self.q: queue.Queue = queue.Queue()
        self.busy = False
        self.current: str | None = None
        self.view_mode = "image"          # "image" | "pair"
        self._pair_rows: dict[str, tuple] = {}
        self._drawn: dict[str, tuple] = {}     # hand-drawn line before µm is entered / 手で引いた線
        self.method = tk.StringVar(value="midlevel")
        self.offset = tk.IntVar(value=0)
        self.lang = tk.StringVar(value=get_lang())
        self.folder = ""

        self._build()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(100, self._poll)
        # start the worker processes in the background / 解析用のプロセスを裏で起こしておく
        threading.Thread(target=self.s.warm_up, daemon=True).start()

    # ── layout / 画面の組み立て（言語を切り替えたら作り直す） ──
    def _build(self):
        for w in self.winfo_children():
            w.destroy()
        menubar = tk.Menu(self)
        lm = tk.Menu(menubar, tearoff=0)
        for code, label in (("ja", "日本語"), ("en", "English")):
            lm.add_radiobutton(label=label, value=code, variable=self.lang, command=self._lang_changed)
        menubar.add_cascade(label=t("menu.language"), menu=lm)
        self.config(menu=menubar)

        bar = ttk.Frame(self, padding=(8, 6))
        bar.pack(fill="x")
        ttk.Button(bar, text=t("btn.open_folder"), command=self.open_folder).pack(side="left")
        ttk.Button(bar, text=t("btn.add_images"), command=self.add_files).pack(side="left", padx=4)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Label(bar, text=t("lbl.method")).pack(side="left")
        for val in METHODS:
            ttk.Radiobutton(bar, text=t(f"method.{val}"), value=val, variable=self.method,
                            command=self.method_changed).pack(side="left", padx=2)
        ttk.Label(bar, text=t("lbl.offset")).pack(side="left")
        sp = ttk.Spinbox(bar, from_=-50, to=50, width=4, textvariable=self.offset, command=self.method_changed)
        sp.pack(side="left")
        sp.bind("<Return>", lambda e: self.method_changed())
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Button(bar, text=t("btn.save"), command=self.save).pack(side="left")
        self.status = tk.StringVar(value=t("status.open"))
        ttk.Label(bar, textvariable=self.status).pack(side="right")
        self.prog = ttk.Progressbar(bar, length=220, mode="determinate")
        self.prog.pack(side="right", padx=8)

        outer = ttk.PanedWindow(self, orient="vertical")
        outer.pack(fill="both", expand=True)
        top = self.top = ttk.PanedWindow(outer, orient="horizontal")
        outer.add(top, weight=4)

        lf = ttk.Frame(top, padding=4)
        ttk.Label(lf, text=t("lbl.images")).pack(anchor="w")
        self.img_list = ttk.Treeview(lf, columns=("n",), show="tree", selectmode="browse")
        self.img_list.column("#0", width=300)
        self.img_list.pack(fill="both", expand=True)
        self.img_list.bind("<<TreeviewSelect>>", self._img_selected)
        self.img_list.tag_configure("review", foreground="#c0392b")
        top.add(lf, weight=1)

        self.viewer = ImageViewer(top)
        top.add(self.viewer, weight=4)

        rf = ttk.Frame(top, padding=4)
        ttk.Label(rf, text=t("lbl.candidates"), wraplength=480).pack(anchor="w")
        cols = ("sel", "id", "mean", "std", "mid", "otsu", "valid", "nest", "rev")
        widths = (44, 44, 70, 58, 72, 64, 56, 60, 52)
        self.groove_tv = ttk.Treeview(rf, columns=cols, show="headings", height=10)
        for c, wd in zip(cols, widths):
            self.groove_tv.heading(c, text=t(f"col.{c}"))
            self.groove_tv.column(c, width=wd, anchor="center")
        self.groove_tv.pack(fill="x")
        self.groove_tv.bind("<ButtonRelease-1>", self._groove_click)
        self.groove_tv.tag_configure("review", foreground="#c0392b")
        self.groove_tv.tag_configure("off", foreground="#9aa0a6")
        row0 = ttk.Frame(rf)
        row0.pack(fill="x", pady=(2, 6))
        self.unit_lbl = ttk.Label(row0, text="")
        self.unit_lbl.pack(side="left")
        ttk.Button(row0, text=t("btn.reset_selection"), command=self.reset_selection).pack(side="right")

        ttk.Label(rf, text=t("lbl.messages")).pack(anchor="w")
        self.msg = tk.Text(rf, height=6, wrap="word", relief="flat", background="#fff8e1")
        self.msg.pack(fill="x")

        sf = ttk.LabelFrame(rf, text=t("lbl.scale"), padding=6)
        sf.pack(fill="x", pady=8)
        self.scale_lbl = ttk.Label(sf, text="—", wraplength=440)
        self.scale_lbl.pack(anchor="w")
        row = ttk.Frame(sf)
        row.pack(fill="x", pady=(6, 0))
        ttk.Label(row, text=t("lbl.bar_equals")).pack(side="left")
        self.bar_um = tk.StringVar()
        e = ttk.Entry(row, textvariable=self.bar_um, width=8)
        e.pack(side="left", padx=4)
        e.bind("<Return>", lambda ev: self.apply_scale())
        ttk.Label(row, text="µm").pack(side="left")
        ttk.Button(row, text=t("btn.apply"), command=self.apply_scale).pack(side="left", padx=4)
        row2 = ttk.Frame(sf)
        row2.pack(fill="x", pady=(6, 0))
        ttk.Button(row2, text=t("btn.draw_bar"), command=self.draw_bar).pack(side="left")
        ttk.Button(row2, text=t("btn.auto_scale"), command=lambda: self.apply_scale(reset=True)).pack(side="left",
                                                                                                     padx=4)
        top.add(rf, weight=2)

        bf = ttk.Frame(outer, padding=4)
        hdr = ttk.Frame(bf)
        hdr.pack(fill="x")
        ttk.Label(hdr, text=t("lbl.pairs")).pack(side="left")
        ttk.Button(hdr, text=t("btn.manual_pair"), command=self.manual_pair).pack(side="right")
        pcols = ("pre", "post", "g", "pg", "w1", "w2", "d", "dw", "warn")
        pheads = (t("col.pre"), t("col.post"), t("col.g"), t("col.pg"), "w₁", "w₂", "d", "d/w₁", t("col.warn"))
        pw = (330, 330, 60, 90, 80, 80, 80, 80, 130)
        self.pair_tv = ttk.Treeview(bf, columns=pcols, show="headings", height=8)
        for c, hd, wd in zip(pcols, pheads, pw):
            self.pair_tv.heading(c, text=hd)
            self.pair_tv.column(c, width=wd, anchor="center" if c not in ("pre", "post") else "w")
        ysb = ttk.Scrollbar(bf, orient="vertical", command=self.pair_tv.yview)
        self.pair_tv.configure(yscrollcommand=ysb.set)
        ysb.pack(side="right", fill="y")
        self.pair_tv.pack(fill="both", expand=True)
        self.pair_tv.tag_configure("warn", background="#fdecea")
        self.pair_tv.bind("<<TreeviewSelect>>", self._pair_selected)
        self.pair_tv.bind("<Double-Button-1>", self._pair_edit)
        outer.add(bf, weight=2)
        self.after(50, self._layout)

    def _layout(self):
        self.update_idletasks()
        w = self.top.winfo_width()
        if w > 600:
            self.top.sashpos(0, 260)
            self.top.sashpos(1, w - 540)

    def _lang_changed(self):
        set_lang(self.lang.get())
        self.title(f"{t('app.title')} {__version__}" + (f" — {self.folder}" if self.folder else ""))
        self._build()
        if self.s.results:
            self.refresh()

    # ── loading and analysis / 読み込みと解析 ──
    def open_folder(self):
        d = filedialog.askdirectory(title=t("dlg.pick_folder"))
        if not d:
            return
        self.s.clear()
        self._drawn.clear()
        if not self.s.load_folder(d):
            messagebox.showinfo("TrenchWise", t("dlg.no_images"))
            return
        self.current = None
        self.folder = d
        self.title(f"{t('app.title')} {__version__} — {d}")
        self.analyze()

    def add_files(self):
        fs = filedialog.askopenfilenames(title=t("dlg.pick_images"),
                                         filetypes=[(t("dlg.images"), "*.png *.jpg *.jpeg *.tif *.tiff *.bmp")])
        if fs and self.s.load_paths(fs):
            self.analyze()

    def method_changed(self):
        try:
            off = int(self.offset.get())
        except (tk.TclError, ValueError):
            off = 0
        self.s.set_method(self.method.get(), off)
        if self.s.names():
            self.analyze()

    def analyze(self):
        if self.busy:
            self.after(300, self.analyze)
            return
        todo = self.s.pending()
        if not todo:
            self.refresh()
            return
        self.busy = True
        self.prog.configure(maximum=len(todo), value=0)
        self.status.set(t("status.analyzing", k=0, n=len(todo), name=""))

        def work():
            try:
                self.s.analyze_pending(on_done=lambda n, k, tt: self.q.put(("done", n, k, tt)))
                self.q.put(("finished",))
            except Exception as ex:   # noqa: BLE001
                self.q.put(("error", str(ex)))

        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                ev = self.q.get_nowait()
                if ev[0] == "done":
                    _, n, k, tt = ev
                    self.prog.configure(value=k)
                    self.status.set(t("status.analyzing", k=k, n=tt, name=n))
                    self._fill_image_list()
                elif ev[0] == "finished":
                    self.busy = False
                    self.refresh()
                elif ev[0] == "error":
                    self.busy = False
                    messagebox.showerror("TrenchWise", t("dlg.analysis_error", e=ev[1]))
        except queue.Empty:
            pass
        self.after(100, self._poll)

    # ── display / 表示の更新 ──
    def refresh(self):
        self._fill_image_list()
        n_rev = sum(r.needs_review for r in self.s.results.values())
        self.status.set(t("status.summary", n=len(self.s.results), r=n_rev, p=len(self.s.batch().pairs)))
        self._fill_pairs()
        if self.current is None and self.s.results:
            first = self.img_list.get_children()
            if first:
                self.img_list.selection_set(first[0])
                return
        self._show_current(keep_view=True)

    def _fill_image_list(self):
        sel = self.current
        self.img_list.delete(*self.img_list.get_children())
        order = sorted(self.s.names(), key=lambda n: (not (n in self.s.results and self.s.results[n].needs_review),
                                                      n not in self.s.results, n))
        for n in order:
            r = self.s.results.get(n)
            mark = "…  " if r is None else ("⚠  " if r.needs_review else "✓  ")
            self.img_list.insert("", "end", iid=n, text=mark + n, tags=("review",) if r and r.needs_review else ())
        if sel and self.img_list.exists(sel):
            self.img_list.selection_set(sel)

    def _img_selected(self, _e=None):
        sel = self.img_list.selection()
        if not sel:
            return
        changed = sel[0] != self.current
        self.current = sel[0]
        self.view_mode = "image"
        self._show_current(keep_view=not changed)

    def _show_current(self, keep_view=False):
        n = self.current
        self.groove_tv.delete(*self.groove_tv.get_children())
        self.msg.delete("1.0", "end")
        if n is None or n not in self.s.results:
            self.viewer.set_image(None)
            self.scale_lbl.configure(text="—")
            return
        res = self.s.results[n]
        if self.view_mode == "image":
            self.viewer.set_image(self._draw(n), keep_view=keep_view)
        for g in res.candidates:
            tags = ("off",) if not g.selected else (("review",) if g.needs_review else ())
            self.groove_tv.insert("", "end", iid=str(g.groove.id), values=(
                "☑" if g.selected else "☐", g.groove.id, _fmt(g.mean_um, 4), _fmt(g.std_um, 4),
                _fmt(g.mean_um_midlevel, 4), _fmt(g.mean_um_otsu, 4), f"{g.valid_ratio:.0%}",
                t("val.nested_in", id=g.nested_in) if g.nested_in else "", "⚠" if g.needs_review else ""), tags=tags)
        unit = t("unit.um") if res.scale.um_per_px else t("unit.px")
        how = t("how.user") if self.s.selected(n) is not None else t("how.auto")
        self.unit_lbl.configure(text=t("lbl.units", unit=unit, a=len(res.grooves), c=len(res.candidates), how=how))
        self.msg.insert("end", "\n".join(msg_text(m) for m in res.messages) or t("msg.nothing"))
        s = res.scale
        if n in self._drawn:
            p1, p2 = self._drawn[n]
            self.scale_lbl.configure(text=t("scale.drawn", L=float(np.hypot(p2[0] - p1[0], p2[1] - p1[1]))))
            self.bar_um.set("")
        elif s.bar_px and s.pt1 is not None:
            conf = t("scale.conf", c=s.confidence) if s.source == "ocr" else ""
            per = t("scale.per", umpp=s.um_per_px) if s.um_per_px else t("scale.per_none")
            self.scale_lbl.configure(text=t("scale.detected", px=s.bar_px, per=per, src=t(f"source.{s.source}"),
                                            conf=conf))
            self.bar_um.set(f"{s.value_um:g}" if s.value_um else "")
        elif s.um_per_px:
            self.scale_lbl.configure(text=t("scale.nopos", umpp=s.um_per_px, src=t(f"source.{s.source}")))
            self.bar_um.set("")
        else:
            self.scale_lbl.configure(text=t("scale.none"))
            self.bar_um.set("")

    def _draw(self, n: str) -> np.ndarray:
        img = draw_result(self.s.image(n), self.s.results[n], stride=5)
        if n in self._drawn:
            p1, p2 = self._drawn[n]
            cv2.line(img, tuple(map(int, map(round, p1))), tuple(map(int, map(round, p2))), (0, 230, 255), 3,
                     cv2.LINE_AA)
        return img

    def _fill_pairs(self):
        self.pair_tv.delete(*self.pair_tv.get_children())
        self._pair_rows.clear()
        b = self.s.batch()
        for (pre, post), tab in zip(b.pairs, b.pair_tables()):
            for r in tab.itertuples():
                warn = warn_text(r.warning if isinstance(r.warning, str) else "")
                pg = "" if r.post_groove_id is None or (isinstance(r.post_groove_id, float)
                                                        and np.isnan(r.post_groove_id)) else int(r.post_groove_id)
                iid = self.pair_tv.insert("", "end", values=(
                    pre, post, r.groove_id, pg, _fmt(r.w1_um), _fmt(r.w2_um), _fmt(r.d_um), _fmt(r.d_over_w1), warn),
                    tags=("warn",) if warn else ())
                self._pair_rows[iid] = (pre, post, int(r.groove_id))

    # ── actions / 操作 ──
    def _groove_click(self, e):
        if self.groove_tv.identify_column(e.x) != "#1" or self.current is None or self.busy:
            return
        iid = self.groove_tv.identify_row(e.y)
        if not iid:
            return
        res = self.s.results[self.current]
        sel = {c.groove.id for c in res.candidates if c.selected} ^ {int(iid)}
        self.s.set_selected(self.current, sel)        # no re-analysis / 解析はやり直さない
        self.refresh()

    def reset_selection(self):
        if self.current is None or self.busy:
            return
        self.s.reset_selection(self.current)
        self.refresh()

    def draw_bar(self):
        if self.current is None or self.busy:
            return
        self.view_mode = "image"
        self.scale_lbl.configure(text=t("scale.draw_hint"))

        def got(p1, p2):
            self._drawn[self.current] = (p1, p2)
            self._show_current(keep_view=True)

        self.viewer.start_line(got)

    def apply_scale(self, reset=False):
        if self.current is None or self.busy:
            return
        n = self.current
        if reset:
            self._drawn.pop(n, None)
            self.s.clear_scale(n)
            self.analyze()
            return
        try:
            v = float(self.bar_um.get())
            if v <= 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("TrenchWise", t("err.bar_um"))
            return
        try:
            if n in self._drawn:
                self.s.set_scale_line(n, *self._drawn.pop(n), v)
            else:
                self.s.set_scale_bar(n, v)
        except ValueError as ex:
            messagebox.showwarning("TrenchWise", t(f"err.{ex}"))
            return
        self.analyze()

    def _pair_selected(self, _e=None):
        sel = self.pair_tv.selection()
        if not sel or sel[0] not in self._pair_rows:
            return
        pre, post, _ = self._pair_rows[sel[0]]
        b = self.s.batch()
        self.view_mode = "pair"
        self.viewer.set_image(draw_pair(b.images[pre], b.results[pre], b.images[post], b.results[post],
                                        b.matches.get((pre, post), [])))

    def _pair_edit(self, e):
        iid = self.pair_tv.identify_row(e.y)
        if self.pair_tv.identify_column(e.x) != "#4" or iid not in self._pair_rows:
            return
        pre, post, gid = self._pair_rows[iid]
        none = t("val.none")
        options = [none] + [str(g.groove.id) for g in self.s.results[post].grooves]
        x, y, w, h = self.pair_tv.bbox(iid, "#4")
        cb = ttk.Combobox(self.pair_tv, values=options, state="readonly", width=8)
        cur = self.pair_tv.set(iid, "pg")
        cb.set(cur if cur else none)
        cb.place(x=x, y=y, width=w, height=h)
        cb.focus_set()

        def done(_ev=None):
            v = cb.get()
            cb.destroy()
            self.s.set_match(pre, post, gid, None if v == none else int(v))
            self._fill_pairs()

        cb.bind("<<ComboboxSelected>>", done)
        cb.bind("<FocusOut>", lambda ev: cb.destroy())
        cb.event_generate("<Button-1>")

    def manual_pair(self):
        b = self.s.batch()
        names = list(b.results)
        if len(names) < 2:
            return
        win = tk.Toplevel(self)
        win.title(t("dlg.pair_title"))
        win.transient(self)
        pre, post = tk.StringVar(value=(b.orphans or names)[0]), tk.StringVar(value=(b.orphans or names)[-1])
        for r, (lbl, var) in enumerate(((t("col.pre"), pre), (t("col.post"), post))):
            ttk.Label(win, text=lbl).grid(row=r, column=0, padx=8, pady=6)
            ttk.Combobox(win, values=names, textvariable=var, state="readonly", width=60).grid(row=r, column=1, padx=8)

        def ok():
            if pre.get() and post.get() and pre.get() != post.get():
                self.s.add_pair(pre.get(), post.get())
                self._fill_pairs()
                self.status.set(t("status.paired", a=pre.get(), b=post.get()))
            win.destroy()

        ttk.Button(win, text=t("btn.pair"), command=ok).grid(row=2, column=1, sticky="e", padx=8, pady=8)

    def save(self):
        if not self.s.results or self.busy:
            return
        d = filedialog.askdirectory(title=t("dlg.pick_out"))
        if not d:
            return
        self.status.set(t("status.saving"))
        self.update_idletasks()
        try:
            idx = self.s.save(d, lang=get_lang())
        except Exception as ex:   # noqa: BLE001
            messagebox.showerror("TrenchWise", t("dlg.save_failed", e=ex))
            return
        self.status.set(t("status.saved", path=d))
        if messagebox.askyesno("TrenchWise", t("dlg.open_index")):
            os.startfile(idx)   # noqa: S606

    def _close(self):
        self.s.shutdown()
        self.destroy()


def main():
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)   # own taskbar icon
            ctypes.windll.shcore.SetProcessDpiAwareness(1)                         # crisp on high-DPI
        except (AttributeError, OSError):
            pass
    App().mainloop()


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
