"""土台の描き直しの速さ: 描き直しが重なるほど遅くなる仕掛けと、描き直しのたびに
同じ「減らない」ことを確かめ直す無駄を無くす（AI モードの「スピードもないし完成すらしない」への直し）。

- 土台の描き直しは種だけを替え、描く工程の数（steps）は増やさない。増やすと、崩れが続くほど
  1 枚が遅くなり、困っている所で一番待たされる（速くするのが本筋。工程数を増やす根拠は推測だった）
- 土台の見張り（崩れが減らなくなったら一番良い土台で進む）は、サムネイルの描き直しや
  アタリからの戻りで土台を選び直すたびに、最初から数え直さない。同じ回の描画の中では
  見張りの覚えを持ち越し、減らないことが分かっている崩れは、戻りのたびに描き直して確かめ直さない。
  ただし本当に崩れが減れば、進んだとして数え直し、描き直しは再開する（回数の上限ではない）"""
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
from tests.test_finish_base import SeedPainter, checks_with, scratch_paints  # noqa: E402

PROMPT = "1girl, red scarf"
SEED = 5


def draw(painter, C, said):
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        return phases.draw(painter, PROMPT, SEED, (64, 96), Path(d) / "k", checks=C, say=said.append)


class BaseStepsTest(unittest.TestCase):
    def test_redrawn_bases_do_not_get_slower(self):
        """同じ崩れが何枚続いても、土台の描き直しの描く工程の数は初めと同じ。
        前は同じ形の崩れが続くたびに工程数を 25% ずつ増やし、描き直しが重なるほど 1 枚が遅くなった"""
        painter = SeedPainter()
        bad = {SEED + k * phases.BASE_RESEED for k in range(1000)}   # 何枚描いても崩れている
        said = []
        draw(painter, checks_with(painter, bad), said)
        steps = [x[2] for x in scratch_paints(painter)]
        self.assertGreaterEqual(len(steps), 3, painter.log)   # 描き直し自体は起きている
        self.assertEqual(steps, [20] * len(steps), steps)   # 工程数は全て初めのまま
        self.assertFalse(any("描く工程の数を" in s and "増やします" in s for s in said), said)
        self.assertEqual(painter.steps, 20)


class BaseWatchCarryTest(unittest.TestCase):
    def test_restarts_do_not_reprove_the_same_stalled_base(self):
        """手の崩れ（土台）と骨組みの崩れ（サムネイル）が両方とも直らないとき:
        サムネイルの描き直しとアタリからの戻りで土台を選び直すたびに、土台の描き直しを
        最初から繰り返さない。土台の描き直しの知らせは、最初の土台選びの分（BASE_PATIENCE 回）だけ。
        前は戻りの回数だけ土台選びが丸ごと繰り返され、土台だけで 15 枚描いていた"""
        painter = SeedPainter()
        C = tp.hand_only_checks(bad_times=0)
        C.hands = staticmethod(lambda image, prompt: dict(tp.HAND))   # 手はどの土台でも崩れたまま
        C.pose = staticmethod(lambda image: {"readable": True, "bad": ["骨の長さの比が外れている"], "map": image})
        said = []
        got = draw(painter, C, said)
        redraws = [s for s in said if "土台を描き直しています" in s]
        self.assertLessEqual(len(redraws), phases.BASE_PATIENCE, said)
        # 戻り自体は起きている（サムネイルの描き直しとアタリからの戻り）。土台は戻りのたびに 1 枚だけ
        self.assertTrue(any("サムネイルを描き直します" in s for s in said), said)
        self.assertLessEqual(len(scratch_paints(painter)), phases.BASE_PATIENCE + 1 + 4, painter.log)
        self.assertFalse(got["complete"])   # 直らなかった崩れは残った崩れとして出す（完成にしない）
        self.assertTrue(any(r["phase"] == "線画" for r in got["history"]))   # 最後まで工程は進む


if __name__ == "__main__":
    unittest.main()
