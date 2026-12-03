import numpy as np
import pytest

from trenchwise.pipeline import analyze_image, sections_to_legacy_csv, summary_table, to_gray, trimmed_stats
from tests.synth import make_trench_image

LEGACY_COLS = ["image_name", "s_um", "width_um", "width_px", "x_px", "y_px", "left_x_px", "left_y_px",
               "right_x_px", "right_y_px", "quality_flag", "um_per_px", "bar_px", "groove_roi", "scale_roi"]


def two_grooves(seed=11):
    gs = [dict(cx=300, cy=200, length=400, width=40, angle=0),
          dict(cx=700, cy=450, length=500, width=30, angle=90)]
    img, truth = make_trench_image(size=(800, 1000), grooves=gs, seed=seed)
    return img, truth


def test_analyze_synthetic_two_grooves():
    img, truth = two_grooves()
    res = analyze_image(img, "syn.png", um_per_px=0.02, memory_path=None)
    assert len(res.grooves) == 2
    for gr, t in zip(res.grooves, truth):
        assert abs(gr.mean_um - t["width"] * 0.02) <= 0.5 * 0.02
    assert res.scale.source == "manual"
    assert res.needs_review is False


def test_input_formats_equivalent():
    img, _ = two_grooves()
    variants = [img, np.dstack([img] * 3), np.dstack([img] * 3 + [np.full_like(img, 255)]),
                img.astype(np.uint16) * 257]
    means = [[g.mean_um for g in analyze_image(v, "x", um_per_px=0.02, memory_path=None).grooves] for v in variants]
    for m in means[1:]:
        assert m == pytest.approx(means[0], abs=1e-6)
    assert to_gray(variants[3]).dtype == np.uint8


def test_exclude_ids():
    img, _ = two_grooves()
    res = analyze_image(img, "x", um_per_px=0.02, exclude_ids={1}, memory_path=None)
    assert [g.groove.id for g in res.grooves] == [2]


def test_legacy_columns_kept():
    img, _ = two_grooves()
    df = sections_to_legacy_csv(analyze_image(img, "x", um_per_px=0.02, memory_path=None))
    for c in LEGACY_COLS + ["width_um_midlevel", "width_um_otsu", "angle_deg", "edge_method", "contrast",
                            "groove_id", "scale_source"]:
        assert c in df.columns


def test_edge_method_selects_width():
    img, _ = two_grooves()
    res = analyze_image(img, "x", um_per_px=0.02, edge_method="otsu_legacy", memory_path=None)
    df = res.grooves[0].sections
    assert np.allclose(df["width_um"], df["width_um_otsu"], equal_nan=True)
    assert res.grooves[0].mean_um == pytest.approx(res.grooves[0].mean_um_otsu)


def test_no_scale_needs_review():
    img, _ = two_grooves()
    res = analyze_image(img, "x", memory_path=None)
    assert res.scale.source == "none"
    assert res.needs_review is True


def test_trimmed_stats_matches_legacy_rule():
    s = np.arange(100, dtype=float)
    mean, std, n = trimmed_stats(s)
    assert n == 90
    assert mean == pytest.approx(np.mean(np.arange(5, 95)))


def test_summary_table_columns():
    img, _ = two_grooves()
    df = summary_table([analyze_image(img, "x", um_per_px=0.02, memory_path=None)])
    assert list(df["groove_id"]) == [1, 2]
    for c in ("image_name", "angle_deg", "length_um", "mean_um", "std_um", "mean_um_midlevel", "mean_um_otsu",
              "n_valid", "valid_ratio", "edge_method", "scale_source", "needs_review"):
        assert c in df.columns


def test_low_contrast_groove_kept_for_review():
    # 明暗差が小さくノイズに対して弱い溝でも、境界が見つかる限り外さず「要確認」で値を出す
    gs = [dict(cx=400, cy=300, length=500, width=40, angle=0)]
    img, _ = make_trench_image(size=(600, 800), grooves=gs, dark=60, bright=68, background=64, noise=6.0, seed=3)
    from tests.test_profile_edges import groove_from_truth
    import trenchwise.pipeline as P
    orig = P.detect_grooves
    P.detect_grooves = lambda gray, roi=None: [groove_from_truth(gs[0])]
    try:
        res = analyze_image(img, "x", um_per_px=0.02, memory_path=None)
    finally:
        P.detect_grooves = orig
    assert len(res.grooves) == 1
    assert res.grooves[0].needs_review is True
    assert not np.isnan(res.grooves[0].mean_um)
    assert abs(res.grooves[0].mean_um - 40 * 0.02) < 0.1
