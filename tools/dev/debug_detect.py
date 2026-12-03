"""溝候補の検出結果を画像に描いて並べる（調整用）。

使い方: .venv\\Scripts\\python.exe scripts\\debug_detect.py 出力.png 画像1 画像2 ... [--mask=dark|verydark|rim] [--rect=0.5]
"""
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trenchwise import detect as D  # noqa: E402

H = 480
opts = dict(a[2:].split("=", 1) for a in sys.argv[1:] if a.startswith("--"))
args = [a for a in sys.argv[1:] if not a.startswith("--")]
out, paths = args[0], args[1:]
if "rect" in opts:
    D.MIN_RECTANGULARITY = float(opts["rect"])
mask_fn = {"dark": D._dark_mask, "verydark": D._very_dark_mask, "rim": D._rim_enclosed_mask}[opts.get("mask", "dark")]

tiles = []
for p in paths:
    gray = np.array(Image.open(p).convert("L"))
    band = D.find_info_band(gray)
    vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    dm = mask_fn(gray[:band])
    sel = vis[:band][dm > 0]
    vis[:band][dm > 0] = (0.6 * sel + 0.4 * np.array([255, 0, 0])).astype(np.uint8)
    cv2.line(vis, (0, band), (gray.shape[1], band), (0, 255, 255), 2)
    found = D.detect_grooves(gray)
    for g in found:
        cv2.line(vis, tuple(map(int, g.p0)), tuple(map(int, g.p1)), (0, 0, 255), 3)
        cv2.putText(vis, f"{g.id}:{g.angle_deg:.0f} w{g.width_px:.0f} r{g.rectangularity:.2f}",
                    (int(g.cx), int(g.cy)), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
    s = H / vis.shape[0]
    tiles.append(cv2.resize(vis, (int(vis.shape[1] * s), H)))
    print(Path(p).name, "band", band, "grooves", len(found))
cv2.imwrite(out, np.hstack(tiles))
