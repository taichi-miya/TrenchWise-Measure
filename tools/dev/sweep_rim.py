"""縁で囲まれた領域の検出パラメータを総当たりして、候補の数と長い溝の有無を表にする（調整用）。

使い方: .venv\\Scripts\\python.exe scripts\\sweep_rim.py 画像
"""
import itertools
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trenchwise import detect as D  # noqa: E402

gray = np.array(Image.open(sys.argv[1]).convert("L"))
for c, blk, cl in itertools.product((-2, -4, -6, -8), (15, 31, 51), (5, 9, 15)):
    D.RIM_C, D.RIM_BLOCK = c, blk
    cands = D._candidates(D._rim_enclosed_mask(gray, cl), (0, 0), gray.shape, 150, 3.0)
    good = [g for g in cands if g.rectangularity >= 0.85]
    longest = max(good, key=lambda g: g.length_px, default=None)
    desc = f"L{longest.length_px:.0f} w{longest.width_px:.0f} a{longest.angle_deg:.0f} ({longest.cx:.0f},{longest.cy:.0f})" if longest else "-"
    print(f"C={c:3d} block={blk:2d} close={cl:2d}  all={len(cands):3d} rect>=.85={len(good):2d}  longest: {desc}")
