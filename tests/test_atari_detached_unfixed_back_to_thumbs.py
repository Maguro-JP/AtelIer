"""アタリで体から離れた物（位置ずれ）が切り貼りでも直らなければ、線画へ持ち越さずにサムネイルと土台から描き直す。

利用者の決まりの順:
- アタリのずれは書き直さず、絵そのものをずらす・回す・切り貼りで直す（CLAUDE.md の「ユーザーの決めたこと」、
  docs/knowledge/decisions.md の 2026-11-28）。だから先に、離れた物を切り取って体のそばへ貼り直す
- 囲めない・手を替え尽くした形の崩れは線画へ持ち越さず、サムネイルと土台を種を替えて描き直す。形・数の崩れを
  アタリより後へ持ち越さない（decisions.md の 2026-12-01、docs/reports/user-requests.md の F64）。位置ずれも形の項目に入る

前は、切り貼りで寄せられなかったとき・寄せても直らなかったとき、位置ずれだけがサムネイルへ戻らず、
残った崩れとして線画へ持ち越していた（線画から後は形を直さないので、体から離れた物が最後まで残った）。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests.test_atari_detached_pulled_in import StuckPartPainter  # noqa: E402
from tests.test_phases import hand_only_checks  # noqa: E402

REAL_PULL = pt.detached_pull


def finds_nothing(_image, _boxes):
    """寄せる道具が離れた塊を見つけない（検品の枠が今の絵の塊と合わない）"""
    return []


def pulls_too_little(image, boxes):
    """寄せる道具が塊を動かすが、体に届く手前で止まる（寄せても直らない）"""
    return [(b, piece, dx / 4, dy / 4) for b, piece, dx, dy in REAL_PULL(image, boxes)]


class AtariDetachedUnfixedBackToThumbsTest(unittest.TestCase):
    def run_draw(self, pull):
        said = []
        with TemporaryDirectory() as d, mock.patch.object(phases, "THUMB_SHAPE", False), \
                mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "detached_pull", pull):
            got = phases.draw(StuckPartPainter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                              say=said.append, checks=hand_only_checks(bad_times=0))
        return got, said

    def assert_back_to_thumbs_after_cut_paste(self, got, said, moved):
        cuts = [m for r in got["history"] if r["phase"] == "アタリ" for m in r.get("mends", [])
                if m.get("item") == "位置ずれ" and m.get("mend") == "切り貼りで寄せる"]
        self.assertTrue(cuts, got["history"])
        self.assertEqual(cuts[0]["changed"], moved, cuts)
        # 切り貼りで直らなかった位置ずれは、サムネイルと土台を種を替えて描き直す（線画へ持ち越さない）
        back = [r for r in got["redo"] if r["at"] == "アタリ" and r["item"] == "位置ずれ"]
        self.assertTrue(back, got["redo"])
        # 描き直すのは、切り貼りを試したあと（アタリのずれは先に絵を動かして直す）
        first_cut = next(n for n, m in enumerate(said) if "切り取って体のそばへ貼り直しています" in m)
        first_back = next(n for n, m in enumerate(said) if "「アタリ」の「位置ずれ」が直りきりません" in m)
        self.assertLess(first_cut, first_back)
        # サムネイルから描き直したアタリでも、種を替える前に切り貼りを試す（1 枚のアタリにつき 1 度）
        ataris = 1 + len([r for r in got["redo"] if r["at"] == "アタリ"])
        self.assertEqual(len(cuts), ataris, (cuts, got["redo"]))
        # 描き直しても減らない崩れは、見張り（ATARI_BACK_PATIENCE）が戻るのを止めて残った崩れにする（回り続けない）
        self.assertLessEqual(len(back), phases.ATARI_BACK_PATIENCE, got["redo"])
        self.assertFalse(got["complete"])

    def test_piece_the_cut_paste_cannot_find_goes_back_to_thumbs(self):
        got, said = self.run_draw(finds_nothing)
        self.assert_back_to_thumbs_after_cut_paste(got, said, moved=False)

    def test_piece_pulled_but_still_detached_goes_back_to_thumbs(self):
        got, said = self.run_draw(pulls_too_little)
        self.assert_back_to_thumbs_after_cut_paste(got, said, moved=True)


if __name__ == "__main__":
    unittest.main()
