"""デスクトップ版を実際に立ち上げ、読み込み→解析→採用の切り替え→バーを手で引いて µm 入力→対応図→保存を
自動で操作して、時間と画面写真を記録する。

使い方: .venv\\Scripts\\python.exe scripts\\smoke_desktop.py <画像フォルダ> <画面写真の保存先フォルダ>
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def pump(app, cond, timeout=180):
    t = time.time()
    while not cond():
        app.update()
        time.sleep(0.02)
        if time.time() - t > timeout:
            raise TimeoutError
    return time.time() - t


def shot(app, path):
    """画面写真の代わりに、表示中の文字（ボタン・ラベル・表の見出し）を書き出す。
    画面を撮ると、利用者がその時に開いている別のウィンドウまで写ってしまうため撮らない。"""
    import tkinter as tk
    from tkinter import ttk
    app.update()
    texts = []

    def walk(w):
        for c in w.winfo_children():
            try:
                if isinstance(c, ttk.Treeview):
                    texts.append("[表] " + " | ".join(c.heading(col)["text"] for col in c["columns"]))
                elif "text" in c.keys() and c.cget("text"):
                    texts.append(str(c.cget("text")))
            except tk.TclError:
                pass
            walk(c)

    walk(app)
    Path(path).with_suffix(".txt").write_text("\n".join(texts), encoding="utf-8")


def main():
    from trenchwise import gui as desktop_app
    folder, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    desktop_app.ctypes.windll.shcore.SetProcessDpiAwareness(1)
    app = desktop_app.App()
    app.update()
    app.s.warm_up()
    t0 = time.time()
    app.s.load_folder(folder)
    app.analyze()
    pump(app, lambda: not app.busy and not app.s.pending())
    print(f"解析（{len(app.s.results)} 枚・並列）: {time.time() - t0:.1f} s")
    # 入れ子の候補が多い画像を選ぶ
    name = max(app.s.results, key=lambda n: sum(c.nested_in is not None for c in app.s.results[n].candidates))
    app.img_list.selection_set(name)
    app.update()
    res = app.s.results[name]
    print(f"{name}: 候補 {len(res.candidates)} 本・入れ子 {sum(c.nested_in is not None for c in res.candidates)} 本"
          f"・採用 {len(res.grooves)} 本")
    shot(app, out / "1_candidates.png")

    t1 = time.time()
    first = res.candidates[0].groove.id
    sel = {c.groove.id for c in res.candidates if c.selected} ^ {first}
    app.s.set_selected(name, sel)
    app.refresh()
    app.update()
    print(f"採用の切り替え（#{first}）: {time.time() - t1:.2f} s")

    # バーを手で引いて µm を入れる（ドラッグの代わりに受け取り先を直接呼ぶ）
    app.draw_bar()
    s = res.scale
    p1 = s.pt1 or (100.0, 100.0)
    p2 = s.pt2 or (300.0, 100.0)
    app.viewer._line_cb(p1, p2)
    app.viewer._line_cb = None
    app.update()
    shot(app, out / "2_drawn_bar.png")
    app.bar_um.set("50")
    app.apply_scale()
    pump(app, lambda: not app.busy and not app.s.pending())
    sc = app.s.results[name].scale
    print(f"手で引いたバー: {sc.bar_px:.0f} px = {sc.value_um} µm → {sc.um_per_px:.5f} µm/px（{sc.source}）")
    shot(app, out / "3_scale_applied.png")

    rows = app.pair_tv.get_children()
    if rows:
        app.pair_tv.selection_set(rows[0])
        app.update()
        shot(app, out / "4_pair.png")

    from trenchwise import i18n      # 英語に切り替えて画面写真（設定ファイルには保存しない）
    i18n.set_lang("en", save=False)
    app.lang.set("en")
    app._build()
    app.refresh()
    app.img_list.selection_set(name)
    app.update()
    shot(app, out / "5_english.png")

    t2 = time.time()
    idx = app.s.save(out / "saved", with_pdf=False)
    print(f"保存: {time.time() - t2:.1f} s -> {idx.exists()}")
    app._close()


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    sys.stdout.reconfigure(encoding="utf-8")
    main()
