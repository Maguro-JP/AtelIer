"""Pro の塗り以降（下塗り・細部・影・明暗・ハイライト・仕上げ）は、上から塗り重ねて直すだけにする（B-830・B-831・B-832）。

前は、下塗りの計算が平らにした手を模型で描き直して別の手にし、線だけの絵へ戻して塗り直し、元の絵の手に直った明暗を
「新しい崩れ」として捨てて平らな手へ戻した。元の絵をそのまま塗る Plus には無い壊れ方だった。確かめること:
- 元の絵と同じになった手を、読みの揺れで捨てない
- 工程の計算で崩れた手・消えた物は、線だけの絵にも前の絵にも戻さず、模型も呼ばず、元の絵の色で 1 回塗り重ねて直る
- 指 1 本・目のような小さい所が消えても、検品が読めたかに関わらず、その工程で元の絵の形に戻る（B-833）
- 元の絵にもある崩れは、隠さずに残った崩れとして 1 回だけ数え、直しの回を足さずに描き終わる
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import base_paint, finish_recipes, phase_dirt, phase_tools as pt, phases, scene_strokes  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import Clean, Rec  # noqa: E402
from tests.test_phases import CLEAN_HAND, HAND  # noqa: E402

RED = (221, 35, 41)
BOX = tuple(HAND["hands"][0]["box"])
COLOR = phases.NAMES[phases.NAMES.index("下塗り"):]
BACK = ("清書に戻します", "前の絵で進みます", "入り口の絵へ戻しました", "へ戻り、")


class Painted(Rec):
    """塗り以降で模型を呼んだ回数を数える描き手"""

    def __init__(self):
        super().__init__()
        self.stage, self.late = "", []

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        if self.stage in COLOR:
            self.late.append(self.stage)
        return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)


def run(checks, prompt="1girl, waving, red scarf", fill=None, gate_open=False, on_say=None):
    """Pro を最後まで流し、(結果, 描き手, 知らせ, 工程ごとの最後の絵, 下塗りのレイヤー) を返す"""
    painter, said, pics = Painted(), [], {}

    def say(m):
        said.append(m)
        if m.startswith("工程 ") and "「" in m:
            painter.stage = m.split("「", 1)[1].split("／")[0].split("」")[0]

    def seen(im):
        tag = im.info.get(phases.PHASE_TAG)
        if tag:
            pics[tag["phase"]] = im.convert("RGB").copy()

    body = scene_strokes.flat_color

    def flat(*a, **kw):
        out, n = body(*a, **kw)
        return (fill(out, a[0]), n) if fill else (out, n)

    def allow(before, after, **_):
        return after if after is not None else before, [], {}

    with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
            patch.object(scene_strokes, "flat_color", side_effect=flat):
        gate = patch.object(phase_dirt, "admit", side_effect=allow) if gate_open else None
        if gate:
            gate.start()
        try:
            got = pro_stop.draw(painter, prompt, 7, (64, 96), Path(d) / "k", checks=checks, prefer_quality=True,
                                pause_key="paint-over", say=say, on_preview=seen)
        finally:
            if gate:
                gate.stop()
        layer = sorted((Path(d) / "k").glob("layer-*-下塗り.png"))
        layer = Image.open(layer[-1]).convert("RGB").copy() if layer else None
    return got, painter, said, pics, layer


class ProPaintOverTest(unittest.TestCase):
    def assert_painted_over(self, painter, said):
        self.assertEqual(painter.late, [], "塗り以降で、形を模型で描き直した")
        self.assertEqual([m for m in said if any(b in m for b in BACK)], [])
        self.assertEqual(sum(m.startswith("工程 ") and "「下塗り／描く" in m for m in said), 1, "下塗りを塗り直した")
        self.assertTrue(any(m.startswith("工程 ") and "「仕上げ" in m for m in said), said[-5:])

    def test_a_stage_that_matches_the_source_is_not_thrown_away(self):
        """本物の回の読みの形: 元の絵の手は崩れなし、工程が平らにした手も崩れなしと読まれ、元の絵の手に直った明暗だけが
        「指を数えられない」と読まれた。前は明暗を捨て、平らな手（元の絵との差 1.8）へ戻した"""
        base = {}

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                if pt.line_like(image):
                    return dict(CLEAN_HAND)
                base.setdefault("im", image)
                good = {**HAND, "bad": [], "hands": [{"box": list(BOX), "bad": [], "seen": True}]}
                if image is base["im"]:
                    return good
                near = np.abs(np.asarray(image.crop(BOX), int) - np.asarray(base["im"].convert("RGB").crop(BOX), int)).max(axis=2)
                return dict(HAND) if near.mean() <= 6 else good

        def flatten(out, ref):   # 陰の 1 段だけ明るくつぶれた手。影と明暗の工程が元の絵へ寄せて直す
            part = np.asarray(ref.convert("RGB").crop(BOX), int)
            out.paste(Image.fromarray(np.clip(part + 14, 0, 255).astype(np.uint8)), BOX[:2])
            return out

        got, painter, said, pics, _layer = run(Checks, fill=flatten)
        self.assert_painted_over(painter, said)
        want = np.asarray(base["im"].convert("RGB").crop(BOX), int)
        for name in ("明暗", "仕上げ"):
            if name in pics:
                self.assertLess(np.abs(np.asarray(pics[name].crop(BOX), int) - want).mean(), 6, name)
        self.assertFalse([f for f in got["left"] if "指" in str(f)], got["left"])

    def test_a_hand_broken_by_the_underpaint_is_painted_over_once(self):
        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                broken = image.convert("RGB").getpixel(((BOX[0] + BOX[2]) // 2, (BOX[1] + BOX[3]) // 2)) == RED
                return dict(HAND) if broken else dict(CLEAN_HAND)

        got, painter, said, pics, layer = run(Checks, fill=lambda out, _ref: (out.paste(RED, BOX), out)[1])
        self.assert_painted_over(painter, said)
        self.assertEqual(sum("塗り重ねました" in m for m in said), 1, [m for m in said if "塗り重ね" in m])
        for picture in (pics["下塗り"], layer):   # 崩れた手は 1 度も見せず、レイヤーにも残さない
            self.assertFalse((np.asarray(picture.crop(BOX)) == RED).all(axis=2).any())
        self.assertFalse([f for f in got["left"] if "指" in str(f)], got["left"])

    def test_a_lost_object_is_painted_over_without_returning_to_the_ink(self):
        class Checks(Clean):
            @staticmethod
            def request(image, prompt):
                lost = image.convert("RGB").getpixel((18, 36)) == RED
                return {"readable": True, "missing": ["apple"] if lost else [], "extra": [], "read": {}}

        for prompt in ("red apple", "red apple, cel shading"):   # 線を強調しない画風と、する画風
            with self.subTest(prompt=prompt):
                got, painter, said, pics, layer = run(
                    Checks, prompt, gate_open=True, fill=lambda out, _ref: (out.paste(RED, (8, 24, 40, 60)), out)[1])
                self.assert_painted_over(painter, said)
                self.assertNotEqual(got["image"].convert("RGB").getpixel((18, 36)), RED)
                self.assertNotEqual(layer.getpixel((18, 36)), RED)
                self.assertFalse([f for f in got["left"] if "apple" in str(f)], got["left"])

    def test_a_flaw_the_source_already_has_is_counted_once_and_the_drawing_ends(self):
        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                return dict(CLEAN_HAND) if pt.line_like(image) else dict(HAND)

        got, painter, said, _pics, _layer = run(Checks)
        self.assert_painted_over(painter, said)
        self.assertEqual(sum("塗り重ねでは直らない崩れ" in m for m in said), 1, [m for m in said if "直ら" in m])
        fingers = [f for f in got["left"] if any(x in str(f) for x in HAND["bad"])]
        self.assertEqual(len(fingers), len(HAND["bad"]), got["left"])   # 隠さず、工程の数だけ重ねない
        self.assertFalse(got["complete"])

    def test_a_small_lost_part_comes_back_even_when_no_check_reads_it(self):
        """顔の囲みを取れない絵や、指が 1 本消えた手は、検品が崩れなしと読む。読みに頼らず、消えた形を色の差で見つける"""
        gone = (30, 40, 36, 47)
        got, painter, said, pics, layer = run(Clean, "red apple", fill=lambda out, _ref: (out.paste(RED, gone), out)[1])
        self.assert_painted_over(painter, said)
        for picture in (pics["下塗り"], layer, got["image"]):
            self.assertFalse((np.asarray(picture.convert("RGB").crop(gone)) == RED).all(axis=2).any())

    def test_damage_smaller_than_a_finger_is_read_and_fixed_in_the_finish(self):
        """仕上げの筆が手の囲みの 1% だけを壊した絵。前は「元の絵とほぼ同じ」として元の絵の読みに差し替え、崩れを隠した"""
        spot = (BOX[0] + 3, BOX[1] + 3, BOX[0] + 5, BOX[1] + 5)
        hits = []

        def finish(op, image, _source, **_kw):
            if op.key != "edges":
                return image, [], "not needed"
            out = image.convert("RGB").copy()
            out.paste(RED, spot)
            hits.append(op.key)
            return out, [object()], None

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                if image.convert("RGB").getpixel(spot[:2]) == RED:
                    return dict(HAND)
                return {**HAND, "bad": [], "hands": [{"box": list(BOX), "bad": [], "seen": True}]}

        with patch.object(finish_recipes, "render_pass", side_effect=finish):
            got, painter, said, _pics, _layer = run(Checks, "1girl, waving, oil painting", gate_open=True)
        self.assertTrue(hits)
        self.assert_painted_over(painter, said)
        self.assertNotEqual(got["image"].convert("RGB").getpixel(spot[:2]), RED)
        self.assertFalse([f for f in got["left"] if "指" in str(f)], got["left"])

    def test_one_missing_finger_is_not_the_same_picture(self):
        src = Image.new("RGB", (200, 200), (90, 120, 160))
        d = ImageDraw.Draw(src)
        for x in range(30, 170, 30):
            d.line((x, 20, x, 120), fill=(240, 205, 185), width=11)
        lost = src.copy()
        ImageDraw.Draw(lost).line((150, 20, 150, 60), fill=(90, 120, 160), width=11)
        box = (10, 10, 190, 190)
        self.assertLess((np.asarray(src) != np.asarray(lost)).any(axis=2).mean(), 0.02)
        self.assertFalse(base_paint.same_place(lost, src, box))
        area = base_paint.lost_places(lost, src, [box])
        back, _px = base_paint.repaint(lost, src, area=area)
        self.assertTrue(base_paint.same_place(back, src, box))
        self.assertIsNone(base_paint.lost_places(back, src, [box]))
        self.assertIsNone(base_paint.lost_places(lost, src, [box], skip=area))   # 直しや赤ペンで変えた所は、消えた形に数えない

    def test_repaint_only_moves_differing_pixels_toward_the_source(self):
        rng = np.random.default_rng(3)
        src = Image.fromarray(rng.integers(0, 256, (60, 40, 3), np.uint8), "RGB")
        now = np.asarray(src).copy()
        now[10:50, 10:30] = (90, 90, 90)
        now[:5] = (1, 2, 3)
        hold = np.zeros((60, 40), bool)
        hold[20:25, 12:20] = True
        image = Image.fromarray(now)
        self.assertFalse(base_paint.same_place(image, src, (10, 10, 30, 50)))
        out, px = base_paint.repaint(image, src, [(10, 10, 30, 50)], hold)
        a, b, c = (np.asarray(x, int) for x in (image, src, out))
        moved = (a != c).any(axis=2)
        self.assertEqual(px, int(moved.sum()))
        inside = np.zeros_like(moved)
        inside[10:50, 10:30] = True
        self.assertFalse((moved & (~inside | hold)).any())
        self.assertLessEqual(np.abs(c - b)[inside & ~hold].max(), base_paint.STEP + base_paint.FAR)
        self.assertTrue(base_paint.same_place(base_paint.repaint(image, src, [(10, 10, 30, 50)])[0], src, (10, 10, 30, 50)))
        self.assertEqual(base_paint.repaint(out, src, [(10, 10, 30, 50)], hold)[1], 0)   # 2 度掛けても変わらない


if __name__ == "__main__":
    unittest.main()
