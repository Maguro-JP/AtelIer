"""Pro draws native ink from one internal reference, without rough or guides."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw
from atelier.ai import phases
from tests.test_phase_tools import Clean


class InkFirstTest(unittest.TestCase):
    def run_pro(self, request, *, first=True):
        ref = Image.new("RGB", (192, 256), "#a0c3dd")
        d = ImageDraw.Draw(ref)
        d.polygon([(0, 166), (63, 112), (100, 126), (192, 109), (192, 256), (0, 256)], "#3d6157")
        d.polygon([(0, 198), (63, 175), (192, 194), (192, 256), (0, 256)], "#719049")
        d.polygon([(72, 178), (115, 201), (70, 256), (40, 256), (98, 201)], "#edd5ae")
        shown = []

        class Painter:
            made = 0

            def paint(self, *_args, **_kwargs):
                self.made += 1
                return ref.copy()

        painter = Painter()
        with TemporaryDirectory() as folder:
            result = phases.draw(painter, request, 7, ref.size, Path(folder), checks=Clean,
                                 only_draw=True, prefer_quality=True, ink_first=first,
                                 original_request=request,
                                 on_preview=lambda image: shown.append(image.copy()))
            self.assertEqual(painter.made, 1)
            tags = [image.info[phases.PHASE_TAG] for image in shown]
            if first:
                target = shown[0]
                self.assertEqual((tags[0]["phase"], tags[0]["tool"]), ("線画", "pen"))
                self.assertTrue(tags[0]["strokes"])
                self.assertNotEqual(target.tobytes(), ref.tobytes())
                self.assertEqual(target.getpixel((0, 0)), (255, 255, 255))
                self.assertFalse(any(s["phase"] in (1, 2) for s in result["plan"]))
            return [tag["phase"] for tag in tags]

    def test_line_art_begins_at_pen_and_has_no_color_pass(self):
        self.assertEqual(self.run_pro("landscape, hills, line art only"), ["線画", "線の仕上げ"])

    def test_colored_result_starts_at_pen_and_then_paints(self):
        names = self.run_pro("landscape, hills, gouache painting")
        self.assertIn("下塗り", names)
        self.assertNotIn("アタリ", names)

    def test_real_studio_route_starts_at_ink_with_the_default_switch(self):
        from atelier.ai.engine import Studio
        from tests.test_draw import FakeWords
        from unittest.mock import patch

        ref=Image.new("RGB",(192,256),"#a0c3dd")
        ImageDraw.Draw(ref).polygon([(0,166),(63,112),(100,126),(191,114),
                                     (191,255),(0,255)],"#38664d")
        class Painter:
            model="fake"
            def paint(self, *_args, **_kw):
                return ref.copy()

        true_draw=phases.draw
        tags=[]
        def measured(*args, **kwargs):
            self.assertTrue(kwargs["ink_first"])
            return true_draw(*args, **kwargs, only_draw=True, checks=Clean, thinker_model=None)

        with TemporaryDirectory() as folder, patch.object(phases,"draw",side_effect=measured):
            studio=Studio(FakeWords(),Painter(),Path(folder))
            _,output=studio._draw_phases("landscape, hills, line art only",7,None,ref.size,
                                       lambda _msg:None,
                                       lambda image:tags.append(image.info[phases.PHASE_TAG]), {})
            self.assertTrue(output.is_file())
            self.assertEqual(tags[0]["phase"],"線画")
            self.assertEqual(tags[0]["tool"],"pen")
            self.assertNotIn("ラフ画",[row["phase"] for row in studio.last_phases])
            self.assertNotIn("アタリ",[row["phase"] for row in studio.last_phases])

    def test_default_color_studio_does_not_require_optional_phase_overrides(self):
        from atelier.ai.engine import Studio
        from tests.test_draw import FakeWords
        from unittest.mock import patch

        ref=Image.new("RGB", (192,256), "#a0c3dd")
        ImageDraw.Draw(ref).polygon([(0,166),(63,112),(100,126),(191,114),
                                     (191,255),(0,255)], "#38664d")
        class Painter:
            model="fake"
            def paint(self, *_args, **_kw):
                return ref.copy()

        true_draw=phases.draw
        def measured(*args, **kwargs):
            return true_draw(*args, **kwargs, checks=Clean, thinker_model=None)

        tagged=[]
        with TemporaryDirectory() as folder, patch.object(phases,"draw",side_effect=measured):
            studio=Studio(FakeWords(),Painter(),Path(folder))
            _,output=studio._draw_phases("landscape, hills",7,None,ref.size,lambda _msg:None,
                                       lambda image:tagged.append(image.info[phases.PHASE_TAG]), {})
            self.assertTrue(output.is_file())
            self.assertEqual(tagged[0]["phase"],"線画")
            names=[row["phase"] for row in studio.last_phases]
            self.assertNotIn("ラフ画",names)
            self.assertNotIn("アタリ",names)
            self.assertIn("下塗り",names)

    def test_legacy_start_is_unchanged(self):
        self.assertEqual(self.run_pro("landscape, hills, line art only", first=False)[:2], ["ラフ画", "アタリ"])


if __name__ == "__main__":
    unittest.main()
