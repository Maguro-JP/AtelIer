"""開いただけの絵の見分け（work_keep.plain）が、元の絵から画素の変わった作業を「開いただけ」と取り違えないか。

AI の絵を置くとレイヤーは [透明の「レイヤー 1」, AI の絵] になり、選ばれるのは AI の絵のレイヤー。
そこへじかに描いた線は、レイヤーの枚数・名前・画素のあるレイヤーの数では見分けられない。
取り違えると、絵を替えるときに作業のファイルを消して書かず、覚えておく数（KEEP_UNDO）を超えるか
開き直したときに線が消える。窓の試験は、利用者と同じ経路（履歴から絵を出す → 描く → 別の絵へ移る → 戻る）で流す"""
import hashlib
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

from PIL import Image  # noqa: E402

from tests.test_editing import app, figure  # noqa: E402

STROKE = [(10, 30), (50, 40), (85, 90)]


def pixels(img) -> str:
    from PySide6.QtGui import QImage
    img = img.convertToFormat(QImage.Format_ARGB32)
    return hashlib.sha1(bytes(img.constBits())).hexdigest()


class PlainTest(unittest.TestCase):
    """キャンバスだけで、plain の答えを確かめる"""

    def setUp(self):
        app()
        from atelier.paint.canvas import Canvas
        self.tmp = TemporaryDirectory()
        self.a = Path(self.tmp.name) / "a.png"
        figure().save(self.a)
        self.c = Canvas()
        self.c.replace_with_image(str(self.a), "AI の絵")

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def test_opened_only_is_plain(self):
        from atelier.files import work_keep
        self.assertEqual([l.name for l in self.c.layers], ["レイヤー 1", "AI の絵"])
        self.assertEqual(self.c.current, 1)
        self.assertTrue(work_keep.plain(work_keep.capture(self.c), str(self.a)))

    def test_stroke_on_ai_layer_is_not_plain(self):
        from atelier.files import work_keep
        before = pixels(self.c.layers[1].image)
        self.c.draw_stroke(STROKE, color="#10e020", size=6)
        self.assertNotEqual(pixels(self.c.layers[1].image), before, "AI の絵のレイヤーに線が入っていない")
        self.assertFalse(work_keep.plain(work_keep.capture(self.c), str(self.a)),
                         "AI の絵のレイヤーにじかに描いた線を、開いただけと見なした")

    def test_fill_on_ai_layer_is_not_plain(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor
        from atelier.files import work_keep
        self.c.color = QColor("#10e020")
        before = pixels(self.c.layers[1].image)
        self.c.fill(QPointF(2, 2))   # 絵の外側（地の色）を塗る
        self.assertNotEqual(pixels(self.c.layers[1].image), before, "AI の絵のレイヤーが塗られていない")
        self.assertFalse(work_keep.plain(work_keep.capture(self.c), str(self.a)))

    def test_unreadable_original_is_not_plain(self):
        """元の絵を読めなければ、変わっていないとは言えない。作業を残す側に倒す（消さない）"""
        from atelier.files import work_keep
        state = work_keep.capture(self.c)
        self.a.unlink()
        self.assertFalse(work_keep.plain(state, str(self.a)))


class _WindowCase(unittest.TestCase):
    """本物の窓と、出力の置き場の絵 a（人物）と b（青一色）"""

    def setUp(self):
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.out = self.d / "out"
        self.out.mkdir()
        self.home = mock.patch("atelier.files.paths.HOME", self.d / "home")
        self.home.start()
        self.a, self.b = self.out / "a.png", self.out / "b.png"
        figure().save(self.a)
        Image.new("RGB", (96, 128), (30, 60, 200)).save(self.b)
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.files.library import Library
        from tests.test_draw import FakePainter, FakeWords
        self.w = Window(Studio(FakeWords(), FakePainter(), self.out))
        self.w.library = Library(self.d / "lib")

    def tearDown(self):
        self.w.dirty = False
        self.w.close()
        self.home.stop()
        self.tmp.cleanup()

    def kept(self, path: Path) -> bool:
        from atelier.files import work_keep
        return any(ora.is_file() and info.is_file() for ora, info in work_keep.places(str(path)))

    def work_files(self, path: Path) -> list[str]:
        """path の絵の作業のファイルのうち、どこかに残っている物（片方だけでも数える）"""
        from atelier.files import work_keep
        return [str(f) for pair in work_keep.places(str(path)) for f in pair if f.exists()]

    def switch_to_b(self):
        self.w.show_history_image(str(self.b))
        self.w.wait_io()
        self.qapp.processEvents()


class WindowKeepsStrokeTest(_WindowCase):
    """履歴から出した AI の絵にじかに描き、別の絵へ移って戻っても線が残るか"""

    def test_stroke_on_ai_layer_survives_switch(self):
        w, c = self.w, self.w.canvas
        w.show_history_image(str(self.a))
        self.assertEqual([l.name for l in c.layers], ["レイヤー 1", "AI の絵"])
        self.assertEqual(c.current, 1)
        c.draw_stroke(STROKE, color="#10e020", size=6)
        drawn = pixels(c.layers[1].image)
        w.show_history_image(str(self.b))
        w.wait_io()
        self.qapp.processEvents()
        self.assertTrue(self.kept(self.a), "AI の絵に描いた線の作業のファイルが無い")
        # 覚えておく数を超えた・開き直したのと同じく、ファイルからだけ戻す
        w._work_mem.clear()
        w.show_history_image(str(self.a))
        self.assertEqual([l.name for l in c.layers], ["レイヤー 1", "AI の絵"])
        self.assertEqual(pixels(c.layers[1].image), drawn, "戻ったら描いた線が消えていた")
        # 何も描かずに見ただけの絵には、作業のファイルを置かない（前のとおり）
        w.wait_io()
        self.qapp.processEvents()
        self.assertFalse(self.kept(self.b), "見ただけの絵に作業のファイルを置いた")


class WindowDeletedImageTest(_WindowCase):
    """出している絵をごみ箱へ移してから別の絵へ移っても、絵の無い場所に作業のファイルを残さない。
    残すと、ごみ箱を空にしても消えないファイルになる。描いた作業は絵と一緒にごみ箱へ移り、戻すと作業も戻る"""

    def test_opened_only_leaves_no_work_files(self):
        h = self.out / "h.png"
        figure().save(h)
        self.w.show_history_image(str(h))
        self.assertTrue(self.w.delete_images([str(h)], ask=False))
        self.switch_to_b()
        self.assertFalse(h.exists())
        self.assertEqual(self.work_files(h), [], "ごみ箱へ移した絵の場所に作業のファイルが残った")

    def test_drawn_work_goes_to_trash_and_comes_back(self):
        w, c = self.w, self.w.canvas
        w.show_history_image(str(self.a))
        c.draw_stroke(STROKE, color="#10e020", size=6)
        drawn = pixels(c.layers[1].image)
        key = w.delete_images([str(self.a)], ask=False)
        self.assertTrue(key)
        self.switch_to_b()
        self.assertEqual(self.work_files(self.a), [], "ごみ箱へ移した絵の場所に作業のファイルが残った")
        self.assertNotIn(str(self.a), w._work_mem)
        self.assertTrue(w.restore_trash(key))
        w.show_history_image(str(self.a))
        self.assertEqual([l.name for l in c.layers], ["レイヤー 1", "AI の絵"])
        self.assertEqual(pixels(c.layers[1].image), drawn, "ごみ箱から戻した絵に、消す前に描いた線が無い")

    def test_restored_while_shown_keeps_new_strokes(self):
        """消してすぐ戻し、出したままの絵に描き足した線も、いつものとおり残る"""
        w, c = self.w, self.w.canvas
        w.show_history_image(str(self.a))
        key = w.delete_images([str(self.a)], ask=False)
        self.assertTrue(w.restore_trash(key))
        c.draw_stroke(STROKE, color="#10e020", size=6)
        drawn = pixels(c.layers[1].image)
        self.switch_to_b()
        self.assertTrue(self.kept(self.a), "戻した絵に描いた線の作業のファイルが無い")
        w._work_mem.clear()
        w.show_history_image(str(self.a))
        self.assertEqual(pixels(c.layers[1].image), drawn, "戻した絵に描いた線が消えた")


class WindowSaveNoticeTest(_WindowCase):
    """作業のファイルを書けなかったときと、開いただけの絵で前の作業のファイルを消せなかったときで、知らせる文を分ける。
    消せなかったときは前の作業が残り、次に開くとそれが戻るので、「残せませんでした」は起きたことと合わない"""

    def test_notice_tells_what_failed(self):
        from atelier.files import work_keep
        w, c = self.w, self.w.canvas
        seen = []
        w.notify = lambda title, *a, **k: seen.append(title)
        w.show_history_image(str(self.a))
        with mock.patch.object(work_keep, "remove", side_effect=PermissionError("使用中")):
            self.switch_to_b()
        self.assertIn("前の作業のファイルを消せませんでした", seen)
        self.assertNotIn("作業を残せませんでした", seen)
        seen.clear()
        c.draw_stroke(STROKE, color="#10e020", size=6)
        with mock.patch.object(work_keep, "write", side_effect=PermissionError("書けない")):
            w.show_history_image(str(self.a))
            w.wait_io()
            self.qapp.processEvents()
        self.assertIn("作業を残せませんでした", seen)
        self.assertNotIn("前の作業のファイルを消せませんでした", seen)


if __name__ == "__main__":
    unittest.main()
