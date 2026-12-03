"""
detect.py - SEM 画像の情報帯の検出と、細長い暗い溝の候補検出
"""
from __future__ import annotations

import cv2
import numpy as np
from skimage.filters import threshold_multiotsu

from trenchwise.types import Groove

BAND_DARK_FRAC = 1 / 3     # 行の中央値が画像中央値のこの割合未満なら情報帯の行
BAND_MIN_ROWS = 10
MIN_RECTANGULARITY = 0.8
MIN_LENGTH_PX = 50
RIM_BLOCK = 31             # 明るい縁を拾う適応しきい値の窓 [px]
RIM_C = -4                 # 局所平均より何段明るければ縁とみなすか（負=明るい側）
RIM_CLOSES = (9, 15)       # 縁の切れ目をふさぐ大きさ [px]（細い溝用・切れ目の大きい縁用）
MIN_WIDTH_PX = 6
BORDER_MARGIN_PX = 5
MAX_GROOVE_WIDTH_FRAC = 0.15  # 溝幅の上限（画像の長辺に対する割合）
ROW_BUCKET_PX = 50         # 番号付けで同じ段とみなす y の幅


def find_info_band(gray: np.ndarray) -> int:
    h = gray.shape[0]
    med = float(np.median(gray))
    row_med = np.median(gray, axis=1)
    y = h
    while y > 0 and row_med[y - 1] < med * BAND_DARK_FRAC:
        y -= 1
    return y if h - y >= BAND_MIN_ROWS else h


def _groove_from_points(xs: np.ndarray, ys: np.ndarray) -> tuple[Groove, float] | None:
    """画素座標（全体座標）から溝の形と矩形度を求める。mask はまだ作らない"""
    if xs.size < 5:
        return None
    pts = np.stack([xs, ys], axis=1).astype(np.float64)
    c = pts.mean(axis=0)
    evals, evecs = np.linalg.eigh(np.cov((pts - c).T))
    v = evecs[:, 1]
    if v[0] < 0 or (v[0] == 0 and v[1] > 0):
        v = -v
    q = pts - c
    proj = q @ v
    length = float(proj.max() - proj.min() + 1)
    width = float(xs.size / length)
    across = q @ np.array([-v[1], v[0]])
    spread = float(np.percentile(across, 99) - np.percentile(across, 1) + 1)
    rect = xs.size / (length * spread)
    angle = float(np.degrees(np.arctan2(-v[1], v[0])))
    angle = ((angle + 90) % 180) - 90
    g = Groove(id=0, cx=float(c[0]), cy=float(c[1]), angle_deg=angle, length_px=length, width_px=width,
               p0=tuple(c + v * proj.min()), p1=tuple(c + v * proj.max()), mask=None, area_px=int(xs.size))
    return g, rect


def _dark_mask(sub: np.ndarray) -> np.ndarray:
    """段1: 背景より暗い溝（暗いスリット）"""
    blur = cv2.GaussianBlur(sub, (5, 5), 0)
    _, bw = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    bw = cv2.morphologyEx(bw, cv2.MORPH_OPEN, k)
    bw = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))
    return bw


def _very_dark_mask(sub: np.ndarray) -> np.ndarray:
    """段3: 3段階の Otsu で最も暗い層（背景も暗めの粗い面で、より深く暗い溝）"""
    blur = cv2.GaussianBlur(sub, (5, 5), 0)
    try:
        t = threshold_multiotsu(blur, classes=3)[0]
    except ValueError:
        return np.zeros_like(sub)
    bw = np.where(blur <= t, 255, 0).astype(np.uint8)
    bw = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))
    return cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7)))


def _rim_enclosed_mask(sub: np.ndarray, close_px: int = 9) -> np.ndarray:
    """段2: 明るい縁に囲まれた領域（内部が背景と同じくらいの明るさの溝）"""
    blur = cv2.GaussianBlur(sub, (3, 3), 0)
    bright = cv2.adaptiveThreshold(blur, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY,
                                   RIM_BLOCK, RIM_C)
    bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE,
                              cv2.getStructuringElement(cv2.MORPH_RECT, (close_px, close_px)))
    inner = cv2.bitwise_not(bright)
    return cv2.morphologyEx(inner, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))


def _candidates(bw: np.ndarray, offset: tuple[int, int], full_shape: tuple[int, int],
                min_area_px: int, min_elongation: float) -> list[Groove]:
    n, labels, stats, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    x0, y0 = offset
    out: list[Groove] = []
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < min_area_px:
            continue
        bx, by, bwd, bht = stats[i, :4]
        m = BORDER_MARGIN_PX
        touches = (int(bx <= m) + int(by <= m) + int(bx + bwd >= bw.shape[1] - m)
                   + int(by + bht >= bw.shape[0] - m))
        if touches >= 3:      # 画像の 3 辺以上に接する＝試料端の外などの広い帯
            continue
        ys, xs = np.nonzero(labels[by:by + bht, bx:bx + bwd] == i)
        xs, ys = xs + bx + x0, ys + by + y0
        r = _groove_from_points(xs, ys)
        if r is None:
            continue
        g, rect = r
        if g.length_px < MIN_LENGTH_PX or g.width_px < MIN_WIDTH_PX:
            continue
        if g.width_px > MAX_GROOVE_WIDTH_FRAC * max(full_shape):
            continue
        if g.length_px / max(g.width_px, 1e-6) < min_elongation or rect < MIN_RECTANGULARITY:
            continue
        g.mask = np.zeros(full_shape, bool)
        g.mask[ys, xs] = True
        g.rectangularity = rect
        out.append(g)
    return out


def _rectangularity(g: Groove) -> float:
    return g.rectangularity


def _iou(a: Groove, b: Groove) -> float:
    inter = np.logical_and(a.mask, b.mask).sum()
    return inter / max(np.logical_or(a.mask, b.mask).sum(), 1)


def detect_grooves(
    gray: np.ndarray,
    roi: tuple[int, int, int, int] | None = None,
    min_area_px: int = 150,
    min_elongation: float = 3.0,
) -> list[Groove]:
    if gray.ndim != 2:
        raise ValueError("gray image required")
    h, w = gray.shape
    if roi is not None:
        x0, y0, x1, y1 = roi
    else:
        x0, y0, x1, y1 = 0, 0, w, find_info_band(gray)
    sub = gray[y0:y1, x0:x1]
    if sub.size == 0:
        return []

    found = _candidates(_dark_mask(sub), (x0, y0), (h, w), min_area_px, min_elongation)
    extra = (_candidates(_very_dark_mask(sub), (x0, y0), (h, w), min_area_px, min_elongation)
             + [g for cl in RIM_CLOSES
                for g in _candidates(_rim_enclosed_mask(sub, cl), (x0, y0), (h, w), min_area_px, min_elongation)])
    for g in extra:
        dup = [f for f in found if _iou(f, g) > 0.3]
        if not dup:
            found.append(g)
        elif _rectangularity(g) > max(_rectangularity(f) for f in dup):
            found = [f for f in found if f not in dup] + [g]

    found.sort(key=lambda g: (int(g.cy // ROW_BUCKET_PX), g.cx))
    for k, g in enumerate(found, start=1):
        g.id = k
    return found
