import numpy as np
import pytest

from trenchwise.profile_edges import measure_sections
from trenchwise.types import Groove
from tests.synth import _axes, make_trench_image


def groove_from_truth(t: dict, gid: int = 1) -> Groove:
    along, _ = _axes(t["angle"])
    hl = t["length"] / 2
    p0 = (t["cx"] - along[0] * hl, t["cy"] - along[1] * hl)
    p1 = (t["cx"] + along[0] * hl, t["cy"] + along[1] * hl)
    ang = ((t["angle"] + 90) % 180) - 90
    return Groove(id=gid, cx=t["cx"], cy=t["cy"], angle_deg=ang, length_px=t["length"],
                  width_px=t["width"], p0=p0, p1=p1)


def _median_ok(df, col="width_px"):
    return float(np.median(df.loc[df["quality_flag"] == 0, col]))


@pytest.mark.parametrize("angle", [0, 15, 30, 45, -60])
@pytest.mark.parametrize("width", [20, 40, 80])
def test_width_accuracy_angles(angle, width):
    t = dict(cx=300, cy=300, length=300, width=width, angle=angle)
    img, _ = make_trench_image(size=(600, 600), grooves=[t], seed=1)
    df = measure_sections(img, groove_from_truth(t), um_per_px=0.02)
    assert abs(_median_ok(df) - width) <= 0.5


def test_tilt_not_inflated():
    res = []
    for angle in (0, 30):
        t = dict(cx=300, cy=300, length=300, width=40, angle=angle)
        img, _ = make_trench_image(size=(600, 600), grooves=[t], seed=2)
        res.append(_median_ok(measure_sections(img, groove_from_truth(t), um_per_px=0.02)))
    assert abs(res[0] - res[1]) <= 0.5


def test_both_methods_present():
    t = dict(cx=300, cy=300, length=300, width=40, angle=90)
    img, _ = make_trench_image(size=(600, 600), grooves=[t], seed=3)
    df = measure_sections(img, groove_from_truth(t), um_per_px=0.02)
    for col in ("width_um_midlevel", "width_um_otsu", "width_px_midlevel", "width_px_otsu",
                "contrast", "left_x_px", "right_y_px", "s_um"):
        assert col in df.columns
    ok = df["quality_flag"] == 0
    assert np.nanmedian(np.abs(df.loc[ok, "width_px_midlevel"] - df.loc[ok, "width_px_otsu"])) <= 2


def test_low_contrast_flag():
    # 明暗差 6 階調に対してノイズ σ=5：境界がノイズに埋もれる
    t = dict(cx=300, cy=300, length=300, width=40, angle=90)
    img, _ = make_trench_image(size=(600, 600), grooves=[t], dark=120, bright=126,
                               background=123, noise=5.0, seed=4)
    df = measure_sections(img, groove_from_truth(t), um_per_px=0.02)
    assert (df["quality_flag"].isin([1, 3])).mean() >= 0.5


def test_faint_but_clean_edges_are_valid():
    # 明暗差 8 階調でもノイズが小さければ測る（暗い YSZ 照射後画像の実例に相当）
    t = dict(cx=300, cy=300, length=300, width=40, angle=90)
    img, _ = make_trench_image(size=(600, 600), grooves=[t], dark=120, bright=128,
                               background=124, noise=0.5, seed=4)
    df = measure_sections(img, groove_from_truth(t), um_per_px=0.02)
    assert (df["quality_flag"] == 0).mean() >= 0.8


def test_step_spacing():
    t = dict(cx=300, cy=300, length=500, width=40, angle=90)
    img, _ = make_trench_image(size=(600, 600), grooves=[t], seed=5)
    df = measure_sections(img, groove_from_truth(t), um_per_px=0.02)
    assert abs(len(df) - 500 * 0.02 / 0.1) <= 1
