"""スケール読み取りの途中経過（バー位置・OCR文字列）を表示する（調整用）。

使い方: .venv\\Scripts\\python.exe scripts\\debug_scale.py 画像1 画像2 ...
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trenchwise import scalebar as S  # noqa: E402
from trenchwise.detect import find_info_band  # noqa: E402
from trenchwise.ocr import read_text  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
for p in sys.argv[1:]:
    g = np.array(Image.open(p).convert("L"))
    h, w = g.shape
    band = find_info_band(g)
    y0 = band if band < h else int(h * (1 - S.BOTTOM_FRAC))
    r = g[y0:]
    bar = S._find_bar(r)
    print("==", Path(p).name, "band", band, "y0", y0, "max", int(r.max()), "bar", bar)
    if bar:
        left, right, cy, bh = bar
        L = right - left
        pad = max(4 * bh, 45)
        crop = r[max(int(cy - pad), 0):int(cy + pad), max(int(left - 0.6 * L), 0):min(int(right + 0.8 * L), w)]
        for sc, b in S.OCR_VARIANTS:
            t = read_text(crop, scale=sc, binarize=b)
            print("   ", sc, b, repr(t), "->", S.parse_length_um(t))
