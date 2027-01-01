"""Pro の色・影のレイヤーの試験（#406 トーン、#407 落ち影、#438 影とハイライトの色、#440 縦の線の縁）。

確かめること:
- 影のレイヤーの手本は、下の色みのまま手本の明るさまで暗くした色（影は明るさだけの膜。B-376）、ハイライトは手本の色そのもの
  （成分ごとに切り詰めた、手本にも下塗りにも無い色にしない）
- 線の芯の色を縁へ引き継ぐのは、横の線でも縦の線でも同じ（縦の線の左右の縁が色の手本に残らない）
- 影の工程の、主役の外へ落ちた影は「落ち影」の別のレイヤー、頼みのトーンは「トーン」の別のレイヤーに分かれる
- トーンを入れたかは、絵が変わったかで決める（見張りが柄を戻したら入れていない）
"""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PIL import Image

from atelier.paint import pro_layers as pro


def _flat(rgb, size=(40, 30)):
    return Image.new("RGB", size, rgb)


class ShadeColorTest(unittest.TestCase):
    """#438: 下地 (200,120,40) に影・黄の光を置く。影は下の色みのまま、光は手本の色のまま届く"""

    def test_shadow_is_dark_only_and_keeps_the_hue_below(self):
        """影は黒い膜 1 枚。明るさは手本と同じになり、3 色の比は下の色と同じまま（影のレイヤーに色を描かない）"""
        below, w8 = np.array([200, 120, 40], float), np.array([0.299, 0.587, 0.114])
        for shadow in ((60, 110, 170), (60, 60, 60)):
            got = np.asarray(pro.layer_target("影", _flat(shadow), _flat((200, 120, 40))))[15, 20].astype(float)
            self.assertLess(abs(got @ w8 - np.array(shadow) @ w8), 1)
            self.assertLessEqual(np.abs(got - below * (got @ w8) / (below @ w8)).max(), 1)

    def test_highlight_keeps_reference_hue(self):
        got = np.asarray(pro.layer_target("ハイライト", _flat((240, 220, 15)), _flat((200, 120, 40))))
        self.assertEqual(tuple(got[15, 20]), (240, 220, 15))

    def test_lighter_pixel_is_not_put_on_shadow_layer(self):
        # 影の所でも、下より明るい画素は下の色のまま（影のレイヤーは暗くするだけ）
        pic = np.full((30, 40, 3), 60, np.uint8)
        pic[15, 20] = (250, 250, 250)
        got = np.asarray(pro.layer_target("影", Image.fromarray(pic), _flat((200, 120, 40))))
        self.assertEqual(tuple(got[15, 20]), (200, 120, 40))
        self.assertLess(abs(got[5, 5] @ np.array([0.299, 0.587, 0.114]) - 60), 1)


class InkCoreEdgeTest(unittest.TestCase):
    """#440: 透明の所が黒 (0,0,0) の清書に 1 画素の青い線。手本の同じ青の縁が、向きによらず面の色で埋まる"""

    BLUE = (0, 0, 190)
    RED = (220, 60, 60)

    def _run(self, vertical: bool):
        from atelier.app.window.image_convert import qimage_from_pil
        from atelier.app.window.pro_tool_draw import ProToolDrawMixin
        from atelier.paint.canvas import Layer
        n = 21
        rgba = np.zeros((n, n, 4), np.uint8)
        pic = np.zeros((n, n, 3), np.uint8)
        pic[:] = self.RED
        if vertical:
            rgba[3:18, 10] = (*self.BLUE, 255)
            pic[3:18, 9:12] = self.BLUE   # 線と左右の縁
        else:
            rgba[10, 3:18] = (*self.BLUE, 255)
            pic[9:12, 3:18] = self.BLUE   # 線と上下の縁
        layer = Layer("清書", qimage_from_pil(Image.fromarray(rgba, "RGBA")))

        class Fake(ProToolDrawMixin):
            def _run_layers(self):
                return {"清書": layer}

        got = Fake()._ink_core()
        self.assertIsNotNone(got)
        out = np.asarray(pro.fill_under_lines(Image.fromarray(pic), got[0], ink_rgb=got[1]))
        return int((np.abs(out.astype(int) - self.BLUE).max(axis=2) <= 10).sum())

    def test_horizontal_line_edges_are_filled(self):
        self.assertEqual(self._run(vertical=False), 0)

    def test_vertical_line_edges_are_filled(self):
        self.assertEqual(self._run(vertical=True), 0, "縦の線の左右の縁が、色の手本に線の色のまま残った")


class SplitLayersTest(unittest.TestCase):
    """#406・#407: 落ち影とトーンは、工程の表を変えずに別のレイヤーとして置く"""

    def test_split_layers_sit_above_their_phase(self):
        k = pro.KINDS
        self.assertEqual(k.index("落ち影"), k.index("影") + 1)
        self.assertEqual(k.index("トーン"), k.index("仕上げ") + 1)
        self.assertLess(pro.rank("影（直し）"), pro.rank("落ち影"))
        self.assertLess(pro.rank("トーン"), pro.rank(pro.OVERLAY))
        self.assertEqual(pro.FINAL, "仕上げ")
        self.assertEqual(pro.TOOL_OF["落ち影"], "brush")
        self.assertEqual(pro.TOOL_OF["トーン"], "brush")
        self.assertIn("落ち影", pro.COLOR_KINDS)
        self.assertEqual(pro.kind_of({"layer": "落ち影", "phase": "影"}), "落ち影")
        from atelier.ai import pro_design
        self.assertNotIn("落ち影", [p.layer for p in pro_design.PHASES], "工程の表（利用者の決めた工程）は変えない")

    def _object_and_floor(self):
        """160×100 の RGB 200 の絵。主役（物）と床に、それぞれ暗い所を持つ影の工程の絵"""
        before = np.full((100, 160, 3), 200, np.uint8)
        after = before.copy()
        after[30:50, 40:60] = 81    # 物の上の陰
        after[80:90, 70:110] = 81   # 床に落ちた影
        subject = np.zeros((100, 160), bool)
        subject[20:70, 30:70] = True
        return Image.fromarray(before), Image.fromarray(after), subject

    def test_cast_shadow_goes_to_its_own_layer(self):
        from atelier.ai import light_steps
        before, after, subject = self._object_and_floor()
        cast = light_steps.cast_part(before, after, subject)
        self.assertIsNotNone(cast)
        self.assertTrue(cast[85, 90])
        self.assertFalse(cast[40, 50])
        form = np.asarray(pro.split_off(after, cast, before))
        self.assertEqual(int(form[40, 50, 0]), 81, "物の上の陰は影のレイヤーに残す")
        self.assertEqual(int(form[85, 90, 0]), 200, "床の落ち影は影のレイヤーに入れない")
        # 影のレイヤー（form を描いた見え方）の上の落ち影のレイヤーは、床の影だけを持つ
        below = Image.fromarray(form)
        cast_layer = np.asarray(pro.paint_layer(pro.layer_target("落ち影", after, below), below))
        self.assertEqual(int(cast_layer[85, 90, 3]), 255)
        self.assertEqual(int(cast_layer[40, 50, 3]), 0)
        self.assertEqual(int(cast_layer[5, 5, 3]), 0)
        # 片方を隠しても、もう片方の画素は残る（別のレイヤー）。重ねた見え方は工程の絵と同じ
        top = Image.alpha_composite(below.convert("RGBA"), Image.fromarray(cast_layer, "RGBA"))
        self.assertTrue((np.asarray(top.convert("RGB")) == np.asarray(after)).all())

    def test_no_subject_means_no_split(self):
        from atelier.ai import light_steps
        before, after, _subject = self._object_and_floor()
        self.assertIsNone(light_steps.cast_part(before, after, None))

    def test_tone_goes_to_its_own_layer(self):
        under = Image.new("RGB", (40, 30), (180, 180, 180))
        toned = np.asarray(under).copy()
        toned[10:20:2, 10:30:2] = 40
        toned = Image.fromarray(toned)
        moved = (np.asarray(toned) != np.asarray(under)).any(axis=2)
        finish = pro.split_off(toned, moved, under)
        self.assertEqual(finish.tobytes(), under.tobytes(), "トーンを仕上げのレイヤーに入れない")
        tone_layer = np.asarray(pro.paint_layer(pro.layer_target("トーン", toned, finish), finish))
        self.assertEqual(int((tone_layer[..., 3] > 0).sum()), int(moved.sum()))


class ToneFlagTest(unittest.TestCase):
    """#406: 線と顔の見張りが柄を全部戻したら、トーンは入れていない（後の検品を省かない）"""

    def _lit(self):
        return {"readable": True, "dir": (-1, -1)}

    def test_rejected_tone_is_not_applied(self):
        from atelier.ai import phase_tools as pt
        from atelier.ai import phases
        img = Image.new("RGB", (64, 64), (200, 200, 200))
        old_mask, old_keep = pt.shadow_side_mask, pt.keep_clean
        pt.shadow_side_mask = lambda image, lit: Image.new("L", image.size, 255)
        pt.keep_clean = lambda a, b, face=None: a.copy()   # 見張りが元の絵を返す（模擬）
        try:
            out, applied = phases.tone_onto(img, "網点", self._lit())
        finally:
            pt.shadow_side_mask, pt.keep_clean = old_mask, old_keep
        self.assertFalse(applied)
        self.assertEqual(out.tobytes(), img.tobytes())

    def test_kept_tone_is_applied(self):
        from atelier.ai import phase_tools as pt
        from atelier.ai import phases
        img = Image.new("RGB", (64, 64), (200, 200, 200))
        old_mask = pt.shadow_side_mask
        pt.shadow_side_mask = lambda image, lit: Image.new("L", image.size, 255)
        try:
            out, applied = phases.tone_onto(img, "網点", self._lit())
        finally:
            pt.shadow_side_mask = old_mask
        self.assertTrue(applied)
        self.assertNotEqual(out.tobytes(), img.tobytes())

    def test_unasked_tone_is_not_drawn(self):
        from atelier.ai import phases
        img = Image.new("RGB", (64, 64), (200, 200, 200))
        self.assertEqual(phases.tone_onto(img, "girl", self._lit()), (img, False))

    def test_light_ground_in_a_narrow_gap_is_not_a_shine(self):
        """暗い物の間に細く入った背景を、小さな照りとみて暗い色で埋めない。暗い物の中の照りは、照りとみる"""
        from atelier.paint import undercoat
        rgb = np.full((240, 240, 3), 230, np.uint8)
        rgb[100:, 60:110] = rgb[100:, 118:170] = (20, 24, 40)   # 間の 8 画素は背景の続き
        rgb[150:156, 80:88] = 250
        mark = undercoat._marks(rgb)
        self.assertFalse(mark[90:, 112:116].any(), "背景の切れ込みを照りとみた")
        self.assertTrue(mark[152, 84], "暗い物の中の照りを見つけない")

    def test_color_that_the_stage_aims_at_is_not_a_bleed(self):
        """行き先のとおりに塗った小さな色を、はみ出しとみて消さない。行き先に無い色は、はみ出しとみる"""
        from atelier.ai import phase_tools as pt
        aim = np.full((200, 200, 3), 255, np.uint8)
        aim[60:140, 60:140] = (90, 60, 50)
        aim[40:50, 150:160] = (200, 60, 40)
        got = aim.copy()
        got[150:160, 40:50] = (200, 60, 40)
        boxes = pt.bleed(Image.fromarray(got), Image.fromarray(aim))["boxes"]
        self.assertEqual([(40, 150, 50, 160)], [tuple(b) for b in boxes])

    def test_ear_between_dark_hair_is_not_a_shine(self):
        """髪の間の耳を照りとみて、下塗りを髪の色で埋めない。同じ所の白い照りは、下塗りでは描かない"""
        from atelier.paint import undercoat
        for color, kept in (((238, 201, 197), True), ((250, 250, 252), False)):
            im = np.full((700, 700, 3), (52, 40, 58), np.uint8)
            im[240:254, 240:248] = color
            mark = undercoat._marks(im)[244:252, 242:246]
            self.assertEqual(kept, not mark.any(), color)

    def test_painted_background_is_not_darkened(self):
        """背景を塗った絵では、主役を際立たせる直しが背景と服をまだらに暗くしない"""
        from atelier.ai import phase_tools as pt
        im = np.zeros((160, 120, 3), np.uint8) + np.linspace(190, 130, 160, dtype=np.uint8)[:, None, None]
        im[30:140, 40:80] = (150, 120, 105)
        self.assertFalse(pt.prominence_fix(Image.fromarray(im))[1])

    def test_wide_face_gets_its_own_color(self):
        """広い面の筆の色は、縁にわずかに混ざった隣の色にも、足し算の桁にも引かれない（1 本目から行き先の色で塗る）"""
        from atelier.paint import coats
        goal = np.full((1000, 1200, 3), (190, 215, 240), np.uint8)
        goal[400:600, 400:800] = (220, 60, 60)
        goal[398:400, 398:802] = goal[600:602, 398:802] = (211, 107, 115)
        now = np.where((goal == (220, 60, 60)).all(2)[..., None], goal, 255).astype(np.uint8)
        first = next(coats.plan("film", now, np.zeros((1000, 1200, 4), np.uint8), goal))
        self.assertEqual((190, 215, 240), first.color)

    def test_shade_does_not_chase_grain(self):
        """影の工程は、目に見えない明るさの粒を 1 つずつ拾わない（影の無い所に筆を入れず、影の面は長いストロークで塗る）"""
        from atelier.paint import coats
        rng = np.random.default_rng(1)
        base = np.full((300, 400, 3), 200.0)
        now = np.clip(base + rng.integers(-3, 4, base.shape), 0, 255).astype(np.uint8)
        base[:, 200:] *= 0.7
        goal = np.clip(base + rng.integers(-5, 6, base.shape), 0, 255).astype(np.uint8)
        layer = np.zeros((300, 400, 4), np.uint8)
        lines = [q for p in coats.plan("light", now, layer, goal) for q in p.lines]
        self.assertLess(len(lines), 700)   # 粒を追うと、この大きさで数千本になる
        self.assertLess(np.count_nonzero(layer[:, :190, 3]), 0.06 * 190 * 300)
        got = coats.seen(now.astype(np.float32), layer)[:, 210:].mean()
        self.assertLess(abs(got - 140), 2)

    def test_depth_is_the_same_as_measuring_the_whole_face(self):
        """1 列引くたびに変わった所だけを測り直す深さは、面の全体を測り直した深さと同じ"""
        from scipy import ndimage
        from atelier.paint import coats
        rng = np.random.default_rng(2)
        part = ndimage.gaussian_filter(rng.normal(size=(120, 150)), 8) > -0.02
        deep = ndimage.distance_transform_edt(np.pad(part, 1))[1:-1, 1:-1]
        for _ in range(25):
            y, x = rng.integers(0, 120), rng.integers(0, 150)
            yy, xx = np.mgrid[y - 5:y + 6, x - 5:x + 6]
            coats._shallower(part, deep, float(deep.max()), yy.ravel(), xx.ravel())
            np.testing.assert_array_equal(ndimage.distance_transform_edt(np.pad(part, 1))[1:-1, 1:-1], deep)


if __name__ == "__main__":
    unittest.main()
