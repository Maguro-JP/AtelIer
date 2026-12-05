"""おまかせの直しの囲み（atelier/ai/omakase.py の _mask と fix_region）が、検品の枠に沿った形で、枠の外へ広がらないこと。

縦長の枠（足 60x140）を中心から長い辺の 0.6 倍の円で囲むと、囲みは枠の 2.6 倍の面積になり、
枠の外の服・髪・背景まで描き直していた。AI モードの直し（Studio._fix_hands）と同じ、枠に沿った楕円
（engine.region_mask）なら、枠の外へのはみ出しは枠の面積の 1 割ほどに収まる"""
import unittest

import numpy as np
from PIL import Image

from atelier.ai import omakase
from atelier.ai.engine import region_mask
from atelier.models.catalog import ImageModel

SIZE = (512, 512)
FOOT = (100, 100, 160, 240)   # 縦長の足の枠（60x140）
FOOT_AREA = (FOOT[2] - FOOT[0]) * (FOOT[3] - FOOT[1])


def outside_and_inside(white):
    """白（True）の画素のうち、枠の外の数と枠の中の数"""
    x0, y0, x1, y1 = FOOT
    inside = int(white[y0:y1, x0:x1].sum())
    return int(white.sum()) - inside, inside


class RedPainter:
    """囲みに関係なく絵全体を赤で返す偽の描き手（模型の直しが囲みの外へ漏れたときに、外が守られるかを見る）"""
    model = "f/foot"

    def redraw(self, prompt, seed, image, mask, strength=0.5, **kw):
        return Image.new("RGB", image.size, (255, 0, 0))


class Words:
    def to_prompt(self, text, tags=True):
        return text


class Studio:
    words = Words()
    painter = None


class OmakaseMendMaskShapeTest(unittest.TestCase):
    def test_mask_is_the_same_shape_as_ai_mode_mends(self):
        mine = np.asarray(omakase._mask(SIZE, [FOOT])) > 0
        theirs = np.asarray(region_mask(SIZE, [(FOOT, "foot")])) > 0
        self.assertEqual(int((mine != theirs).sum()), 0)

    def test_tall_box_mask_stays_near_the_box(self):
        out, inside = outside_and_inside(np.asarray(omakase._mask(SIZE, [FOOT])) > 0)
        self.assertLessEqual(out, FOOT_AREA * 0.1)        # はみ出しは枠の 1 割まで（円では枠の 1.67 倍がはみ出した）
        self.assertGreaterEqual(inside, FOOT_AREA * 0.85)  # 枠の中は直す（囲みを細くしすぎて直せなくしない）

    def test_fix_region_does_not_repaint_clothes_outside_the_box(self):
        m = ImageModel("f/foot", "F/FOOT", "", "", 1.0, 20, 5.0, en="anime", family="sdxl", score=70)
        o = omakase.Omakase(Studio(), [m], painter_for=lambda _m: RedPainter())
        o.plan = omakase.Plan(parts={}, fix={"foot": [(m, "足")]})
        image = Image.new("RGB", SIZE, (200, 200, 200))
        out, used = o.fix_region(image, "foot", [FOOT], "足", 1, "", lambda _s: None)
        self.assertIs(used, m)
        changed = np.any(np.asarray(out) != np.asarray(image), axis=2)
        out_px, inside = outside_and_inside(changed)
        self.assertLessEqual(out_px, FOOT_AREA * 0.1)
        self.assertGreaterEqual(inside, FOOT_AREA * 0.85)
        x0, y0, x1, y1 = FOOT
        # 枠の左右の 20 画素より外（服・背景）は 1 画素も変わらない（円では左右に 54 画素はみ出していた）
        self.assertFalse(changed[:, :x0 - 20].any())
        self.assertFalse(changed[:, x1 + 20:].any())


if __name__ == "__main__":
    unittest.main()
