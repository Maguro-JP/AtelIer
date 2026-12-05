"""絵ごとの作業（.layers.ora と .work.json）を読めないときは、その絵を出すのを止めて知らせ、作業のファイルを消さず上書きもしない。

Qt は大きすぎる絵（既定で 256MB を超える絵）や壊れた PNG を null で返す。前は null のレイヤーを黙って透明なレイヤーにして絵を出し、
次に別の絵へ移るときの保存が、開いただけに見える作業なら作業のファイルを消し、そうでなければ透明なレイヤーで上書きしていた。
作業ファイル（.atelier）の同じ道（tests/test_project_unreadable_layer.py）と同じく、読めなければ開くのを止める。
大きすぎる絵は、読める大きさの上限（QImageReader.setAllocationLimit）を 1MB に下げ、1024×1024 のレイヤーで同じ道を通す。
"""
import os
import re
import sys
import time
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from atelier.files import work_keep  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402


def _filled(img) -> bool:
    from PySide6.QtGui import QImage
    a = img.convertToFormat(QImage.Format_Alpha8)   # 名前で持つ（一時の絵の constBits は、読む前に絵が消えて別の中身を指す）
    return bool(bytes(a.constBits()).strip(b"\0"))


def _break_layer(ora: Path, name: str):
    """ORA の中の、name のレイヤーの PNG だけを読めない中身にする（ほかは 1 バイトも変えない）"""
    with zipfile.ZipFile(ora) as z:
        stack = z.read("stack.xml").decode("utf-8")
    src = re.search(r'<layer name="%s" src="([^"]+)"' % re.escape(name), stack).group(1)
    part = ora.with_name(ora.name + ".tmp")
    with zipfile.ZipFile(ora) as zin, zipfile.ZipFile(part, "w") as zout:
        for info in zin.infolist():
            zout.writestr(info, b"not a png" if info.filename == src else zin.read(info.filename))
    part.replace(ora)


class Base(unittest.TestCase):
    def setUp(self):
        from PySide6.QtGui import QImageReader
        self.qapp = app()
        self._limit = QImageReader.allocationLimit()
        self.addCleanup(QImageReader.setAllocationLimit, self._limit)   # ほかの試験の読み込みに上限を残さない
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        home = mock.patch("atelier.files.paths.HOME", self.d / "home")
        home.start()
        self.addCleanup(home.stop)
        self.out = self.d / "out"
        self.out.mkdir()


class ReadTest(Base):
    def _work(self, size) -> Path:
        """絵 1 枚と線のレイヤーの作業を write で書き、絵の置き場（key）を返す"""
        from atelier.paint.canvas import Canvas
        key = self.out / "a.png"
        figure(size).save(key)
        c = Canvas()
        c.show_image(str(key))
        c.add_layer()
        c.draw_stroke([(5, 5), (size[0] - 5, size[1] - 5)], color="#2040e0", size=5)
        work_keep.write(work_keep.capture(c), str(key))
        return key

    def test_no_work_is_none(self):
        key = self.out / "none.png"
        figure().save(key)
        self.assertIsNone(work_keep.read(str(key)))

    def test_broken_layer_png_is_refused(self):
        key = self._work((96, 128))
        self.assertEqual(len(work_keep.read(str(key))["layers"]), 3)   # 壊す前は読める
        _break_layer(work_keep.places(str(key))[0][0], "レイヤー 2")
        with self.assertRaises(ValueError) as cm:
            work_keep.read(str(key))
        self.assertIn("レイヤー 2", str(cm.exception))   # どのレイヤーかを利用者に出せる
        self.assertNotIn("data/", str(cm.exception))      # zip の中の道は出さない

    def test_layer_over_allocation_limit_is_refused(self):
        from PySide6.QtGui import QImageReader
        key = self._work((1024, 1024))   # 1 枚 4MB。上限を下げる前に書く
        self.assertEqual(len(work_keep.read(str(key))["layers"]), 3)
        QImageReader.setAllocationLimit(1)
        with self.assertRaises(ValueError):
            work_keep.read(str(key))

    def test_broken_info_is_refused(self):
        """ORA の隣の .work.json が壊れていても、無いと同じ None にしない（None だと次の保存が作業のファイルを消す）"""
        key = self._work((96, 128))
        work_keep.places(str(key))[0][1].write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError):
            work_keep.read(str(key))


class WindowTest(Base):
    def setUp(self):
        super().setUp()
        self.a, self.b = self.out / "a.png", self.out / "b.png"
        Image.new("RGB", (64, 48), (30, 60, 200)).save(self.b)
        self.w = None
        self.addCleanup(lambda: self.w is not None and self.close(self.w))

    def window(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        self.w = Window(Studio(FakeWords(), FakePainter(), self.out))
        return self.w

    def close(self, w):
        w.dirty = False
        w.closing_checked = True
        w.close()
        self.w = None

    def settle(self, w):
        w.wait_io()
        end = time.time() + 60
        while getattr(w, "bg_pending", 0) and time.time() < end:
            self.qapp.processEvents()
            time.sleep(0.005)
        self.qapp.processEvents()

    def keep_work(self, size, extra_layer: bool) -> Path:
        """A を履歴から出して線を引き、B へ移って A の作業を書かせ、窓を閉じる。A の作業の ORA を返す"""
        figure(size).save(self.a)
        w = self.window()
        w.show_history_image(str(self.a))
        c = w.canvas
        if extra_layer:
            c.add_layer()
        else:
            c.current = [l.name for l in c.layers].index("レイヤー 1")
        c.draw_stroke([(10, 10), (size[0] - 10, size[1] - 10)], color="#2040e0", size=9)
        w.show_history_image(str(self.b))
        self.settle(w)
        self.close(w)
        ora = work_keep.places(str(self.a))[0][0]
        self.assertTrue(ora.is_file(), "A の作業が書かれていない")
        return ora

    def assert_refused_and_kept(self, ora: Path):
        """新しい窓で A を履歴から出すと止めて知らせ、B のまま。直すで開いても同じ。絵を替えて閉じても A の作業は 1 バイトも変わらない"""
        before = ora.read_bytes()
        info = work_keep.places(str(self.a))[0][1]
        info_before = info.read_bytes()
        w = self.window()
        w.show_history_image(str(self.b))
        pic = w.canvas.flatten()
        with mock.patch.object(w, "notify") as notify:
            w.show_history_image(str(self.a))
        self.assertTrue(any(c.args and c.args[0] == "絵を出せません" for c in notify.call_args_list), notify.call_args_list)
        self.assertEqual(w.work_key, str(self.b))         # 読めなかった絵を作業の置き場にしない
        self.assertEqual(w.canvas.size_px(), (64, 48))
        self.assertEqual(w.canvas.flatten(), pic)
        with mock.patch.object(w, "notify") as notify:
            w.edit_image(str(self.a))
        self.assertTrue(any(c.args and c.args[0] == "開けませんでした" for c in notify.call_args_list), notify.call_args_list)
        self.assertEqual(w.work_key, str(self.b))
        self.assertNotEqual(getattr(w, "source_path", None), str(self.a))   # 「結合して元の画像に上書き」の先にしない
        self.assertEqual(w.canvas.flatten(), pic)
        w.show_history_image(str(self.b))
        self.settle(w)
        self.close(w)
        self.assertTrue(ora.is_file(), "読めなかった作業の ORA が消された")
        self.assertEqual(ora.read_bytes(), before, "読めなかった作業の ORA が上書きされた")
        self.assertEqual(info.read_bytes(), info_before)

    def test_unreadable_layer_of_opened_picture_is_not_removed(self):
        """絵と線のレイヤーだけの作業で線のレイヤーを読めないと、前は開いただけの絵に見えて作業のファイルを消していた"""
        ora = self.keep_work((96, 128), extra_layer=False)
        _break_layer(ora, "レイヤー 1")
        self.assert_refused_and_kept(ora)

    def test_layer_over_allocation_limit_is_not_overwritten(self):
        """大きすぎて読めないレイヤーは、前は透明なレイヤーにして作業のファイルを上書きし、上限を戻しても線が戻らなかった"""
        from PySide6.QtGui import QImageReader
        ora = self.keep_work((1024, 1024), extra_layer=True)
        QImageReader.setAllocationLimit(1)
        self.assert_refused_and_kept(ora)
        QImageReader.setAllocationLimit(self._limit)
        layers = work_keep.read(str(self.a))["layers"]
        self.assertEqual([l.name for l in layers][-1], "レイヤー 2")
        self.assertTrue(_filled(layers[-1].image), "描いた線が残っていない")


if __name__ == "__main__":
    unittest.main()
