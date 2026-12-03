import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

from trenchwise.overlay import draw_pair, draw_result
from trenchwise.pipeline import analyze_image
from tests.synth import make_trench_image

ROOT = Path(__file__).resolve().parents[1]


def _pair_images():
    g1 = [dict(cx=300, cy=200, length=400, width=40, angle=0), dict(cx=700, cy=450, length=500, width=30, angle=90)]
    g2 = [dict(g, width=g["width"] - 10) for g in g1]
    a, _ = make_trench_image(size=(800, 1000), grooves=g1, seed=1)
    b, _ = make_trench_image(size=(800, 1000), grooves=g2, seed=2)
    return a, b


def test_draw_result_and_pair_shapes():
    a, b = _pair_images()
    ra = analyze_image(a, "a", um_per_px=0.02, memory_path=None)
    rb = analyze_image(b, "b", um_per_px=0.02, memory_path=None)
    ov = draw_result(cv2.cvtColor(a, cv2.COLOR_GRAY2BGR), ra)
    assert ov.shape == (800, 1000, 3)
    assert not np.array_equal(ov, cv2.cvtColor(a, cv2.COLOR_GRAY2BGR))
    from trenchwise.pairing import match_grooves
    pv = draw_pair(cv2.cvtColor(a, cv2.COLOR_GRAY2BGR), ra, cv2.cvtColor(b, cv2.COLOR_GRAY2BGR), rb,
                   match_grooves(ra, rb))
    assert pv.ndim == 3 and pv.shape[1] >= 2000


def test_batch_on_synthetic_folder(tmp_path):
    a, b = _pair_images()
    src = tmp_path / "in"
    src.mkdir()
    cv2.imwrite(str(src / "s_unirr.png"), a)
    cv2.imwrite(str(src / "s_irrd.png"), b)
    out = tmp_path / "out"
    r = subprocess.run([sys.executable, "-m", "trenchwise", str(src), "--out", str(out),
                        "--um-per-px", "0.02"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    for p in ("sections.csv", "summary.csv", "pairs.csv", "index.html"):
        assert (out / p).exists(), p
    assert (out / "overlays" / "s_unirr.png").exists()
    assert len(list((out / "pairs").glob("*.png"))) == 1
    pairs = pd.read_csv(out / "pairs.csv")
    assert len(pairs) == 2
    assert (pairs["d_um"] > 0).all()
    assert pairs["d_um"].tolist() == [pytest_approx(0.1), pytest_approx(0.1)]


def pytest_approx(v):
    import pytest
    return pytest.approx(v, abs=0.02)
