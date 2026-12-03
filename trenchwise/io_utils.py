"""
io_utils.py - ZIP展開と画像読込ユーティリティ
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Generator

import cv2
import numpy as np

# サポート対象画像拡張子
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}


def is_image_path(path: str) -> bool:
    return Path(path).suffix.lower() in IMAGE_EXTENSIONS


def load_image_from_bytes(data: bytes, filename: str = "") -> np.ndarray | None:
    """
    バイト列から画像をBGR形式のndarrayとして読込む。
    失敗時はNoneを返す。
    """
    try:
        arr = np.frombuffer(data, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is not None:
            return img
    except Exception:
        pass

    # PIL fallback（TIFFなど）
    try:
        from PIL import Image

        pil_img = Image.open(io.BytesIO(data)).convert("RGB")
        return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    except Exception:
        return None


def list_images_in_zip(zip_bytes: bytes) -> list[str]:
    """
    ZIPバイト列から画像ファイル名一覧（ソート済み）を返す。
    サブディレクトリ内も含む。__MACOSX などは除外。
    """
    names: list[str] = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for name in zf.namelist():
            if "__MACOSX" in name or name.endswith("/"):
                continue
            if is_image_path(name):
                names.append(name)
    return sorted(names)


def load_image_from_zip(zip_bytes: bytes, member: str) -> np.ndarray | None:
    """
    ZIPバイト列から指定メンバーの画像を読込む。
    """
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        with zf.open(member) as f:
            data = f.read()
    return load_image_from_bytes(data, member)


def image_to_png_bytes(img: np.ndarray) -> bytes:
    """
    ndarrayをPNGバイト列に変換（BGRまたはグレー）。
    """
    success, buf = cv2.imencode(".png", img)
    if not success:
        raise RuntimeError("PNG encode failed")
    return bytes(buf)


def imwrite(path, img: np.ndarray) -> None:
    """cv2.imwrite は日本語など ASCII 以外を含むパスに黙って失敗するので、エンコードしてから書く"""
    ext = Path(str(path)).suffix or ".png"
    ok, buf = cv2.imencode(ext, img)
    if not ok:
        raise RuntimeError(f"encode failed: {path}")
    Path(path).write_bytes(buf.tobytes())
