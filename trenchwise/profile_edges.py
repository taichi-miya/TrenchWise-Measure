"""
profile_edges.py - 溝の長手方向に垂直な輝度プロファイルから、暗部の境界をサブピクセルで求める

新方式（midlevel）: 境界 = 溝中央の暗レベルと、その側の縁の明るさのピークの中間の輝度を、
                    中心から外へ最初に横切る位置
旧方式（otsu）    : 境界 = 溝付近の Otsu しきい値 + offset を中心から外へ最初に横切る位置
"""
from __future__ import annotations

import cv2
import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter1d, map_coordinates

from trenchwise.types import Groove

SUB = 0.1                 # プロファイルの刻み [px]
MIN_STEP_PX = 1.0         # 断面の間隔の下限 [px]
CHUNK_SECTIONS = 100      # 一度に計算する断面の数
MIN_CONTRAST = 4.0        # 明暗差の絶対的な下限（8bit 階調）
CONTRAST_SNR = 5.0        # 明暗差が溝中央のノイズ（標準偏差）の何倍未満なら低コントラストか
OUTLIER_WIN = 21          # 外れ値判定の移動中央値の窓（断面数）
OUTLIER_FRAC = 0.25       # 移動中央値からの許容ずれ

FLAG_OK, FLAG_NO_EDGE, FLAG_OUTLIER, FLAG_LOW_CONTRAST = 0, 1, 2, 3


def _unit_axes(g: Groove) -> tuple[np.ndarray, np.ndarray, float]:
    p0, p1 = np.asarray(g.p0, float), np.asarray(g.p1, float)
    d = p1 - p0
    L = float(np.hypot(*d))
    along = d / L if L > 0 else np.array([1.0, 0.0])
    across = np.array([-along[1], along[0]])
    return along, across, L


def _crossing(prof: np.ndarray, c: int, level: float, step: int) -> float | None:
    """index c から step(+1/-1) 方向へ、prof >= level となる最初の位置（線形補間, index単位）"""
    i = c
    n = len(prof)
    while 0 <= i < n and prof[i] < level:
        i += step
    if not (0 <= i < n) or i == c:
        return None
    j = i - step
    d = prof[i] - prof[j]
    frac = (level - prof[j]) / d if d != 0 else 0.0
    return j + step * frac


def _otsu_level(gray: np.ndarray, g: Groove, along: np.ndarray, across: np.ndarray, L: float) -> float:
    half_w = max(g.width_px, 3.0)
    c = (np.asarray(g.p0, float) + np.asarray(g.p1, float)) / 2
    pts = np.array([c + sa * along * L / 2 + sb * across * half_w for sa, sb in
                    ((-1, -1), (1, -1), (1, 1), (-1, 1))], np.float32)
    m = np.zeros(gray.shape[:2], np.uint8)
    cv2.fillPoly(m, [np.round(pts).astype(np.int32)], 255)
    vals = gray[m > 0]
    if vals.size < 10:
        return float(np.median(gray))
    t, _ = cv2.threshold(vals.reshape(-1, 1).astype(np.uint8), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return float(t)


def measure_sections(
    gray: np.ndarray,
    groove: Groove,
    um_per_px: float,
    step_um: float = 0.1,
    otsu_offset: int = 0,
    band_half_px: int = 2,
) -> pd.DataFrame:
    img = gray.astype(np.float32)
    along, across, L = _unit_axes(groove)
    step_px = step_um / um_per_px if um_per_px and um_per_px > 0 else 1.0
    step_px = max(step_px, MIN_STEP_PX)      # 1 px より細かく切っても同じ画素を測り直すだけ
    ts = np.arange(0.0, L + 1e-9, step_px)
    w0 = max(float(groove.width_px), 2.0)
    R = 1.5 * w0 + 15
    offs = np.arange(-R, R + SUB / 2, SUB)
    bands = np.arange(-band_half_px, band_half_px + 1, dtype=float)
    p0 = np.asarray(groove.p0, float)

    centers = p0[None, :] + ts[:, None] * along[None, :]                       # (n,2)
    raw = np.empty((len(ts), len(offs)), np.float64)
    for a in range(0, len(ts), CHUNK_SECTIONS):                                 # メモリを抑えるため分けて計算
        c = centers[a:a + CHUNK_SECTIONS]
        xy = (c[:, None, None, :]
              + bands[None, :, None, None] * along[None, None, None, :]
              + offs[None, None, :, None] * across[None, None, None, :])      # (n,b,o,2)
        vals = map_coordinates(img, [xy[..., 1].ravel(), xy[..., 0].ravel()], order=1, mode="nearest")
        raw[a:a + len(c)] = vals.reshape(len(c), len(bands), len(offs)).mean(axis=1)
    profs = gaussian_filter1d(raw, 3, axis=1)
    smooth = gaussian_filter1d(profs, 10, axis=1)

    mask_prof = None
    if groove.mask is not None:
        mxy = centers[:, None, :] + offs[None, :, None] * across[None, None, :]
        mi = np.clip(np.round(mxy[..., 1]).astype(int), 0, groove.mask.shape[0] - 1)
        mj = np.clip(np.round(mxy[..., 0]).astype(int), 0, groove.mask.shape[1] - 1)
        mask_prof = groove.mask[mi, mj]

    t_otsu = _otsu_level(gray, groove, along, across, L) + otsu_offset
    zero = len(offs) // 2
    search_c = int(max(0.75 * w0, 5) / SUB)
    core_half = max(int(0.25 * w0 / SUB), 1)
    out_win = int((w0 / 2 + max(10.0, 0.5 * w0)) / SUB)

    rows = []
    for k, t in enumerate(ts):
        p = profs[k]
        c = None
        if mask_prof is not None:
            run = np.flatnonzero(mask_prof[k])
            if run.size:
                breaks = np.flatnonzero(np.diff(run) != 1)
                segs = np.split(run, breaks + 1)
                seg = min(segs, key=lambda s: abs((s[0] + s[-1]) / 2 - zero))
                c = int((seg[0] + seg[-1]) // 2)
        if c is None:
            lo, hi = max(zero - search_c, 0), min(zero + search_c + 1, len(p))
            c = lo + int(np.argmin(smooth[k][lo:hi]))

        dark = float(np.median(p[max(c - core_half, 0):c + core_half + 1]))
        b_left = float(p[max(c - out_win, 0):c + 1].max())
        b_right = float(p[c:c + out_win + 1].max())
        contrast = min(b_left, b_right) - dark
        core = raw[k][max(c - core_half, 0):c + core_half + 1:int(1 / SUB)]
        noise = 1.4826 * float(np.median(np.abs(core - np.median(core)))) if core.size >= 3 else 0.0

        lm = _crossing(p, c, (dark + b_left) / 2, -1)
        rm = _crossing(p, c, (dark + b_right) / 2, +1)
        lo_ = _crossing(p, c, t_otsu, -1)
        ro_ = _crossing(p, c, t_otsu, +1)

        flag = FLAG_OK
        if lm is None or rm is None:
            flag = FLAG_NO_EDGE
        elif contrast < max(MIN_CONTRAST, CONTRAST_SNR * noise):
            flag = FLAG_LOW_CONTRAST

        def to_xy(idx):
            o = offs[0] + idx * SUB
            q = centers[k] + o * across
            return float(q[0]), float(q[1])

        if lm is not None and rm is not None:
            wm = (rm - lm) * SUB
            lx, ly = to_xy(lm)
            rx, ry = to_xy(rm)
        else:
            wm = np.nan
            lx = ly = rx = ry = np.nan
        wo = (ro_ - lo_) * SUB if (lo_ is not None and ro_ is not None) else np.nan

        rows.append({
            "s_um": round(float(t * um_per_px), 4),
            "x_px": (lx + rx) / 2 if flag != FLAG_NO_EDGE else float(centers[k][0]),
            "y_px": (ly + ry) / 2 if flag != FLAG_NO_EDGE else float(centers[k][1]),
            "left_x_px": lx, "left_y_px": ly, "right_x_px": rx, "right_y_px": ry,
            "width_px_midlevel": wm, "width_um_midlevel": wm * um_per_px,
            "width_px_otsu": wo, "width_um_otsu": wo * um_per_px,
            "contrast": round(contrast, 2),
            "quality_flag": flag,
        })

    df = pd.DataFrame(rows)
    if df.empty:
        return df
    ok = df["quality_flag"] == FLAG_OK
    med = df["width_px_midlevel"].where(ok).rolling(OUTLIER_WIN, center=True, min_periods=3).median()
    out = ok & ((df["width_px_midlevel"] - med).abs() > OUTLIER_FRAC * med)
    df.loc[out, "quality_flag"] = FLAG_OUTLIER
    df["width_px"] = df["width_px_midlevel"]
    df["width_um"] = df["width_um_midlevel"]
    return df
