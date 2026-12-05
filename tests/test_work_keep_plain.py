"""開いただけの絵の見分け（work_keep.plain）が、元の絵から画素の変わった作業を「開いただけ」と取り違えないか。

AI の絵を置くとレイヤーは [透明の「レイヤー 1」, AI の絵] になり、選ばれるのは AI の絵のレイヤー。
そこへじかに描いた線は、レイヤーの枚数・名前・画素のあるレイヤーの数では見分けられない。
取り違えると、絵を替えるときに作業のファイルを消して書かず、覚えておく数（KEEP_UNDO）を超えるか
開き直したときに線が消える。比べる相手は開いたときに置いた絵で、絵のファイルは読み直さない
（アプリの外で消した・書き換えた絵や、ごみ箱へ移している途中の絵で、見分けを誤らないため）。
窓の試験は、利用者と同じ経路（履歴から絵を出す → 描く → 別の絵へ移る → 戻る）で流す"""
import hashlib
import os
import sys
import threading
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
        from PySide6.QtGui import QImage
        self.c = Canvas()
        self.c.replace_with_image(str(self.a), "AI の絵")
        self.opened = QImage(self.c.layers[1].image)   # 開いたときに置いた絵（窓は work_opened で覚える）

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def test_opened_only_is_plain(self):
        from atelier.files import work_keep
        self.assertEqual([l.name for l in self.c.layers], ["レイヤー 1", "AI の絵"])
        self.assertEqual(self.c.current, 1)
        self.assertTrue(work_keep.plain(work_keep.capture(self.c), self.opened))

    def test_stroke_on_ai_layer_is_not_plain(self):
        from atelier.files import work_keep
        before = pixels(self.c.layers[1].image)
        self.c.draw_stroke(STROKE, color="#10e020", size=6)
        self.assertNotEqual(pixels(self.c.layers[1].image), before, "AI の絵のレイヤーに線が入っていない")
        self.assertEqual(pixels(self.opened), before, "覚えておいた開いたときの絵が、描いた線で変わった")
        self.assertFalse(work_keep.plain(work_keep.capture(self.c), self.opened),
                         "AI の絵のレイヤーにじかに描いた線を、開いただけと見なした")

    def test_fill_on_ai_layer_is_not_plain(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor
        from atelier.files import work_keep
        self.c.color = QColor("#10e020")
        before = pixels(self.c.layers[1].image)
        self.c.fill(QPointF(2, 2))   # 絵の外側（地の色）を塗る
        self.assertNotEqual(pixels(self.c.layers[1].image), before, "AI の絵のレイヤーが塗られていない")
        self.assertFalse(work_keep.plain(work_keep.capture(self.c), self.opened))

    def test_unknown_opened_image_is_not_plain(self):
        """開いたときの絵が分からなければ（作業のファイルから戻した絵など）、変わっていないとは言えない。残す側に倒す"""
        from atelier.files import work_keep
        self.assertFalse(work_keep.plain(work_keep.capture(self.c), None))

    def test_file_is_not_read(self):
        """絵のファイルを消しても書き換えても、答えは開いたときの絵との比べだけで決まる"""
        from atelier.files import work_keep
        state = work_keep.capture(self.c)
        Image.new("RGB", (96, 128), (200, 30, 30)).save(self.a)
        self.assertTrue(work_keep.plain(state, self.opened))
        self.a.unlink()
        self.assertTrue(work_keep.plain(state, self.opened))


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
        self.assertTrue(w.restore_trash(key))
        w.wait_io()
        w._work_mem.clear()   # 覚えている作業ではなく、ごみ箱から絵と一緒に戻った作業のファイルで戻ることを見る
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


class WindowOutsideChangeTest(_WindowCase):
    """出している開いただけの絵を、アプリの外で消した・書き換えたとき。作業のファイルを作らず、次に開くと今のファイルが出る"""

    def test_deleted_outside_leaves_no_work_files(self):
        x = self.out / "x.png"
        figure().save(x)
        self.w.show_history_image(str(x))
        x.unlink()
        self.switch_to_b()
        self.assertEqual(self.work_files(x), [], "外で消した絵の場所に作業のファイルを作った")

    def test_rewritten_outside_shows_current_file(self):
        from PySide6.QtGui import QImage
        w, c = self.w, self.w.canvas
        x = self.out / "x.png"
        figure().save(x)
        w.show_history_image(str(x))
        Image.new("RGB", (96, 128), (200, 30, 30)).save(x)
        self.switch_to_b()
        self.assertEqual(self.work_files(x), [], "開いただけの絵の古い画素を、作業として書いた")
        w._work_mem.clear()
        w.show_history_image(str(x))
        now = QImage(str(x)).convertToFormat(QImage.Format_ARGB32_Premultiplied)
        self.assertEqual(pixels(c.layers[1].image), pixels(now), "開き直したら、今のファイルではなく古い絵が出た")


class WindowDeleteQueuedTest(_WindowCase):
    """別の絵へ移った直後（前の絵の作業の保存がまだ裏の糸に並んでいる間）に、前の絵を消す。
    並んだ保存を書き終えてから移さないと、絵の無い場所に作業のファイルが残る"""

    def _delete_while_queued(self, draw: bool) -> tuple[Path, str | None, str | None]:
        w, c = self.w, self.w.canvas
        x = self.out / f"q{int(draw)}.png"
        figure().save(x)
        self.switch_to_b()   # b を覚えている作業に入れる（戻るときにファイルを読まず、並んだ保存を待たない）
        w.show_history_image(str(x))
        drawn = None
        if draw:
            c.draw_stroke(STROKE, color="#10e020", size=6)
            drawn = pixels(c.layers[1].image)
        gate = threading.Event()
        w.run_io(lambda: gate.wait(20), lambda _v: None, "ふさぐ")   # 大きな絵を書いている間と同じく、裏の糸をふさぐ
        w.show_history_image(str(self.b))   # x の作業の保存が、ふさいだ物のうしろに並ぶ
        opener = threading.Timer(1.0, gate.set)
        opener.start()
        try:
            key = w.delete_images([str(x)], ask=False)
        finally:
            gate.set()
            opener.cancel()
        w.wait_io()
        self.qapp.processEvents()
        return x, key, drawn

    def test_opened_only(self):
        x, key, _ = self._delete_while_queued(False)
        self.assertTrue(key)
        self.assertEqual(self.work_files(x), [], "ごみ箱へ移した絵の場所に作業のファイルが残った")

    def test_drawn(self):
        w, c = self.w, self.w.canvas
        x, key, drawn = self._delete_while_queued(True)
        self.assertTrue(key)
        self.assertEqual(self.work_files(x), [], "ごみ箱へ移した絵の場所に作業のファイルが残った")
        self.assertTrue(w.restore_trash(key))
        w._work_mem.clear()
        w.show_history_image(str(x))
        self.assertEqual(pixels(c.layers[1].image), drawn, "ごみ箱から戻した絵に、描いた線が戻らない")


class WindowNewCanvasTest(_WindowCase):
    """新しいキャンバス（Ctrl+N と、チャットの「新しいキャンバス 幅 高さ」）にしても、前に出していた絵の作業のファイルに
    白いキャンバスを書かない。書くと、その絵を履歴から出し直したときに元の絵ではなく白いキャンバスが出る"""

    def _open_after(self, path: Path):
        """覚えている作業を忘れてから（覚えておく数を超えた・開き直したのと同じ）、path を履歴から出す"""
        self.w.wait_io()
        self.qapp.processEvents()
        self.w._work_mem.clear()
        self.w.show_history_image(str(path))
        return self.w.canvas.layers

    def test_opened_only_then_new_blank(self):
        from PySide6.QtGui import QImage
        w = self.w
        w.show_history_image(str(self.a))
        w.new_blank(64, 64)
        self.assertEqual([l.name for l in w.canvas.layers], ["背景", "レイヤー 1"])
        self.switch_to_b()
        self.assertEqual(self.work_files(self.a), [], "見ただけの絵の作業のファイルに、白いキャンバスを書いた")
        layers = self._open_after(self.a)
        now = QImage(str(self.a)).convertToFormat(QImage.Format_ARGB32_Premultiplied)
        self.assertEqual([l.name for l in layers], ["レイヤー 1", "AI の絵"], "出し直した絵が白いキャンバスになった")
        self.assertEqual(pixels(layers[1].image), pixels(now))

    def test_opened_only_then_chat_new_canvas(self):
        from atelier.agent import commands
        w = self.w
        w.show_history_image(str(self.a))
        cmd = next(c for c in commands.COMMANDS if c.name == "new_canvas")
        cmd.run(w, "64 64")
        self.assertEqual(w.canvas.size_px(), (64, 64))
        self.switch_to_b()
        self.assertEqual(self.work_files(self.a), [], "見ただけの絵の作業のファイルに、白いキャンバスを書いた")
        self.assertEqual([l.name for l in self._open_after(self.a)], ["レイヤー 1", "AI の絵"])

    def test_drawn_then_new_blank_keeps_stroke(self):
        """描いた線は、新しいキャンバスにする前に前の絵の作業として残す（白いキャンバスに描いた物はその絵に混ぜない）"""
        w, c = self.w, self.w.canvas
        w.show_history_image(str(self.a))
        c.draw_stroke(STROKE, color="#10e020", size=6)
        drawn = pixels(c.layers[1].image)
        w.new_blank(64, 64)
        c.draw_stroke([(5, 5), (40, 50)], color="#e01010", size=6)
        self.switch_to_b()
        layers = self._open_after(self.a)
        self.assertEqual([l.name for l in layers], ["レイヤー 1", "AI の絵"])
        self.assertEqual(pixels(layers[1].image), drawn, "新しいキャンバスにする前に描いた線が消えた")


class WindowTrashedShownStrokeTest(_WindowCase):
    """出している絵をごみ箱へ移したあとも、キャンバスにはその絵が残って描ける。そのあとに描いた線を黙って捨てない。
    絵の無い場所には作業のファイルを置かず（ごみ箱を空にしても消えないため）、残していないことを知らせ、
    ごみ箱から戻したときに戻した絵の隣へ書く"""

    NOTICE = "ごみ箱へ移した絵に描いた線は、まだ残していません"

    def setUp(self):
        super().setUp()
        self.seen = []
        self.w.notify = lambda title, *a, **k: self.seen.append(title)

    def test_stroke_after_trash_comes_back_with_restore(self):
        w, c = self.w, self.w.canvas
        w.show_history_image(str(self.a))
        key = w.delete_images([str(self.a)], ask=False)
        self.assertTrue(key)
        c.draw_stroke(STROKE, color="#10e020", size=6)
        drawn = pixels(c.layers[1].image)
        self.switch_to_b()
        self.assertIn(self.NOTICE, self.seen, "ごみ箱へ移した絵に描いた線を、知らせずに残さなかった")
        self.assertEqual(self.work_files(self.a), [], "ごみ箱へ移した絵の場所に作業のファイルが残った")
        self.assertTrue(w.restore_trash(key))
        w.wait_io()
        self.qapp.processEvents()
        self.assertTrue(self.kept(self.a), "ごみ箱から戻した絵に、移したあとに描いた線の作業のファイルが無い")
        w._work_mem.clear()   # 開き直したのと同じく、ファイルからだけ戻す
        w.show_history_image(str(self.a))
        self.assertEqual(pixels(c.layers[1].image), drawn, "ごみ箱から戻した絵に、移したあとに描いた線が無い")

    def test_stroke_after_trash_comes_back_in_same_window(self):
        """戻すまでは覚えている作業にある。戻してすぐ出せば、ファイルを読まずに線が出る"""
        w, c = self.w, self.w.canvas
        w.show_history_image(str(self.a))
        key = w.delete_images([str(self.a)], ask=False)
        c.draw_stroke(STROKE, color="#10e020", size=6)
        drawn = pixels(c.layers[1].image)
        self.switch_to_b()
        self.assertIn(str(self.a), w._work_mem, "ごみ箱へ移したあとに描いた線を、覚えている作業からも捨てた")
        self.assertTrue(w.restore_trash(key))
        w.show_history_image(str(self.a))
        self.assertEqual(pixels(c.layers[1].image), drawn)

    def test_no_notice_without_new_stroke(self):
        """移したあとに何も描いていなければ知らせない（描いた作業は絵と一緒にごみ箱にある）"""
        w, c = self.w, self.w.canvas
        w.show_history_image(str(self.a))
        c.draw_stroke(STROKE, color="#10e020", size=6)
        self.assertTrue(w.delete_images([str(self.a)], ask=False))
        self.switch_to_b()
        self.assertNotIn(self.NOTICE, self.seen)
        self.assertEqual(self.work_files(self.a), [])


class WindowDeleteFailedTest(_WindowCase):
    """出している絵をごみ箱へ移すのが落ちたときは、キャンバスに何もしない（隠した赤ペンの直しも消さない）"""

    def test_hidden_redpen_layer_stays(self):
        from atelier.paint.canvas import Layer, blank
        w, c = self.w, self.w.canvas
        w.show_history_image(str(self.a))
        wd, ht = c.size_px()
        c.layers.append(Layer("赤ペンの直し", blank(wd, ht), False, 1.0, False, True))
        c.rebuild()
        before = [l.name for l in c.layers]
        seen = []
        w.notify = lambda title, *a, **k: seen.append(title)
        with mock.patch.object(w.trash, "put", side_effect=OSError("使用中")):
            self.assertIsNone(w.delete_images([str(self.a)], ask=False))
        self.assertIn("消せませんでした", seen)
        self.assertTrue(self.a.exists())
        self.assertEqual([l.name for l in c.layers], before, "消せなかったのに、隠した赤ペンの直しのレイヤーが消えた")


if __name__ == "__main__":
    unittest.main()
