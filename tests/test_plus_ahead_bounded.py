"""Plus の塗りで、裏の糸が先に塗って並べておく未表示のコマに上限があることを確かめる試験（#485）。

前は並べる入れ物（deque）に上限が無く、表示が遅れると、まだ見せていないコマ（置いた画素の番号と筆先）を
塗り終わりまで全部抱えた。570×700 の人物の塗りで、表示しないまま 5,216 コマ（画素の番号だけで 3.2 MB）が溜まった。
確かめること:
- 表示しないでいると、裏の糸は上限のコマ数で止まって待つ（塗り終わらず、並ぶコマは上限を超えない）
- 待っていた裏の糸は、表示が進めば続きを塗り、描く量は減らない（最後の絵は採用した絵と 1 画素も違わない）
- 見せる側を捨てると、上限で待っていた裏の糸も抜ける
"""
import gc
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

SAMPLE = ROOT / "tests" / "fixtures" / "swordswoman-front.png"
LIMIT = 16


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _pair():
    from atelier.ai import light_steps
    with Image.open(SAMPLE) as im:
        guide = im.convert("RGB").crop((140, 0, 340, 240))
    return Image.new("RGB", guide.size, (250, 248, 244)), light_steps.split(guide)["塗り"]


def _settle(replay, events, seconds=120):
    """裏の糸が上限まで並べるか、塗り終えるまで待つ（試験の側の待ち。描く側の秒の上限ではない）"""
    end = time.time() + seconds
    while time.time() < end and not replay._ahead_done.is_set() and len(events) < LIMIT:
        time.sleep(0.02)
    time.sleep(0.5)   # 上限を超えて並べ続けるなら、この間に増える


class PlusAheadBoundedTest(unittest.TestCase):
    def test_unshown_frames_stop_at_the_limit_and_resume(self):
        _app()
        from atelier.paint import plus_reveal
        before, after = _pair()
        with patch.object(plus_reveal.ColorReplay, "ahead_limit", LIMIT, create=True):
            replay = plus_reveal.ColorReplay(before, after, ahead=True)
            events = replay.steps.gi_frame.f_locals["events"]
            _settle(replay, events)
            self.assertLessEqual(len(events), LIMIT, "未表示のコマが上限を超えて溜まった")
            self.assertFalse(replay._ahead_done.is_set(), "表示していないのに、裏の糸が塗り終えた（溜め続けた）")
            shown = 0
            for tip in replay.steps:
                shown += tip is not None
                self.assertLessEqual(len(events), LIMIT)
                if tip is None:
                    time.sleep(0.002)
        self.assertGreater(shown, 5 * LIMIT)
        self.assertTrue(replay._ahead_done.is_set())
        self.assertEqual(replay._now.tobytes(), np.asarray(after).tobytes())

    def test_dropping_the_viewer_ends_the_waiting_worker(self):
        _app()
        from atelier.paint import plus_reveal
        before, after = _pair()
        with patch.object(plus_reveal.ColorReplay, "ahead_limit", LIMIT, create=True):
            replay = plus_reveal.ColorReplay(before, after, ahead=True)
            events = replay.steps.gi_frame.f_locals["events"]
            done = replay._ahead_done
            _settle(replay, events)
            self.assertFalse(done.is_set())
            del replay, events
            gc.collect()
            self.assertTrue(done.wait(10), "見せる側を捨てても、上限で待つ裏の糸が抜けない")

    def test_default_limit_is_finite(self):
        from atelier.paint import plus_reveal
        self.assertIsInstance(getattr(plus_reveal.ColorReplay, "ahead_limit", None), int)


if __name__ == "__main__":
    unittest.main()
