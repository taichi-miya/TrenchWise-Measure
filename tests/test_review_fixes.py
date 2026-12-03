"""全体レビュー（2026-12-03）の指摘を再現するテスト"""
import time

import numpy as np
import pytest

from trenchwise.pairing import match_grooves, pair_table
from trenchwise.types import Match, ScaleResult
from tests.test_pairing import fake_result


# C1: 等間隔に並んだ同じ長さの溝で、照射後に端の 1 本が閉じると 1 本ずつずれて組まれる
ROW = [(200, 300), (400, 300), (600, 300), (800, 300)]


@pytest.mark.parametrize("missing", [0, 3])
def test_equally_spaced_with_one_closed_is_flagged(missing):
    pre = fake_result("p_unirr", ROW, [300] * 4, [90] * 4, [5] * 4)
    keep = [i for i in range(4) if i != missing]
    post = fake_result("p_irrd", [ROW[i] for i in keep], [300] * 3, [90] * 3, [3] * 3)
    ms = {m.pre_id: m for m in match_grooves(pre, post)}
    tab = pair_table(pre, post, list(ms.values()))
    # 正しい対応か、そうでなければ「あいまい」「未対応」の印が付くこと（黙って誤った d を出さない）
    truth = {i + 1: keep.index(i) + 1 for i in keep}
    for r in tab.itertuples():
        correct = truth.get(r.groove_id) == (None if np.isnan(r.post_groove_id) else int(r.post_groove_id))
        assert correct or r.warning in ("ambiguous", "unmatched")


def test_single_post_groove_among_many_identical_is_flagged():
    pre = fake_result("p_unirr", ROW, [300] * 4, [90] * 4, [5] * 4)
    post = fake_result("p_irrd", [ROW[3]], [300], [90], [3])
    tab = pair_table(pre, post, match_grooves(pre, post))
    matched = tab[tab["post_groove_id"].notna()]
    assert (matched["warning"] == "ambiguous").all()


# I4: スケールの無い画像（px 単位）を µm の画像と組むと単位が混ざる
def test_pair_without_scale_has_no_d():
    pre = fake_result("p_unirr", ROW[:1], [300], [90], [5])
    post = fake_result("p_irrd", ROW[:1], [300], [90], [3])
    post.scale = ScaleResult(um_per_px=None, source="none")
    tab = pair_table(pre, post, [Match(1, 1, 1.0)])
    assert np.isnan(tab["d_um"].iloc[0])
    assert tab["warning"].iloc[0] == "no_scale"


# I3: 記憶したスケールは倍率が違っても使われうるので要確認にする
def test_remembered_scale_needs_review(tmp_path):
    from trenchwise.pipeline import analyze_image
    from trenchwise.scalebar import remember_scale
    from tests.synth import make_trench_image
    img, _ = make_trench_image(size=(400, 500), grooves=[dict(cx=250, cy=200, length=300, width=30, angle=0)])
    mem = str(tmp_path / "m.json")
    remember_scale(img, 0.05, memory_path=mem)
    res = analyze_image(img, "x", memory_path=mem)
    assert res.scale.source == "remembered"
    assert res.needs_review is True


# I5: 画像の横幅いっぱいの横溝（切り抜き画像）が検出されない
def test_full_width_horizontal_groove_detected():
    from trenchwise.detect import detect_grooves
    from tests.synth import make_trench_image
    img, _ = make_trench_image(size=(250, 500), grooves=[dict(cx=250, cy=125, length=560, width=40, angle=0)])
    assert len(detect_grooves(img)) == 1


# I6: スケールが無い（1 µm/px 扱い）と 0.1 px 刻みの断面になり、メモリと時間が膨らむ
def test_no_scale_is_fast_and_bounded():
    from trenchwise.profile_edges import measure_sections
    from tests.synth import make_trench_image
    from tests.test_profile_edges import groove_from_truth
    t = dict(cx=400, cy=300, length=800, width=80, angle=0)
    img, _ = make_trench_image(size=(600, 900), grooves=[t], seed=1)
    t0 = time.time()
    df = measure_sections(img, groove_from_truth(t), um_per_px=1.0)
    assert time.time() - t0 < 5
    assert len(df) <= 801
    assert abs(np.nanmedian(df.loc[df.quality_flag == 0, "width_px"]) - 80) <= 0.5


# I2: 手入力（スケール・採用）がファイル名だけで別の画像に引き継がれない
def test_override_key_depends_on_content():
    from trenchwise.session import override_key
    assert override_key("a.tif", b"111") != override_key("a.tif", b"222")
