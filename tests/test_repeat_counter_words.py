"""チャットの文の「数＋枚/回」を、描く回数として読むのは「〜枚描いて」「〜回繰り返して」の形だけにする試験。

「6枚の翼を持つ天使」「3回転ジャンプ」の「枚」「回」は描く物を数える頼みの語で、描く回数ではない。
これを回数と読むと、頼んだ 1 枚の代わりに同じ絵を何枚も描き、頼みから数の語が消えて模型に渡っていた。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.agent import chat_plan as chatplan  # noqa: E402


class CounterInSubjectTest(unittest.TestCase):
    """物を数える「枚」「回」は頼みの語として残し、1 回だけ描く"""

    def test_counted_things_stay_in_request(self):
        for text, kept in (("6枚の翼を持つ天使を描いて", "6枚の翼"),
                           ("3回転ジャンプする選手を描いて", "3回転"),
                           ("4枚の花びらの花を描いて", "4枚の花びら"),
                           ("2回目のデートをする二人を描いて", "2回目")):
            p = chatplan.parse(text)
            self.assertEqual(p.repeat, 1, text)
            self.assertIn(kept, p.body, text)
            self.assertFalse(p.special, text)   # 段取りに回さず、普通の 1 回の頼みとして描く

    def test_counted_thing_and_repeat_together(self):
        # 物の数と描く回数が両方ある文は、描く回数だけを抜き、物の数は頼みに残す
        p = chatplan.parse("6枚の翼を持つ天使を3枚描いて")
        self.assertEqual((p.repeat, p.body), (3, "6枚の翼を持つ天使"))
        p = chatplan.parse("3枚の翼の天使を3枚描いて")
        self.assertEqual((p.repeat, p.body), (3, "3枚の翼の天使"))


class RepeatRequestTest(unittest.TestCase):
    """「〜枚描いて」「〜回繰り返して」の形は、今までどおり描く回数として読む"""

    def test_repeat_forms(self):
        for text, n, body in (("猫を3枚描いて", 3, "猫"),
                              ("猫耳の少女を5枚描いて良いのを残して", 5, "猫耳の少女"),
                              ("猫耳の少女を3回描いて", 3, "猫耳の少女"),
                              ("猫を 3 枚描いて", 3, "猫"),
                              ("3枚描いて", 3, ""),
                              ("100回描いて", 100, "")):
            p = chatplan.parse(text)
            self.assertEqual((p.repeat, p.body), (n, body), text)
        self.assertEqual(chatplan.parse("3回繰り返して").repeat, 3)
        self.assertEqual(chatplan.parse("4回描き直して").repeat, 4)


class WindowRouteTest(unittest.TestCase):
    """窓のチャットの道（chat_send が先に呼ぶ chat_plan）でも、物の数を描く回数にしない"""

    def setUp(self):
        from PySide6.QtWidgets import QApplication
        from tests.test_draw import FakePainter, FakeWords
        from atelier.app.main_window import Window
        from atelier.ai.engine import Studio
        self.app = QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()
        self.w = Window(Studio(FakeWords(), FakePainter(), Path(self.tmp.name)))

    def tearDown(self):
        from tests.test_draw import sweep_windows
        sweep_windows()
        self.tmp.cleanup()

    def test_wings_are_not_drawn_six_times(self):
        sent = []
        self.w.send = lambda *a, **k: sent.append(a)   # 描く入口は記録だけにする
        self.assertFalse(self.w.chat_plan("6枚の翼を持つ天使を描いて"))   # 段取りにせず、今までの 1 回の描く道に任せる
        self.assertEqual(getattr(self.w, "_plan_queue", []), [])   # 段取りを積むまでは持っていない
        self.assertEqual(sent, [])


if __name__ == "__main__":
    unittest.main()
