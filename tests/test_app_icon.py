"""アプリのアイコン（atelier/app/app_icon.py）。選んだ絵から、窓とインストーラーが使う .ico を作る"""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from atelier.app import app_icon


class IconTest(unittest.TestCase):
    def test_make_ico(self):
        with TemporaryDirectory() as d:
            png = Path(d) / "app.png"
            Image.new("RGBA", (300, 200), (200, 60, 30, 255)).save(png)
            ico = app_icon.make_ico(png, Path(d) / "app.ico")
            im = Image.open(ico)
            self.assertEqual(im.format, "ICO")
            self.assertIn((256, 256), im.info["sizes"])
            self.assertIn((16, 16), im.info["sizes"])


if __name__ == "__main__":
    unittest.main()
