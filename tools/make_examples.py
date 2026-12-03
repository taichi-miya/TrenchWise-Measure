"""Generate the synthetic example images in examples/ (no real research data).
examples/ のお試し画像（合成）を作る。研究データは含まない。

Usage: python tools/make_examples.py
"""
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.synth import make_trench_image  # noqa: E402
from trenchwise.io_utils import imwrite  # noqa: E402

GROOVES = [
    dict(cx=330, cy=230, length=480, width=60, angle=0),
    dict(cx=330, cy=380, length=480, width=30, angle=0),
    dict(cx=780, cy=330, length=420, width=45, angle=90),
]


def main():
    out = ROOT / "examples"
    out.mkdir(exist_ok=True)
    pre, _ = make_trench_image(size=(800, 1000), grooves=GROOVES, band_px=80, bar_px=200, bar_text="10 um",
                               noise=4.0, seed=1)
    # after irradiation: every trench is 16 px narrower (d = 8 px per side) / 照射後: 各溝が 16 px 細い
    post_g = [dict(g, width=g["width"] - 16) for g in GROOVES]
    post, _ = make_trench_image(size=(800, 1000), grooves=post_g, band_px=80, bar_px=200, bar_text="10 um",
                                noise=4.0, seed=2)
    imwrite(out / "sample_unirr.png", pre)
    imwrite(out / "sample_irrd.png", post)
    print("written:", out)


if __name__ == "__main__":
    main()
