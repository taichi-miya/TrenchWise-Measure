"""コマンドから叩く（Claude などから呼ぶ）ときの入出力"""
import json
import subprocess
import sys
from pathlib import Path

import cv2

from tests.synth import make_trench_image

ROOT = Path(__file__).resolve().parents[1]


def _img(tmp_path, name, width):
    gs = [dict(cx=300, cy=200, length=400, width=width, angle=0),
          dict(cx=700, cy=420, length=450, width=30, angle=90)]
    img, _ = make_trench_image(size=(800, 1000), grooves=gs, band_px=80, bar_px=200, bar_text="10 um", seed=3)
    p = tmp_path / name
    cv2.imwrite(str(p), img)
    return p


def _run(*args):
    r = subprocess.run([sys.executable, "-m", "trenchwise", *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return r


def test_json_to_stdout_without_out(tmp_path):
    a = _img(tmp_path, "s_unirr.png", 40)
    b = _img(tmp_path, "s_irrd.png", 30)
    data = json.loads(_run(a, b, "--json").stdout)
    names = [im["name"] for im in data["images"]]
    assert names == ["s_irrd.png", "s_unirr.png"]
    im = data["images"][1]
    assert im["scale"]["value_um"] == 10.0 and im["scale"]["source"] == "ocr"
    assert im["scale"]["pt1"] is not None and im["scale"]["bar_px"] > 0
    c = im["candidates"][0]
    for k in ("id", "selected", "nested_in", "mean_um", "std_um", "mean_um_midlevel", "mean_um_otsu",
              "valid_ratio", "needs_review", "angle_deg", "length_um", "center_px"):
        assert k in c
    assert len(data["pairs"]) == 2 and data["pairs"][0]["d_um"] > 0


def test_select_and_bar_override(tmp_path):
    a = _img(tmp_path, "s_unirr.png", 40)
    data = json.loads(_run(a, "--json", "--select", "s_unirr.png:2", "--bar-um", "20").stdout)
    im = data["images"][0]
    assert [c["id"] for c in im["candidates"] if c["selected"]] == [2]
    assert im["scale"]["source"] == "manual" and im["scale"]["value_um"] == 20.0
    assert abs(im["scale"]["um_per_px"] - 20.0 / im["scale"]["bar_px"]) < 1e-9


def test_out_folder_also_writes_json(tmp_path):
    a = _img(tmp_path, "s_unirr.png", 40)
    out = tmp_path / "out"
    _run(a, "--out", out, "--no-pdf")
    assert (out / "results.json").exists() and (out / "summary.csv").exists()
