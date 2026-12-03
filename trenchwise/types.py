"""
types.py - 自動計測で共有するデータ型
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class Groove:
    id: int
    cx: float
    cy: float
    angle_deg: float          # 長手方向。x軸から反時計回り（画像の見た目で）、[-90, 90)
    length_px: float
    width_px: float           # 粗い幅
    p0: tuple[float, float]   # 長手方向の両端
    p1: tuple[float, float]
    mask: np.ndarray | None = None
    area_px: int = 0
    rectangularity: float = 0.0


@dataclass
class ScaleResult:
    um_per_px: float | None
    bar_px: float = 0.0
    value_um: float | None = None
    source: str = "none"      # "ocr" | "manual" | "remembered" | "none"
    pt1: tuple | None = None
    pt2: tuple | None = None
    confidence: float = 1.0   # OCR の票の一致率。低ければ要確認


@dataclass
class GrooveResult:
    groove: Groove
    sections: pd.DataFrame
    mean_um: float
    std_um: float
    n_valid: int
    valid_ratio: float
    mean_um_midlevel: float
    mean_um_otsu: float
    needs_review: bool
    nested_in: int | None = None   # ほかの溝の内側にある候補なら、その溝の番号
    selected: bool = True          # 採用（真の溝）かどうか


@dataclass
class ImageResult:
    image_name: str
    shape: tuple
    scale: ScaleResult
    grooves: list[GrooveResult]
    edge_method: str
    needs_review: bool
    messages: list[str] = field(default_factory=list)
    candidates: list[GrooveResult] = field(default_factory=list)   # 採用しなかった候補も含む全部
    base_messages: list[str] = field(default_factory=list)         # 溝の採用に関係しない確認事項


@dataclass
class Match:
    pre_id: int
    post_id: int | None
    confidence: float
    ambiguous: bool = False   # 同じくらいよく当てはまる別の組み方がある
