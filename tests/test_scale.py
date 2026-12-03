import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from trenchwise.scalebar import auto_scale, parse_length_um, remember_scale
from tests.synth import make_trench_image


def load_bgr(p: Path) -> np.ndarray:
    return np.array(Image.open(p).convert("RGB"))[:, :, ::-1].copy()


@pytest.mark.parametrize("text,val", [
    ("5.00µm", 5.0), ("5.00 µ m", 5.0), ("10 um", 10.0), ("50.0µm", 50.0),
    ("2,000x 5.00µm", 5.0), ("1.00mm", 1000.0), ("500nm", 0.5),
    ("2,000x 5.00 2m WD: 8.3mm 3k¥", 5.0),   # Tesseract が µ を 2 と読んだ実例。WD は無視
])
def test_parse_length_variants(text, val):
    assert parse_length_um(text) == pytest.approx(val)


def test_parse_length_none():
    assert parse_length_um("abc") is None
    assert parse_length_um("WD: 8.3mm") is None


def test_synthetic_bar_ocr(tmp_path):
    img, _ = make_trench_image(size=(800, 1000), grooves=[dict(cx=500, cy=300, length=300, width=30, angle=0)],
                               band_px=80, bar_px=200, bar_text="10 um")
    res = auto_scale(np.dstack([img] * 3), memory_path=str(tmp_path / "m.json"))
    assert res.source == "ocr"
    assert res.value_um == 10.0
    assert abs(res.bar_px - 200) <= 2
    assert res.um_per_px == pytest.approx(10.0 / res.bar_px)


def test_unreadable_returns_none(tmp_path):
    img = np.full((300, 400, 3), 128, np.uint8)
    res = auto_scale(img, memory_path=str(tmp_path / "m.json"))
    assert res.source == "none"
    assert res.um_per_px is None


def test_remember_roundtrip(tmp_path):
    mem = str(tmp_path / "m.json")
    img = np.full((300, 400, 3), 128, np.uint8)
    remember_scale(img, 0.05, memory_path=mem)
    res = auto_scale(img.copy(), memory_path=mem)
    assert res.source == "remembered"
    assert res.um_per_px == pytest.approx(0.05)


def test_read_texts_batch_matches_single():
    import cv2
    from trenchwise.ocr import read_text, read_texts
    img = np.full((60, 260), 255, np.uint8)
    cv2.putText(img, "10.0 um", (10, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.2, 0, 2, cv2.LINE_AA)
    singles = [read_text(img, scale=s, binarize=b) for s, b in ((2, True), (3, True))]
    assert read_texts([(img, 2, True), (img, 3, True)]) == singles


def _tm_marker(with_drawn_bar: bool):
    """日立 TM4000Plus 風の目盛り: 間隔 50.25 px の点（幅 4 px）が 11 個＝50 µm。右下に「50.0µm」"""
    import cv2
    img = np.full((960, 1280), 120, np.uint8)
    cy = 906
    centers = [747.5 + 50.25 * k for k in range(11)]
    for c in centers:
        img[cy - 5:cy + 6, int(round(c - 2)):int(round(c + 2))] = 255
    if with_drawn_bar:      # 過去に Fiji で足した四角（0 本目と 1 本目の点の外側の端から端まで）
        img[901:913, 744:800] = 255
    cv2.putText(img, "50.0um", (1120, 945), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 255, 2, cv2.LINE_AA)
    return img, centers[-1] - centers[0]


@pytest.mark.parametrize("drawn", [False, True])
def test_tm_ticks_center_to_center(tmp_path, drawn):
    # 目盛りの長さは点の中心どうし（10 目盛り = 502.5 px）。Fiji で足した四角があっても無くても同じ
    img, true_len = _tm_marker(drawn)
    res = auto_scale(img, memory_path=str(tmp_path / "m.json"))
    assert res.value_um == 50.0
    assert abs(res.bar_px - true_len) <= 1.0
