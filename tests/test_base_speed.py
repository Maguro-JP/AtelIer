"""土台の速さ: 崩れが続いても土台を描き直さず、描く工程の数も増やさない。

- 土台は 1 回だけ描く。種を替えた描き直しは、崩れの減らない頼みで土台とサムネイルを何枚も描き、
  本物の模型で 1 枚を 42 分から 208〜284 分に延ばした（docs/knowledge/tech/pro-time-restore.md）
- 描く工程の数（steps）は増やさない。増やすと、崩れが続くほど 1 枚が遅くなり、困っている所で一番待たされる"""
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
    def test_broken_base_is_drawn_once_with_the_same_steps(self):
        """何枚描いても崩れる頼みでも、土台は 1 枚で、描く工程の数は初めと同じ"""
        painter = SeedPainter()
        bad = {SEED + k * 7919 for k in range(1000)}   # 何枚描いても崩れている
        said = []
        got = draw(painter, checks_with(painter, bad), said)
        steps = [x[2] for x in scratch_paints(painter)]
        self.assertEqual(steps, [20], painter.log)
        self.assertFalse(any("描く工程の数を" in s and "増やします" in s for s in said), said)
        self.assertEqual(painter.steps, 20)
        self.assertFalse(got["complete"])


class BaseAndShapeStallTest(unittest.TestCase):
    def test_stalled_hand_and_shape_do_not_redraw_or_go_back(self):
        """手の崩れ（土台）と骨組みの崩れ（サムネイル）が両方とも直らないとき、土台もサムネイルも描き直さず、
        アタリからサムネイルへも戻らない。直らなかった崩れは残った崩れとして出し、工程は最後まで進む"""
        painter = SeedPainter()
        C = tp.hand_only_checks(bad_times=0)
        C.hands = staticmethod(lambda image, prompt: dict(tp.HAND))   # 手はどの土台でも崩れたまま
        C.pose = staticmethod(lambda image: {"readable": True, "bad": ["骨の長さの比が外れている"], "map": image})
        said = []
        got = draw(painter, C, said)
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)
        self.assertFalse([s for s in said if "土台を描き直しています" in s or "サムネイルを描き直します" in s
                          or "サムネイルへ戻る" in s], said)
        self.assertFalse(got["complete"])   # 直らなかった崩れは残った崩れとして出す（完成にしない）
        self.assertTrue(any(r["phase"] == "線画" for r in got["history"]))   # 最後まで工程は進む


if __name__ == "__main__":
    unittest.main()
