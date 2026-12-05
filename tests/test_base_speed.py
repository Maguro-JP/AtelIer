"""土台の速さ: 崩れが続いても遅くなる仕掛けと、同じ「減らない」ことを確かめ直す無駄を持たない（AI モードの「スピードもないし完成すらしない」への直し）。

- 土台は白紙から 1 回だけ描き、崩れはアタリで土台の囲みの中だけを直す。種を替えて土台を描き直さない
  （前は描き直すたびに同じ崩れを確かめ直し、ラフ画とアタリの戻りのたびに土台選びを丸ごと繰り返して、土台だけで 15 枚描いた）
- 描く工程の数（steps）は増やさない。増やすと、崩れが続くほど 1 枚が遅くなり、困っている所で一番待たされる
  （速くするのが本筋。工程数を増やす根拠は推測だった）
- 直らない崩れは、手の表を全部試したらアタリで止めて聞く。利用者が「このまま進む」を選べば、残った崩れとして最後まで進む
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
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests import test_phases as tp  # noqa: E402
from tests.test_finish_base import SeedPainter, hand_checks, scratch_paints  # noqa: E402

PROMPT = "1girl, red scarf"
SEED = 5


def draw(painter, C, said, **kw):
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        return phases.draw(painter, PROMPT, SEED, (64, 96), Path(d) / "k", checks=C, say=said.append, **kw)


class BaseStepsTest(unittest.TestCase):
    def test_never_fixed_hand_does_not_slow_or_repaint(self):
        """何度直しても崩れたままの手でも、土台（ラフ画）は割った工程数（EARLY_STEPS）のまま 1 枚だけで、描き直さない。
        前は同じ形の崩れが続くたびに工程数を 25% ずつ増やし、種を替えた描き直しが重なるほど 1 枚が遅くなった"""
        painter = SeedPainter()
        said = []
        draw(painter, hand_checks(painter, never=True), said)
        steps = [x[2] for x in scratch_paints(painter)]
        self.assertEqual(steps, [max(4, int(20 * phases.EARLY_STEPS))], painter.log)   # 土台は 1 枚だけ、割った工程数のまま
        self.assertTrue(painter.redraws)   # 手の直しは線画から後の囲みの中で試している
        self.assertFalse(any("描く工程の数を" in s and "増やします" in s for s in said), said)
        self.assertEqual(painter.steps, 20)


class BaseWatchCarryTest(unittest.TestCase):
    def test_stalled_hand_and_bones_do_not_repaint_the_base(self):
        """手の崩れ（土台）と骨組みの崩れ（ラフ画）が両方とも直らないとき、ラフ画と土台を描き直して確かめ直さない。
        白紙から描くのは 1 回だけで、手の表を全部試したらアタリで止めて聞き、「このまま進む」なら最後の工程まで進む。
        前は戻りの回数だけ土台選びが丸ごと繰り返され、土台だけで 15 枚描いていた"""
        painter = SeedPainter()
        C = tp.hand_only_checks(bad_times=0)
        C.hands = staticmethod(lambda image, prompt: dict(tp.HAND))   # 手はどの絵でも崩れたまま
        C.pose = staticmethod(lambda image: {"readable": True, "bad": ["骨の長さの比が外れている"], "map": image})
        said = []
        got = draw(painter, C, said, ask=lambda *a: phases.GO_ON)
        self.assertFalse([s for s in said if "土台を描き直しています" in s], said)
        self.assertFalse([s for s in said if "ラフ画を描き直します" in s], said)
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)
        self.assertFalse(got["complete"])   # 直らなかった崩れは残った崩れとして出す（完成にしない）
        self.assertTrue(any(r["phase"] == "線画" for r in got["history"]))   # 「このまま進む」で最後まで工程は進む


if __name__ == "__main__":
    unittest.main()
