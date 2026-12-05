"""線画で見つかった大きな画角の傾きで、線画を捨ててサムネイルと土台から描き直さない。

利用者の決まり: 絵全体の形の項目（人数、重心と等身、骨組みの比、画角）は、線画から後の工程では直さず、確かめて知らせる
だけにする（docs/knowledge/decisions.md の 2026-12-01、利用者の指摘）。描いている途中で別の絵にせず、ゼロに戻らない
（docs/reports/user-requests.md の F8）。どの工程でも絵の全体を描き直さない（F19）。
前は線画の確かめで 5 度（ROTATE_MOST）を超える傾きが見つかると、線画を捨て、種を替えた新しい土台とサムネイルから
描き直し、筆で見せ終えた線画が別の構図の絵に替わっていた。
見つけた傾きは黙って捨てず、知らせて残った崩れとして最後に出す（検品から崩れを逃がさない）。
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
from tests.test_phases import LandPainter, _scene_checks  # noqa: E402


class LineTiltNotRedrawnTest(unittest.TestCase):
    def test_large_tilt_found_at_line_phase_is_told_and_kept_not_redrawn(self):
        seen = {"horizon": 0, "line": 0}

        def fake_horizon(im):
            seen["horizon"] += 1
            # サムネイルの形の検品を切っているので、地平線を測るのはアタリから。アタリ（土台の色の絵を測る。下描きのあとにも
            # 測り直す）は水平で、線画の線の絵を初めて測ったときにだけ 12 度の傾きが見つかる。そのあとは水平。
            # 何回目かではなく、線の絵かどうかで線画の確かめを見分ける（アタリで測る回数に頼らない）
            if pt.line_like(im):
                seen["line"] += 1
                return {"readable": True, "tilt": 12.0 if seen["line"] == 1 else 0.0}
            return {"readable": True, "tilt": 0.0}

        said = []
        painter = LandPainter()
        with TemporaryDirectory() as d, mock.patch.object(phases, "THUMB_SHAPE", False), \
                mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "horizon", fake_horizon):
            got = phases.draw(painter, "mountain, field", 5, (128, 96), Path(d) / "k", say=said.append, checks=_scene_checks())
        self.assertGreaterEqual(seen["horizon"], 2)
        self.assertGreaterEqual(seen["line"], 1)   # 線画で傾きを確かめた（場面が試験の形になっている）
        # 線画からサムネイルと土台へ戻って描き直していない
        self.assertFalse(any("線画からサムネイルへ戻る" in m for m in said), said)
        order = [r["phase"] for r in got["history"]]
        first_line = order.index("線画")
        self.assertNotIn("サムネイル", order[first_line:], order)   # 線画のあとにサムネイルへ戻っていない
        self.assertNotIn("アタリ", order[first_line:], order)
        # 新しい種の土台を描いていない（種を替えた描き直しは白紙から描き直すこと。白紙から描くのはサムネイルの 1 回だけ）
        scratch = [x for x in painter.log if x[0] == "paint" and not x[3]]
        self.assertEqual(len(scratch), 1, painter.log)
        # 見つけた傾きは知らせて、残った崩れとして最後に出す（完成にしない）
        self.assertTrue(any("地平線が傾いている" in m and "線画" in m for m in said), said)
        self.assertTrue(any("地平線が傾いている" in f for f in got["left"]), got["left"])
        self.assertFalse(got["complete"])


if __name__ == "__main__":
    unittest.main()
