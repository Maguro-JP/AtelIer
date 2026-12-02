"""LogoDesigner の三角形のマーク。頭文字が三角の外へはみ出さず、geometric の差し色の丸が文字に重ならないことを、
SVG を QSvgRenderer で描いた画素で数えて確かめる。要素を 1 つずつ描き分けて、文字・丸・三角の画素を別々に取る"""
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QByteArray  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.bundled.logo_designer.logo_core import build_svg  # noqa: E402

SPEC = {"brand": "AtelIer", "shape": "triangle", "style": "geometric", "primary": "#ff5a1f",
        "accent": "#e5322d", "text_color": "#17181b", "background": "#ffffff",
        "layout": "icon-only", "size": 512}


def mask(svg_head: str, element: str, size: int) -> set:
    """1 つの要素だけを透明な地に描き、描かれた画素（不透明度が半分を超える所）の座標を返す"""
    svg = f"{svg_head}{element}</svg>"
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    return {(x, y) for y in range(size) for x in range(size)
            if (image.pixel(x, y) >> 24) & 0xFF > 128}


def parts(spec: dict):
    svg = build_svg(spec)
    head = re.match(r"<svg[^>]*>", svg).group(0)
    # minimal は線だけの三角なので、中を塗った形で三角の内側を取る
    polygon = re.sub(r'fill="[^"]*"', 'fill="#000000"', re.search(r"<polygon[^>]*/>", svg).group(0))
    text = re.search(r"<text[^>]*>.*?</text>", svg).group(0)
    dots = re.findall(r"<circle[^>]*/>", svg)
    return head, polygon, text, dots


class TriangleLogoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def check(self, spec):
        size = spec["size"]
        head, polygon, text, dots = parts(spec)
        triangle = mask(head, polygon, size)
        letters = mask(head, text, size)
        self.assertGreater(len(letters), 500, "文字が描かれていない（字体が無い）")
        outside = letters - triangle
        self.assertEqual(len(outside), 0, f"{spec['brand']} {spec['layout']}: 文字の {len(outside)} 画素が三角の外")
        for dot in dots:
            circle = mask(head, dot, size)
            self.assertGreater(len(circle), 50)
            overlap = circle & letters
            self.assertEqual(len(overlap), 0, f"{spec['layout']}: 丸と文字が {len(overlap)} 画素重なる")
            self.assertEqual(len(circle - triangle), 0, "差し色の丸が三角の外に出ている")

    def test_example_spec(self):
        self.check(SPEC)

    def test_layouts_and_wide_letters(self):
        for layout in ("icon-only", "icon-top", "icon-left"):
            for brand in ("AtelIer", "Mega Works", "ねこ屋"):
                with self.subTest(layout=layout, brand=brand):
                    self.check(dict(SPEC, layout=layout, brand=brand))

    def test_other_styles_keep_letters_inside(self):
        for style in ("monogram", "badge", "minimal"):
            with self.subTest(style=style):
                self.check(dict(SPEC, style=style))


if __name__ == "__main__":
    unittest.main()
