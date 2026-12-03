import io
import zipfile

import pandas as pd

from trenchwise.bundle import analyze_batch, bundle_files, bundle_zip
from trenchwise.types import Match
from tests.test_batch import _pair_images


def _batch(**kw):
    a, b = _pair_images()
    return analyze_batch([("s_unirr.png", a), ("s_irrd.png", b)], um_per_px=0.02, memory_path=None, **kw)


def test_bundle_files_contents():
    files = bundle_files(_batch())
    for k in ("sections.csv", "summary.csv", "pairs.csv", "index.html", "report.pdf",
              "overlays/s_unirr.png", "overlays/s_irrd.png", "pairs/s_unirr__s_irrd.png"):
        assert k in files, k
    assert files["report.pdf"][:4] == b"%PDF"
    pairs = pd.read_csv(io.BytesIO(files["pairs.csv"]))
    assert len(pairs) == 2


def test_manual_pair_and_match_override():
    b = _batch()
    assert b.pairs == [("s_unirr.png", "s_irrd.png")]
    # 対応の付け替え: 溝1 を照射後の溝2 に（手動なので信頼度 1.0）
    b.set_matches("s_unirr.png", "s_irrd.png", [Match(1, 2, 1.0), Match(2, 1, 1.0)])
    tab = b.pair_tables()[0]
    assert list(tab["post_groove_id"]) == [2, 1]
    assert (tab["match_confidence"] == 1.0).all()


def test_bundle_zip_roundtrip():
    z = zipfile.ZipFile(io.BytesIO(bundle_zip(_batch())))
    assert "index.html" in z.namelist()
