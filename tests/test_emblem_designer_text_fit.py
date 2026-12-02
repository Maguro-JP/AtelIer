"""同梱のエンブレムデザインの核（emblem_core）で、検証を通る長さの名前とモットーが絵の中に収まること。

名前は 30 文字、モットーは 60 文字まで通すのに、紋章左では日本語の会社名の程度で絵の右の端から切れ、
帯のモットーは白い文字が帯の外の白い背景へこぼれて読めなかった。
描いた絵の文字の画素の左右の端を、絵の外まで広げた viewBox で数えて確かめる（絵の中だけで数えると、切れた分が見えない）。
"""
from __future__ import annotations

import importlib.util
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

from tests.test_editing import app  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "emblem_designer_core_text_fit", ROOT / "atelier/bundled/emblem_designer/emblem_core.py")
core = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(core)

# 字の幅の広い物（W、全角の漢字）と、よくある長さの会社名
NAMES = ("W" * 30, "株" * 30, "Maguro Fisheries Holdings Co.", "株式会社まぐろ東京本店")
MOTTOS = ("W" * 60, "株" * 60)
SCALE = 0.5            # 1 画素 = 2 単位（viewBox の 1000 を 500 画素で描く）
LEFT = -1000           # 絵の左の外も描く（viewBox を左右に 1000 ずつ広げる）
COLORS = dict(text_color="#ff0000", primary="#0000ff", accent="#00ff00", background="transparent")


def render_wide(svg: str, scale: float = SCALE) -> np.ndarray:
    """絵の左右の外まで描いた RGBA の配列を返す（x の 0 画素 = viewBox の -1000）"""
    svg = svg.replace('viewBox="0 0 1000 1000"', f'viewBox="{LEFT} 0 3000 1000"', 1)
    w, h = int(3000 * scale), int(1000 * scale)
    img = QImage(w, h, QImage.Format_RGBA8888)
    img.fill(0)
    p = QPainter(img)
    QSvgRenderer(svg.encode("utf-8")).render(p, QRectF(0, 0, w, h))
    p.end()
    return np.frombuffer(bytes(img.constBits()), np.uint8).reshape(h, img.bytesPerLine() // 4, 4)[:, :w]


def x_extent(mask: np.ndarray, scale: float = SCALE) -> tuple[float, float]:
    """mask の画素の左右の端を、viewBox の単位で返す"""
    cols = np.where(mask.any(axis=0))[0]
    if cols.size == 0:
        return (0.0, 0.0)
    return (cols[0] / scale + LEFT, (cols[-1] + 1) / scale + LEFT)


def text_ink(a: np.ndarray) -> np.ndarray:
    """文字色（赤）の画素。紋章は青・緑・白なので混ざらない"""
    r, g, b, al = (a[..., i].astype(int) for i in range(4))
    return (al > 60) & (r > 120) & (g < 90) & (b < 90)


def white_ink(a: np.ndarray) -> np.ndarray:
    r, g, b, al = (a[..., i].astype(int) for i in range(4))
    return (al > 150) & (r > 200) & (g > 200) & (b > 200)


class TextFitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = app()

    def test_name_and_motto_stay_inside_the_picture(self):
        for layout in ("crest-top", "crest-left", "text-only"):
            for name in NAMES:
                for motto in ("",) + MOTTOS:
                    with self.subTest(layout=layout, name=name, motto=motto[:3]):
                        svg = core.build_svg(dict(COLORS, name=name, motto=motto, layout=layout))
                        lo, hi = x_extent(text_ink(render_wide(svg)))
                        self.assertGreaterEqual(lo, 0, svg)
                        self.assertLessEqual(hi, 1000, svg)
                        if layout == "crest-left":
                            # 紋章（右の端は 520）に文字が重ならない
                            self.assertGreaterEqual(lo, 540, svg)

    def test_motto_stays_on_the_ribbon(self):
        """帯のモットーは白い文字なので、帯（x 190〜810）の外へ出た分は白い背景で見えなくなった"""
        for motto in MOTTOS + ("Since 1990",):
            with self.subTest(motto=motto[:3]):
                svg = core.build_svg(dict(COLORS, name="AtelIer", motto=motto, layout="crest-top"))
                # 60 字の帯の文字は小さいので、1 単位 = 1 画素で描いて数える
                band = white_ink(render_wide(svg, 1.0))
                band[:780] = False   # 帯（y 800〜884）より上の白（紋章の頭文字）は見ない
                lo, hi = x_extent(band, 1.0)
                self.assertGreater(hi, lo, "モットーが描かれていない")
                self.assertGreaterEqual(lo, 190, svg)
                self.assertLessEqual(hi, 810, svg)

    def test_short_text_keeps_its_size(self):
        """収まる長さの文字は小さくしない（前と同じ大きさで描く）"""
        sizes = {"crest-top": ("88", "40"), "crest-left": ("84", "42"), "text-only": ("96", "44")}
        for layout, (name_size, motto_size) in sizes.items():
            with self.subTest(layout=layout):
                svg = core.build_svg(dict(COLORS, name="AtelIer", motto="Since 1990", layout=layout))
                found = re.findall(r'font-size="([\d.]+)"', svg)
                self.assertIn(name_size, found, svg)
                self.assertIn(motto_size, found, svg)


if __name__ == "__main__":
    unittest.main()
