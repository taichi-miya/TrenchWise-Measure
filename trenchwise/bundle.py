"""
bundle.py - 複数画像の自動計測（照射前後の対応つき）と、出力ファイル一式の組み立て
CLI（trenchwise_batch.py）と画面（ui_auto.py）の両方から使う。
"""
from __future__ import annotations

import html
import json
import io
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

from trenchwise import report
from trenchwise.i18n import get_lang, msg_text, t, warn_text
from trenchwise.overlay import draw_pair, draw_result
from trenchwise.pairing import match_grooves, pair_files, pair_table
from trenchwise.pipeline import analyze_image, sections_to_legacy_csv, summary_table
from trenchwise.types import ImageResult, Match

PAIR_COLS = ["pre_image", "post_image", "groove_id", "post_groove_id", "w1_um", "w2_um", "d_um", "d_over_w1",
             "method_pre", "method_post", "match_confidence", "warning"]


@dataclass
class Batch:
    images: dict[str, np.ndarray]
    results: dict[str, ImageResult]
    pairs: list[tuple[str, str]]
    orphans: list[str]
    matches: dict[tuple[str, str], list[Match]] = field(default_factory=dict)

    def add_pair(self, pre: str, post: str) -> None:
        if (pre, post) not in self.pairs:
            self.pairs.append((pre, post))
            self.orphans = [n for n in self.orphans if n not in (pre, post)]
        self.matches[(pre, post)] = match_grooves(self.results[pre], self.results[post])

    def set_matches(self, pre: str, post: str, matches: list[Match]) -> None:
        self.matches[(pre, post)] = matches

    def rematch(self) -> None:
        for p in self.pairs:
            self.matches[p] = match_grooves(self.results[p[0]], self.results[p[1]])

    def pair_tables(self) -> list[pd.DataFrame]:
        return [pair_table(self.results[a], self.results[b], self.matches.get((a, b), []))
                for a, b in self.pairs]


def analyze_batch(items: list[tuple[str, np.ndarray]], um_per_px: float | None = None,
                  edge_method: str = "midlevel", otsu_offset: int = 0,
                  memory_path: str | None = "scale_memory.json",
                  per_image: dict[str, dict] | None = None, progress=None) -> Batch:
    """per_image: {画像名: {"um_per_px": X, "exclude_ids": {...}}} で画像ごとに上書き"""
    per_image = per_image or {}
    images, results = {}, {}
    for k, (name, img) in enumerate(items):
        opt = per_image.get(name, {})
        results[name] = analyze_image(img, name, um_per_px=opt.get("um_per_px", um_per_px),
                                      edge_method=edge_method, otsu_offset=otsu_offset,
                                      exclude_ids=opt.get("exclude_ids", frozenset()), memory_path=memory_path)
        images[name] = img
        if progress:
            progress(k + 1, len(items), name)
    pairs, orphans = pair_files([n for n, _ in items])
    b = Batch(images=images, results=results, pairs=pairs, orphans=orphans)
    b.rematch()
    return b


def _png(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    return buf.tobytes() if ok else b""


def _fmt(v, nd=3):
    try:
        return "" if pd.isna(v) else f"{v:.{nd}f}"
    except (TypeError, ValueError):
        return html.escape(str(v))


def build_index_html(b: Batch, summary: pd.DataFrame, ptab: pd.DataFrame, pair_imgs: list[str],
                     lang: str | None = None) -> str:
    T = lambda key, **kw: t(key, lang, **kw)   # noqa: E731
    results = list(b.results.values())
    rows = []
    for res in sorted(results, key=lambda r: (not r.needs_review, r.image_name)):
        stem = html.escape(Path(res.image_name).stem)
        reasons = "<br>".join(html.escape(msg_text(m, lang)) for m in res.messages) or "—"
        sub = summary[summary["image_name"] == res.image_name]
        widths = "<br>".join(f"#{r.groove_id}: {_fmt(r.mean_um)} ± {_fmt(r.std_um)}" for r in sub.itertuples())
        badge = (f'<span class="rv">{T("html.review")}</span>' if res.needs_review
                 else f'<span class="ok">{T("html.ok")}</span>')
        s = res.scale
        conf = T("scale.conf", c=s.confidence) if s.source == "ocr" else ""
        scale = (f"{s.value_um} µm / {s.bar_px:.0f} px ({T('source.' + s.source)}{conf})"
                 if s.um_per_px else T("html.none"))
        rows.append(f"<tr><td>{badge}</td><td>{html.escape(res.image_name)}<br>"
                    f"<a href='overlays/{stem}.png'><img src='overlays/{stem}.png'></a></td>"
                    f"<td>{scale}</td><td>{widths or '—'}</td><td>{reasons}</td></tr>")
    prow = []
    for r in ptab.itertuples():
        warn = warn_text(r.warning if isinstance(r.warning, str) else "", lang)
        cls = " class='warn'" if warn else ""
        post_id = "" if pd.isna(r.post_groove_id) else f"#{int(r.post_groove_id)}"
        prow.append(f"<tr{cls}><td>{html.escape(r.pre_image)}</td><td>{html.escape(r.post_image)}</td>"
                    f"<td>#{r.groove_id}</td><td>{post_id}</td><td>{_fmt(r.w1_um)}</td><td>{_fmt(r.w2_um)}</td>"
                    f"<td>{_fmt(r.d_um)}</td><td>{_fmt(r.d_over_w1)}</td><td>{html.escape(warn)}</td></tr>")
    pimgs = "".join(f"<a href='pairs/{html.escape(p)}'><img class='pair' src='pairs/{html.escape(p)}'></a>"
                    for p in pair_imgs)
    n_rev = sum(r.needs_review for r in results)
    heads_p = "".join(f"<th>{h}</th>" for h in (T("col.pre"), T("col.post"), T("col.g"), T("col.pg"),
                                               "w₁", "w₂", "d", "d/w₁", T("col.warn")))
    heads_i = "".join(f"<th>{T(k)}</th>" for k in ("html.verdict", "html.image", "html.scale", "html.widths",
                                                  "html.notes"))
    return f"""<!doctype html><html lang="{lang or get_lang()}"><head><meta charset="utf-8"><title>{T("html.title")}</title>
<style>
body{{font-family:'Yu Gothic UI','Meiryo',sans-serif;margin:16px;color:#222}}
table{{border-collapse:collapse;margin:8px 0 24px}} td,th{{border:1px solid #ccc;padding:4px 8px;vertical-align:top;font-size:13px}}
th{{background:#f2f2f2}} img{{max-width:420px}} img.pair{{max-width:880px;display:block;margin:8px 0}}
.rv{{background:#d33;color:#fff;padding:2px 6px;border-radius:3px}} .ok{{background:#2a2;color:#fff;padding:2px 6px;border-radius:3px}}
tr.warn td{{background:#fff3f3}}
</style></head><body>
<h1>{T("html.title")}</h1>
<p>{T("html.lead", n=len(results), r=n_rev)}</p>
<h2>{T("html.pairs")}</h2>
<table><tr>{heads_p}</tr>
{''.join(prow) or f'<tr><td colspan=9>{T("html.no_pairs")}</td></tr>'}</table>
{pimgs}
<h2>{T("html.per_image")}</h2>
<table><tr>{heads_i}</tr>
{''.join(rows)}</table>
</body></html>"""


def _pdf(b: Batch) -> bytes:
    items = []
    for name, res in b.results.items():
        legacy = sections_to_legacy_csv(res)
        ov = _png(draw_result(b.images[name], res))
        orig = _png(b.images[name])
        for gr in res.grooves:
            mask = np.where(gr.groove.mask, 0, 255).astype(np.uint8) if gr.groove.mask is not None else None
            items.append({"image_name": f"{name}  #{gr.groove.id}",
                          "df": legacy[legacy["groove_id"] == gr.groove.id],
                          "orig_img_bytes": orig, "mask_bytes": _png(mask) if mask is not None else orig,
                          "overlay_bytes": ov, "scalebar_um": res.scale.value_um or 0.0})
    return report.generate_batch_pdf_report_bytes(items) if items else b""


def _num(v):
    try:
        return None if v is None or (isinstance(v, float) and np.isnan(v)) else (int(v) if isinstance(v, (np.integer,)) else float(v) if isinstance(v, (float, np.floating)) else v)
    except TypeError:
        return v


def to_json_dict(b: Batch) -> dict:
    """機械が読む用の結果（Claude などからコマンドで呼んだときに使う）。候補は採用していないものも含む"""
    images = []
    for name in sorted(b.results):
        res = b.results[name]
        um = res.scale.um_per_px or 1.0
        s = res.scale
        images.append({
            "name": name, "needs_review": bool(res.needs_review),
            "messages": [dict(m, text=msg_text(m, "en")) if isinstance(m, dict) else {"code": "", "args": {}, "text": m}
                         for m in res.messages],
            "edge_method": res.edge_method, "unit": "um" if s.um_per_px else "px",
            "scale": {"um_per_px": _num(s.um_per_px), "bar_px": _num(s.bar_px), "value_um": _num(s.value_um),
                      "source": s.source, "confidence": _num(s.confidence),
                      "pt1": [float(v) for v in s.pt1] if s.pt1 is not None else None,
                      "pt2": [float(v) for v in s.pt2] if s.pt2 is not None else None},
            "candidates": [{
                "id": c.groove.id, "selected": bool(c.selected), "nested_in": c.nested_in,
                "mean_um": _num(c.mean_um), "std_um": _num(c.std_um), "mean_um_midlevel": _num(c.mean_um_midlevel),
                "mean_um_otsu": _num(c.mean_um_otsu), "n_valid": int(c.n_valid), "valid_ratio": _num(c.valid_ratio),
                "needs_review": bool(c.needs_review), "angle_deg": _num(c.groove.angle_deg),
                "length_um": _num(c.groove.length_px * um), "center_px": [_num(c.groove.cx), _num(c.groove.cy)],
            } for c in (res.candidates or res.grooves)],
        })
    pairs = []
    for t in b.pair_tables():
        for r in t.to_dict("records"):
            pairs.append({k: (_num(v) if k != "warning" else (v if isinstance(v, str) else "")) for k, v in r.items()})
    return {"images": images, "pairs": pairs}


def bundle_files(b: Batch, with_pdf: bool = True, lang: str | None = None) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    files["results.json"] = json.dumps(to_json_dict(b), ensure_ascii=False, indent=1).encode("utf-8")
    results = list(b.results.values())
    secs = [sections_to_legacy_csv(r) for r in results]
    files["sections.csv"] = pd.concat(secs, ignore_index=True).to_csv(index=False).encode("utf-8-sig")
    summary = summary_table(results)
    files["summary.csv"] = summary.to_csv(index=False).encode("utf-8-sig")
    tabs = [t.dropna(axis=1, how="all") for t in b.pair_tables() if not t.empty]
    ptab = (pd.concat(tabs, ignore_index=True).reindex(columns=PAIR_COLS) if tabs
            else pd.DataFrame(columns=PAIR_COLS))
    files["pairs.csv"] = ptab.to_csv(index=False).encode("utf-8-sig")
    for name, res in b.results.items():
        files[f"overlays/{Path(name).stem}.png"] = _png(draw_result(b.images[name], res))
    pair_imgs = []
    for pre_n, post_n in b.pairs:
        fn = f"{Path(pre_n).stem}__{Path(post_n).stem}.png"
        files[f"pairs/{fn}"] = _png(draw_pair(b.images[pre_n], b.results[pre_n], b.images[post_n],
                                              b.results[post_n], b.matches.get((pre_n, post_n), [])))
        pair_imgs.append(fn)
    files["index.html"] = build_index_html(b, summary, ptab, pair_imgs, lang).encode("utf-8")
    if with_pdf:
        pdf = _pdf(b)
        if pdf:
            files["report.pdf"] = pdf
    return files


def bundle_zip(b: Batch, with_pdf: bool = True, lang: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for k, v in bundle_files(b, with_pdf, lang).items():
            zf.writestr(k, v)
    return buf.getvalue()
