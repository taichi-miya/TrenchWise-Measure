"""合成の溝画像（真の幅が分かっている）を作る。テスト専用。"""
from __future__ import annotations

import cv2
import numpy as np

SS = 4  # 超解像の倍率（面積平均でアンチエイリアス）


def _axes(angle_deg: float) -> tuple[np.ndarray, np.ndarray]:
    a = np.deg2rad(angle_deg)
    along = np.array([np.cos(a), -np.sin(a)])   # 画像座標（y下向き）で見た目の反時計回り
    across = np.array([np.sin(a), np.cos(a)])
    return along, across


def make_trench_image(
    size: tuple[int, int] = (800, 1000),
    grooves: list[dict] | None = None,
    dark: float = 60,
    bright: float = 200,
    background: float = 130,
    rim_px: float = 4,
    noise: float = 5.0,
    seed: int = 0,
    band_px: int = 0,
    bar_px: int = 200,
    bar_text: str = "10 um",
    circles: list[dict] | None = None,
) -> tuple[np.ndarray, list[dict]]:
    """size=(高さ, 幅)。grooves は dict(cx, cy, length, width, angle)。真値の幅は暗部と縁の境界の間隔。"""
    h, w = size
    grooves = grooves or []
    circles = circles or []
    ys, xs = np.mgrid[0:h * SS, 0:w * SS].astype(np.float32)
    xs = (xs + 0.5) / SS
    ys = (ys + 0.5) / SS
    img = np.full((h * SS, w * SS), background, np.float32)

    for g in grooves:
        along, across = _axes(g["angle"])
        dx, dy = xs - g["cx"], ys - g["cy"]
        u = np.abs(dx * along[0] + dy * along[1])
        v = np.abs(dx * across[0] + dy * across[1])
        hl, hw = g["length"] / 2, g["width"] / 2
        rim = (u < hl + rim_px) & (v < hw + rim_px)
        inside = (u < hl) & (v < hw)
        img[rim] = bright
        img[inside] = dark

    for c in circles:
        d = np.hypot(xs - c["cx"], ys - c["cy"])
        img[d < c["r"] + rim_px] = bright
        img[d < c["r"]] = dark

    img = img.reshape(h, SS, w, SS).mean(axis=(1, 3))

    if noise > 0:
        img += np.random.default_rng(seed).normal(0, noise, img.shape)

    if band_px > 0:
        img[h - band_px:, :] = 0
        y_bar = h - band_px // 2 + 10
        img[y_bar - 4:y_bar + 4, 40:40 + bar_px] = 255
        out = np.clip(img, 0, 255).astype(np.uint8)
        cv2.putText(out, bar_text, (40 + bar_px // 2 - 45, y_bar - 14),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, 255, 2, cv2.LINE_AA)
        return out, [dict(g) for g in grooves]

    return np.clip(img, 0, 255).astype(np.uint8), [dict(g) for g in grooves]
