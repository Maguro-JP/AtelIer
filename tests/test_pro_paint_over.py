"""Pro の塗り以降（下塗り・細部・影・明暗・ハイライト・仕上げ）は、上から塗り重ねて直すだけにする（B-830・B-831・B-832）。

前は、下塗りの計算が平らにした手を模型で描き直して別の手にし、線だけの絵へ戻して塗り直し、元の絵の手に直った明暗を
「新しい崩れ」として捨てて平らな手へ戻した。元の絵をそのまま塗る Plus には無い壊れ方だった。確かめること:
- 元の絵と同じになった手を、読みの揺れで捨てない
- 工程の計算で崩れた手・消えた物は、線だけの絵にも前の絵にも戻さず、模型も呼ばず、元の絵の色で 1 回塗り重ねて直る
- 指 1 本・目のような小さい所が消えても、検品が読めたかに関わらず、その工程で元の絵の形に戻る（B-833）
- 影・明暗・ハイライトの計算が、手・足・顔の囲みの外の物を潰しても、その工程の絵に出さない（B-836）
- 明暗から後で塗り重ねた所に、色の段（縞）を残さない（B-835）
- 仕上げの計算（手本合わせ、画風の筆）が形を潰しても、検品が読めたかに関わらず、潰した所だけ元の絵の形に戻る。良い筆は残す（B-837）
- 色をならす道具が広く変えた絵でも、潰れた所は全部戻る。赤ペンなどの直しを守るために塗り重ねない所は、残った崩れに出す（B-841）
- 頼まれた網点の点が乗った手を崩れと読んで、手の囲みの網点だけを消さない（B-842）
- 元の絵で見つかっていた手が見つからなくなっても、直ったことにして残った崩れから消さない（B-837）
- 前の版（0.2.24）で止めた途中保存に残る、手本の画素へ戻す直しと模型の描き直しを、線画を貼らず模型も呼ばずに続ける（B-838）
- 元の絵にもある崩れは、隠さずに残った崩れとして 1 回だけ数え、直しの回を足さずに描き終わる
"""
import gzip
import json
import os
import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import base_paint, finish_recipes, light_steps, phase_dirt, phase_tools as pt, phases, reference_restore, scene_strokes  # noqa: E402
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

    def test_a_part_crushed_by_a_light_stage_never_shows_even_outside_the_known_boxes(self):
        """顔の囲みを取れない絵の目や、囲みの外の小物。検品は崩れなしと読む。影・明暗・ハイライトのどれで潰れても、その工程で直る"""
        gone, body = (30, 40, 38, 50), light_steps.from_reference
        for stage in ("影", "明暗", "ハイライト"):
            with self.subTest(stage=stage):
                hits = []

                def crush(img, ref, kind, *a, **kw):
                    out, n = body(img, ref, kind, *a, **kw)
                    if kind == stage:
                        hits.append(kind)
                        out = out.copy()
                        out.paste(RED, gone)
                    return out, n

                with patch.object(light_steps, "from_reference", side_effect=crush):
                    got, painter, said, pics, _layer = run(Clean, "red apple")
                self.assertTrue(hits)
                self.assert_painted_over(painter, said)
                self.assertTrue(any(f"「{stage}」の計算でつぶれた所" in m for m in said))
                for name, picture in [*pics.items(), ("最後", got["image"])]:
                    self.assertFalse((np.asarray(picture.convert("RGB").crop(gone)) == RED).all(axis=2).any(), name)

    def test_a_late_repaint_leaves_no_steps_of_color(self):
        """なだらかな面を明暗の工程がぼかして潰した絵。段に分けた色と、塗った所の縁に残した差は、後の工程がならさず縞で残った"""
        y, x = np.mgrid[0:80, 0:80]
        src = np.stack([200 + x * .5, 150 + y * .6, 120 + (x + y) * .3], axis=2)
        dent = 40 * np.exp(-((x - 40) ** 2 + (y - 40) ** 2) / 200.0)   # 縁へ向かって 0 になる、なだらかな潰れ
        ref = Image.fromarray(src.astype(np.uint8), "RGB")
        entry = Image.fromarray((src - 1).astype(np.uint8), "RGB")
        now = Image.fromarray(np.clip(src - dent[..., None], 0, 255).astype(np.uint8), "RGB")
        area = base_paint.pushed_away(entry, now, ref)
        out, _px = base_paint.repaint(now, ref, area=area, fine=True)
        self.assertLessEqual(np.abs(np.asarray(out, int) - np.asarray(ref, int)).max(), base_paint.NEAR)
        self.assertIsNone(base_paint.pushed_away(entry, out, ref))
        self.assertIsNone(base_paint.pushed_away(now, out, ref))   # 元の絵へ近づいた絵は、壊れた所に数えない

    def test_a_shape_crushed_by_the_reference_match_of_the_finish_comes_back(self):
        """手本合わせの出力で、囲みの外の形を潰す。検品は崩れなしと読む"""
        gone, body, hits = (22, 30, 42, 50), reference_restore.toward_reference, []

        def crush(ref, img, **kw):
            out, n = body(ref, img, **kw)
            hits.append(1)
            out = out.convert("RGB").copy()
            out.paste(RED, gone)
            return out, max(n, 1)

        with patch.object(reference_restore, "toward_reference", side_effect=crush):
            got, painter, said, _pics, _layer = run(Clean, "red apple", gate_open=True)
        self.assertTrue(hits)
        self.assert_painted_over(painter, said)
        self.assertTrue(any("「仕上げ」の計算（手本合わせ）でつぶれた所" in m for m in said))
        self.assertFalse((np.asarray(got["image"].convert("RGB").crop(gone)) == RED).all(axis=2).any())

    def crush_where_a_color_tool_worked(self, stage):
        """下塗りで斑点の道具が絵の広い範囲の色を変えたあと、stage の計算がその中の形を潰す。返すのは (結果, 描き手, 知らせ, 潰した所)"""
        wide, gone = (8, 20, 56, 80), (22, 30, 42, 50)
        light, match, worked, hits = light_steps.from_reference, reference_restore.toward_reference, [], []

        def spots(image, *_a, **_kw):
            return (None, 0) if worked else (Image.new("L", image.size, 255), 1)

        def tone(image, *_a, **_kw):
            worked.append(1)
            out = image.convert("RGB").copy()
            out.paste(out.crop(wide).point([min(255, v + 40) for v in range(256)] + [max(0, v - 40) for v in range(256)] * 2), wide)
            return out, Image.new("L", image.size, 255)

        def crushed(out, name):
            if name != stage:
                return out
            hits.append(1)
            out = out.convert("RGB").copy()
            out.paste(RED, gone)
            return out

        def lit(img, ref, kind, *a, **kw):
            out, n = light(img, ref, kind, *a, **kw)
            return crushed(out, kind), n

        def matched(ref, img, **kw):
            out, n = match(ref, img, **kw)
            return crushed(out, "仕上げ"), max(n, 1)

        with patch.object(pt, "new_blotch_mask", side_effect=spots), patch.object(pt, "mend_blotches", side_effect=tone), \
                patch.object(light_steps, "from_reference", side_effect=lit), \
                patch.object(reference_restore, "toward_reference", side_effect=matched):
            got, painter, said, _pics, _layer = run(Clean, "red apple", gate_open=True)
        self.assertTrue(worked and hits, "色の道具か、潰す計算が動いていない")
        self.assertFalse([m for m in said if "直す前の絵に戻します" in m], "色の道具の直しが残っていない")
        self.assertEqual(painter.late, [])
        return got, painter, said, gone

    def test_a_shape_crushed_where_a_color_tool_worked_comes_back_whole(self):
        """色をならす道具の跡を守る所に入れると、潰れた所が残り、残った崩れにも出なかった（B-841）"""
        for stage in ("影", "明暗", "ハイライト", "仕上げ"):
            with self.subTest(stage=stage):
                got, painter, said, gone = self.crush_where_a_color_tool_worked(stage)
                self.assert_painted_over(painter, said)
                self.assertFalse((np.asarray(got["image"].convert("RGB").crop(gone)) == RED).all(axis=2).any())
                self.assertFalse([f for f in got["left"] if "つぶれた所" in str(f)], got["left"])

    def test_a_crushed_place_kept_for_a_repair_is_reported(self):
        """直しの跡がまだ絵に残っている所は塗り重ねない。潰れたまま残るので、残った崩れに出す"""
        for stage in ("ハイライト", "仕上げ"):
            with self.subTest(stage=stage), patch.object(phases, "COLOR_TOOLS", ()), \
                    patch.object(base_paint, "differs", side_effect=lambda image, _ref: np.ones((image.height, image.width), bool)):
                got, _painter, said, gone = self.crush_where_a_color_tool_worked(stage)
                self.assertTrue((np.asarray(got["image"].convert("RGB").crop(gone)) == RED).all(axis=2).any())
                self.assertEqual(sum("つぶれた所が残っている" in str(f) for f in got["left"]), 1, got["left"])

    def finish_with(self, checks, paint, prompt="1girl, waving, oil painting"):
        """画風の筆の段の 1 つを paint に替えて最後まで流す"""
        def finish(op, image, _source, **_kw):
            if op.key != "edges":
                return image, [], "not needed"
            out = image.convert("RGB").copy()
            paint(out)
            return out, [object()], None

        with patch.object(finish_recipes, "render_pass", side_effect=finish):
            return run(checks, prompt, gate_open=True)

    def test_a_brush_that_erases_lines_is_painted_over_and_a_good_brush_stays(self):
        gone, good = (20, 30, 44, 60), (2, 2, 14, 10)
        got, painter, said, _pics, _layer = self.finish_with(Clean, lambda out: (out.paste(RED, gone), out.paste((250, 240, 200), good)))
        self.assert_painted_over(painter, said)
        end = got["image"].convert("RGB")
        self.assertFalse((np.asarray(end.crop(gone)) == RED).all(axis=2).any())
        self.assertTrue((np.asarray(end.crop(good)) == (250, 240, 200)).all())   # 離れた所の筆は 1 画素も変えない

    def test_the_asked_tone_stays_on_a_hand(self):
        """点の乗った手を検品が崩れと読んでも、手は点を除いて読み直し、頼まれた網点を手の囲みだけ消さない"""
        dot = (40, 40, 40)

        def has_dots(image):
            return (np.asarray(image.convert("RGB").crop(BOX)) == dot).all(axis=2).any()

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                return dict(HAND) if has_dots(image) else dict(CLEAN_HAND)

        def tone(img, *_a):
            out = np.array(img.convert("RGB"))
            out[::4, ::4] = dot
            return Image.fromarray(out, "RGB"), True

        with patch.object(phases, "tone_onto", side_effect=tone):
            got, painter, said, _pics, _layer = run(Checks, "1girl, waving, halftone")
        self.assert_painted_over(painter, said)
        end = np.asarray(got["image"].convert("RGB"))[::4, ::4]
        self.assertEqual(int((end != dot).any(axis=2).sum()), 0, "頼まれた網点が消えた")
        self.assertFalse([f for f in got["left"] if "指" in str(f)], got["left"])

    def test_the_asked_tone_hides_no_repair_and_is_not_read_as_letters(self):
        """網点を入れる前に壊れていた手は、点を残して塗り重ねて直り、直した後は崩れと数えない。点の並びを崩れた文字と読んで埋めない"""
        from atelier.qc import picture_flaws
        dot, base, match = (40, 40, 40), {}, reference_restore.toward_reference

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                good = {**HAND, "bad": [], "hands": [{"box": list(BOX), "bad": [], "seen": True}]}
                if pt.line_like(image):
                    return good
                now = np.asarray(image.convert("RGB").crop(BOX), int)
                off = np.abs(now - base.setdefault("hand", now)).max(axis=2) > 20
                return dict(HAND) if off.sum() >= 3 else good

        def tone(img, *_a):
            out = np.array(img.convert("RGB"))
            out[::4, ::4] = dot
            return Image.fromarray(out, "RGB"), True

        def scratch(ref, img, **kw):   # 線 1 本だけの崩れ。計算の見張りは拾わず、手の検品だけが拾う
            out, n = match(ref, img, **kw)
            out = np.array(out.convert("RGB"))
            out[12, 12:28] = RED
            return Image.fromarray(out), max(n, 1)

        def letters(image):
            dots = (np.asarray(image.convert("RGB"))[::4, ::4] == dot).all(axis=2).any()
            return {"readable": True, "boxes": [[4, 40, 60, 90]] if dots else []}

        with patch.object(phases, "tone_onto", side_effect=tone), patch.object(picture_flaws, "stray_text", side_effect=letters), \
                patch.object(reference_restore, "toward_reference", side_effect=scratch):
            got, painter, _said, _pics, _layer = run(Checks, "1girl, waving, halftone")
        self.assertEqual(painter.late, [])
        end = np.asarray(got["image"].convert("RGB"))
        self.assertEqual(int((end[::4, ::4] != dot).any(axis=2).sum()), 0, "頼まれた網点が消えた")
        self.assertFalse((end == RED).all(axis=2).any(), "壊れた線が残った")
        self.assertFalse([f for f in got["left"] if "指" in str(f) or "文字" in str(f)], got["left"])

    def test_a_flawed_hand_that_can_no_longer_be_found_is_not_counted_as_fixed(self):
        spot = (BOX[0] + 3, BOX[1] + 3, BOX[0] + 5, BOX[1] + 5)
        for held in (False, True):   # 塗り重ねで元の絵の手に戻る回と、守る所（直しの跡）なので塗り重ねられない回
            with self.subTest(held=held):
                class Checks(Clean):
                    @staticmethod
                    def hands(image, prompt):
                        if pt.line_like(image) or image.convert("RGB").getpixel(spot[:2]) == RED:
                            return dict(CLEAN_HAND)
                        return dict(HAND)

                keep = patch.object(base_paint, "repaint", side_effect=lambda image, *_a, **_kw: (image, 0)) if held else nullcontext()
                with keep:
                    got, painter, said, _pics, _layer = self.finish_with(Checks, lambda out: out.paste(RED, spot))
                self.assertEqual(painter.late, [])
                self.assertTrue([f for f in got["left"] if "指が 6 本" in str(f)], got["left"])
                self.assertEqual(any(phases.LOST_PART in str(f) for f in got["left"]), held, got["left"])
                self.assertEqual(got["image"].convert("RGB").getpixel(spot[:2]) == RED, held)

    def test_a_drawing_paused_by_the_last_version_goes_on_without_ink_or_a_model(self):
        """0.2.24 で実際に止めた途中保存 2 つ。finish は「仕上げ／直す 手」（手本の画素へ戻す直し。線画の印が無い）、
        color は「下塗り／直す 手」（模型の描き直し）に入った所"""
        box = (20, 40, 44, 64)
        for name in ("finish", "color"):
            with self.subTest(name), TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                    patch.object(finish_recipes, "render_pass", side_effect=lambda op, image, *_a, **_kw: (image, [], "not needed")):
                (Path(d) / "paused").mkdir()
                raw = gzip.decompress((Path(__file__).parent / "fixtures" / "paused-0.2.24" / f"{name}.pickle.gz").read_bytes())
                (Path(d) / "paused" / "old.pickle").write_bytes(raw)
                saved = pause_keep.state("old")
                base = saved["st"]["base"]["image"].convert("RGB")
                at = saved["plan"]["steps"][saved["plan"]["pos"]]
                self.assertEqual((at["kind"], at["item"]), ("mend", "手"))

                class Checks(Clean):
                    @staticmethod
                    def hands(image, prompt):
                        bad = not pt.line_like(image) if name == "color" else image.convert("RGB").getpixel((32, 52)) == RED
                        flaws = ["指が 6 本"] if bad else []
                        return {"readable": True, "bad": [f"手 1: {f}" for f in flaws], "feet": [], "faces": [],
                                "hands": [{"box": list(box), "bad": flaws, "seen": True}]}

                painter, said = Painted(), []

                def say(m):
                    said.append(m)
                    if m.startswith("工程 ") and "「" in m:
                        painter.stage = m.split("「", 1)[1].split("／")[0].split("」")[0]
                    if pro_stop.EXTENDED in m:
                        painter.stop = True

                try:   # 途中保存の記録は、止めた機械の絵の道を持つ。pro_stop.draw はその絵を開くので使わない
                    phases.draw(painter, "1girl, waving, oil painting", 7, (64, 96), Path(d) / "k", checks=Checks,
                                prefer_quality=True, pause_key="old", resume=True, say=say)
                except Exception as e:   # noqa: BLE001  止めのボタンで止まったときだけ記録を読む
                    if type(e).__name__ != "Stopped":
                        raise
                left = json.loads((Path(d) / "k" / "progress.json").read_text(encoding="utf-8"))["left"]
                self.assertEqual(painter.late, [], "塗り以降で、形を模型で描き直した")
                last = Image.open(sorted((Path(d) / "k").glob("[0-9][0-9][0-9]-*.png"))[-1])   # 最後に描けた絵（直しの絵も含む）
                away = np.abs(np.asarray(last.convert("RGB").crop(box), int) - np.asarray(base.crop(box), int)).max(axis=2)
                self.assertLessEqual(away.max(), base_paint.STEP + base_paint.FAR)
                self.assertTrue(any("元の絵の色で塗り重ねています" in m for m in said), said[:8])
                self.assertEqual(bool([f for f in left if "指" in str(f)]), name == "color", left)   # 元の絵にもある崩れだけを残す

    def test_a_see_through_stroke_does_not_count_as_crushed(self):
        src = Image.new("RGB", (120, 120), (240, 205, 185))
        for x in range(20, 110, 15):
            ImageDraw.Draw(src).line((x, 10, x, 110), fill=(60, 40, 40), width=2)
        veil = Image.blend(src, Image.new("RGB", src.size, (90, 120, 160)), 0.4)
        self.assertIsNone(base_paint.crushed(src, veil, src))
        flat = src.copy()
        flat.paste((90, 120, 160), (30, 30, 70, 70))
        area = base_paint.crushed(src, flat, src)
        inside = np.zeros((120, 120), bool)
        inside[30:70, 30:70] = True
        self.assertTrue((area == inside).all())   # 潰した所の全部と、そこだけ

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
