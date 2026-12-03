import numpy as np

from tests.synth import make_trench_image


def _half_crossings(profile: np.ndarray, dark: float, bright: float) -> float:
    half = (dark + bright) / 2
    c = int(np.argmin(profile))
    xs = np.arange(len(profile), dtype=float)
    i = c
    while profile[i] < half:
        i += 1
    right = xs[i - 1] + (half - profile[i - 1]) / (profile[i] - profile[i - 1])
    i = c
    while profile[i] < half:
        i -= 1
    left = xs[i + 1] - (half - profile[i + 1]) / (profile[i] - profile[i + 1])
    return right - left


def test_synth_truth_width():
    img, truth = make_trench_image(
        size=(400, 600),
        grooves=[dict(cx=300, cy=200, length=300, width=40, angle=90)],
        noise=0.0,
    )
    assert img.dtype == np.uint8 and img.ndim == 2
    assert truth[0]["width"] == 40
    row = img[200, :].astype(float)
    w = _half_crossings(row, dark=60, bright=200)
    assert abs(w - 40) <= 0.3
