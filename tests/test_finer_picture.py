"""描き終えた Pro の絵の画素を 2 倍に増やす（B-898）"""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import finer_picture
from atelier.ai.engine import hires_inpaint


def scene(k):
    """k 倍の大きさで描いた、細い縞のある絵"""
    im = Image.new("RGB", (120 * k // 2, 160 * k // 2), (230, 220, 210))
    d = ImageDraw.Draw(im)
    d.rectangle((10 * k, 10 * k, 50 * k, 70 * k), fill=(40, 60, 120))
    for x in range(12 * k, 48 * k, 3):
        d.line((x, 15 * k, x, 65 * k), fill=(200, 210, 240))
    return im


def soft(img, scale, on_step=None):
    return img.resize((img.width * scale, img.height * scale), Image.BICUBIC)


def detail(img):
    a = np.asarray(img.convert("L"), np.float32)
    return float(np.abs(np.diff(a, axis=1)).mean())


class FinerPictureTest(unittest.TestCase):
    def test_the_enlarged_drawing_is_handed_over_before_it_is_shrunk(self):
        small = scene(2)
        out = hires_inpaint(small, Image.new("L", small.size, 255), lambda base, _m: base, 1.5)
        self.assertEqual((small.size, (round(small.width * 1.5), round(small.height * 1.5))), (out.size, out.large.size))
        self.assertIsNone(hires_inpaint(small, Image.new("L", small.size, 255), lambda base, _m: base, 1.0).large)

    def test_the_drawing_before_shrinking_is_used_except_where_it_was_mended_or_failed(self):
        """筆が手本のとおりに描いた所は縮める前の絵になり、あとから直した所と、検品に通らなかった所は、描き終えた絵のまま"""
        large = scene(3)
        reference = large.resize((120, 160), Image.LANCZOS)
        picture = reference.copy()
        ImageDraw.Draw(picture).rectangle((60, 100, 90, 130), fill=(220, 40, 40))   # あとで直した所
        area = np.ones((160, 120), bool)
        area[60:100, 20:60] = False   # 検品に通らなかった所
        with TemporaryDirectory() as d:
            plain = finer_picture.finer(picture, d, enlarge=soft)
            finer_picture.keep(d, large, picture.size)
            finer_picture.keep_reference(d, reference, area)
            got = finer_picture.finer(picture, d, enlarge=soft)
        self.assertEqual((240, 320), got.size)
        self.assertGreater(detail(got.crop((60, 40, 190, 110))), detail(plain.crop((60, 40, 190, 110))) * 1.15)
        for box in ((130, 210, 170, 250), (52, 132, 108, 188)):
            self.assertEqual(plain.crop(box).tobytes(), got.crop(box).tobytes(), f"{box} に、縮める前の絵が出た")

    def test_a_second_try_changes_only_its_area(self):
        with TemporaryDirectory() as d:
            first, second = Image.new("RGB", (180, 240), "white"), Image.new("RGB", (180, 240), "black")
            area = Image.new("L", (120, 160), 0)
            finer_picture.keep(d, second, area.size, area)
            self.assertFalse((Path(d) / finer_picture.NAME).exists(), "囲みの分だけを、絵の全体として残した")
            finer_picture.keep(d, first, area.size)
            ImageDraw.Draw(area).rectangle((40, 40, 79, 79), fill=255)
            finer_picture.keep(d, second, area.size, area)
            got = np.asarray(Image.open(Path(d) / finer_picture.NAME).convert("L"))
        self.assertEqual((0, 255), (got[90, 90], got[10, 10]))


class WindowTest(unittest.TestCase):
    from tests import test_pro_draw_with_tools as T
    setUp = T.ProWindowDrawsWithToolsTest.setUp
    _close = T.ProWindowDrawsWithToolsTest._close
    begin_run = T.ProWindowDrawsWithToolsTest.begin_run

    def put(self, touch=False):
        """描き終えた絵の画素を増やし、（窓, 増やす前の見え方, ライブラリーの絵）を返す"""
        from unittest.mock import patch
        from tests.test_editing import app
        from atelier.app.window.image_convert import qimage_from_pil, qimage_to_pil
        w = self.w
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        target = Path(folder.name) / "a.png"
        layer = w.canvas.layers[-1]
        layer.image = qimage_from_pil(scene(2).resize(w.canvas.size_px()).convert("RGBA"))
        w.canvas.rebuild()
        before = qimage_to_pil(w.canvas.flatten())
        before.save(target)
        w._placed = str(target)

        def slow(picture, _folder):
            return soft(picture, 2)
        waiting = []
        with patch.object(finer_picture, "finer", slow), patch.object(w, "in_background", lambda work, done, name: waiting.append((work, done))):
            w.thread = None
            w.finer_later(str(target), folder.name)
            if touch:
                layer.image = qimage_from_pil(Image.new("RGBA", before.size, "red"))
                w.canvas.rebuild()
            for work, done in waiting:
                done(work())
        w.wait_io()
        app().processEvents()
        with Image.open(target) as f:
            return w, before, f.convert("RGB")

    def test_the_canvas_and_the_library_get_the_doubled_picture_and_undo_returns(self):
        from atelier.app.window.image_convert import qimage_to_pil
        w, before, saved = self.put()
        size = (before.width * 2, before.height * 2)
        self.assertEqual((size, size), (w.canvas.size_px(), saved.size))
        self.assertEqual(saved.tobytes(), qimage_to_pil(w.canvas.flatten()).tobytes())
        self.assertEqual({size}, {(x.image.width(), x.image.height()) for x in w.canvas.layers})
        w.canvas.undo()
        self.assertEqual(before.tobytes(), qimage_to_pil(w.canvas.flatten()).tobytes())

    def test_the_time_the_brush_stood_still_is_kept(self):
        from atelier.app.window.finer_result import front_times
        log = [{"name": "前の回", "began": 50.0, "ended": 60.0}, {"name": "構図ラフ", "began": 130.0, "ended": 150.0},
               {"name": "線画", "began": 750.0, "ended": 795.0}]
        rows = front_times(100.0, log)
        self.assertEqual([("構図ラフ", 30.0, 20.0), ("線画", 600.0, 45.0)], [(r["name"], r["stopped"], r["moved"]) for r in rows])

    def test_a_canvas_the_user_touched_is_left_alone(self):
        w, before, saved = self.put(touch=True)
        self.assertEqual(before.size, w.canvas.size_px())
        self.assertEqual((before.width * 2, before.height * 2), saved.size)


if __name__ == "__main__":
    unittest.main()
