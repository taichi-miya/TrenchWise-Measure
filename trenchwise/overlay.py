"""
overlay.py - overlay画像・mask画像の生成
"""
from __future__ import annotations

import cv2
import numpy as np


def draw_overlay(
    base_img: np.ndarray,
    sample_points: list[dict],
    scale_pt1: tuple[int, int] | None,
    scale_pt2: tuple[int, int] | None,
    roi_offset: tuple[int, int] = (0, 0),
    section_stride: int = 10,
) -> np.ndarray:
    """
    元画像にoverlay描画した画像（BGR）を返す。

    Parameters
    ----------
    base_img       : BGR ndarray（元画像またはROI）
    sample_points  : measure.get_sample_points_for_overlay() の結果
                     各点座標は元画像座標系
    scale_pt1/pt2  : スケールバー端点（元画像座標系）
    roi_offset     : groove ROI左上の元画像座標 (x0, y0)
    """
    out = base_img.copy()
    if out.ndim == 2:
        out = cv2.cvtColor(out, cv2.COLOR_GRAY2BGR)

    x0, y0 = roi_offset

    # ── 計測断面（シアン）＋左右交点（マゼンタ小丸） ──
    for sp in sample_points:
        lx, ly = int(round(sp["lx"])), int(round(sp["ly"]))
        rx, ry = int(round(sp["rx"])), int(round(sp["ry"]))
        cv2.line(out, (lx, ly), (rx, ry), (255, 230, 0), 1, cv2.LINE_AA)  # シアン
        cv2.circle(out, (lx, ly), 3, (255, 0, 200), -1, cv2.LINE_AA)       # マゼンタ
        cv2.circle(out, (rx, ry), 3, (255, 0, 200), -1, cv2.LINE_AA)

    # ── スケールバー端点（黄色 × マーカー） ──
    if scale_pt1 is not None:
        _draw_cross(out, scale_pt1, (0, 230, 255), size=8, thickness=2)
    if scale_pt2 is not None:
        _draw_cross(out, scale_pt2, (0, 230, 255), size=8, thickness=2)

    return out


def make_mask_image(mask: np.ndarray) -> np.ndarray:
    """
    二値マスク（0/255）をグレースケール画像として返す（そのままPNG保存可）。
    """
    return mask.copy()


# ──────────────────────────────────────────────
def _draw_cross(
    img: np.ndarray,
    pt: tuple[int, int],
    color: tuple[int, int, int],
    size: int = 8,
    thickness: int = 2,
):
    x, y = int(round(pt[0])), int(round(pt[1]))
    cv2.line(img, (x - size, y - size), (x + size, y + size), color, thickness, cv2.LINE_AA)
    cv2.line(img, (x + size, y - size), (x - size, y + size), color, thickness, cv2.LINE_AA)


# ──────────────────────────────────────────────
# 自動計測の結果の描画
# ──────────────────────────────────────────────
OK_COLOR = (60, 200, 60)        # BGR 緑
REVIEW_COLOR = (40, 40, 230)    # BGR 赤
EDGE_COLOR = (255, 0, 200)      # マゼンタ
SECTION_COLOR = (255, 230, 0)   # シアン
SCALE_COLOR = (0, 230, 255)     # 黄
CANDIDATE_COLOR = (150, 150, 150)  # 灰（採用していない候補）


def _to_bgr(img: np.ndarray) -> np.ndarray:
    out = img.copy()
    if out.ndim == 2:
        out = cv2.cvtColor(out, cv2.COLOR_GRAY2BGR)
    elif out.shape[2] == 4:
        out = cv2.cvtColor(out, cv2.COLOR_BGRA2BGR)
    if out.dtype != np.uint8:
        out = cv2.normalize(out, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    return out


def _label(img, text, org, color, scale=0.6):
    x, y = int(org[0]), int(org[1])
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 4, cv2.LINE_AA)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def _groove_box(g) -> np.ndarray:
    p0, p1 = np.asarray(g.p0, float), np.asarray(g.p1, float)
    d = p1 - p0
    n = np.hypot(*d) or 1.0
    across = np.array([-d[1], d[0]]) / n
    hw = max(g.width_px, 4) / 2 + 6
    return np.round(np.array([p0 + across * hw, p1 + across * hw, p1 - across * hw, p0 - across * hw])).astype(np.int32)


def draw_result(img_bgr: np.ndarray, res, stride: int = 10, labels: dict[int, str] | None = None) -> np.ndarray:
    """番号付きの溝の枠（要確認は赤）・断面の左右境界点・スケールバーを描く。labels で番号の表示を差し替えられる"""
    out = _to_bgr(img_bgr)
    unit = "um" if res.scale.um_per_px else "px"
    for c in getattr(res, "candidates", []):          # 採用していない候補は灰色の細い枠と（番号）
        if not c.selected:
            cv2.polylines(out, [_groove_box(c.groove)], True, CANDIDATE_COLOR, 1, cv2.LINE_AA)
            _label(out, f"(#{c.groove.id})", (c.groove.cx + 8, c.groove.cy + 14), CANDIDATE_COLOR, 0.5)
    for gr in res.grooves:
        g = gr.groove
        color = REVIEW_COLOR if gr.needs_review else OK_COLOR
        cv2.polylines(out, [_groove_box(g)], True, color, 2, cv2.LINE_AA)
        df = gr.sections
        ok = df[df["quality_flag"] == 0]
        for _, r in ok.iloc[::max(1, stride)].iterrows():
            lp = (int(round(r["left_x_px"])), int(round(r["left_y_px"])))
            rp = (int(round(r["right_x_px"])), int(round(r["right_y_px"])))
            cv2.line(out, lp, rp, SECTION_COLOR, 1, cv2.LINE_AA)
            cv2.circle(out, lp, 2, EDGE_COLOR, -1, cv2.LINE_AA)
            cv2.circle(out, rp, 2, EDGE_COLOR, -1, cv2.LINE_AA)
        name = (labels or {}).get(g.id, f"#{g.id}")
        _label(out, f"{name}  {gr.mean_um:.3f} {unit}", (g.cx + 8, g.cy - 8), color)
    s = res.scale
    if s.pt1 is not None and s.pt2 is not None:
        # 測ったバーの区間を太線で示す（どこを何 µm とみなしたかを目で確かめられるように）
        p1 = (int(round(s.pt1[0])), int(round(s.pt1[1])))
        p2 = (int(round(s.pt2[0])), int(round(s.pt2[1])))
        cv2.line(out, p1, p2, SCALE_COLOR, 3, cv2.LINE_AA)
        _draw_cross(out, s.pt1, SCALE_COLOR)
        _draw_cross(out, s.pt2, SCALE_COLOR)
        val = f"{s.value_um:g} um" if s.value_um else "? um"
        # put the label below the bar (the instrument's own text is usually above it) / 装置の文字と重ならないよう下に
        ty = max(p1[1], p2[1]) + 24
        if ty > out.shape[0] - 4:
            ty = min(p1[1], p2[1]) - 14
        _label(out, f"{val} = {s.bar_px:.0f} px ({s.source})", (min(p1[0], p2[0]), ty), SCALE_COLOR)
    return out


def draw_pair(pre_img, pre, post_img, post, matches) -> np.ndarray:
    """照射前（左）と照射後（右）を並べ、対応する溝に同じ番号を描く"""
    left = draw_result(pre_img, pre)
    post_labels = {m.post_id: f"#{m.pre_id}" for m in matches if m.post_id is not None}
    unmatched = {g.groove.id for g in post.grooves} - set(post_labels)
    post_labels.update({i: f"(post {i})" for i in unmatched})
    right = draw_result(post_img, post, labels=post_labels)
    h = max(left.shape[0], right.shape[0])
    rs = [cv2.resize(im, (int(im.shape[1] * h / im.shape[0]), h)) for im in (left, right)]
    sep = np.full((h, 8, 3), 255, np.uint8)
    out = np.hstack([rs[0], sep, rs[1]])
    _label(out, "pre (unirr)", (10, 28), (255, 255, 255), 0.9)
    _label(out, "post (irrd)", (rs[0].shape[1] + 18, 28), (255, 255, 255), 0.9)
    return out
