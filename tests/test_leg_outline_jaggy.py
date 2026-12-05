"""脚の縁の階段の線（帳簿 B-147）。

本物の模型の回で、輪郭線の無い塗りの絵（肌色の脚が近い色の壁の前に立つだけの絵）を、検品が「透け」と読み、
直しが部位分けの 2 値の縁の 1 画素を黒くして、脚の縁に階段（ジャギー）の黒い線を描き足し、奇麗な絵を壊した。
門（phase_dirt.admit）も、縁のギザギザを絵全体の縁に対する割合で見ていたので、この線を通した。
0.1.135 で直したのは直し方と門で、透けの物差し（picture_flaws.see_through）は 0.1.134 のままにしている。
物差しは B-150 で、脚の縁の内側が同じ人の顔と腕の肌の色のまま（背景の色へ寄っていない）縁を透けから外した。
ここでは合成の絵で次を確かめる（本物の絵はリポジトリに入れない）。
(a) 顔と腕のある絵で、肌の色のまま塗った脚が近い色の壁の前に立つだけの絵は、透けと読まない（B-150）
(b) 背景の模様が脚の中に続いている絵や、脚の色が壁へ溶けている絵（本当に透けた絵）は、今の物差しで透けと読む。
    物差しを変えるときに、読めていた透けを読めなくしないための見張り
(c) 線を強調しない画風の頼みでは、透けの直しが脚の縁に線を描き足さない（囲みの描き直しに回す）
(d) 線を強調する画風で線を描き足すときは、縁が階段にならない。枠の外は変えない
(e) 階段の線が乗った絵を、門が拾う。線の絵では 1 画素の線を比べない
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from atelier.ai import phase_dirt as pd
from atelier.ai import phase_tools as pt
from atelier.ai import phases
from atelier.qc import picture_flaws as pf

SKIN = (205, 163, 155)   # 本物の絵の、脚の縁の内側の色の平均に近い色
WALL = (195, 152, 124)   # 同じく、縁の外側（壁）の色。色の差は 33 ほどで、透けた脚ではない
SIZE = (512, 768)


def leg_polygons(w, h):
    """斜めに傾いた 2 本の脚（斜めの縁は、部位分けの 2 値の境が階段になる）"""
    out = []
    for x in (0.36, 0.54):
        top, bot = h * 0.5, h * 0.92
        out.append([(w * x, top), (w * (x + 0.12), top), (w * (x + 0.07), bot), (w * (x - 0.05), bot)])
    return out


def painted(stripes=False, ghost=False, dots=False, show=0.5, wall=WALL, brick=False):
    """輪郭線の無い塗りの絵と部位分け。絵は 4 倍で描いて縮める（縁は滑らかで中間の色が入る）。
    stripes のときは背景に横の暗い線の模様を、dots のときは水玉の模様を入れ、ghost のときは脚の下半分を透かして
    背景の模様を脚の中に続ける（show は背景の見える割合）。wall は壁の色、brick のときは細い目地のまばらなレンガの模様"""
    w, h = SIZE
    big = Image.new("RGB", (w * 4, h * 4), wall)
    d = ImageDraw.Draw(big)
    if brick:
        joint = tuple(int(c * 0.72) for c in wall)
        for y in range(0, h * 4, 96):
            d.rectangle([0, y, w * 4, y + 6], fill=joint)
            for x in range(0 if (y // 96) % 2 == 0 else 96, w * 4, 192):
                d.rectangle([x, y, x + 6, y + 96], fill=joint)
    if stripes:
        for y in range(0, h * 4, 48):
            d.rectangle([0, y, w * 4, y + 7], fill=(150, 112, 88))
    if dots:
        for y in range(0, h * 4, 36):
            for x in range(0, w * 4, 36):
                d.ellipse([x, y, x + 12, y + 12], fill=(140, 97, 69))
    bg = big.copy()
    legs = leg_polygons(w * 4, h * 4)
    for poly in legs:
        d.polygon(poly, fill=SKIN)
    d.rectangle([w * 4 * 0.3, h * 4 * 0.2, w * 4 * 0.7, h * 4 * 0.5], fill=(70, 80, 120))   # 胴とスカート
    if ghost:
        mask = Image.new("L", big.size, 0)
        md = ImageDraw.Draw(mask)
        for poly in legs:
            md.polygon(poly, fill=int(255 * show))
        md.rectangle([0, 0, w * 4, int(h * 4 * 0.68)], fill=0)
        big = Image.composite(bg, big, mask)
    im = big.resize(SIZE, Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.6))
    pm = Image.new("L", SIZE, 0)
    pdw = ImageDraw.Draw(pm)
    pdw.rectangle([w * 0.3, h * 0.2, w * 0.7, h * 0.5], fill=4)
    for k, poly in enumerate(leg_polygons(w, h)):
        pdw.polygon(poly, fill=12 + k)
    return im, np.asarray(pm)


def with_skin(image, parts_arr, skin=SKIN):
    """顔と両腕を肌の色で足した絵と部位分け（本物の部位分けにある 11・14・15 の所）"""
    im = image.copy()
    pm = Image.fromarray(np.array(parts_arr))
    d, pdw = ImageDraw.Draw(im), ImageDraw.Draw(pm)
    w, h = im.size
    for box, lab in (([w * 0.42, h * 0.05, w * 0.58, h * 0.19], 11), ([w * 0.22, h * 0.22, w * 0.28, h * 0.48], 14),
                     ([w * 0.72, h * 0.22, w * 0.78, h * 0.48], 15)):
        d.ellipse(box, fill=skin)
        pdw.ellipse(box, fill=lab)
    return im, np.asarray(pm)


def stair_line(image, parts_arr, box):
    """前の版の直し（部位分けの 2 値の縁の 1 画素を out*0.42-6 にする）。門が拾うかを見るための再現"""
    from scipy import ndimage
    p = np.asarray(parts_arr)
    leg = np.isin(p, pf.LEGS)
    edge = leg & ~ndimage.binary_erosion(leg) & ndimage.binary_dilation(p == pf.BACKGROUND)
    x0, y0, x1, y1 = box
    sel = np.zeros(p.shape, bool)
    sel[y0:y1, x0:x1] = True
    a = np.asarray(image).astype(np.float32)
    a[edge & sel] = np.clip(a[edge & sel] * 0.42 - 6, 0, 255)
    return Image.fromarray(a.round().astype(np.uint8))


def darkened(before, after, by=60):
    a = np.asarray(before).astype(int).mean(2)
    b = np.asarray(after).astype(int).mean(2)
    return int(((a - b) >= by).sum())


class SeeThroughReadingTest(unittest.TestCase):
    def test_a_skin_colored_leg_before_a_near_colored_wall_is_not_see_through(self):
        """本物の回の影の工程の絵（B-150）と同じ形。脚は顔と腕と同じ肌の色で塗られていて、壁の色との差は 33 ほど、輪郭線は無い。
        直す前の物差しは縦 300 画素ほどを透けと読み、直しが空振りして回が終わらなかった"""
        im, parts = with_skin(*painted())
        got = pf.see_through(im, parts)
        self.assertTrue(got["readable"], got)
        self.assertFalse(got["bad"], got)

    def test_a2_see_through_is_still_read_when_face_and_arms_are_there(self):
        """顔と腕のある絵でも、脚の色が壁の色へ寄った透け（薄い 0.35 も、模様のある壁も）は、直す前と同じく透けと読む"""
        for kw in (dict(show=0.35), dict(show=0.7), dict(show=0.7, wall=(120, 140, 200)),
                   dict(show=0.7, wall=(230, 230, 225), brick=True), dict(show=0.35, stripes=True),
                   dict(show=0.35, dots=True), dict(show=0.5, dots=True)):
            with self.subTest(**kw):
                im, parts = with_skin(*painted(ghost=True, **kw))
                self.assertTrue(pf.see_through(im, parts)["bad"], pf.see_through(im, parts))

    def test_b_background_lines_through_the_leg_are_see_through(self):
        im, parts = painted(stripes=True, ghost=True)
        got = pf.see_through(im, parts)
        self.assertTrue(got["bad"], got)
        clean, _p = painted(stripes=True, ghost=False)   # 同じ模様の壁でも、脚が透けていなければ透けにしない
        self.assertFalse(pf.see_through(clean, parts)["bad"])

    def test_b2_faint_see_through_over_a_pattern_is_still_read(self):
        """背景が 3〜5 割しか見えない薄い透けでも、背景の模様が脚の中に続いていれば透けと読む。0.1.134 の物差しは
        読めている。薄い透けの模様の強さは背景の約 0.35 倍で、ぼけでさらに下がるので、模様の続きを 0.35 倍以上で見る
        物差しに変えると見逃した（横縞で 0.35、水玉で 0.35 と 0.5。0.1.135 には入れていない試み）。人の目では一目で透けている"""
        for kw in (dict(stripes=True, show=0.35), dict(dots=True, show=0.35), dict(dots=True, show=0.5)):
            with self.subTest(**kw):
                im, parts = painted(ghost=True, **kw)
                self.assertTrue(pf.see_through(im, parts)["bad"], pf.see_through(im, parts))
                clean, _p = painted(ghost=False, **kw)   # 同じ模様の壁でも、透けていない脚は透けにしない
                self.assertFalse(pf.see_through(clean, parts)["bad"])

    def test_b3_leg_melting_into_a_plain_or_sparse_wall_is_read(self):
        """背景が 7 割見える透けで、脚の色が壁の色へ溶けている絵は、模様の無い壁（色の差が 25〜45 になる）でも、
        細い目地のまばらなレンガの壁（模様の強さが模様の境に届かない）でも透けと読む。0.1.134 の物差しは読めている。
        物差しを変えた試み（0.1.135 には入れていない）では読めなくなった（合成の 128 枚で 9 枚）。人の目では一目で透けている。
        同じ壁の前の透けていない脚は透けにしない"""
        for kw in (dict(wall=(120, 140, 200)), dict(wall=(230, 230, 225)), dict(wall=(120, 140, 200), brick=True),
                   dict(wall=(230, 230, 225), brick=True)):
            with self.subTest(**kw):
                im, parts = painted(ghost=True, show=0.7, **kw)
                got = pf.see_through(im, parts)
                self.assertTrue(got["bad"], got)
                clean, _p = painted(ghost=False, **kw)
                self.assertFalse(pf.see_through(clean, parts)["bad"])


class StrongLineOutlineTest(unittest.TestCase):
    def test_d_outline_is_smooth_not_stairs(self):
        im, parts = painted(stripes=True, ghost=True)
        box = pf.see_through(im, parts)["box"]
        fixed, n = pt.outline_legs(im, [box], parts)
        self.assertGreater(n, 0)
        self.assertFalse(pf.see_through(fixed, parts)["bad"])   # 線を戻せば透けは直る
        before, after, old = pd.dirt(im)["thin"], pd.dirt(fixed)["thin"], pd.dirt(stair_line(im, parts, box))["thin"]
        self.assertLess(after - before, (old - before) / 3, (before, after, old))   # 1 画素の硬い線（階段）が前の版の 3 分の 1 未満
        self.assertEqual(pd.admit(im, fixed)[1], [])   # 門を通る

    def test_nothing_outside_the_box_changes(self):
        im, parts = painted(stripes=True, ghost=True)
        box = pf.see_through(im, parts)["box"]
        fixed, _n = pt.outline_legs(im, [box], parts)
        a, b = np.asarray(im).astype(int), np.asarray(fixed).astype(int)
        x0, y0, x1, y1 = box
        outside = np.ones(a.shape[:2], bool)
        outside[y0:y1, x0:x1] = False
        self.assertTrue((a[outside] == b[outside]).all())


class GateTest(unittest.TestCase):
    def test_e_gate_refuses_stair_line(self):
        im, parts = painted()
        w, h = SIZE
        box = (0, int(h * 0.5), w, int(h * 0.92))
        stairs = stair_line(im, parts, box)
        self.assertGreater(darkened(im, stairs), 300)   # 再現: 前の直しは脚の縁を大きく暗くする
        out, why, _n = pd.admit(im, stairs)
        self.assertIs(out, im)
        self.assertTrue(any("階段の細い線" in x for x in why), why)

    def test_gate_does_not_compare_thin_on_line_pictures(self):
        before = {"line": True, "thin": 10}
        after = {"line": True, "thin": 5000}
        self.assertEqual(pd.worse(before, after), [])


def flow(prompt):
    """透けた脚の場面を描かせ、仕上げの透けの直しが何をしたかを返す"""
    from tests.test_see_through_fix import ScenePainter, make_checks, scene
    from tests import test_see_through_fix as stf

    class P(ScenePainter):
        pass
    P.scene = staticmethod(lambda size: scene(size, ghost=True)[0])
    calls = []
    real = pt.outline_legs

    def spy(image, boxes, parts_arr=None):
        calls.append(boxes)
        return real(image, boxes, parts_arr)
    stf.setUpModule()
    try:
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(pt, "lines", return_value={"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "parts", side_effect=lambda image: scene(image.size, ghost=True)[1]), \
                mock.patch.object(pt, "outline_legs", side_effect=spy):
            got = phases.draw(P(), prompt, 5, (64, 96), Path(d) / "k", say=lambda m: None, checks=make_checks())
    finally:
        stf.tearDownModule()
    return got, calls


class MendStyleTest(unittest.TestCase):
    def test_c_no_outline_drawn_for_painted_style(self):
        got, calls = flow("1girl, red scarf")
        self.assertEqual(len(got["phases"]), len(phases.PHASES))   # 完走した
        self.assertEqual(calls, [], "線を強調しない画風で、脚の縁に輪郭線を描き足した")
        mends = [m for row in got["history"] for m in row["mends"] if m["item"] == "透け"]
        self.assertTrue(mends, "透けの直し（囲みの描き直し）が走っていない")

    def test_strong_line_style_draws_outline(self):
        got, calls = flow("1girl, red scarf, manga")
        self.assertEqual(len(got["phases"]), len(phases.PHASES))
        self.assertTrue(calls, "線を強調する画風で、透けの直しが輪郭線を戻していない")


if __name__ == "__main__":
    unittest.main()
