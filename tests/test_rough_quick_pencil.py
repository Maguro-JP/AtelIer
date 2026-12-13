"""ラフ画は鉛筆のスケッチとして、人物を絵として描き込むこと（rough_strokes.pencil_plan）。

0.1.27x の鉛筆画のラフ画は、手本の暗さの段ごとの斜線（調子）を背景にも引き、背景の暗い絵（雪女）では余白の 67% を
斜線で埋め、筆圧 1.0 の重ねた斜線がペンで塗りつぶしたように見えた。0.1.292 で斜線と細部を全部外すと、外形だけの
スカスカな線になり、顔の中も無く、絵として読めなかった。
ここでは、余白を斜線で埋めないこと・ペンのように濃く塗らないこと（筆圧の上限）と、鉛筆の絵として描き込むこと
（主役の範囲の明暗が手本に合うこと、顔の中に線があること、頭・胴・脚の高さのどこにも中の線があること、形の線に軽い探りの線を重ねること、
主役の上に斜線の調子があること）を確かめる。線の本数は目標にしないので、本数の上限は見ない。
"""
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import rough_strokes  # noqa: E402
from atelier.paint import stroke_render  # noqa: E402

# 絵と、その絵の顔の枠（元の大きさの画素。手本を見て決めた）
PICTURES = [(ROOT / "tests/fixtures/yukionna.png", (215, 70, 290, 135)),
            (ROOT / "tests/fixtures/people/base-female.png", (108, 30, 145, 78)),
            (ROOT / "tests/fixtures/people/anime-ideal-female.png", (185, 65, 235, 120))]
OUTSIDE_INK_MOST = 0.03   # 主役の外（余白）で墨の乗る画素の割合の上限。斜線で埋めた版は雪女で 0.67、今の版は 0.001 未満
TONE_PRESSURE_MOST = 0.65  # 斜線の筆圧の上限（鉛筆の軽さ。濃さは重ねる数で出す）。ペンで塗ったように見えた版は 1.0
PRESSURE_MOST = 0.8       # どの線も、この筆圧より強く押さない（鉛筆。前の鉛筆画の版は 1.0）
FACE_INK_LEAST = 0.02     # 顔の枠の中で、細部の線の墨が乗る画素の割合の下限（外形だけの版は 0）
SUBJECT_TONE_CORR_LEAST = 0.65   # 主役の範囲の明暗の相関の下限。今の版は 0.73〜0.89、外形だけの版は -0.47〜0.23
PART_DETAIL_LEAST = 3     # 主役を高さで 3 つ（頭・胴・脚）に分けたとき、それぞれに通る細部の線の本数の下限


def subject_full(raw):
    """主役の塊（rough_strokes.subject_mask）を元の大きさにした物"""
    from skimage import color
    edges, _k = rough_strokes.outline_edges(raw)
    small, _ = rough_strokes._work_image(raw)
    sub = rough_strokes.subject_mask(color.rgb2lab(np.asarray(small, np.float32) / 255.0), edges)
    return np.asarray(Image.fromarray(sub.astype(np.uint8) * 255).resize(raw.size, Image.NEAREST)) > 0


def figure_full(raw):
    """主役の塊の内で、背景の色から離れた画素（人物と物そのもの）。元の大きさ"""
    from skimage import color
    small, _ = rough_strokes._work_image(raw)
    off = rough_strokes.background_off(color.rgb2lab(np.asarray(small, np.float32) / 255.0)) > rough_strokes.BG_DIFF
    off = np.asarray(Image.fromarray(off.astype(np.uint8) * 255).resize(raw.size, Image.NEAREST)) > 0
    return off & subject_full(raw)


def subject_tone_corr(raw, pic):
    """主役の範囲（figure_full）で、手本の灰色とラフ画を長い辺の 1.5% でぼかしてから比べた明暗の相関"""
    from PIL import ImageFilter
    r = max(2, 0.015 * max(raw.size))
    a = np.asarray(raw.convert("L").filter(ImageFilter.GaussianBlur(r)), float)
    b = np.asarray(pic.convert("L").resize(raw.size).filter(ImageFilter.GaussianBlur(r)), float)
    m = figure_full(raw)
    return float(np.corrcoef(a[m], b[m])[0, 1])


def outside_share(raw, pic):
    """主役の塊を長い辺の 3% 太らせた外で、墨の乗った画素の割合"""
    from scipy import ndimage
    near = ndimage.binary_dilation(subject_full(raw), iterations=max(2, round(0.03 * max(raw.size))))
    ink = np.asarray(pic.convert("L")) < 240
    return float((ink & ~near).sum() / max(1, (~near).sum()))


class RoughQuickPencilTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.got = []
        for path, face in PICTURES:
            raw = Image.open(path).convert("RGB")
            strokes, info = rough_strokes.pencil_plan(raw)
            cls.got.append((path.name, raw, strokes, info, stroke_render.render(strokes, raw.size), face))

    def test_every_line_is_the_pencil(self):
        for name, _raw, strokes, _info, _pic, _face in self.got:
            self.assertTrue(strokes, name)
            self.assertEqual({s["tool"] for s in strokes}, {"pencil"}, name)

    def test_margin_is_not_filled_with_hatching(self):
        for name, raw, _strokes, _info, pic, _face in self.got:
            share = outside_share(raw, pic)
            self.assertLess(share, OUTSIDE_INK_MOST, (name, round(share, 4)))

    def test_hatching_stays_on_the_subject(self):
        """斜線の調子は主役の塊の内だけに引く（余白には 1 画素も乗せない）"""
        for name, raw, strokes, _info, _pic, _face in self.got:
            tone = [s for s in strokes if s["what"] == "調子"]
            self.assertTrue(tone, name)
            ink = np.asarray(stroke_render.render(tone, raw.size).convert("L")) < 240
            from scipy import ndimage
            near = ndimage.binary_dilation(subject_full(raw), iterations=max(2, round(0.01 * max(raw.size))))
            self.assertEqual(int((ink & ~near).sum()), 0, name)

    def test_pencil_is_not_pressed_like_a_pen(self):
        for name, _raw, strokes, _info, _pic, _face in self.got:
            tone_high = max(p[2] for s in strokes if s["what"] == "調子" for p in s["points"])
            self.assertLessEqual(tone_high, TONE_PRESSURE_MOST, name)
            high = max(p[2] for s in strokes for p in s["points"])
            self.assertLessEqual(high, PRESSURE_MOST, name)

    def test_light_and_dark_follow_the_picture_on_the_subject(self):
        """主役の範囲では、鉛筆の濃淡が手本の明暗に合う（暗い所は線を重ねて暗く、明るい所は紙の白を残す）"""
        for name, raw, _strokes, _info, pic, _face in self.got:
            corr = subject_tone_corr(raw, pic)
            self.assertGreater(corr, SUBJECT_TONE_CORR_LEAST, (name, round(corr, 3)))

    def test_face_has_lines_inside(self):
        """顔の中（目・鼻・口・前髪）に線がある。外形だけの版は顔の枠の中が空だった"""
        for name, raw, strokes, _info, _pic, face in self.got:
            inner = [s for s in strokes if s["what"] in ("細部", "調子")]
            ink = np.asarray(stroke_render.render(inner, raw.size).convert("L").crop(face)) < 240
            self.assertGreater(float(ink.mean()), FACE_INK_LEAST, (name, round(float(ink.mean()), 4)))

    def test_every_part_is_drawn_inside(self):
        """頭・胴・脚の高さ（主役の高さを 3 つに分けた帯）のどれにも、中の線（細部）がある"""
        for name, raw, strokes, _info, _pic, _face in self.got:
            ys = np.nonzero(subject_full(raw).any(axis=1))[0]
            top, bottom = int(ys[0]), int(ys[-1])
            bands = [0, 0, 0]
            for s in strokes:
                if s["what"] != "細部":
                    continue
                y = float(np.mean([p[1] for p in s["points"]]))
                i = min(2, max(0, int(3 * (y - top) / max(1, bottom - top))))
                bands[i] += 1
            self.assertGreaterEqual(min(bands), PART_DETAIL_LEAST, (name, bands))

    def test_outlines_are_sketched_with_light_overlapping_lines(self):
        """形の線は 1 本の固い線にせず、形の線と同じ数の軽い探りの線を重ねる"""
        for name, _raw, strokes, info, _pic, _face in self.got:
            self.assertGreaterEqual(info["stages"]["探り"], 0.8 * info["stages"]["形"], name)
            light = max(p[2] for s in strokes if s["what"] == "探り" for p in s["points"])
            form = max(p[2] for s in strokes if s["what"] == "輪郭" for p in s["points"])
            self.assertLess(light, form, name)


if __name__ == "__main__":
    unittest.main()
