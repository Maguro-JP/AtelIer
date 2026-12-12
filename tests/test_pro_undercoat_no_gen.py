"""Pro の下塗りは筆で色を置く工程で、絵の模型による画像生成（描く・描き重ね・囲みの描き直し）を呼ばない。

色の元は、もう出来ている参照の絵（土台）と清書の線だけ。前は土台の記録が無い回に、下塗りが描き重ね（img2img）や
描き直しへ落ちて、画像生成を呼んでいた。偽の描き手で、下塗りの工程の間の生成の呼び出しを数える。"""
import os
import pickle
import re
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phases, scene_strokes  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests.test_phase_tools import Clean, Rec  # noqa: E402

PHASE = re.compile(r"工程 \d+/\d+「([^」／]+)")


class Counting(Rec):
    """生成の呼び出しを、そのときの工程の名前と一緒に数える偽の描き手"""

    def __init__(self):
        super().__init__()
        self.phase = None
        self.calls = []

    def say(self, message):
        got = PHASE.match(message)
        if got:
            self.phase = got.group(1)

    def paint(self, *a, **k):
        self.calls.append((self.phase, "paint"))
        return super().paint(*a, **k)

    def refine(self, *a, **k):
        self.calls.append((self.phase, "refine"))
        return super().refine(*a, **k)

    def redraw(self, *a, **k):
        self.calls.append((self.phase, "redraw"))
        return super().redraw(*a, **k)

    def in_undercoat(self):
        return [c for c in self.calls if c[0] == "下塗り"]


class ProUndercoatNoGenerationTest(unittest.TestCase):
    def test_undercoat_makes_no_generation_call(self):
        """土台のある普通の回: 下塗りの工程の間の生成の呼び出しは 0 回で、色は塗られる"""
        painter = Counting()
        with TemporaryDirectory() as work:
            got = phases.draw(painter, "1girl, red hair, blue dress", 7, (64, 96), Path(work) / "k",
                              say=painter.say, checks=Clean, prefer_quality=True, only_draw=True)
        self.assertTrue(painter.calls, "土台は描かれるはず")
        self.assertEqual(painter.in_undercoat(), [], painter.calls)
        row = {r["phase"]: r for r in got["phases"]}["下塗り"]
        self.assertIn("下塗り", row["numbers"].get("layers", []), row)

    def test_undercoat_without_base_record_still_makes_no_generation_call(self):
        """土台の記録が無いまま下塗りへ来た回（途中から続けた回）も、描き重ねに落ちず生成を呼ばない"""
        painter = Counting()
        real = scene_strokes.flat_color
        failed = []

        def fail_once(*a, **k):
            if not failed:
                failed.append(True)
                raise RuntimeError("試験のための打ち切り")
            return real(*a, **k)

        with TemporaryDirectory() as work, patch.object(pause_keep, "ROOT", Path(work) / "paused"), \
                patch.object(scene_strokes, "flat_color", side_effect=fail_once):
            args = (painter, "1girl, red hair, blue dress", 7, (64, 96), Path(work) / "k")
            options = dict(say=painter.say, checks=Clean, prefer_quality=True, only_draw=True, pause_key="undercoat")
            with self.assertRaises(pause_keep.Paused):
                phases.draw(*args, **options)
            path = pause_keep.root() / "undercoat.pickle"
            saved = pickle.loads(path.read_bytes())  # noqa: S301 試験が自分で書いた物
            self.assertIsNotNone(saved["st"].get("base"))
            for key in ("base", "pro_foundation"):
                saved["st"].pop(key, None)
            path.write_bytes(pickle.dumps(saved))
            painter.calls.clear()
            phases.draw(*args, **options, resume=True)
        self.assertEqual(painter.in_undercoat(), [], painter.calls)


if __name__ == "__main__":
    unittest.main()
