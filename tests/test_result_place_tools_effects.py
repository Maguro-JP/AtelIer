"""「整える・揃える・消す」の道具とエフェクトも、設定「AI の結果の置き場」に従う。
「上のレイヤー」なら変わった画素だけのレイヤーを一番上に置いて選び、「別ファイル」なら今のキャンバスには触らずに、
掛けた絵全体を新しい作業ファイル（別のウィンドウ）で開く。囲みから掛けたときも、囲みの外は元の絵のまま"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageChops  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402
from tests.test_editing import app, box_mask, figure  # noqa: E402


class ResultPlaceToolsEffectsTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.old_place = self.w.settings.store.value("result_place")
        self.w.settings.set("result_place", "上のレイヤー")
        self.w.settings.set("output_dir", str(self.d / "out"))
        src = self.d / "a.png"
        figure().save(src)
        self.w.edit_image(str(src))

    def tearDown(self):
        if self.old_place is None:
            self.w.settings.store.remove("result_place")
        else:
            self.w.settings.set("result_place", self.old_place)
        self.w.dirty = False
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def base(self):
        from atelier.app.main_window import qimage_to_pil
        return qimage_to_pil(self.w.canvas.flatten()).convert("RGB")

    def mark(self, box=(30, 40, 66, 90)):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainterPath
        p = QPainterPath()
        p.addRect(QRectF(box[0], box[1], box[2] - box[0], box[3] - box[1]))
        self.w.canvas.redpen.add_shape(p)

    def separate(self, run):
        """「別ファイル」にして run を呼び、キャンバスに触らなかったことを見て、開いた絵（RGB）を返す"""
        c = self.w.canvas
        self.w.settings.set("result_place", "別ファイル")
        names = [l.name for l in c.layers]
        with mock.patch("PySide6.QtCore.QProcess.startDetached", return_value=True) as start:
            run()
        self.assertEqual([l.name for l in c.layers], names)   # 今のキャンバスには触らない
        self.assertTrue(start.called, "別ファイルで開いていません")
        args = start.call_args[0][1]
        self.assertEqual(args[-2], "--open")
        opened = Image.open(args[-1])
        self.assertEqual(opened.convert("RGBA").getchannel("A").getextrema(), (255, 255))   # 透明だらけの絵を開かない
        return opened.convert("RGB")

    def separate_failed(self, run):
        """「別ファイル」で開けなかったとき、キャンバスに触らず、開けなかったことだけを知らせ、開いたとは知らせないことを見る。
        PySide6 の静的な startDetached は (成否, pid) の組を返す（開けないと (False, -1)）。run の返りを返す"""
        c = self.w.canvas
        self.w.settings.set("result_place", "別ファイル")
        names = [l.name for l in c.layers]
        with mock.patch("PySide6.QtCore.QProcess.startDetached", return_value=(False, -1)), \
                mock.patch.object(self.w, "notify") as said:
            got = run()
        self.assertEqual([l.name for l in c.layers], names)                    # 今のキャンバスには触らない
        kinds = [(a.args[0], a.args[1] if len(a.args) > 1 else a.kwargs.get("kind", "info")) for a in said.call_args_list]
        self.assertIn(("別ファイルで開けませんでした", "error"), kinds)
        self.assertEqual([k for k in kinds if k[1] == "ok"], [])                 # 開けなかったのに開いたと知らせない
        return got

    def test_fix_tool_separate_file_failed_does_not_say_opened(self):
        from atelier.ai import fix_menu
        self.mark()
        self.assertFalse(self.separate_failed(lambda: fix_menu.apply_tool(self.w, "erase")))

    def test_effect_separate_file_failed_does_not_say_opened(self):
        base = figure()
        out = base.copy()
        out.paste((0, 200, 0), (10, 10, 40, 40))
        self.separate_failed(lambda: self.w._place_finished("detail", base, out))

    def test_fix_tool_opens_whole_result_in_separate_file(self):
        from atelier.ai import fix_menu
        self.mark()
        before = self.base()
        opened = self.separate(lambda: self.assertTrue(fix_menu.apply_tool(self.w, "erase")))
        inside = box_mask(before.size, (30, 40, 66, 90))
        diff = ImageChops.difference(before, opened).convert("L").point(lambda v: 255 if v else 0)
        self.assertIsNotNone(diff.getbbox())                                     # 囲んだ物は消えた
        self.assertIsNone(ImageChops.subtract(diff, inside).getbbox())           # 囲みの外は元の絵のまま

    def test_fix_tool_top_layer_by_default(self):
        from atelier.ai import fix_menu
        self.mark()
        n = len(self.w.canvas.layers)
        picked = self.w.canvas.current
        self.assertTrue(fix_menu.apply_tool(self.w, "erase"))
        c = self.w.canvas
        self.assertEqual(len(c.layers), n + 1)
        self.assertEqual(c.current, picked)   # 結果は一番上に置き、利用者の選んだレイヤーは動かさない
        self.assertEqual(c.layers[-1].name, "囲んだ物を消す")

    def test_effect_opens_whole_result_in_separate_file(self):
        base = figure()
        out = base.copy()
        out.paste((0, 200, 0), (10, 10, 40, 40))
        opened = self.separate(lambda: self.w._place_finished("detail", base, out))
        self.assertEqual(opened.tobytes(), out.tobytes())                        # エフェクトを掛けた絵全体

    def test_effect_from_mark_keeps_outside_in_separate_file(self):
        base = figure()
        out = Image.new("RGB", base.size, (0, 200, 0))                           # 絵全体が変わる結果
        clip = box_mask(base.size, (30, 40, 66, 90))
        opened = self.separate(lambda: self.w._place_finished("detail", base, out, clip=clip))
        self.assertEqual(opened.getpixel((48, 64)), (0, 200, 0))                 # 囲みの中は掛かる
        outside = ImageChops.multiply(ImageChops.difference(base, opened).convert("L"), ImageChops.invert(clip))
        self.assertIsNone(outside.getbbox())                                     # 囲みの外は 1 画素も変えない

    def test_effect_top_layer_by_default(self):
        from atelier.app.main_window import qimage_to_pil_rgba
        base = figure()
        out = base.copy()
        out.paste((0, 200, 0), (10, 10, 40, 40))
        picked = self.w.canvas.current
        self.w._place_finished("detail", base, out)
        c = self.w.canvas
        self.assertEqual(c.current, picked)   # 結果は一番上に置き、利用者の選んだレイヤーは動かさない
        self.assertEqual(c.layers[-1].name, "エフェクト: ディテール追加")
        alpha = qimage_to_pil_rgba(c.layers[-1].image).getchannel("A")
        self.assertEqual(alpha.getbbox(), (10, 10, 40, 40))                     # 変わった画素だけのレイヤー


if __name__ == "__main__":
    unittest.main()
