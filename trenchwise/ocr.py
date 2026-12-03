"""
ocr.py - Tesseract（exe）で画像中の短い文字列を読む
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from contextlib import nullcontext

import cv2
import numpy as np

from trenchwise.io_utils import imwrite

TESSERACT_CANDIDATES = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
)


_LOCK = None   # 並列解析のとき、Tesseract を同時に 1 本だけ動かすためのプロセス間ロック


def set_lock(lock) -> None:
    """同時に動かすと互いに遅くなる（4 本同時で 1 本あたり約 6 倍）ので、並列解析では 1 本ずつにする"""
    global _LOCK
    _LOCK = lock


def _tesseract_path() -> str | None:
    """順に: 環境変数 TESSERACT_CMD → exe 版に同梱した tesseract → よくある入れ場所 → PATH"""
    env = os.environ.get("TESSERACT_CMD")
    if env and os.path.exists(env):
        return env
    import sys
    bases = [getattr(sys, "_MEIPASS", None), os.path.dirname(sys.executable)]
    for b in filter(None, bases):
        p = os.path.join(b, "tesseract", "tesseract.exe")
        if os.path.exists(p):
            return p
    for p in TESSERACT_CANDIDATES:
        if os.path.exists(p):
            return p
    return shutil.which("tesseract")


def _prepare(img: np.ndarray, scale: int, binarize: bool) -> np.ndarray:
    """白文字・黒文字どちらでも読めるよう、黒文字/白背景に正規化する"""
    gray = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    light_text = (bw > 0).mean() < 0.5     # 白文字が少数派
    if binarize:
        return cv2.bitwise_not(bw) if light_text else bw
    return cv2.bitwise_not(gray) if light_text else gray


def read_texts(jobs: list[tuple[np.ndarray, int, bool]], psm: int = 7) -> list[str]:
    """(画像, 拡大率, 二値化) の組をまとめて 1 回の Tesseract 起動で読む（起動が遅いため）。exe が無ければ空文字。"""
    exe = _tesseract_path()
    if exe is None or not jobs:
        return [""] * len(jobs)
    tmp = tempfile.mkdtemp()
    try:
        paths = []
        for k, (img, sc, binz) in enumerate(jobs):
            p = os.path.join(tmp, f"{k:03d}.png")
            imwrite(p, _prepare(img, sc, binz) if img.size else np.full((10, 10), 255, np.uint8))
            paths.append(p)
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w", encoding="utf-8") as f:
            f.write("\n".join(paths) + "\n")
        with (_LOCK if _LOCK is not None else nullcontext()):
            r = subprocess.run([exe, lst, "-", "--psm", str(psm)], capture_output=True, timeout=120,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        pages = r.stdout.decode("utf-8", errors="ignore").split("\f")
        out = [pg.strip() for pg in pages[:len(jobs)]]
        return out + [""] * (len(jobs) - len(out))
    except (OSError, subprocess.SubprocessError):
        return [""] * len(jobs)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def read_text(img: np.ndarray, psm: int = 7, scale: int = 2, binarize: bool = True) -> str:
    if img.size == 0:
        return ""
    return read_texts([(img, scale, binarize)], psm)[0]
