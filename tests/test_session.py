from pathlib import Path

import cv2
import pandas as pd

from trenchwise.session import Session
from tests.test_batch import _pair_images


def _folder(tmp_path) -> Path:
    a, b = _pair_images()
    d = tmp_path / "imgs"
    d.mkdir()
    cv2.imwrite(str(d / "s_unirr.png"), a)
    cv2.imwrite(str(d / "s_irrd.png"), b)
    return d


def _run(s: Session):
    s.analyze_pending(max_workers=2)
    return s.batch()


def test_load_and_analyze_in_parallel(tmp_path):
    s = Session(memory_path=None)
    s.load_paths(sorted(_folder(tmp_path).iterdir()))
    s.set_scale("s_unirr.png", 0.02)
    s.set_scale("s_irrd.png", 0.02)
    b = _run(s)
    assert set(b.results) == {"s_unirr.png", "s_irrd.png"}
    assert b.pairs == [("s_unirr.png", "s_irrd.png")]
    assert len(b.results["s_unirr.png"].grooves) == 2


def test_selection_needs_no_reanalysis(tmp_path):
    s = Session(memory_path=None)
    s.load_paths(sorted(_folder(tmp_path).iterdir()))
    _run(s)
    s.set_selected("s_unirr.png", {2})
    assert s.pending() == []                              # 採用の切り替えは解析し直さない
    b = s.batch()
    assert [g.groove.id for g in b.results["s_unirr.png"].grooves] == [2]
    assert [c.groove.id for c in b.results["s_unirr.png"].candidates] == [1, 2]


def test_scale_from_bar_value(tmp_path):
    s = Session(memory_path=None)
    s.load_paths(sorted(_folder(tmp_path).iterdir()))
    _run(s)
    # 手で引いたバー（200 px）が 10 µm → 0.05 µm/px。その画像だけ解析し直す
    s.set_scale_line("s_unirr.png", (100, 700), (300, 700), 10.0)
    assert s.pending() == ["s_unirr.png"]
    b = _run(s)
    sc = b.results["s_unirr.png"].scale
    assert sc.source == "manual" and abs(sc.um_per_px - 0.05) < 1e-9 and sc.bar_px == 200
    assert sc.pt1 == (100, 700) and sc.value_um == 10.0
    s.clear_scale("s_unirr.png")
    assert s.pending() == ["s_unirr.png"]


def test_method_change_reanalyzes_all(tmp_path):
    s = Session(memory_path=None)
    s.load_paths(sorted(_folder(tmp_path).iterdir()))
    _run(s)
    s.set_method("otsu_legacy")
    assert sorted(s.pending()) == ["s_irrd.png", "s_unirr.png"]


def test_match_edit_and_save(tmp_path):
    s = Session(memory_path=None)
    s.load_paths(sorted(_folder(tmp_path).iterdir()))
    s.set_scale("s_unirr.png", 0.02)
    s.set_scale("s_irrd.png", 0.02)
    _run(s)
    s.set_match("s_unirr.png", "s_irrd.png", pre_id=1, post_id=2)
    tab = s.batch().pair_tables()[0]
    assert tab.loc[tab["groove_id"] == 1, "post_groove_id"].iloc[0] == 2
    out = tmp_path / "out"
    s.save(out, with_pdf=False)
    assert (out / "pairs.csv").exists() and (out / "index.html").exists()
    saved = pd.read_csv(out / "pairs.csv")
    assert saved.loc[saved["groove_id"] == 1, "post_groove_id"].iloc[0] == 2


def test_manual_pair(tmp_path):
    a, b = _pair_images()
    d = tmp_path / "imgs"
    d.mkdir()
    cv2.imwrite(str(d / "before.png"), a)
    cv2.imwrite(str(d / "after.png"), b)
    s = Session(memory_path=None)
    s.load_paths(sorted(d.iterdir()))
    _run(s)
    assert s.batch().pairs == []
    s.add_pair("before.png", "after.png")
    assert s.batch().pairs == [("before.png", "after.png")]
