import os
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from trenchwise.detect import detect_grooves, find_info_band
from tests.synth import make_trench_image


def load_gray(p: Path) -> np.ndarray:
    return np.array(Image.open(p).convert("L"))


def _ang_diff(a, b):
    d = abs(a - b) % 180
    return min(d, 180 - d)


def test_detect_multi_with_circles_and_band():
    grooves = [
        dict(cx=250, cy=150, length=300, width=30, angle=0),
        dict(cx=700, cy=300, length=350, width=40, angle=90),
        dict(cx=300, cy=500, length=300, width=25, angle=30),
    ]
    circles = [dict(cx=550, cy=600, r=40), dict(cx=850, cy=620, r=25)]
    img, _ = make_trench_image(size=(800, 1000), grooves=grooves, circles=circles, band_px=80, seed=7)
    assert 690 <= find_info_band(img) <= 725
    found = detect_grooves(img)
    assert len(found) == 3
    assert [g.id for g in found] == [1, 2, 3]
    # 番号は上→下、左→右
    assert abs(found[0].cy - 150) < 10 and abs(found[1].cy - 300) < 10 and abs(found[2].cy - 500) < 10
    for g, t in zip(found, grooves):
        assert _ang_diff(g.angle_deg, t["angle"]) <= 2


def test_groove_touching_top_bottom_edges():
    img, _ = make_trench_image(size=(500, 250), grooves=[dict(cx=125, cy=250, length=560, width=40, angle=90)], seed=8)
    found = detect_grooves(img)
    assert len(found) == 1
    assert _ang_diff(found[0].angle_deg, 90) <= 2


def test_no_band_returns_height():
    img, _ = make_trench_image(size=(300, 300), grooves=[dict(cx=150, cy=150, length=200, width=20, angle=0)])
    assert find_info_band(img) == 300
