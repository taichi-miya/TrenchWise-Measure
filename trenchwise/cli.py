"""
trenchwise.cli - command-line interface / コマンド版（Claude などから呼ぶ用）

Usage / 使い方:
  trenchwise <images | folders | .zip ...> [--json] [--out DIR]
      [--method midlevel|otsu] [--offset 0]
      [--select NAME:1,3 ...] [--all-candidates]
      [--bar-um 50] [--um-per-px 0.05] [--lang ja|en] [--no-pdf]
  (or: python -m trenchwise ...)

  --json            print results as JSON to stdout (scale, candidates, selection, widths, pre/post d)
                    結果を JSON で標準出力へ
  --out DIR         write sections.csv / summary.csv / pairs.csv / results.json / overlays/ / pairs/ /
                    index.html / report.pdf. Without it no files are written. / 出力フォルダ
  --select          trenches to use per image (e.g. --select a_unirr.tif:1,3). Default: all non-nested
                    candidates. / 採用する溝
  --all-candidates  use every candidate including nested ones / 入れ子も含めて全部採用
  --bar-um          length of the detected scale bar in µm (applied to every image where a bar was found)
                    検出したスケールバーの長さ [µm]
  --um-per-px       µm/px for every image / µm/px を直接指定
  --method          edge definition: midlevel (half-level, default) or otsu / 境界の決め方
  --lang            language of index.html / 一覧ページの言語
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import zipfile
from pathlib import Path

from trenchwise import __version__, default_memory_path, io_utils
from trenchwise.bundle import bundle_files, to_json_dict
from trenchwise.session import Session


def collect_paths(srcs: list[Path], tmpdir: Path) -> list[Path]:
    paths: list[Path] = []
    for src in srcs:
        if src.is_dir():
            paths += [p for p in sorted(src.iterdir()) if p.is_file() and io_utils.is_image_path(p.name)]
        elif src.suffix.lower() == ".zip":
            data = src.read_bytes()
            with zipfile.ZipFile(src) as zf:
                for m in io_utils.list_images_in_zip(data):
                    p = tmpdir / src.stem / Path(m).name
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(zf.read(m))
                    paths.append(p)
        elif src.is_file() and io_utils.is_image_path(src.name):
            paths.append(src)
    return paths


def parse_select(items: list[str]) -> dict[str, set[int]]:
    out: dict[str, set[int]] = {}
    for it in items or []:
        name, _, ids = it.rpartition(":")
        if not name:
            raise SystemExit(f"--select must look like NAME:1,3 ({it})")
        out[name] = {int(x) for x in ids.split(",") if x.strip()}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Automatic trench-width measurement for SEM top-view images / SEM 画像の溝幅を自動計測")
    ap.add_argument("src", type=Path, nargs="+")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--method", choices=["midlevel", "otsu", "otsu_legacy"], default="midlevel")
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--select", action="append", default=[])
    ap.add_argument("--all-candidates", action="store_true")
    ap.add_argument("--bar-um", type=float)
    ap.add_argument("--um-per-px", type=float)
    ap.add_argument("--memory", default=default_memory_path())
    ap.add_argument("--lang", choices=["ja", "en"], default=None)
    ap.add_argument("--version", action="version", version=f"TrenchWise Measure {__version__}")
    ap.add_argument("--no-pdf", action="store_true")
    ap.add_argument("--workers", type=int, default=None)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    log = sys.stderr if a.json else sys.stdout      # --json のときは標準出力を JSON だけにする

    with tempfile.TemporaryDirectory() as td:
        paths = collect_paths(a.src, Path(td))
        if not paths:
            print("No images found:", *a.src, file=sys.stderr)
            return 1
        s = Session(memory_path=a.memory, edge_method=a.method, otsu_offset=a.offset)
        names = s.load_paths(paths)
        if a.um_per_px:
            for n in names:
                s.set_scale(n, a.um_per_px)
        kw = {"max_workers": a.workers} if a.workers else {}
        s.analyze_pending(on_done=lambda n, k, t: print(f"[{k}/{t}] {n}", file=log, flush=True), **kw)
        if a.bar_um:
            for n in names:
                if n in s.results and s.results[n].scale.bar_px and s.results[n].scale.pt1 is not None:
                    s.set_scale_bar(n, a.bar_um)
            s.analyze_pending(**kw)
        sel = parse_select(a.select)
        for n in names:
            if n not in s.results:
                continue
            if n in sel:
                s.set_selected(n, sel[n])
            elif a.all_candidates:
                s.set_selected(n, {c.groove.id for c in s.results[n].candidates})
        unknown = set(sel) - set(names)
        if unknown:
            print("--select: image not found:", *sorted(unknown), file=sys.stderr)
        b = s.batch()
        for n in names:
            r = s.results.get(n)
            if r is not None:
                print(f"{'REVIEW' if r.needs_review else 'OK    '}  {n}  used {len(r.grooves)}/{len(r.candidates)}",
                      file=log)
        if a.out:
            for rel, data in bundle_files(b, with_pdf=not a.no_pdf, lang=a.lang).items():
                p = a.out / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
            print("Output:", a.out / "index.html", file=log)
        if a.json:
            print(json.dumps(to_json_dict(b), ensure_ascii=False, indent=1))
        s.shutdown()
    return 0


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
