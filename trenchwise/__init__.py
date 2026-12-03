"""TrenchWise Measure — automatic trench-width measurement for SEM top-view images."""
from __future__ import annotations

import os
from pathlib import Path

__version__ = "1.0.0"

ASSETS = Path(__file__).resolve().parent / "assets"


def user_dir() -> Path:
    """利用者ごとの設定の置き場（言語・記憶したスケール）。Windows は %APPDATA%\\TrenchWise"""
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    d = Path(base) / "TrenchWise"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def default_memory_path() -> str:
    return str(user_dir() / "scale_memory.json")
