"""Manual local editing only covers pixels selected for replacement."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from PIL import Image, ImageDraw

from atelier.ai.engine import Studio
from tests.test_draw import FakePainter, FakeWords


class SelectionOpacityTest(TestCase):
    def test_local_edit_does_not_freeze_soft_mask_fringe(self):
        image = Image.new("RGB", (64, 96), "#152438")
        mask = Image.new("L", image.size)
        draw = ImageDraw.Draw(mask)
        draw.rectangle((10, 12, 43, 53), fill=80)
        draw.rectangle((14, 16, 38, 48), fill=255)
        with TemporaryDirectory() as folder, mock.patch("atelier.ai.engine.flaws", return_value=[]):
            studio = Studio(FakeWords(), FakePainter(), Path(folder))
            _, path = studio.fix(image, [(mask, "white scarf")], 7)
            with Image.open(path) as saved:
                layer = saved.convert("RGBA")
            self.assertEqual(layer.getpixel((26, 30)), (255, 255, 255, 255))
            self.assertEqual(layer.getpixel((12, 20))[3], 0)
            later = image.convert("RGBA")
            later.putpixel((12, 20), (80, 170, 220, 255))
            actual = Image.alpha_composite(later, layer)
            self.assertEqual(actual.getpixel((12, 20)), later.getpixel((12, 20)))
            self.assertEqual(actual.getpixel((2, 3)), later.getpixel((2, 3)))

    def test_explicit_unchecked_transform_still_composes_its_soft_fringe(self):
        image = Image.new("RGB", (64, 96), "#152438")
        mask = Image.new("L", image.size)
        mask.putpixel((12, 20), 80)
        with TemporaryDirectory() as folder:
            studio = Studio(FakeWords(), FakePainter(), Path(folder))
            _, path = studio.fix(image, [(mask, "white scarf")], 7, check=False)
            with Image.open(path) as saved:
                actual = Image.alpha_composite(image.convert("RGBA"), saved.convert("RGBA"))
                self.assertNotEqual(actual.getpixel((12, 20)), (*image.getpixel((12, 20)), 255))
                self.assertEqual(actual.getpixel((2, 3)), (*image.getpixel((2, 3)), 255))
