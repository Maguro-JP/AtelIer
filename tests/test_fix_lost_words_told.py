"""赤ペンの直しで、指示のうち絵の模型に伝わらなかった語（訳せなかった語）を、直しが済んだあとも利用者に見える所に残すか。
進みの欄の 1 行だけで知らせていたときは、すぐ次の「渡した言葉」と「直しを重ねました」に上書きされ、
利用者は言い換える語を知らないままだった。描く回の「模型に伝わらなかった言葉」と同じ知らせを、直しの回にも出す。
直しは本物と同じ経路（赤ペンで囲む → Window.send の直す形 → 裏の糸の Job → Studio.fix）で、小さな偽の模型で流す"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402
from PySide6.QtCore import QPointF  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, assume_parts  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402

TOLD = "模型に伝わらなかった言葉"


class LostWords(FakeWords):
    """直しの表で「ぴえん」だけが訳せない言葉の係（言葉の模型が無いときの辞書の訳と同じ返し方）"""
    def fix_prompt(self, note):
        return (["smile"], ["ぴえん"]) if "ぴえん" in note else (["smile"], [])


def mask(size=(64, 96)):
    m = Image.new("L", size, 0)
    m.paste(255, (16, 16, 48, 48))
    return m


class StudioKeepsLostWordsTest(unittest.TestCase):
    """Studio.fix が、窓に渡す訳せなかった語を直しの回ごとに入れ替えるか（前の直しの語を次の直しで出さない）"""
    def test_lost_words_are_kept_for_the_window_and_replaced_next_time(self):
        with TemporaryDirectory() as d:
            painter = FakePainter()
            studio = Studio(LostWords(), painter, Path(d))
            image = Image.new("RGB", (64, 96), (200, 180, 160))
            studio.fix(image, [(mask(), "ぴえんな顔に")], 1, source="1girl")
            self.assertEqual(studio.last_fix_lost, ["ぴえん"])
            self.assertTrue(any(c[0] == "redraw" for c in painter.calls), "訳せない語があっても描く")
            studio.fix(image, [(mask(), "笑顔に")], 2, source="1girl")
            self.assertEqual(studio.last_fix_lost, [], "前の直しの語が残っている")


class WindowTellsLostWordsTest(unittest.TestCase):
    def setUp(self):
        self.qapp = app()
        assume_parts(self)   # 偽の描き手で直しを走らせる。torch の無い機械でも直しの道を通す
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.out = self.d / "out"
        self.out.mkdir()
        self.home = mock.patch("atelier.files.paths.HOME", self.d / "home")
        self.home.start()
        self.pic = self.out / "a.png"
        figure().save(self.pic)
        from atelier.app.main_window import Window
        from atelier.files.library import Library
        self.w = Window(Studio(LostWords(), FakePainter(), self.out))
        self.old_place = self.w.settings.store.value("result_place")
        self.w.settings.set("result_place", "上のレイヤー")
        self.w.library = Library(self.d / "lib")

    def tearDown(self):
        w = self.w
        if self.old_place is None:
            w.settings.store.remove("result_place")
        else:
            w.settings.set("result_place", self.old_place)
        w.dirty = False
        w.close()
        self.home.stop()
        self.tmp.cleanup()

    def wait(self, sec=120):
        end = time.time() + sec
        while (self.w.thread is not None or getattr(self.w, "bg_pending", 0)) and time.time() < end:
            self.qapp.processEvents()
            time.sleep(0.01)
        self.qapp.processEvents()

    def redpen_fix(self, note):
        """赤ペンで囲んで指示を書き、「描く」で直す（アプリの経路そのまま）。会話に出した知らせを返す"""
        w = self.w
        said = []
        real = w.say
        w.say = lambda msg, *a, **k: (said.append(msg), real(msg, *a, **k))[1]
        c = w.canvas
        c.set_tool("redpen")
        pen = c.redpen
        pen.begin(QPointF(20, 20))
        for x, y in ((50, 20), (50, 50), (20, 50), (20, 21)):
            pen.add(QPointF(x, y))
        pen.end()
        pen.set_text(len(pen.marks), note)
        w.mode.setCurrentIndex(2)
        w.entry.setText("")
        with mock.patch.object(w, "_keep_original", lambda text: text):
            w.send()
        self.wait()
        self.assertIsNone(w.thread, "直しが終わらない")
        return said

    def test_lost_word_is_told_after_the_fix(self):
        w = self.w
        w.show_history_image(str(self.pic))
        self.wait()
        said = self.redpen_fix("ぴえんな顔に")
        told = [s for s in said if s.startswith(TOLD)]
        self.assertEqual(len(told), 1, f"直しの回に訳せなかった語を知らせていない: {said}")
        self.assertIn("ぴえん", told[0])
        # 直しが済んだあとも、進み具合の欄の知らせの記録に残っている（次の知らせで消えない）
        self.assertTrue(any(TOLD in n and "ぴえん" in n for n in w.progress_notes), w.progress_notes)
        self.assertTrue(any(layer.redpen for layer in w.canvas.layers), "訳せない語があっても直しは置く")

    def test_nothing_is_told_when_every_word_is_passed(self):
        self.w.show_history_image(str(self.pic))
        self.wait()
        said = self.redpen_fix("笑顔に")
        self.assertFalse([s for s in said if s.startswith(TOLD)], said)


if __name__ == "__main__":
    unittest.main()
