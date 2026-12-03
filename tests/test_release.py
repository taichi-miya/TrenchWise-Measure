"""公開版の整備: 方式の名前・日英の切り替え・Tesseract の指定"""
import json

from trenchwise import i18n
from trenchwise.pipeline import EDGE_METHODS, analyze_image
from tests.synth import make_trench_image


def _img():
    gs = [dict(cx=300, cy=200, length=400, width=40, angle=0)]
    return make_trench_image(size=(500, 600), grooves=gs, seed=2)[0]


def test_method_names_and_legacy_alias():
    assert EDGE_METHODS == ("midlevel", "otsu")
    res = analyze_image(_img(), "x", um_per_px=0.02, edge_method="otsu_legacy", memory_path=None)
    assert res.edge_method == "otsu"                 # 旧名も受け付けて新しい名前で持つ
    assert i18n.t("method.midlevel", "ja") == "中間レベル法"
    assert i18n.t("method.otsu", "en") == "Otsu threshold"


def test_messages_are_codes_translated_in_both_languages():
    res = analyze_image(_img(), "x", memory_path=None)          # スケールなし
    codes = [m["code"] for m in res.messages]
    assert "scale_unreadable" in codes
    m = res.messages[codes.index("scale_unreadable")]
    assert "スケール" in i18n.msg_text(m, "ja")
    assert "Scale" in i18n.msg_text(m, "en")


def test_every_key_has_both_languages():
    for k, v in i18n.STRINGS.items():
        assert set(v) == {"ja", "en"}, k


def test_language_setting_persists(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(i18n, "_lang", None)
    i18n.set_lang("en")
    assert json.loads((tmp_path / "TrenchWise" / "settings.json").read_text(encoding="utf-8"))["lang"] == "en"
    monkeypatch.setattr(i18n, "_lang", None)
    assert i18n.get_lang() == "en"


def test_tesseract_cmd_env(monkeypatch, tmp_path):
    from trenchwise import ocr
    fake = tmp_path / "tesseract.exe"
    fake.write_bytes(b"")
    monkeypatch.setenv("TESSERACT_CMD", str(fake))
    assert ocr._tesseract_path() == str(fake)


def test_json_messages_have_code_and_english_text(tmp_path):
    from trenchwise.bundle import analyze_batch, to_json_dict
    b = analyze_batch([("a.png", _img())], memory_path=None)
    m = to_json_dict(b)["images"][0]["messages"][0]
    assert set(m) >= {"code", "args", "text"}
    assert m["text"] and all(ord(ch) < 0x3000 for ch in m["text"])   # 英文（日本語の文字を含まない）
