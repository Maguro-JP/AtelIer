"""棚卸し検品の巻き戻し（0.1.106）の守りの試験のうち、現行 main に無い観点だけを残した物。

監査班（AtelIer-noshow）の試験 4 件のうち:
- 「棚卸しの崩れだけではサムネイルを描き直さない」「数は記録に残る」「判定はアタリで効く」は、
  現行 main の tests/test_atari_first.py の test_inventory_is_counted_at_thumbnail_and_judged_at_atari が
  既に見ているので、ここには入れない。
- 「土台の段階で棚卸しの件数を知らせ文（say）でも知らせる」は、現行 main の実装では
  numbers に数を残すだけで知らせ文は出ない（監査班の実装との振る舞いの違い）。
  コードは取り込まない決まりのため、その試験はここには入れていない。
- 残るこの 1 件は、巻き戻しで本来の形の崩れまで描き直さなくなる退行を防ぐ守りで、
  現行 main には「頼んだ物が描かれていない（missing）→ サムネイルを描き直す」を
  流れ全体で見る試験が無かったため追加した。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gen"))

from PIL import ImageChops  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests import test_phases as tp  # noqa: E402


class SeedPainter(tp.Painter):
    """種を替えれば土台の絵も変わる画家（実モデル相当。tp.Painter は土台の種では絵が変わらない）"""

    def paint(self, prompt, seed, on_step=None, **kw):
        self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
        im = tp.figure(kw.get("size") or (64, 96))
        im = ImageChops.add(im, im.point(lambda _v: seed % 23))
        if kw.get("on_preview"):
            pv = tp.figure(kw.get("size") or (64, 96))
            kw["on_preview"](ImageChops.add(pv, pv.point(lambda _v: (seed + 5) % 23)))
        return im


BASE_REQ = {"readable": True, "missing": [], "extra": [], "people": [], "body": []}


def draw(req_fn):
    painter = SeedPainter()
    C = tp.hand_only_checks(bad_times=0)
    C.request = staticmethod(req_fn)
    said = []
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C, say=said.append)
    return painter, got, said


class InventoryThumbsGuardTest(unittest.TestCase):
    def test_missing_still_redraws_at_thumbs(self):
        """守り: 本来の形の崩れ（頼んだ物が描かれていない）は、今までどおりサムネイルで描き直す"""
        _painter, _got, said = draw(lambda im, pr: dict(BASE_REQ, missing=["red scarf"]))
        self.assertTrue(any("サムネイルを描き直します" in s for s in said), said)


if __name__ == "__main__":
    unittest.main()
