"""
session.py - デスクトップアプリの画面なしの状態管理

画像の読み込み、方式、画像ごとの上書き（外す溝・µm/px）、変わった画像だけの並列解析、
照射前後の組・対応の修正、保存までを受け持つ。画面（desktop_app.py）はこれを呼ぶだけ。
"""
from __future__ import annotations

import hashlib
import json
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from trenchwise import default_memory_path, io_utils
from trenchwise.bundle import Batch, bundle_files
from trenchwise.pairing import match_grooves, pair_files
from trenchwise.pipeline import METHOD_ALIASES, analyze_image, apply_selection
from trenchwise.types import ImageResult, Match, ScaleResult

DEFAULT_WORKERS = min(8, os.cpu_count() or 1)


def override_key(name: str, data: bytes) -> str:
    """手入力を覚えるキー。名前だけだと別フォルダの同名画像に引き継がれるので中身も使う"""
    return f"{name}:{hashlib.sha1(data).hexdigest()[:16]}"


def _worker_init(ocr_lock=None) -> None:
    """各プロセスで 1 回だけ: 重い import を済ませ、OpenCV のスレッドを 1 本にする（8 プロセス×多スレッドの取り合いを防ぐ）"""
    from trenchwise import ocr
    ocr.set_lock(ocr_lock)
    import cv2
    cv2.setNumThreads(1)
    import trenchwise.pipeline  # noqa: F401
    import skimage.filters  # noqa: F401


def _ping() -> int:
    import time
    time.sleep(0.3)        # 同じプロセスが続けて取らないよう少し待つ（全プロセスを起こすため）
    return os.getpid()


def _scale_from_override(o: dict) -> ScaleResult | None:
    b = o.get("scale_bar")
    if not b or not b.get("bar_px") or not b.get("value_um"):
        return None
    return ScaleResult(um_per_px=b["value_um"] / b["bar_px"], bar_px=b["bar_px"], value_um=b["value_um"],
                       source="manual", pt1=tuple(b["pt1"]) if b.get("pt1") else None,
                       pt2=tuple(b["pt2"]) if b.get("pt2") else None)


def _analyze_worker(name: str, data: bytes, um_per_px, method: str, offset: int,
                    exclude: tuple, memory_path, selected=None, scale_bar: dict | None = None) -> ImageResult | None:
    img = io_utils.load_image_from_bytes(data, name)
    if img is None:
        return None
    return analyze_image(img, name, um_per_px=um_per_px, edge_method=method, otsu_offset=offset,
                         exclude_ids=set(exclude), memory_path=memory_path,
                         selected_ids=None if selected is None else set(selected),
                         scale_override=_scale_from_override({"scale_bar": scale_bar}))


class Session:
    def __init__(self, memory_path: str | None = "default", edge_method: str = "midlevel",
                 otsu_offset: int = 0):
        self.memory_path = default_memory_path() if memory_path == "default" else memory_path
        self.edge_method = edge_method
        self.otsu_offset = otsu_offset
        self.paths: dict[str, Path] = {}
        self.data: dict[str, bytes] = {}
        self.results: dict[str, ImageResult] = {}
        self._done: dict[str, tuple] = {}
        self._images: dict[str, np.ndarray] = {}
        self.overrides: dict[str, dict] = {}            # override_key -> {"um_per_px", "exclude_ids"}
        self.manual_pairs: list[tuple[str, str]] = []   # (pre key, post key)
        self.match_edits: dict[tuple[str, str], dict[int, int | None]] = {}
        self._batch: Batch | None = None
        self._pool: ProcessPoolExecutor | None = None

    # ── 読み込み ──
    def clear(self) -> None:
        self.paths.clear(); self.data.clear(); self.results.clear(); self._done.clear(); self._images.clear()
        self._batch = None

    def load_paths(self, paths) -> list[str]:
        added = []
        for p in map(Path, paths):
            if not (p.is_file() and io_utils.is_image_path(p.name)):
                continue
            name = p.name
            if name in self.paths and self.paths[name] != p:     # 別フォルダの同名画像
                name = f"{p.parent.name}/{p.name}"
            self.paths[name] = p
            self.data[name] = p.read_bytes()
            self._images.pop(name, None)
            added.append(name)
        self._batch = None
        return added

    def load_folder(self, folder) -> list[str]:
        return self.load_paths(sorted(Path(folder).iterdir()))

    def names(self) -> list[str]:
        return list(self.paths)

    def key(self, name: str) -> str:
        return override_key(name, self.data[name])

    def image(self, name: str) -> np.ndarray | None:
        if name not in self._images:
            self._images[name] = io_utils.load_image_from_bytes(self.data[name], name)
        return self._images[name]

    # ── 設定と上書き ──
    def _ov(self, name: str) -> dict:
        return self.overrides.get(self.key(name), {})

    def set_method(self, method: str, offset: int | None = None) -> None:
        self.edge_method = METHOD_ALIASES.get(method, method)
        if offset is not None:
            self.otsu_offset = int(offset)

    def set_scale(self, name: str, um_per_px: float | None) -> None:
        o = self.overrides.setdefault(self.key(name), {})
        if um_per_px:
            o["um_per_px"] = float(um_per_px)
        else:
            o.pop("um_per_px", None)

    def set_excluded(self, name: str, ids) -> None:
        """旧方式の互換: 外す番号を指定（入れ子でない候補から外す）"""
        res = self.results.get(name)
        if res is None:
            self.overrides.setdefault(self.key(name), {})["exclude_ids"] = sorted(int(i) for i in ids)
            return
        auto = {c.groove.id for c in res.candidates if c.nested_in is None}
        self.set_selected(name, auto - {int(i) for i in ids})

    def set_selected(self, name: str, ids) -> None:
        """採用する溝（真の溝）を本人が決める。解析はやり直さない"""
        self.overrides.setdefault(self.key(name), {})["selected_ids"] = sorted(int(i) for i in ids)
        if name in self.results:
            apply_selection(self.results[name], set(self._ov(name)["selected_ids"]))
        self._batch = None

    def reset_selection(self, name: str) -> None:
        self.overrides.setdefault(self.key(name), {}).pop("selected_ids", None)
        if name in self.results:
            apply_selection(self.results[name], None)
        self._batch = None

    def selected(self, name: str) -> list[int] | None:
        v = self._ov(name).get("selected_ids")
        return None if v is None else list(v)

    def set_scale_bar(self, name: str, value_um: float) -> None:
        """検出したバー（画面に表示している位置）が何 µm かを入れる"""
        s = self.results[name].scale
        if not s.bar_px or s.pt1 is None:
            raise ValueError("no_bar")
        self.set_scale_line(name, s.pt1, s.pt2, value_um)

    def set_scale_line(self, name: str, pt1, pt2, value_um: float) -> None:
        """画面上で引いた線（またはバー）の両端と、その長さが何 µm か"""
        L = float(np.hypot(pt2[0] - pt1[0], pt2[1] - pt1[1]))
        if L <= 0 or value_um <= 0:
            raise ValueError("bad_line")
        o = self.overrides.setdefault(self.key(name), {})
        o["scale_bar"] = {"bar_px": L, "value_um": float(value_um),
                          "pt1": [float(pt1[0]), float(pt1[1])], "pt2": [float(pt2[0]), float(pt2[1])]}
        o.pop("um_per_px", None)

    def clear_scale(self, name: str) -> None:
        o = self.overrides.setdefault(self.key(name), {})
        o.pop("scale_bar", None)
        o.pop("um_per_px", None)

    # ── 解析 ──
    def _job_key(self, name: str) -> tuple:
        o = {k: v for k, v in self._ov(name).items() if k != "selected_ids"}   # 採用の切り替えは解析し直さない
        return (self.key(name), self.edge_method, self.otsu_offset, json.dumps(o, sort_keys=True))

    def pending(self) -> list[str]:
        return [n for n in self.paths if self._done.get(n) != self._job_key(n)]

    def _executor(self, max_workers: int = DEFAULT_WORKERS) -> ProcessPoolExecutor:
        # 一度作ったプロセスは使い回す（起動と import に 1 プロセスあたり数秒かかるため）
        if self._pool is None:
            # 子プロセス（と、そこから呼ぶ Tesseract）の内部スレッドを 1 本に（8 並列でスレッドを取り合わないように）
            for k in ("OMP_THREAD_LIMIT", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
                os.environ.setdefault(k, "1")
            self._pool = ProcessPoolExecutor(max_workers=max_workers, initializer=_worker_init,
                                             initargs=(multiprocessing.Lock(),))
        return self._pool

    def warm_up(self, max_workers: int = DEFAULT_WORKERS) -> None:
        """アプリ起動直後に呼ぶ: 裏でプロセスを立ち上げておき、最初の解析を待たせない"""
        pool = self._executor(max_workers)
        for f in [pool.submit(_ping) for _ in range(max_workers)]:
            f.result()

    def analyze_pending(self, max_workers: int = DEFAULT_WORKERS, on_done=None) -> list[str]:
        """変わった画像だけを並列に解析する。on_done(name, k, n) は 1 枚終わるごとに呼ばれる（別スレッドから呼んでよい）"""
        todo = self.pending()
        if not todo:
            return []
        pool = self._executor(max_workers)
        futs = {}
        for n in todo:
            o = self._ov(n)
            jk = self._job_key(n)
            f = pool.submit(_analyze_worker, n, self.data[n], o.get("um_per_px"), self.edge_method,
                            self.otsu_offset, tuple(o.get("exclude_ids", [])), self.memory_path,
                            o.get("selected_ids"), o.get("scale_bar"))
            futs[f] = (n, jk)
        for k, f in enumerate(as_completed(futs), start=1):
            n, jk = futs[f]
            res = f.result()
            if res is not None:
                self.results[n] = res
                self._done[n] = jk
            self._batch = None
            if on_done:
                on_done(n, k, len(futs))
        return todo

    def shutdown(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None

    # ── 照射前後 ──
    def add_pair(self, pre: str, post: str) -> None:
        pk = (self.key(pre), self.key(post))
        if pk not in self.manual_pairs:
            self.manual_pairs.append(pk)
        self._batch = None

    def set_match(self, pre: str, post: str, pre_id: int, post_id: int | None) -> None:
        self.match_edits.setdefault((self.key(pre), self.key(post)), {})[int(pre_id)] = (
            None if post_id is None else int(post_id))
        self._batch = None

    def batch(self) -> Batch:
        if self._batch is not None:
            return self._batch
        names = [n for n in self.paths if n in self.results]
        results = {n: self.results[n] for n in names}
        images = {n: self.image(n) for n in names}
        pairs, orphans = pair_files(names)
        b = Batch(images=images, results=results, pairs=pairs, orphans=orphans)
        b.rematch()
        by_key = {self.key(n): n for n in names}
        for kp, kq in self.manual_pairs:
            if kp in by_key and kq in by_key:
                b.add_pair(by_key[kp], by_key[kq])
        for (kp, kq), edits in self.match_edits.items():
            pre, post = by_key.get(kp), by_key.get(kq)
            if (pre, post) not in b.pairs:
                continue
            cur = b.matches.get((pre, post)) or match_grooves(results[pre], results[post])
            b.set_matches(pre, post, [Match(m.pre_id, edits[m.pre_id], 1.0) if m.pre_id in edits else m
                                      for m in cur])
        self._batch = b
        return b

    # ── 保存 ──
    def save(self, out_dir, with_pdf: bool = True, lang: str | None = None) -> Path:
        out = Path(out_dir)
        for rel, data in bundle_files(self.batch(), with_pdf=with_pdf, lang=lang).items():
            p = out / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        return out / "index.html"
