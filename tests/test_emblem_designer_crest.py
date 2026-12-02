"""同梱のエンブレムデザインの核（emblem_core）の紋章の形。

ヴィンテージは二重の縁を描くために形を丸ごともう 1 つ重ねていて、クレストでは星が 2 つずれて重なり、
月桂樹では葉の輪が二重になった。縁の線だけを二重にし、星や葉は 1 組だけ描く。
月桂樹は、葉が丸く 1 周並ぶだけで点線の輪に見えたので、2 本の枝（茎）に葉を付けて描く。
"""
from __future__ import annotations

import importlib.util
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location(
    "emblem_designer_core_crest", ROOT / "atelier/bundled/emblem_designer/emblem_core.py")
core = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(core)

SHAPE = re.compile(r"<(path|circle|polygon|ellipse)\b")


def svg(crest: str, style: str) -> str:
    return core.build_svg({"name": "AtelIer", "crest": crest, "style": style, "layout": "crest-only"})


class VintageTest(unittest.TestCase):
    def test_vintage_adds_only_one_border_line(self):
        """ヴィンテージはクラシックに縁の線を 1 本足すだけ（星・葉・内側の輪を写さない）"""
        for crest in core.CRESTS:
            with self.subTest(crest=crest):
                classic, vintage = svg(crest, "classic"), svg(crest, "vintage")
                self.assertEqual(len(SHAPE.findall(vintage)), len(SHAPE.findall(classic)) + 1, vintage)

    def test_crest_has_one_star(self):
        for style in core.STYLES:
            with self.subTest(style=style):
                self.assertEqual(svg("crest", style).count("<polygon"), 1)

    def test_laurel_leaves_are_drawn_once(self):
        counts = {style: svg("laurel", style).count("<ellipse") for style in core.STYLES}
        self.assertEqual(len(set(counts.values())), 1, counts)


class LaurelTest(unittest.TestCase):
    def test_laurel_is_two_branches(self):
        """葉は 2 本の茎（線だけの弧）に付ける。茎が無いと、葉が輪に並ぶだけで点線の輪に見えた"""
        for style in core.STYLES:
            with self.subTest(style=style):
                out = svg("laurel", style)
                stems = re.findall(r'<path d="M [^"]* A [^"]*" fill="none"', out)
                self.assertEqual(len(stems), 2, out)

    def test_laurel_is_open_at_the_top(self):
        """月桂樹の冠は上が開いている。葉の真ん中が真上の左右 30 度の中に入らない"""
        import math
        out = svg("laurel", "classic")
        cx, cy = 500, 500
        for x, y in re.findall(r'<ellipse cx="([\d.]+)" cy="([\d.]+)"', out):
            angle = math.degrees(math.atan2(float(y) - cy, float(x) - cx)) % 360
            self.assertFalse(240 < angle < 300, (x, y, angle))


if __name__ == "__main__":
    unittest.main()
