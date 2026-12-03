"""
i18n.py - 画面・確認事項・一覧ページの日本語／英語

確認事項（パイプラインのメッセージ）は {"code": ..., "args": {...}} の形で持ち、表示のときに訳す。
"""
from __future__ import annotations

import ctypes
import json
import sys

from trenchwise import user_dir

LANGS = ("ja", "en")

STRINGS: dict[str, dict[str, str]] = {
    # ── 確認事項（解析結果のメッセージ） ──
    "msg.scale_unreadable": {"ja": "スケールが読めませんでした。バーの長さ（µm）を入れてください（いまは px 単位）。",
                             "en": "Scale could not be read. Enter the scale-bar length in µm (values are in px for now)."},
    "msg.scale_uncertain": {"ja": "スケールの数値（{value} µm）の読み取りが不確かです。確認してください。",
                            "en": "The scale value read by OCR ({value} µm) is uncertain. Please check it."},
    "msg.scale_remembered": {"ja": "記憶していた µm/px（{umpp:.5f}）を使いました。倍率が同じか確認してください。",
                             "en": "A remembered µm/px ({umpp:.5f}) was used. Check that the magnification is the same."},
    "msg.auto_dropped": {"ja": "候補 #{id} は境界がほとんど取れないため自動で外しました。",
                         "en": "Candidate #{id} was dropped automatically (edges could not be found)."},
    "msg.low_valid": {"ja": "溝 #{id} は有効な断面が {ratio:.0%} しかありません。確認してください。",
                      "en": "Trench #{id} has only {ratio:.0%} valid cross-sections. Please check it."},
    "msg.nested_unselected": {"ja": "ほかの溝の内側にある候補 {n} 本は採用していません（必要なら表で採用に切り替え）。",
                              "en": "{n} candidate(s) inside another trench are not selected (select them in the table if needed)."},
    "msg.none_selected": {"ja": "採用した溝がありません。", "en": "No trench is selected."},
    "msg.none_found": {"ja": "溝が見つかりませんでした。", "en": "No trench was found."},
    "err.no_bar": {"ja": "この画像ではバーが見つかっていません。画面上でバーを引いてください。",
                   "en": "No scale bar was detected in this image. Draw the bar on the image."},
    "err.bad_line": {"ja": "線の長さと µm は正の値にしてください。", "en": "Line length and µm must be positive."},

    # ── 照射前後の警告 ──
    "warn.unmatched": {"ja": "未対応", "en": "unmatched"},
    "warn.ambiguous": {"ja": "あいまい", "en": "ambiguous"},
    "warn.no_scale": {"ja": "スケールなし", "en": "no scale"},
    "warn.method_mismatch": {"ja": "方式が違う", "en": "method mismatch"},

    # ── 方式・スケールの出どころ ──
    "method.midlevel": {"ja": "中間レベル法", "en": "Half-level edge"},
    "method.otsu": {"ja": "Otsu しきい値法", "en": "Otsu threshold"},
    "source.ocr": {"ja": "自動で読み取り", "en": "read by OCR"},
    "source.manual": {"ja": "本人が入力", "en": "entered by user"},
    "source.remembered": {"ja": "記憶した値", "en": "remembered"},
    "source.none": {"ja": "なし", "en": "none"},

    # ── 画面 ──
    "app.title": {"ja": "TrenchWise Measure", "en": "TrenchWise Measure"},
    "btn.open_folder": {"ja": "📂 フォルダを開く", "en": "📂 Open folder"},
    "btn.add_images": {"ja": "＋ 画像を追加", "en": "＋ Add images"},
    "lbl.method": {"ja": "境界の決め方:", "en": "Edge method:"},
    "lbl.offset": {"ja": "  Otsu の補正:", "en": "  Otsu offset:"},
    "btn.save": {"ja": "💾 結果を保存", "en": "💾 Save results"},
    "menu.language": {"ja": "言語 / Language", "en": "Language / 言語"},
    "status.open": {"ja": "フォルダを開いてください", "en": "Open a folder of SEM images"},
    "status.analyzing": {"ja": "解析中… {k}/{n}  {name}", "en": "Analyzing… {k}/{n}  {name}"},
    "status.summary": {"ja": "画像 {n} 枚・要確認 {r} 枚・照射前後 {p} 組",
                       "en": "{n} images · {r} need review · {p} pre/post pairs"},
    "status.saving": {"ja": "保存中…", "en": "Saving…"},
    "status.saved": {"ja": "保存しました: {path}", "en": "Saved: {path}"},
    "status.paired": {"ja": "組にしました: {a} → {b}", "en": "Paired: {a} → {b}"},
    "lbl.images": {"ja": "画像（⚠ 要確認が上）", "en": "Images (⚠ need review first)"},
    "lbl.candidates": {"ja": "溝の候補（「採用」列をクリックで真の溝を選ぶ・灰色＝不採用）",
                       "en": "Trench candidates (click the “Use” column to choose real trenches · grey = not used)"},
    "col.sel": {"ja": "採用", "en": "Use"},
    "col.id": {"ja": "番号", "en": "No."},
    "col.mean": {"ja": "平均幅", "en": "Mean"},
    "col.std": {"ja": "±", "en": "±"},
    "col.mid": {"ja": "中間レベル", "en": "Half-level"},
    "col.otsu": {"ja": "Otsu", "en": "Otsu"},
    "col.valid": {"ja": "有効率", "en": "Valid"},
    "col.nest": {"ja": "入れ子", "en": "Nested"},
    "col.rev": {"ja": "要確認", "en": "Review"},
    "val.nested_in": {"ja": "#{id}の中", "en": "in #{id}"},
    "lbl.units": {"ja": "単位: {unit}・採用 {a}/{c} 本（{how}）", "en": "Unit: {unit} · used {a}/{c} ({how})"},
    "unit.um": {"ja": "µm", "en": "µm"},
    "unit.px": {"ja": "px（スケールなし）", "en": "px (no scale)"},
    "how.user": {"ja": "本人が選んだ", "en": "chosen by you"},
    "how.auto": {"ja": "自動で選んだ（入れ子は除く）", "en": "automatic, nested excluded"},
    "btn.reset_selection": {"ja": "自動の選び方に戻す", "en": "Reset to automatic"},
    "lbl.messages": {"ja": "確認事項", "en": "Notes"},
    "msg.nothing": {"ja": "特になし", "en": "Nothing to check"},
    "lbl.scale": {"ja": "スケール（選んだ画像）", "en": "Scale (selected image)"},
    "lbl.bar_equals": {"ja": "画像上の黄色いバー =", "en": "Yellow bar on the image ="},
    "btn.apply": {"ja": "適用", "en": "Apply"},
    "btn.draw_bar": {"ja": "✏ バーを手で引く", "en": "✏ Draw the bar"},
    "btn.auto_scale": {"ja": "自動に戻す", "en": "Back to automatic"},
    "scale.drawn": {"ja": "手で引いた線: {L:.0f} px（黄色の線）。この長さが何 µm かを入れて「適用」。",
                    "en": "Drawn line: {L:.0f} px (yellow). Enter its length in µm and press Apply."},
    "scale.detected": {"ja": "検出したバー: {px:.0f} px（画像上の黄色い線）{per}（{src}{conf}）",
                       "en": "Detected bar: {px:.0f} px (yellow line on the image) {per} ({src}{conf})"},
    "scale.per": {"ja": "→ {umpp:.5f} µm/px", "en": "→ {umpp:.5f} µm/px"},
    "scale.per_none": {"ja": "→ 数値が読めませんでした", "en": "→ value could not be read"},
    "scale.conf": {"ja": "・一致率 {c:.0%}", "en": " · agreement {c:.0%}"},
    "scale.nopos": {"ja": "{umpp:.5f} µm/px（{src}）。バーの位置は不明です。",
                    "en": "{umpp:.5f} µm/px ({src}). Bar position unknown."},
    "scale.none": {"ja": "スケールバーが見つかりません。「バーを手で引く」でバーをなぞってください。",
                   "en": "No scale bar found. Use “Draw the bar” and trace it on the image."},
    "scale.draw_hint": {"ja": "画像上でスケールバーの端から端までドラッグしてください（ホイールで拡大できます）。",
                        "en": "Drag along the scale bar from end to end (mouse wheel zooms)."},
    "err.bar_um": {"ja": "バーの長さ（µm）を正の数で入れてください。", "en": "Enter the bar length in µm as a positive number."},
    "lbl.pairs": {"ja": "照射前後の対応（d = (w₁ − w₂)/2）。「照射後の溝」をダブルクリックで付け替え・行を選ぶと対応図を表示",
                  "en": "Pre/post matching (d = (w₁ − w₂)/2). Double-click “Post trench” to reassign; select a row to show the pair view"},
    "btn.manual_pair": {"ja": "2 枚を手動で組にする", "en": "Pair two images manually"},
    "col.pre": {"ja": "照射前", "en": "Pre"},
    "col.post": {"ja": "照射後", "en": "Post"},
    "col.g": {"ja": "溝", "en": "Trench"},
    "col.pg": {"ja": "照射後の溝", "en": "Post trench"},
    "col.warn": {"ja": "警告", "en": "Warning"},
    "val.none": {"ja": "（なし）", "en": "(none)"},
    "dlg.pair_title": {"ja": "2 枚を組にする", "en": "Pair two images"},
    "btn.pair": {"ja": "組にする", "en": "Pair"},
    "dlg.pick_folder": {"ja": "SEM 画像のフォルダを選ぶ", "en": "Choose a folder of SEM images"},
    "dlg.no_images": {"ja": "このフォルダには画像（png/jpg/tif）がありません。", "en": "No images (png/jpg/tif) in this folder."},
    "dlg.pick_images": {"ja": "SEM 画像を選ぶ", "en": "Choose SEM images"},
    "dlg.images": {"ja": "画像", "en": "Images"},
    "dlg.pick_out": {"ja": "結果を保存するフォルダを選ぶ（中に CSV・重ね絵・index.html・PDF を作ります）",
                     "en": "Choose a folder for the results (CSV, overlays, index.html and PDF are written there)"},
    "dlg.save_failed": {"ja": "保存できませんでした:\n{e}", "en": "Could not save:\n{e}"},
    "dlg.open_index": {"ja": "保存しました。確認用の一覧（index.html）を開きますか？",
                       "en": "Saved. Open the overview page (index.html)?"},
    "dlg.analysis_error": {"ja": "解析でエラーが起きました:\n{e}", "en": "An error occurred during analysis:\n{e}"},
    "viewer.empty": {"ja": "「フォルダを開く」で SEM 画像を読み込んでください", "en": "Use “Open folder” to load SEM images"},

    # ── 一覧ページ（index.html） ──
    "html.title": {"ja": "TrenchWise 結果", "en": "TrenchWise results"},
    "html.lead": {"ja": "画像 {n} 枚・要確認 {r} 枚。要確認の画像が先頭に並びます。幅は µm（スケールが無い画像は px）。",
                  "en": "{n} images · {r} need review (listed first). Widths in µm (px when no scale)."},
    "html.pairs": {"ja": "照射前後の対応（d = (w₁ − w₂)/2）", "en": "Pre/post matching (d = (w₁ − w₂)/2)"},
    "html.no_pairs": {"ja": "組になった画像はありません", "en": "No pre/post pairs"},
    "html.per_image": {"ja": "画像ごとの結果", "en": "Per image"},
    "html.verdict": {"ja": "判定", "en": "Status"},
    "html.image": {"ja": "画像", "en": "Image"},
    "html.scale": {"ja": "スケール", "en": "Scale"},
    "html.widths": {"ja": "溝ごとの平均幅 ± 標準偏差", "en": "Mean width ± SD per trench"},
    "html.notes": {"ja": "確認事項", "en": "Notes"},
    "html.review": {"ja": "要確認", "en": "Review"},
    "html.ok": {"ja": "OK", "en": "OK"},
    "html.none": {"ja": "なし", "en": "none"},
}

_lang = None


def _system_lang() -> str:
    try:
        if sys.platform == "win32":
            lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return "ja" if (lcid & 0x3FF) == 0x11 else "en"
    except (AttributeError, OSError):
        pass
    import locale
    loc = (locale.getlocale()[0] or "").lower()
    return "ja" if loc.startswith("ja") else "en"


def _settings_path():
    return user_dir() / "settings.json"


def get_lang() -> str:
    global _lang
    if _lang is None:
        try:
            _lang = json.loads(_settings_path().read_text(encoding="utf-8")).get("lang")
        except (OSError, ValueError):
            _lang = None
        if _lang not in LANGS:
            _lang = _system_lang()
    return _lang


def set_lang(lang: str, save: bool = True) -> None:
    global _lang
    if lang not in LANGS:
        raise ValueError(lang)
    _lang = lang
    if save:
        try:
            p = _settings_path()
            data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
            data["lang"] = lang
            p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except (OSError, ValueError):
            pass


def t(key: str, lang: str | None = None, **kw) -> str:
    entry = STRINGS.get(key)
    if entry is None:
        return key
    s = entry.get(lang or get_lang()) or entry["en"]
    return s.format(**kw) if kw else s


def msg(code: str, **args) -> dict:
    return {"code": code, "args": args}


def msg_text(m, lang: str | None = None) -> str:
    """確認事項を表示用の文に。古い形（文字列）も受け付ける"""
    if isinstance(m, str):
        return m
    return t(f"msg.{m['code']}", lang, **m.get("args", {}))


def warn_text(code: str, lang: str | None = None) -> str:
    return t(f"warn.{code}", lang) if code else ""
