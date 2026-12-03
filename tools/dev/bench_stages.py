"""並列実行したときの各段階（読み込み・スケール・検出・計測）の時間を、プロセスの中で測る（調整用）。

使い方: .venv\\Scripts\\python.exe scripts\\bench_stages.py <画像フォルダ> [並列数]
"""
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def stages(path: str) -> dict:
    from trenchwise import io_utils
    from trenchwise.detect import detect_grooves
    from trenchwise.pipeline import to_gray
    from trenchwise.profile_edges import measure_sections
    from trenchwise.scalebar import auto_scale
    import trenchwise.ocr as O, subprocess as SP
    orig = SP.run
    acc = {'tess': 0.0}
    def timed(*a, **k):
        t0 = time.time(); r = orig(*a, **k); acc['tess'] += time.time() - t0; return r
    O.subprocess.run = timed
    t = time.time(); img = io_utils.load_image_from_bytes(Path(path).read_bytes(), path); a = time.time() - t
    t = time.time(); g = to_gray(img); s = auto_scale(g, memory_path=None); b = time.time() - t
    t = time.time(); gs = detect_grooves(g); c = time.time() - t
    t = time.time()
    for x in gs:
        measure_sections(g, x, s.um_per_px or 1.0)
    d = time.time() - t
    return dict(name=Path(path).name[:30], load=a, scale=b, detect=c, measure=d, tess=acc["tess"])


def main():
    files = sorted(str(p) for p in Path(sys.argv[1]).glob("*.tif"))
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    with ProcessPoolExecutor(n) as ex:
        list(ex.map(time.sleep, [0.01] * n))
        t = time.time()
        rows = list(ex.map(stages, files))
        print(f"並列 {n}: 合計 {time.time() - t:.1f} s")
    for r in rows:
        print(f"{r['name']:30s} load {r['load']:.2f}  scale {r['scale']:.2f}  detect {r['detect']:.2f}  measure {r['measure']:.2f}  tesseract {r['tess']:.2f}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
