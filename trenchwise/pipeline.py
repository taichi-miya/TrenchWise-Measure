"""
pipeline.py - 1 枚の画像の自動解析（スケール → 溝検出 → 断面計測 → 統計）
"""
from __future__ import annotations

import cv2
import numpy as np
import pandas as pd

from trenchwise.detect import detect_grooves
from trenchwise.profile_edges import FLAG_LOW_CONTRAST, FLAG_OK, MIN_CONTRAST, measure_sections
from trenchwise.scalebar import auto_scale
from trenchwise.i18n import msg
from trenchwise.types import GrooveResult, ImageResult, ScaleResult

EDGE_METHODS = ("midlevel", "otsu")
METHOD_ALIASES = {"otsu_legacy": "otsu"}   # 旧名も受け付ける
REVIEW_VALID_RATIO = 0.7      # 有効断面率がこれ未満の溝は要確認
AUTO_DROP_VALID_RATIO = 0.3   # 境界が見つかる断面がこれ未満なら溝ではない（影・汚れ）とみなして自動で外す
MIN_VALID_SECTIONS = 10       # 正常判定の断面がこれ未満なら、低コントラストの断面も使って値を出す（要確認）
SCALE_CONFIDENT = 0.75
NEST_FRAC = 0.6              # 候補の画素のこの割合以上がほかの溝の枠内なら「入れ子」
NEST_MARGIN_MIN_PX = 8.0     # 入れ子判定で外側の溝の枠を広げる最小幅 [px]

LEGACY_COLS = ["image_name", "s_um", "width_um", "width_px", "x_px", "y_px", "left_x_px", "left_y_px",
               "right_x_px", "right_y_px", "quality_flag", "um_per_px", "bar_px", "groove_roi", "scale_roi"]
EXTRA_COLS = ["width_um_midlevel", "width_um_otsu", "width_px_midlevel", "width_px_otsu", "angle_deg",
              "edge_method", "contrast", "groove_id", "scale_source"]


def to_gray(img: np.ndarray) -> np.ndarray:
    """BGR / BGRA / グレー / 16bit を 8bit グレーへ"""
    a = img
    if a.ndim == 3:
        if a.shape[2] == 4:
            a = a[:, :, :3]
        if a.shape[2] == 3:
            b, g, r = (a[:, :, i].astype(np.float64) for i in range(3))
            a = 0.114 * b + 0.587 * g + 0.299 * r
        else:
            a = a[:, :, 0]
    if a.dtype == np.uint8:
        return a
    a = a.astype(np.float64)
    if img.dtype == np.uint16:
        a = a / (16.0588 if a.max() <= 4095 else 257.0)   # 12bit / 16bit
    return np.clip(np.round(a), 0, 255).astype(np.uint8)


def trimmed_stats(widths: pd.Series) -> tuple[float, float, int]:
    """既存の統計と同じ: 有効点を並び順のまま両端 5% ずつ棄却して平均・標準偏差"""
    s = pd.Series(widths).dropna().reset_index(drop=True)
    n = len(s)
    trim = int(n * 0.05)
    if trim > 0 and n > 2 * trim:
        s = s.iloc[trim:-trim]
    if len(s) == 0:
        return float("nan"), float("nan"), 0
    return float(s.mean()), float(s.std()) if len(s) > 1 else 0.0, int(len(s))


def analyze_image(
    img: np.ndarray,
    image_name: str,
    um_per_px: float | None = None,
    edge_method: str = "midlevel",
    otsu_offset: int = 0,
    roi: tuple | None = None,
    exclude_ids: set[int] = frozenset(),
    memory_path: str | None = "scale_memory.json",
    selected_ids: set[int] | None = None,
    scale_override: ScaleResult | None = None,
) -> ImageResult:
    """selected_ids: 採用する溝の番号（None なら自動: 入れ子でない候補）。exclude_ids は採用から外す番号（旧方式の互換）。
    scale_override: 本人が決めたスケール（検出したバー＝何 µm、または手で引いたバー）"""
    edge_method = METHOD_ALIASES.get(edge_method, edge_method)
    if edge_method not in EDGE_METHODS:
        raise ValueError(f"edge_method must be one of {EDGE_METHODS}")
    gray = to_gray(img)
    msgs: list[str] = []

    if scale_override is not None and scale_override.um_per_px:
        scale = scale_override
    elif um_per_px:
        scale = ScaleResult(um_per_px=float(um_per_px), source="manual")
    else:
        scale = auto_scale(gray, memory_path=memory_path)
    if scale.um_per_px is None:
        msgs.append(msg("scale_unreadable"))
    elif scale.source == "ocr" and scale.confidence < SCALE_CONFIDENT:
        msgs.append(msg("scale_uncertain", value=scale.value_um))
    elif scale.source == "remembered":
        msgs.append(msg("scale_remembered", umpp=scale.um_per_px))
    um = scale.um_per_px or 1.0

    suffix = edge_method
    results: list[GrooveResult] = []
    for g in detect_grooves(gray, roi=roi):
        df = measure_sections(gray, g, um_per_px=um, otsu_offset=otsu_offset)
        if df.empty:
            continue
        df["width_px"] = df[f"width_px_{suffix}"]
        df["width_um"] = df[f"width_um_{suffix}"]
        ok = df["quality_flag"] == FLAG_OK
        valid_ratio = float(ok.mean())
        edge_found = df["quality_flag"].isin([FLAG_OK, FLAG_LOW_CONTRAST])
        if edge_found.mean() < AUTO_DROP_VALID_RATIO or df["contrast"].median() < MIN_CONTRAST:
            msgs.append(msg("auto_dropped", id=g.id))
            continue
        if ok.sum() < MIN_VALID_SECTIONS:
            # 低コントラストで正常判定の断面が少ない: 境界が見つかった断面で値を出し、要確認にする
            ok = edge_found
        mean, std, n = trimmed_stats(df.loc[ok, "width_um"])
        mm, _, _ = trimmed_stats(df.loc[ok, "width_um_midlevel"])
        mo, _, _ = trimmed_stats(df.loc[ok, "width_um_otsu"])
        review = valid_ratio < REVIEW_VALID_RATIO
        results.append(GrooveResult(groove=g, sections=df, mean_um=mean, std_um=std, n_valid=n,
                                    valid_ratio=valid_ratio, mean_um_midlevel=mm, mean_um_otsu=mo,
                                    needs_review=review))
    mark_nested(results)
    res = ImageResult(image_name=image_name, shape=gray.shape, scale=scale, grooves=[],
                      edge_method=edge_method, needs_review=False, candidates=results, base_messages=msgs)
    if selected_ids is None and exclude_ids:
        selected_ids = {c.groove.id for c in results if c.nested_in is None} - set(exclude_ids)
    return apply_selection(res, selected_ids)


def _box_mask(g, shape: tuple[int, int], margin: float = 3.0) -> np.ndarray:
    p0, p1 = np.asarray(g.p0, float), np.asarray(g.p1, float)
    d = p1 - p0
    n = float(np.hypot(*d)) or 1.0
    across = np.array([-d[1], d[0]]) / n
    along = d / n
    hw = max(g.width_px, 2.0) / 2 + margin
    pts = np.array([p0 - along * margin + across * hw, p1 + along * margin + across * hw,
                    p1 + along * margin - across * hw, p0 - along * margin - across * hw])
    m = np.zeros(shape, np.uint8)
    cv2.fillPoly(m, [np.round(pts).astype(np.int32)], 1)
    return m.astype(bool)


def mark_nested(cands: list[GrooveResult]) -> None:
    """ほかの（より大きい）候補の枠の内側にほぼ収まる候補に nested_in を付ける（溝の中の溝・底の影など）"""
    for c in cands:
        c.nested_in = None
    big_first = sorted(cands, key=lambda c: -c.groove.area_px)
    for i, inner in enumerate(big_first):
        m = inner.groove.mask
        if m is None or not m.any():
            continue
        for outer in big_first[:i]:
            if outer.groove.mask is None:
                continue
            # 暗い底の枠を側壁ぶん（底の幅の半分、最低 8 px）広げて判定する
            margin = max(0.5 * outer.groove.width_px, NEST_MARGIN_MIN_PX)
            frac = np.logical_and(m, _box_mask(outer.groove, m.shape, margin)).sum() / m.sum()
            if frac >= NEST_FRAC:
                inner.nested_in = outer.groove.id
                break


def apply_selection(res: ImageResult, selected_ids: set[int] | None) -> ImageResult:
    """採用する溝を決め直す（解析はやり直さない）。None なら自動: 入れ子でない候補をすべて採用"""
    for c in res.candidates:
        c.selected = (c.nested_in is None) if selected_ids is None else (c.groove.id in selected_ids)
    res.grooves = [c for c in res.candidates if c.selected]
    msgs = list(res.base_messages)
    for g in res.grooves:
        if g.needs_review:
            msgs.append(msg("low_valid", id=g.groove.id, ratio=g.valid_ratio))
    n_nested = sum(1 for c in res.candidates if c.nested_in is not None and not c.selected)
    if n_nested:
        msgs.append(msg("nested_unselected", n=n_nested))
    if not res.grooves:
        msgs.append(msg("none_selected") if res.candidates else msg("none_found"))
    s = res.scale
    res.messages = msgs
    res.needs_review = (not res.grooves or s.um_per_px is None
                        or (s.source == "ocr" and s.confidence < SCALE_CONFIDENT)
                        or s.source == "remembered"
                        or any(g.needs_review for g in res.grooves))
    return res


def _bbox(mask: np.ndarray | None) -> str:
    if mask is None or not mask.any():
        return "0,0,0,0"
    ys, xs = np.nonzero(mask)
    return f"{xs.min()},{ys.min()},{xs.max()},{ys.max()}"


def _scale_roi(s: ScaleResult) -> str:
    if s.pt1 is None or s.pt2 is None:
        return "0,0,0,0"
    return f"{int(s.pt1[0])},{int(s.pt1[1]) - 5},{int(s.pt2[0])},{int(s.pt2[1]) + 5}"


def sections_to_legacy_csv(res: ImageResult) -> pd.DataFrame:
    frames = []
    for gr in res.grooves:
        df = gr.sections.copy()
        df["image_name"] = res.image_name
        df["um_per_px"] = round(res.scale.um_per_px, 6) if res.scale.um_per_px else np.nan
        df["bar_px"] = round(res.scale.bar_px, 2)
        df["groove_roi"] = _bbox(gr.groove.mask)
        df["scale_roi"] = _scale_roi(res.scale)
        df["angle_deg"] = round(gr.groove.angle_deg, 2)
        df["edge_method"] = res.edge_method
        df["groove_id"] = gr.groove.id
        df["scale_source"] = res.scale.source
        frames.append(df)
    if not frames:
        return pd.DataFrame(columns=LEGACY_COLS + EXTRA_COLS)
    out = pd.concat(frames, ignore_index=True)
    return out[LEGACY_COLS + EXTRA_COLS]


def summary_table(results: list[ImageResult]) -> pd.DataFrame:
    rows = []
    for res in results:
        um = res.scale.um_per_px or 1.0
        for gr in res.grooves:
            rows.append({
                "image_name": res.image_name, "groove_id": gr.groove.id,
                "angle_deg": round(gr.groove.angle_deg, 2), "length_um": round(gr.groove.length_px * um, 3),
                "mean_um": gr.mean_um, "std_um": gr.std_um,
                "mean_um_midlevel": gr.mean_um_midlevel, "mean_um_otsu": gr.mean_um_otsu,
                "n_valid": gr.n_valid, "valid_ratio": round(gr.valid_ratio, 3),
                "edge_method": res.edge_method, "scale_source": res.scale.source,
                "needs_review": bool(gr.needs_review or res.needs_review),
            })
    cols = ["image_name", "groove_id", "angle_deg", "length_um", "mean_um", "std_um", "mean_um_midlevel",
            "mean_um_otsu", "n_valid", "valid_ratio", "edge_method", "scale_source", "needs_review"]
    return pd.DataFrame(rows, columns=cols)
