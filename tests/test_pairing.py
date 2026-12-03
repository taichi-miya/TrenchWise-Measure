import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from PIL import Image

from trenchwise.pairing import match_grooves, pair_files, pair_table
from trenchwise.types import Groove, GrooveResult, ImageResult, ScaleResult


def fake_result(name, centers, lengths, angles, widths, um=0.05, method="midlevel"):
    grs = []
    for i, ((cx, cy), L, a, w) in enumerate(zip(centers, lengths, angles, widths), start=1):
        g = Groove(id=i, cx=cx, cy=cy, angle_deg=a, length_px=L, width_px=w / um, p0=(0, 0), p1=(1, 1))
        grs.append(GrooveResult(groove=g, sections=pd.DataFrame(), mean_um=w, std_um=0.1, n_valid=50,
                                valid_ratio=1.0, mean_um_midlevel=w, mean_um_otsu=w, needs_review=False))
    return ImageResult(image_name=name, shape=(960, 1280), scale=ScaleResult(um_per_px=um, source="ocr"),
                       grooves=grs, edge_method=method, needs_review=False)


LAYOUT = [(200, 150), (600, 160), (300, 500), (800, 600), (1000, 300)]
LENGTHS = [300, 200, 250, 400, 150]
ANGLES = [0, 0, 90, 0, 90]


def transform(pts, deg, t, s):
    a = np.deg2rad(deg)
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    return [tuple(s * R @ np.array(p) + np.array(t)) for p in pts]


def test_pair_files():
    pairs, orphans = pair_files(["Al2O3_unirr.tif", "Al2O3_irrd.tif",
                                 "rot_YSZ_singleXtal_unirr_01.tif", "rot_YSZ_singleXtal_irrd_01.tif"])
    assert sorted(pairs) == [("Al2O3_unirr.tif", "Al2O3_irrd.tif"),
                             ("rot_YSZ_singleXtal_unirr_01.tif", "rot_YSZ_singleXtal_irrd_01.tif")]
    assert orphans == []


def test_pair_files_orphans():
    pairs, orphans = pair_files(["mullite_unirr.tif", "x_irrd.tif"])
    assert pairs == []
    assert sorted(orphans) == ["mullite_unirr.tif", "x_irrd.tif"]


def test_match_rotated_shifted_layout():
    pre = fake_result("a_unirr", LAYOUT, LENGTHS, ANGLES, [5, 5, 5, 5, 5])
    post_c = transform(LAYOUT, 20, (40, -30), 1.05)
    perm = [3, 0, 4, 1, 2]                        # 番号の付き方も変える
    post = fake_result("a_irrd", [post_c[i] for i in perm], [LENGTHS[i] for i in perm],
                       [ANGLES[i] + 20 for i in perm], [3, 3, 3, 3, 3])
    m = {x.pre_id: x.post_id for x in match_grooves(pre, post)}
    for post_idx, pre_idx in enumerate(perm, start=1):
        assert m[pre_idx + 1] == post_idx


def test_missing_post_groove_is_unmatched():
    pre = fake_result("a_unirr", LAYOUT, LENGTHS, ANGLES, [5, 5, 5, 5, 5])
    post = fake_result("a_irrd", LAYOUT[:4], LENGTHS[:4], ANGLES[:4], [3, 3, 3, 3])
    matches = match_grooves(pre, post)
    assert {x.pre_id: x.post_id for x in matches}[5] is None
    tab = pair_table(pre, post, matches)
    row = tab[tab["groove_id"] == 5].iloc[0]
    assert row["warning"] == "unmatched"
    assert np.isnan(row["d_um"])
    ok = tab[tab["groove_id"] == 1].iloc[0]
    assert ok["d_um"] == pytest.approx(1.0)
    assert ok["d_over_w1"] == pytest.approx(0.2)


def test_method_mismatch_warning():
    pre = fake_result("a_unirr", LAYOUT, LENGTHS, ANGLES, [5] * 5, method="midlevel")
    post = fake_result("a_irrd", LAYOUT, LENGTHS, ANGLES, [3] * 5, method="otsu_legacy")
    tab = pair_table(pre, post, match_grooves(pre, post))
    assert (tab["warning"] == "method_mismatch").all()


def test_single_groove_each():
    pre = fake_result("a_unirr", [(500, 400)], [600], [0], [5])
    post = fake_result("a_irrd", [(560, 380)], [590], [3], [3], um=0.048)
    assert match_grooves(pre, post)[0].post_id == 1
