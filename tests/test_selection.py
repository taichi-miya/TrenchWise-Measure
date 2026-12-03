"""入れ子の候補の見分けと、採用する溝を本人が決める仕組み"""
import numpy as np
import pandas as pd

from trenchwise.pipeline import analyze_image, apply_selection, mark_nested
from trenchwise.types import Groove, GrooveResult, ImageResult, ScaleResult
from tests.synth import make_trench_image


def _gr(gid, x0, y0, x1, y1, shape=(400, 400)):
    m = np.zeros(shape, bool)
    m[y0:y1, x0:x1] = True
    cy = (y0 + y1) / 2
    g = Groove(id=gid, cx=(x0 + x1) / 2, cy=cy, angle_deg=0, length_px=x1 - x0, width_px=y1 - y0,
               p0=(x0, cy), p1=(x1, cy), mask=m, area_px=int(m.sum()))
    return GrooveResult(groove=g, sections=pd.DataFrame(), mean_um=1.0, std_um=0.1, n_valid=10, valid_ratio=1.0,
                        mean_um_midlevel=1.0, mean_um_otsu=1.0, needs_review=False)


def test_mark_nested_inner_groove():
    outer, inner, other = _gr(1, 50, 100, 350, 180), _gr(2, 80, 130, 320, 150), _gr(3, 50, 250, 350, 300)
    mark_nested([outer, inner, other])
    assert outer.nested_in is None and other.nested_in is None
    assert inner.nested_in == 1


def _res(cands):
    return ImageResult(image_name="x", shape=(400, 400), scale=ScaleResult(um_per_px=0.05, source="ocr"),
                       grooves=[], edge_method="midlevel", needs_review=False, candidates=cands)


def test_apply_selection_auto_and_manual():
    outer, inner, other = _gr(1, 50, 100, 350, 180), _gr(2, 80, 130, 320, 150), _gr(3, 50, 250, 350, 300)
    mark_nested([outer, inner, other])
    res = _res([outer, inner, other])
    apply_selection(res, None)                      # 自動: 入れ子は採用しない
    assert [g.groove.id for g in res.grooves] == [1, 3]
    assert [c.selected for c in res.candidates] == [True, False, True]
    apply_selection(res, {2})                       # 本人が決めた: 2 だけ採用
    assert [g.groove.id for g in res.grooves] == [2]
    assert res.needs_review is False


def test_analyze_keeps_all_candidates():
    gs = [dict(cx=300, cy=200, length=400, width=40, angle=0), dict(cx=700, cy=450, length=500, width=30, angle=90)]
    img, _ = make_trench_image(size=(800, 1000), grooves=gs, seed=11)
    res = analyze_image(img, "x", um_per_px=0.02, selected_ids={2}, memory_path=None)
    assert [g.groove.id for g in res.grooves] == [2]
    assert [c.groove.id for c in res.candidates] == [1, 2]
    assert [c.selected for c in res.candidates] == [False, True]


def test_slit_in_sidewall_is_nested():
    # 太い溝（暗い底の幅 100 px）のすぐ横、側壁の中に出る細いスリットも「溝の中の溝」とみなす
    outer = _gr(1, 50, 100, 350, 200, shape=(500, 400))       # 底の幅 100 px（y 100–200）
    slit = _gr(2, 80, 215, 320, 232, shape=(500, 400))        # 底の外 15–32 px の側壁の中
    far = _gr(3, 80, 300, 320, 317, shape=(500, 400))         # 100 px 離れた別の溝
    mark_nested([outer, slit, far])
    assert slit.nested_in == 1
    assert far.nested_in is None
