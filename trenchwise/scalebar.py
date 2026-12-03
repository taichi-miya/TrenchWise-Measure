"""
scalebar.py - スケールバー両端の自動検出
"""
from __future__ import annotations

import cv2
import numpy as np

MIN_BAR_PX = 20      # これ未満はエラー


class ScaleBarError(RuntimeError):
    """スケールバー検出失敗時の例外"""


def detect_endpoints(
    roi_img: np.ndarray,
    roi_offset: tuple[int, int] = (0, 0),
    scale_bar_um: float = 5.0,
) -> dict:
    """
    ROI切り出し済み画像からスケールバーの両端を検出する。

    Parameters
    ----------
    roi_img : ndarray  BGRまたはグレースケール
    roi_offset : (x0, y0)  ROI左上の元画像座標

    Returns
    -------
    dict with keys:
        pt1, pt2: (x, y) 端点（元画像座標系）
        pt1_roi, pt2_roi: (x, y) ROI座標系
        bar_px: float
        um_per_px: float
        polarity: str  "normal" or "inverted"
    """
    gray = _to_gray(roi_img)
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)

    # 通常/反転両極性で二値化し、スコアの高い方を採用
    best_result = None
    best_score = -1.0

    for inverted in (False, True):
        try:
            result = _try_detect(blurred, inverted)
            if result["score"] > best_score:
                best_score = result["score"]
                best_result = result
        except ScaleBarError:
            continue

    if best_result is None or best_score < 0.1:
        raise ScaleBarError(
            "スケールバーを検出できませんでした。ROIを広げて再指定してください。"
        )

    pt1_roi = best_result["pt1_roi"]
    pt2_roi = best_result["pt2_roi"]
    bar_px = best_result["bar_px"]

    if bar_px < MIN_BAR_PX:
        raise ScaleBarError(
            f"検出したバー長 {bar_px:.1f}px が短すぎます。ROIを確認してください。"
        )

    x0, y0 = roi_offset
    pt1 = (pt1_roi[0] + x0, pt1_roi[1] + y0)
    pt2 = (pt2_roi[0] + x0, pt2_roi[1] + y0)
    um_per_px = scale_bar_um / bar_px

    return {
        "pt1": pt1,
        "pt2": pt2,
        "pt1_roi": pt1_roi,
        "pt2_roi": pt2_roi,
        "bar_px": bar_px,
        "um_per_px": um_per_px,
        "polarity": "inverted" if best_result["inverted"] else "normal",
    }


# ──────────────────────────────────────────────
# 内部関数
# ──────────────────────────────────────────────

def _to_gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return img
    if img.shape[2] == 4:
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def _try_detect(blurred: np.ndarray, inverted: bool) -> dict:
    """
    一方の極性で検出を試みてスコア付き結果を返す。
    """
    if inverted:
        src = cv2.bitwise_not(blurred)
    else:
        src = blurred

    _, binary = cv2.threshold(src, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    # Morphology: close → open でノイズ除去・穴埋め
    # 横線なので横に長く繋ぎすぎるとテキストを巻き込むため、(3,3)など小さめに抑える
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel, iterations=1)
    kernel_open = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 2))
    binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel_open, iterations=1)

    # 輪郭抽出
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise ScaleBarError("輪郭なし")

    h_img, w_img = blurred.shape
    img_area = h_img * w_img

    # スコアリング: 横長度・面積・アスペクト比
    best_cnt = None
    best_cnt_score = -1.0
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < 30:
            continue
        x, y, w, h = cv2.boundingRect(cnt)
        if h == 0:
            continue
        
        # 明らかに画像全体の外枠（背景）を拾っている場合は除外
        if w > w_img * 0.95 or h > h_img * 0.95:
            continue
            
        aspect = w / h
        # 横長であること、画像全体に対して適度な面積
        fill = area / (w * h + 1e-6)
        score = aspect * fill * min(area / (img_area * 0.5 + 1e-6), 1.0)
        if score > best_cnt_score:
            best_cnt_score = score
            best_cnt = cnt

    if best_cnt is None:
        raise ScaleBarError("有効な輪郭なし")

    # スケールバーの「芯」である水平方向の長さを厳密に算出する
    # バウンディングボックスの中央Y座標を利用してスキャンする
    x, y, w, h = cv2.boundingRect(best_cnt)
    center_y = int(y + h / 2)
    
    # 対象行の２値化ピクセルを取得（白255がスケールバーまたは文字）
    row_pixels = binary[center_y, x : x + w]
    
    # 前景画素（>0）のインデックスを取得
    fg_indices = np.where(row_pixels > 0)[0]
    
    if len(fg_indices) > 0:
        # スキャン線上の最も左と最も右の前景画素を両端とする
        left_offset = fg_indices[0]
        right_offset = fg_indices[-1]
    else:
        # 万が一スキャン線上に前方画素が見つからなければ全体をフォールバックとして使う
        left_offset = 0
        right_offset = w - 1

    pt1_roi = (x + left_offset, center_y)
    pt2_roi = (x + right_offset, center_y)
    bar_px = float(right_offset - left_offset)

    return {
        "pt1_roi": pt1_roi,
        "pt2_roi": pt2_roi,
        "bar_px": bar_px,
        "score": best_cnt_score,
        "inverted": inverted,
    }


# ──────────────────────────────────────────────
# 自動取得（情報欄のバー＋数値の OCR＋記憶）
# ──────────────────────────────────────────────
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402

from trenchwise.types import ScaleResult  # noqa: E402

WHITE_LEVEL = 200          # バー・目盛りとみなす明るさ
BAR_MAX_H = 20
BAR_MIN_W = 20
BAR_MIN_ASPECT = 4.0
TICK_MAX_W = 10
TICK_MIN_COUNT = 5
TICK_MAX_CV = 0.15         # 目盛り間隔のばらつき（標準偏差/平均）の上限
BOTTOM_FRAC = 0.15         # 情報帯が無いときに探す下側の割合
# (バー左端から左へ広げる比, 右端から右へ広げる比)。負の値は内側へ。最後は目盛り型の右下の数値用
OCR_CROPS = ((0.6, 0.8), (0.1, 0.8), (0.1, 0.4), (-0.7, 0.4))
OCR_CONFIDENT = 0.75       # 票の一致率がこれ未満なら「要確認」
OCR_VARIANTS = ((2, True), (2, False), (3, True), (4, True))   # (拡大率, 二値化)
OCR_MIN_VOTES = 2          # 同じ値がこの回数以上読めたときだけ採用（誤読対策）

# µ は OCR で u, p, y, q, z, j, t, tt, e などに化ける。数字（2, 4）に化けたときは前に空白がある場合だけ認める
_UNIT_RE = re.compile(
    r"(\d+(?:\.\d+)?)(?![\d.,]*\s*[xX])"
    r"(?:(?:\s*(?:µ|μ|u|p|y|q|z|j|tt?|e)|\s+(?:2|4))\s*m(?!m)|\s*(nm)|\s*(mm))"
)


def parse_length_um(text: str) -> float | None:
    """スケール表記の文字列から µm 単位の長さを返す。µm/nm を優先し、mm は最後の手段。WD の値は無視。"""
    t = re.sub(r"WD\s*:?\s*[\d.,]+\s*mm", " ", text, flags=re.IGNORECASE)
    um_hits, mm_hits = [], []
    for m in _UNIT_RE.finditer(t):
        v = float(m.group(1))
        if m.group(3):
            mm_hits.append(v * 1000.0)
        elif m.group(2):
            um_hits.append(v / 1000.0)
        else:
            um_hits.append(v)
    if um_hits:
        return um_hits[0]
    return mm_hits[0] if mm_hits else None


def _find_bar(region: np.ndarray) -> tuple[float, float, float, float] | None:
    """(左端x, 右端x, 中心y, 高さ) を region 座標で返す。目盛り型なら最後の目盛りの右端までを長さとする。"""
    r = _find_bar_ex(region)
    return None if r is None else r[:4]


def _find_bar_ex(region: np.ndarray) -> tuple[float, float, float, float, bool] | None:
    """_find_bar に「目盛り型（日立 TM4000Plus など）か」を足して返す。

    目盛り型は、点の中心どうしの間隔 × 目盛りの数 を長さとする。点の上に棒が描き足されている
    （過去に Fiji で 1 目盛りぶんの四角を足した画像）ときは、棒の下に隠れた点の数を間隔から数えて足す。
    """
    bw = (region >= WHITE_LEVEL).astype(np.uint8)
    n, _, stats, cents = cv2.connectedComponentsWithStats(bw, connectivity=8)
    bars = [i for i in range(1, n)
            if stats[i, cv2.CC_STAT_HEIGHT] <= BAR_MAX_H and stats[i, cv2.CC_STAT_WIDTH] >= BAR_MIN_W
            and stats[i, cv2.CC_STAT_WIDTH] / max(stats[i, cv2.CC_STAT_HEIGHT], 1) >= BAR_MIN_ASPECT]

    tick = _tick_row(stats, cents, n)
    if tick is not None:
        centers, cy, th, spacing = tick
        n_div = len(centers) - 1
        first = centers[0]
        # 目盛りの列のすぐ左に棒があれば（点が隠れている）、棒の左端まで目盛りが続いているとみなす
        near = [i for i in bars if abs(cents[i][1] - cy) <= max(th, stats[i, 3])
                and 0 < first - (stats[i, 0] + stats[i, 2]) < 2 * spacing]
        if near:
            bx = stats[max(near, key=lambda i: stats[i, 2]), 0]
            hidden = int(round((first - bx) / spacing))
            n_div += hidden
            first -= hidden * spacing
        last = centers[-1]
        return float(first), float(last), float(cy), float(th), True

    if not bars:
        return None
    b = max(bars, key=lambda i: stats[i, cv2.CC_STAT_WIDTH])
    bx, by, bwid, bh = stats[b, :4]
    return float(bx), float(bx + bwid), by + bh / 2, float(bh), False


def _tick_row(stats, cents, n):
    """等間隔に並んだ小さな点（目盛り）の列を探す。(中心x の配列, 中心y, 点の高さ, 間隔) を返す"""
    small = [i for i in range(1, n) if stats[i, 2] <= TICK_MAX_W and 3 <= stats[i, 3] <= BAR_MAX_H]
    best = None
    for i in small:
        row = sorted((j for j in small if abs(cents[j][1] - cents[i][1]) <= 3), key=lambda j: cents[j][0])
        if len(row) < TICK_MIN_COUNT or (best is not None and len(row) <= len(best)):
            continue
        xs = np.array([cents[j][0] for j in row], float)
        gaps = np.diff(xs)
        if gaps.mean() > 0 and gaps.std() / gaps.mean() < TICK_MAX_CV:
            best = row
    if best is None:
        return None
    xs = np.array([cents[j][0] for j in best], float)
    spacing = float(np.polyfit(np.arange(len(xs)), xs, 1)[0])     # 間隔は全部の点から直線の当てはめで
    fitted = xs[0] + spacing * np.arange(len(xs))
    offset = float(np.mean(xs - fitted))
    centers = fitted + offset
    th = float(np.median([stats[j, 3] for j in best]))
    return centers, float(np.mean([cents[j][1] for j in best])), th, spacing


def _memory_key(gray: np.ndarray) -> str:
    from trenchwise.detect import find_info_band
    h, w = gray.shape
    return f"{w}x{h}:{h - find_info_band(gray)}"


def _load_memory(path: str | None) -> dict:
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def remember_scale(img_bgr: np.ndarray, um_per_px: float, memory_path: str = "scale_memory.json") -> None:
    mem = _load_memory(memory_path)
    mem[_memory_key(_to_gray(img_bgr))] = float(um_per_px)
    with open(memory_path, "w", encoding="utf-8") as f:
        json.dump(mem, f, ensure_ascii=False, indent=1)


def auto_scale(img_bgr: np.ndarray, memory_path: str | None = "scale_memory.json") -> ScaleResult:
    from trenchwise.detect import find_info_band
    from trenchwise.ocr import read_texts

    gray = _to_gray(img_bgr)
    if gray.dtype != np.uint8:
        gray = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    h, w = gray.shape
    band = find_info_band(gray)
    y0 = band if band < h else int(h * (1 - BOTTOM_FRAC))
    region = gray[y0:]

    bar = _find_bar_ex(region)
    if bar is not None:
        left, right, cy, bh, ticked = bar
        L = right - left
        pad = max(4 * bh, 45)
        votes: dict[float, int] = {}
        jobs = []
        if ticked:
            # 目盛り型は数値が最後の目盛りの右下にある。左の「X1.00k SE M」などを含めないよう、そこだけを先に読む
            crop = region[max(int(cy - 5), 0):int(cy + 6 * bh), max(int(right - 0.25 * L), 0):w]
            jobs += [(crop, sc, binz) for sc, binz in OCR_VARIANTS]
        for lf, rf in OCR_CROPS:
            crop = region[max(int(cy - pad), 0):int(cy + pad),
                          max(int(left - lf * L), 0):min(int(right + rf * L), w)]
            jobs += [(crop, sc, binz) for sc, binz in OCR_VARIANTS]
        # まず最初の切り出しの 4 通りだけ読み、全部同じ値なら残りは省く（読みが割れたときだけ全部読む）
        first = len(OCR_VARIANTS)
        texts = read_texts(jobs[:first])
        vals = [parse_length_um(t) for t in texts]
        if not (all(v is not None and v > 0 for v in vals) and len(set(vals)) == 1):
            texts += read_texts(jobs[first:])
        for text in texts:
            v = parse_length_um(text)
            if v is not None and v > 0:
                votes[v] = votes.get(v, 0) + 1
        value, conf = None, 0.0
        if votes:
            ranked = sorted(votes.items(), key=lambda kv: -kv[1])
            top_v, top_n = ranked[0]
            if top_n >= OCR_MIN_VOTES and (len(ranked) == 1 or top_n > ranked[1][1]):
                value, conf = top_v, top_n / sum(votes.values())
        if value is not None and L >= MIN_BAR_PX:
            return ScaleResult(um_per_px=value / L, bar_px=L, value_um=value, source="ocr",
                               pt1=(left, y0 + cy), pt2=(right, y0 + cy), confidence=conf)
        # バーはあるが数値が読めない: 倍率が分からないので記憶は使わない（同じ装置でも倍率で値が変わる）
        return ScaleResult(um_per_px=None, bar_px=L, source="none",
                           pt1=(left, y0 + cy), pt2=(right, y0 + cy), confidence=0.0)

    mem = _load_memory(memory_path)
    key = _memory_key(gray)
    if key in mem:
        return ScaleResult(um_per_px=float(mem[key]), source="remembered")
    return ScaleResult(um_per_px=None, source="none")
