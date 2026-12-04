"""白・黒・銀・灰（無彩色）は描く色で、描けていれば崩れではない（F59、F43）。下塗りの「色が付いていない」の検品と
その直し（色を濃くする）を、頼んで描いた無彩色に掛けない。

- 色が付いているかは、土台（頼みの言葉そのままで描いた 1 枚）で色の付いていた所に、下塗りで色が乗ったかで測る。
  黒い服・銀髪・白い服・灰色の物は土台でも無彩色なので、下塗りが無彩色のままでも崩れに数えない
- 土台では色があったのに下塗りで灰色になった絵（検証 #44 の落ち方）は、今までどおり崩れに数える
- 色を濃くする直しは、土台で色があったのに色の抜けた所だけを変える。肌・無彩色の所・主役の外は 1 画素も変えない
"""
import os
import re
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_phases import LayerBasePainter, hand_only_checks  # noqa: E402

SKIN = (255, 228, 210)       # 色白の肌（HSV の S は 45 で、色の付いた画素の下限 50 に届かない）
BLACK = (30, 30, 35)         # 黒い服
SILVER = (200, 200, 210)     # 銀髪
WHITE_DRESS = (250, 250, 250)
RED = (200, 40, 40)
BROWN = (120, 70, 40)
DRESS = (40, 60, 160, 230)   # 服の所（x0, y0, x1, y1）
HAIR = (60, 5, 100, 40)
FACE = (68, 20, 92, 50)


def person(dress=BLACK, hair=SILVER, skin=SKIN, paper=(255, 255, 255)):
    """紙に、黒い輪郭で描いた人物（髪・顔・服）"""
    im = Image.new("RGB", (140, 240), paper)
    d = ImageDraw.Draw(im)
    d.ellipse(HAIR, fill=hair, outline=(0, 0, 0), width=2)
    d.ellipse(FACE, fill=skin, outline=(0, 0, 0), width=2)
    d.rectangle(DRESS, fill=dress, outline=(0, 0, 0), width=2)
    return im


def inside(box, pad=5):
    x0, y0, x1, y1 = box
    return slice(y0 + pad, y1 - pad), slice(x0 + pad, x1 - pad)


def flagged(coat, base):
    """下塗りの検品（m_base）と同じ判定: 色の割合が測れて、境より少ないときだけ「色が付いていない」"""
    share = pt.colored_share(coat, base)
    return share is not None and share < pt.COLOR_SHARE_LEAST


class AchromaticRequestTest(unittest.TestCase):
    def test_black_dress_silver_hair_fair_skin_is_not_uncolored(self):
        """黒い服・銀髪・色白の肌を描いた絵は、土台でも無彩色。下塗りがそのまま描けていれば崩れにしない"""
        base = person()
        self.assertFalse(flagged(base.copy(), base))

    def test_white_dress_is_not_uncolored(self):
        base = person(dress=WHITE_DRESS, hair=BLACK)
        self.assertFalse(flagged(base.copy(), base))

    def test_grey_animal_is_not_uncolored(self):
        """全部が灰色の物（灰色の動物など）も、灰色に描けていれば崩れにしない"""
        base = person(dress=(120, 120, 120), hair=(90, 90, 90), skin=(160, 160, 160))
        self.assertFalse(flagged(base.copy(), base))

    def test_partly_achromatic_picture_keeps_its_color(self):
        """黒い服に茶色の髪の絵は、色の付いた所が主役の一部でも、髪の色が乗っていれば崩れにしない"""
        base = person(dress=BLACK, hair=BROWN)
        self.assertFalse(flagged(base.copy(), base))


class FadedCoatTest(unittest.TestCase):
    def test_coat_that_lost_the_base_colors_is_still_flagged(self):
        """土台では赤い服・茶色の髪だったのに、下塗りで灰色になった絵（検証 #44 の落ち方）は今までどおり崩れ"""
        base = person(dress=RED, hair=BROWN)
        coat = person(dress=(120, 120, 120), hair=(110, 110, 110))
        self.assertTrue(flagged(coat, base))

    def test_without_base_the_share_is_measured_as_before(self):
        """土台と比べられないとき（土台が無い、大きさが違う）は、主役のうち色の付いた所の割合で測る"""
        coat = person(dress=(120, 120, 120), hair=(110, 110, 110))
        self.assertEqual(pt.colored_share(coat, None), pt.colored_share(coat))
        self.assertEqual(pt.colored_share(coat, person().resize((70, 120))), pt.colored_share(coat))


class SaturateOnlyFadedTest(unittest.TestCase):
    def test_saturate_changes_only_the_faded_places(self):
        """色を濃くする直しは、土台で色があったのに色の抜けた所（服）だけを変える。
        肌・銀髪・紙（色の付いた地でも）は 1 画素も変えない（HSV の往復で 1 ずれることも無い）"""
        paper = (180, 210, 235)   # 色の付いた地
        base = person(dress=RED, hair=SILVER, paper=paper)
        coat = person(dress=(160, 130, 135), hair=SILVER, paper=paper)   # 服の色が抜けて、くすんだ（S は境の下）
        fixed, hit = pt.saturate_subject(coat, ref=base)
        self.assertTrue(hit)
        a, b = np.asarray(coat), np.asarray(fixed)
        changed = (a != b).any(axis=2)
        ys, xs = inside(DRESS)
        self.assertTrue(changed[ys, xs].all())   # 抜けた服の色は濃くなる
        keep = np.ones(changed.shape, bool)
        keep[DRESS[1]:DRESS[3] + 1, DRESS[0]:DRESS[2] + 1] = False
        self.assertFalse(changed[keep].any(), int(changed[keep].sum()))   # 服の外（肌・銀髪・紙）は変えない
        self.assertGreater(pt.colored_share(fixed, base), pt.colored_share(coat, base))

    def test_saturate_does_not_tint_achromatic_request(self):
        """土台でも無彩色の絵（黒い服・銀髪・色白の肌）には、色を濃くする直しで何も足さない"""
        base = person()
        fixed, hit = pt.saturate_subject(base.copy(), ref=base)
        self.assertFalse(hit)
        self.assertTrue((np.asarray(fixed) == np.asarray(base)).all())

    def test_phases_pass_the_base_to_the_color_check_and_mend(self):
        """下塗りの確かめと色を濃くする直しは、土台を ref として渡す"""
        import inspect
        src = inspect.getsource(phases.draw)
        self.assertNotIn("pt.colored_share(img)", src)
        self.assertNotIn("pt.saturate_subject(cur)", src)


class AchromaticCoatPainter(LayerBasePainter):
    """下塗りの描き重ねで、黒い服・銀髪・色白の肌の人物（無彩色）を描く画家。土台（線画の帯）にも色は無い"""

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        if strength in (phases.BASE_COLOR, phases.BASE_OVER):
            self.log.append(("refine", seed, strength))
            w, h = image.size
            out = np.zeros((h, w, 3), np.uint8)
            out[:] = (250, 250, 250)
            out[:h // 4, w * 3 // 10:w * 7 // 10] = SILVER
            out[h // 4:h * 3 // 10, w * 3 // 10:w * 7 // 10] = SKIN
            out[h * 3 // 10:, w * 3 // 10:w * 7 // 10] = BLACK
            if strength == phases.BASE_OVER:   # 線のある土台からの描き重ねは、土台の線を残す（本物の描き重ねと同じ）
                a = np.asarray(image.convert("RGB"))
                dark = a.mean(axis=2) < 80
                out[dark] = a[dark]
            return Image.fromarray(out)
        return super().refine(prompt, seed, image, strength=strength, on_step=on_step, on_preview=on_preview)


class DrawFlowTest(unittest.TestCase):
    def test_pro_mode_does_not_call_drawn_achromatic_uncolored(self):
        """Pro モードで黒い服・銀髪を頼んで無彩色に描けた下塗りを「色が付いていない」と数えず、色を濃くする直しを掛けない"""
        painter = AchromaticCoatPainter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, black dress, silver hair", 5, (64, 96), Path(d) / "k",
                              checks=hand_only_checks(bad_times=0))
            kept = (Path(d) / "k" / "phases.json").read_text(encoding="utf-8")
        rows = {r["phase"]: r for r in got["phases"]}
        self.assertIn("下塗り", rows)
        shares = [float(v) for v in re.findall(r'"colored": ([0-9.]+)', kept)]
        self.assertTrue(shares, "下塗りの色の検品が流れていない")
        self.assertTrue(all(v >= pt.COLOR_SHARE_LEAST for v in shares), shares)
        self.assertNotIn("色が付いていない", kept)
        self.assertFalse([s for s in got["plan"] if (s.get("how") or {}).get("op") == "saturate"])


if __name__ == "__main__":
    unittest.main()
