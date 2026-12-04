"""棚卸し検品: サムネイル段階では数えて記録するだけでなく、件数と名前を知らせ文でも言う。

0.1.106 の方針は「サムネイル段階では数えて記録のみ、判断と直しはアタリから」。
禁じられているのは崩れに数えることと描き直すことで、知らせることは含まれない。
監査班の実装は件数と名前を知らせ文でも出していた（黙って通さない）が、現行 main は
numbers に数を残すだけで知らせ文が出ず、見つけた頼んでいない物が利用者に
知らされないまま進んでいた。あわせて、土台の形を見ない経路（THUMB_SHAPE 無効）では
数えた件数が numbers にすら残らなかった（m_thumbs 自身の docstring との食い違い）。
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from tests.test_atari_first import BasePainter, base_checks, run  # noqa: E402
from tests.test_phases import CLEAN_HAND  # noqa: E402


def inventory_checks():
    """頼んだ物は全部描けていて、棚卸しでだけ頼んでいない物（chair）が見つかる検品"""
    class C(base_checks(lambda _im: dict(CLEAN_HAND))):
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": [], "extra": [], "people": [], "body": [],
                    "inventory": ["chair"]}
    return C


class InventoryAnnounceTest(unittest.TestCase):
    def test_count_and_names_are_said_at_thumbnail(self):
        """サムネイル段階で、棚卸しの件数と名前が知らせ文に出る（描き直しはしない）"""
        _got, said, _kept = run(BasePainter(), inventory_checks())
        self.assertTrue(
            any("棚卸し" in s and "chair" in s and "1 件" in s for s in said), said)
        self.assertFalse(
            [m for m in said if "サムネイルを描き直します" in m], said)   # 棚卸しだけでは描き直さない

    def test_count_is_recorded_and_judged_at_atari(self):
        """数は記録に残り、崩れとして扱うのはアタリから（従来の固定の再確認）"""
        got, _said, _kept = run(BasePainter(), inventory_checks())
        thumb = next(r for r in got["history"] if r["phase"] == "サムネイル")
        self.assertEqual(thumb["numbers"].get("inventory"), 1, thumb["numbers"])
        atari = next(r for r in got["phases"] if r["phase"] == "アタリ")
        self.assertTrue(any("chair" in f for f in atari["found"]), atari["found"])

    def test_count_is_recorded_and_said_without_thumb_shape(self):
        """土台の形を見ない経路でも、数えた件数は記録に残り、知らせ文も出る"""
        with mock.patch.object(phases, "THUMB_SHAPE", False):
            got, said, _kept = run(BasePainter(), inventory_checks())
        thumb = next(r for r in got["history"] if r["phase"] == "サムネイル")
        self.assertEqual(thumb["numbers"].get("inventory"), 1, thumb["numbers"])
        self.assertTrue(
            any("棚卸し" in s and "chair" in s and "1 件" in s for s in said), said)


if __name__ == "__main__":
    unittest.main()
