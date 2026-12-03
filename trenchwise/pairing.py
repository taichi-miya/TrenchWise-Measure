"""
pairing.py - 照射前後の画像の組み合わせと、溝どうしの対応づけ、w1・w2・d の表
"""
from __future__ import annotations

import itertools
import re
from pathlib import Path

import numpy as np
import pandas as pd

from trenchwise.types import ImageResult, Match

LEN_RATIO = (0.7, 1.3)        # 対応する溝の長さの比の許容範囲
SCALE_RANGE = (0.9, 1.1)      # 前後の配置の拡大率の許容範囲（µm 座標どうし）
SINGLE_MAX_ANGLE = 15.0       # 1 本どうしのときの向きの差の上限 [deg]
AMBIG_RESID_UM = 1.0          # 最良の当てはめと溝 1 本あたりこの差 [µm] 以内の残差なら同等とみなす


def _key(name: str) -> tuple[str, str] | None:
    stem = Path(name).stem.lower()
    stem = re.sub(r"^rot_", "", stem)
    if "unirr" in stem:
        return "pre", stem.replace("unirr", "#")
    if "irrd" in stem:
        return "post", stem.replace("irrd", "#")
    return None


def pair_files(names: list[str]) -> tuple[list[tuple[str, str]], list[str]]:
    pre: dict[str, list[str]] = {}
    post: dict[str, list[str]] = {}
    orphans: list[str] = []
    for n in names:
        k = _key(n)
        if k is None:
            orphans.append(n)
            continue
        (pre if k[0] == "pre" else post).setdefault(k[1], []).append(n)
    pairs: list[tuple[str, str]] = []
    for key in sorted(set(pre) | set(post)):
        a, b = sorted(pre.get(key, [])), sorted(post.get(key, []))
        # rot_ の有無が同じもの同士を優先して組む
        for x in list(a):
            same = [y for y in b if x.lower().startswith("rot_") == y.lower().startswith("rot_")]
            if same:
                pairs.append((x, same[0]))
                a.remove(x)
                b.remove(same[0])
        while a and b:
            pairs.append((a.pop(0), b.pop(0)))
        orphans += a + b
    return pairs, orphans


def _ang(a: float, b: float) -> float:
    d = abs(a - b) % 180
    return min(d, 180 - d)


def _features(res: ImageResult) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[int]]:
    um = res.scale.um_per_px
    pts = np.array([[g.groove.cx * um, g.groove.cy * um] for g in res.grooves], float).reshape(-1, 2)
    lens = np.array([g.groove.length_px * um for g in res.grooves], float)
    angs = np.array([g.groove.angle_deg for g in res.grooves], float)
    return pts, lens, angs, [g.groove.id for g in res.grooves]


def _len_ok(a: float, b: float) -> bool:
    return LEN_RATIO[0] <= b / a <= LEN_RATIO[1] if a > 0 else False


def match_grooves(pre: ImageResult, post: ImageResult, tol_um: float = 3.0) -> list[Match]:
    if not pre.grooves:
        return []
    none = [Match(pre_id=g.groove.id, post_id=None, confidence=0.0) for g in pre.grooves]
    if not post.grooves or not pre.scale.um_per_px or not post.scale.um_per_px:
        return none
    P, Lp, Ap, idp = _features(pre)
    Q, Lq, Aq, idq = _features(post)

    if len(P) == 1 or len(Q) == 1:
        # 位置の手がかりが無いので、長さと向きが近いものを 1 対 1 で組む。
        # 相手の候補が複数あれば区別がつかないので「あいまい」にする
        ok = np.array([[_len_ok(Lp[i], Lq[j]) and _ang(Ap[i], Aq[j]) < SINGLE_MAX_ANGLE
                        for j in range(len(Q))] for i in range(len(P))])
        cand = sorted((abs(np.log(Lq[j] / Lp[i])) + _ang(Ap[i], Aq[j]) / 90, i, j)
                      for i in range(len(P)) for j in range(len(Q)) if ok[i, j])
        used_i, used_j, out = set(), set(), {}
        for _, i, j in cand:
            if i not in used_i and j not in used_j:
                out[i] = j
                used_i.add(i)
                used_j.add(j)
        conf = len(out) / len(P)
        return [Match(pre_id=idp[i], post_id=idq[out[i]] if i in out else None, confidence=conf,
                      ambiguous=i in out and (ok[:, out[i]].sum() > 1 or ok[i, :].sum() > 1))
                for i in range(len(P))]

    compat = np.array([[_len_ok(Lp[i], Lq[j]) for j in range(len(Q))] for i in range(len(P))])
    best = None
    hyps: list[tuple[tuple[int, float], dict[int, int]]] = []
    for i1, i2 in itertools.permutations(range(len(P)), 2):
        vp = P[i2] - P[i1]
        np_ = np.hypot(*vp)
        if np_ < 1e-6:
            continue
        for j1, j2 in itertools.permutations(range(len(Q)), 2):
            if not (compat[i1, j1] and compat[i2, j2]):
                continue
            vq = Q[j2] - Q[j1]
            s = np.hypot(*vq) / np_
            if not SCALE_RANGE[0] <= s <= SCALE_RANGE[1]:
                continue
            th = np.arctan2(vq[1], vq[0]) - np.arctan2(vp[1], vp[0])
            R = s * np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]])
            T = (P - P[i1]) @ R.T + Q[j1]
            D = np.linalg.norm(T[:, None, :] - Q[None, :, :], axis=2)
            D[~compat] = np.inf
            near = D.min(axis=1)
            inl = near < tol_um
            score = (int(inl.sum()), -float(near[inl].sum()))
            hyps.append((score, _assign(D, tol_um)))
            if best is None or score > best[0]:
                best = (score, D)
    if best is None:
        return none
    out = _assign(best[1], tol_um)
    # 同じ数の溝が重なる別の当てはめがあり、組み方が食い違う溝は「あいまい」（等間隔の同じ溝の列など）
    rivals = [a for s, a in hyps if s[0] == best[0][0] and s[1] >= best[0][1] - AMBIG_RESID_UM * s[0]]
    ambig = {i for i in range(len(P)) if any(a.get(i) != out.get(i) for a in rivals)}
    conf = len(out) / len(P)
    return [Match(pre_id=idp[i], post_id=idq[out[i]] if i in out else None, confidence=conf,
                  ambiguous=i in ambig and i in out)
            for i in range(len(P))]


def _assign(D: np.ndarray, tol_um: float) -> dict[int, int]:
    pairs = sorted((D[i, j], i, j) for i in range(D.shape[0]) for j in range(D.shape[1]) if D[i, j] < tol_um)
    used_j, out = set(), {}
    for _, i, j in pairs:
        if i not in out and j not in used_j:
            out[i] = j
            used_j.add(j)
    return out


def pair_table(pre: ImageResult, post: ImageResult, matches: list[Match]) -> pd.DataFrame:
    by_pre = {g.groove.id: g for g in pre.grooves}
    by_post = {g.groove.id: g for g in post.grooves}
    rows = []
    for m in matches:
        w1 = by_pre[m.pre_id].mean_um if m.pre_id in by_pre else np.nan
        w2 = by_post[m.post_id].mean_um if m.post_id in by_post else np.nan
        no_scale = not pre.scale.um_per_px or not post.scale.um_per_px
        if m.post_id is None:
            warn = "unmatched"
        elif no_scale:
            warn = "no_scale"         # px と µm が混ざるので d は出さない
        elif m.ambiguous:
            warn = "ambiguous"
        elif pre.edge_method != post.edge_method:
            warn = "method_mismatch"
        else:
            warn = ""
        d = (w1 - w2) / 2 if m.post_id is not None and not no_scale else np.nan
        rows.append({
            "pre_image": pre.image_name, "post_image": post.image_name,
            "groove_id": m.pre_id, "post_groove_id": m.post_id,
            "w1_um": w1, "w2_um": w2, "d_um": d, "d_over_w1": d / w1 if w1 and not np.isnan(d) else np.nan,
            "method_pre": pre.edge_method, "method_post": post.edge_method,
            "match_confidence": round(m.confidence, 3), "warning": warn,
        })
    return pd.DataFrame(rows)
