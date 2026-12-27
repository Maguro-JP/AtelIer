"""Pro の途中の赤ペンの直し。囲みの中の見つけた崩れだけを道具で直し、直した所はそのあとの工程でも残る（B-839）。

塗り以降の計算は絵の全体を元の絵へ寄せる。前は今の絵だけを直していたので、元の絵にある黒いゴミを下塗りで消しても、影の工程で戻った。
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np
from PIL import Image,ImageDraw
from atelier.ai import phase_plan, phases, redpen_local
from atelier.ai.redpen_local import repair
from atelier.files import pause_keep
from tests import pro_stop
from tests.test_phase_tools import Clean, Rec

class ProRedPenLocalTest(unittest.TestCase):
    def test_edit_intersects_detected_dark_mark_and_aperture(self):
        canvas=Image.new("RGB",(120,100),"white")
        ImageDraw.Draw(canvas).rectangle((22,18,90,74),outline="black",width=3)
        ImageDraw.Draw(canvas).point((7,4),fill="black")
        ImageDraw.Draw(canvas).point((110,7),fill="black")
        aperture=Image.new("L",canvas.size)
        ImageDraw.Draw(aperture).rectangle((0,0,12,10),fill=255)
        mask=Image.new("L",canvas.size)
        ImageDraw.Draw(mask).point((7,4),fill=255)
        ImageDraw.Draw(mask).point((110,7),fill=255)
        with patch("atelier.ai.phase_tools.dust_mask",return_value=mask):
            fixed,label=repair(canvas,aperture,defects=["ゴミがある"])
        self.assertEqual(label,"ゴミ")
        self.assertEqual(fixed.getpixel((7,4)),(255,255,255))
        self.assertEqual(fixed.getpixel((110,7)),(0,0,0))
        self.assertEqual(fixed.crop((22,18,90,74)).tobytes(), canvas.crop((22,18,90,74)).tobytes())
    def test_unclassified_edit_leaves_entire_canvas(self):
        canvas=Image.new("RGB",(90,110),"black")
        fixed,label=repair(canvas,Image.new("L",canvas.size,255),defects=["指が多い"])
        self.assertIs(fixed,canvas)
        self.assertIsNone(label)


SIZE, DUST, PEN = (128, 192), (8, 8, 11, 11), (3, 3, 20, 20)
COLOR = phases.NAMES[phases.NAMES.index("下塗り"):]


class Dusty(Rec):
    """隅に黒いゴミのある元の絵を返す描き手"""

    def paint(self, *a, **kw):
        out = super().paint(*a, **kw).convert("RGB")
        ImageDraw.Draw(out).rectangle((DUST[0], DUST[1], DUST[2] - 1, DUST[3] - 1), fill="black")
        return out


class RedPenStaysTest(unittest.TestCase):
    def draw(self, stage, prompt, redo=False, dot=None, painter=Dusty, kind="ゴミ", spoil=None):
        """kind は直す崩れ。spoil は、赤ペンで直す前の絵を崩す関数。dot は、赤ペンで直す前の絵に置く黒い汚れの四角（元の絵には無い物）。
        stage を描いたあとで止め、赤ペンでゴミを囲んで再開する。返すのは (赤ペンのあとに窓へ届いた絵, 直す前と直した絵, 結果)"""
        at, initial, repair_, redone = phases.NAMES.index(stage), phase_plan.Plan.initial.__func__, redpen_local.repair, []
        shown, pair = [], []

        def with_ask(cls, *a, **kw):
            plan = initial(cls, *a, **kw)
            k = next(k for k, s in enumerate(plan.steps) if s["phase"] == at and s["kind"] == "draw") + 1
            plan.steps.insert(k, phase_plan.step("ask", at, kind, flaws=[f"{kind}がある"], why="試験"))
            return plan

        def fix(cur, *a, **kw):
            if dot:
                ImageDraw.Draw(cur).rectangle((dot[0], dot[1], dot[2] - 1, dot[3] - 1), fill=20 if cur.mode == "L" else (20, 20, 20))
            if spoil:
                spoil(cur, kw["reference"])
            out, name = repair_(cur, *a, **kw)
            self.assertEqual(name, kind)
            pair.append((cur, out))
            return out, name

        def seen(im):
            if pair and phases.PHASE_TAG in im.info:
                shown.append((im.info[phases.PHASE_TAG]["phase"], im.convert("RGB").copy()))

        def confirm(i, *_a):   # 直したあとに、その工程を初めから描き直す
            if redo and i == at and not redone:
                redone.append(i)
                return phases.REDO
            return None

        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(phase_plan.Plan, "initial", classmethod(with_ask)), patch.object(redpen_local, "repair", fix):
            pen = Image.new("L", SIZE)
            ImageDraw.Draw(pen).rectangle((PEN[0], PEN[1], PEN[2] - 1, PEN[3] - 1), fill=255)
            pen.save(Path(d) / "pen.png")
            kw = dict(checks=Clean, prefer_quality=True, pause_key="pen", on_preview=seen, confirm=confirm)
            self.assertTrue(pro_stop.draw(painter(), prompt, 7, SIZE, Path(d) / "k", **kw)["asked"])
            got = pro_stop.draw(painter(), prompt, 7, SIZE, Path(d) / "k", resume=True, answer=(phases.REDPEN, str(Path(d) / "pen.png")), **kw)
            self.under = Image.open(next((Path(d) / "k").glob("layer-*-下塗り.png"))).convert("RGB")   # 作業の置き場の下塗りのレイヤー
        self.assertEqual(redone, [at] if redo else [])
        self.assertEqual(len(pair), 1)
        return shown, pair[0], got

    def assert_gone(self, picture, where):
        """消した所が、すぐ外の色と同じか（紙の粒の揺れは許す）"""
        a = np.asarray(picture.convert("RGB"), int)
        x0, y0, x1, y1 = DUST
        around = a[y0:y1, PEN[2] + 2:PEN[2] + 5].reshape(-1, 3).mean(axis=0)
        self.assertLess(np.abs(a[y0:y1, x0:x1] - around).max(), 24, where)

    def test_a_mark_removed_while_painting_never_comes_back(self):
        for stage, prompt, redo in (("下塗り", "1girl, waving, red scarf", False), ("影", "red apple", True),
                                    ("仕上げ", "1girl, waving, red scarf, cel shading", False)):
            with self.subTest(stage=stage):
                shown, (before, after), got = self.draw(stage, prompt, redo)
                self.assertTrue(set(COLOR[COLOR.index(stage):]) - {"光源"} <= {name for name, _im in shown}, [n for n, _im in shown])
                for name, picture in [*shown, ("最後", got["image"])]:
                    self.assert_gone(picture, name)
                moved = (np.asarray(before.convert("RGB")) != np.asarray(after)).any(axis=2)
                moved[PEN[1]:PEN[3], PEN[0]:PEN[2]] = False
                self.assertFalse(moved.any())   # 囲みの外は 1 画素も変えない

    def test_a_mark_removed_from_the_lines_leaves_no_paper_in_the_paint(self):
        """清書の白い紙で消した黒い点は、色の付いた元の絵には無い物なので、塗った絵に紙の白を残さない"""
        class Dark(Rec):
            def paint(self, *a, **kw):
                out = super().paint(*a, **kw).convert("RGB")
                ImageDraw.Draw(out).rectangle((0, 0, 23, 23), fill=(50, 77, 97))
                return out

        _shown, _pair, got = self.draw("清書", "1girl, waving, red scarf", dot=DUST, painter=Dark)
        a = np.asarray(got["image"].convert("RGB"), int)[PEN[1]:PEN[3], PEN[0]:PEN[2]]
        self.assertLess(np.abs(a - (50, 77, 97)).max(), 24)

    def test_a_line_fix_reaches_the_source_only_where_the_source_has_the_mark(self):
        """線の絵の直しは、元の絵にも同じ物（1 画素のずれは許す）があるときだけ入れ、まわりの色で消す。髪のように続く線は消さない"""
        after = Image.new("RGB", (60, 40), "white")
        before = after.copy()
        before.paste((20, 20, 20), (30, 18, 33, 21))
        pen = Image.new("L", (60, 40))
        pen.paste(255, (22, 10, 42, 30))
        plain = np.repeat(np.tile(np.linspace(40, 90, 60), (40, 1))[..., None], 3, axis=2).astype(np.uint8) + np.uint8([0, 30, 50])
        strand = plain.copy() + np.uint8(90)
        strand[:, 30:33] = 30   # 上から下まで続く暗い髪
        for source in (plain, strand):
            im = Image.fromarray(source)
            self.assertIs(redpen_local.carry_source(im, before, after, pen), im)
        dusty = plain.copy()
        dusty[18:21, 31:34] = 0
        out = np.asarray(redpen_local.carry_source(Image.fromarray(dusty), before, after, pen), int)
        self.assertLess(np.abs(out - plain).max(), 12)
        changed = (out != dusty).any(axis=2)
        changed[10:30, 22:42] = False
        self.assertFalse(changed.any())

    def test_a_paint_fix_leaves_the_lines_as_lines(self):
        """塗った絵で消したゴミは、清書に同じ点があるときだけ紙の白で消す。通っている線に肌の色を置かない"""
        after = Image.new("RGB", (60, 40), (240, 200, 185))
        before = after.copy()
        before.paste((0, 0, 0), (30, 18, 34, 22))
        pen = Image.new("L", (60, 40))
        pen.paste(255, (22, 10, 42, 30))
        stroke = Image.new("RGB", (60, 40), "white")
        stroke.paste((20, 20, 20), (0, 19, 60, 21))
        self.assertIs(redpen_local.carry_source(stroke, before, after, pen, sheet=(255, 255, 255)), stroke)
        speck = Image.new("RGB", (60, 40), "white")
        speck.paste((20, 20, 20), (30, 18, 34, 22))
        self.assertEqual(redpen_local.carry_source(speck, before, after, pen, sheet=(255, 255, 255)).getcolors(), [(2400, (255, 255, 255))])

    def test_a_speck_beside_a_line_leaves_no_black_patch_in_the_lines(self):
        """線のすぐ横のゴミの輪郭を清書から消すとき、隣の線の黒を流し込まず、線も消さない（B-839）"""
        after = Image.new("RGB", (60, 40), (240, 200, 185))
        before = after.copy()
        ImageDraw.Draw(before).ellipse((26, 14, 34, 22), fill=(0, 0, 0))
        lines = Image.new("RGB", (60, 40), "white")
        lines.paste((20, 20, 20), (36, 0, 38, 40))
        ring = lines.copy()
        ImageDraw.Draw(ring).ellipse((26, 14, 34, 22), outline=(20, 20, 20))
        pen = Image.new("L", (60, 40))
        pen.paste(255, (20, 8, 42, 30))
        out = redpen_local.carry_source(ring, before, after, pen, sheet=(255, 255, 255))
        self.assertEqual(out.tobytes(), lines.tobytes())

    def test_a_line_right_beside_the_speck_keeps_its_soft_edge(self):
        """縁のにじんだ線のすぐ横のゴミの輪郭を消しても、その線は 1 画素も細らない（B-839）"""
        after = Image.new("RGB", (60, 40), (240, 200, 185))
        before = after.copy()
        ImageDraw.Draw(before).ellipse((26, 14, 34, 22), fill=(0, 0, 0))
        ring = Image.new("RGB", (60, 40), "white")
        ring.paste((20, 20, 20), (36, 0, 38, 40))
        ring.paste((170, 170, 170), (35, 0, 36, 40))
        line = np.asarray(ring)[:, 35:]
        ImageDraw.Draw(ring).ellipse((26, 14, 34, 22), outline=(20, 20, 20))
        pen = Image.new("L", (60, 40))
        pen.paste(255, (20, 8, 42, 30))
        out = np.asarray(redpen_local.carry_source(ring, before, after, pen, sheet=(255, 255, 255)))
        np.testing.assert_array_equal(out[:, 35:], line)
        self.assertTrue((out[:, 26:33] == 255).all())   # 輪郭は消えている

    def test_a_tiny_speck_drawn_thick_in_the_lines_leaves_the_source_too(self):
        """元の絵の 5 画素の点は、線の絵では太った線になる。線の絵で消したら、元の絵からも消える（B-839）"""
        after = Image.new("RGB", (60, 40), "white")
        before = after.copy()
        before.paste((20, 20, 20), (26, 19, 35, 21))
        before.paste((20, 20, 20), (30, 16, 32, 24))
        plain = Image.new("RGB", (60, 40), (140, 140, 140))
        dusty = plain.copy()
        dusty.paste((0, 0, 0), (30, 19, 33, 20))
        dusty.paste((0, 0, 0), (31, 18, 32, 21))
        pen = Image.new("L", (60, 40))
        pen.paste(255, (20, 8, 42, 30))
        self.assertEqual(redpen_local.carry_source(dusty, before, after, pen).tobytes(), plain.tobytes())

    def test_a_dot_erased_beside_a_line_puts_no_black_in_the_source(self):
        """線の絵で線に触れた点を消したとき、残った線の黒を、点の無い元の絵へ置かない（B-839）"""
        before = Image.new("RGB", (60, 40), "white")
        before.paste((20, 20, 20), (28, 0, 30, 40))
        after = before.copy()
        ImageDraw.Draw(before).ellipse((29, 16, 35, 22), fill=(20, 20, 20))
        after.paste((60, 60, 60), (30, 17, 32, 21))   # 消した跡に、線の黒が流れ込んでいる
        source = Image.new("RGB", (60, 40), (240, 235, 250))
        source.paste((200, 40, 50), (29, 0, 60, 40))
        pen = Image.new("L", (60, 40))
        pen.paste(255, (20, 8, 42, 30))
        self.assertIs(redpen_local.carry_source(source, before, after, pen), source)
        plain = Image.new("RGB", (60, 40), (240, 235, 250))   # 元の絵にも同じ点があれば、線に触れていても、その点は消える
        dusty = plain.copy()
        ImageDraw.Draw(dusty).ellipse((29, 16, 35, 22), fill=(0, 0, 0))
        self.assertEqual(redpen_local.carry_source(dusty, before, after, pen).tobytes(), plain.tobytes())

    def test_the_fix_is_carried_into_the_source_with_its_own_light(self):
        """元の絵は右ほど暗い。直した所には元の絵の明るさの流れを足し、直す前の黒は残さず、囲みの外は変えない"""
        x = np.linspace(230, 130, 60)
        src = np.repeat(np.tile(x, (40, 1))[..., None], 3, axis=2).astype(np.uint8)
        src[10:16, 30:36] = 0
        src[9, 30:36] = 70   # ゴミの縁のにじみ（塗った絵には無い）
        source = Image.fromarray(src)
        after = Image.new("RGB", (60, 40), (200, 200, 200))
        before = after.copy()
        before.paste((0, 0, 0), (30, 10, 36, 16))
        pen = Image.new("L", (60, 40))
        pen.paste(255, (26, 5, 42, 20))
        out = np.asarray(redpen_local.carry(source, before, after, pen), int)
        self.assertLess(np.abs(out[9:16, 30:36, 0] - x[30:36]).max(), 14)
        changed = (out != src).any(axis=2)
        changed[5:20, 26:42] = False
        self.assertFalse(changed.any())
        self.assertIs(redpen_local.carry(after, before, after, pen), after)   # もう直っている絵は、そのまま
        half = source.resize((30, 20), Image.Resampling.NEAREST)   # 大きさの違う元の絵にも、同じ所に入る
        self.assertGreater(np.asarray(redpen_local.carry(half, before, after, pen))[5:8, 15:18].min(), 100)

    def test_filling_an_unpainted_spot_keeps_the_source(self):
        """塗り残しを埋めた直しでは、元の絵はもともとその色なので変えない"""
        source = Image.new("RGB", (40, 40), (190, 60, 60))
        after = Image.new("RGB", (40, 40), (200, 70, 70))
        before = after.copy()
        before.paste("white", (10, 10, 16, 16))
        self.assertIs(redpen_local.carry(source, before, after, Image.new("L", (40, 40), 255)), source)

    def test_a_half_filled_gap_leaves_no_scrap_in_the_end(self):
        """細かい模様の上の塗り残しは、道具が一部しか埋められない。残った白と線の黒を元の絵や清書へ写すと、最後の絵に欠片が残る"""
        class Pattern(Rec):
            def paint(self, *a, **kw):
                out = super().paint(*a, **kw).convert("RGB")
                draw = ImageDraw.Draw(out)
                draw.rectangle((20, 20, 107, 171), fill=(200, 60, 70), outline=(30, 20, 30), width=2)
                for k in range(24, 104, 8):
                    draw.line((k, 24, k + 4, 168), fill=(245, 215, 205), width=3)
                    draw.line((k + 4, 24, k + 1, 168), fill=(60, 40, 70), width=1)
                return out

        source = []

        def spoil(cur, reference):
            source.append(np.asarray(reference.convert("RGB"), int))
            draw = ImageDraw.Draw(cur)
            for y in (50, 90, 130):
                draw.ellipse((50, y, 74, y + 24), fill="white")
                for k in range(54, 74, 6):
                    draw.line((k, y + 5, k + 3, y + 19), fill=(20, 20, 20), width=2)

        with patch(f"{__name__}.PEN", (40, 40, 84, 164)):
            _shown, _pair, got = self.draw("下塗り", "red apple", painter=Pattern, kind="塗り残し", spoil=spoil)
        far = np.abs(np.asarray(got["image"].convert("RGB"), int) - source[0]).max(axis=2) > 40
        self.assertLess(int(far.sum()), 20)   # 元の絵へ写していた版では 634 画素。7 画素は、道具が埋めた色のまま残る縁

    def test_a_gap_made_while_shading_leaves_no_scrap_in_the_flat_paint(self):
        """影で出来た塗り残しは、下塗りのレイヤーには無い。塗り残しの隣の淡い色まで道具が埋めても、レイヤーへ白や線の黒を写さない"""
        pale, disc = (228, 236, 240), (44, 60, 80, 96)

        class Pale(Rec):
            def paint(self, *a, **kw):
                out = super().paint(*a, **kw).convert("RGB")
                draw = ImageDraw.Draw(out)
                draw.rectangle((20, 20, 107, 171), fill=(200, 60, 70))
                for x in range(24, 104, 12):
                    draw.rectangle((x, 24, x + 4, 167), fill=pale)
                return out

        source = []

        def spoil(cur, reference):
            source.append(np.asarray(reference.convert("RGB"), int))
            a = np.asarray(cur.convert("RGB"), int)
            light = np.abs(a - pale).max(axis=2) < 16
            cur.paste((246, 246, 246), (0, 0), Image.fromarray(light))   # 紙に近い淡い色は、道具が塗り残しとみて埋める
            draw = ImageDraw.Draw(cur)
            draw.ellipse(disc, fill="white")
            for k in range(50, 76, 6):
                draw.line((k, 66, k + 3, 90), fill=(20, 20, 20), width=2)

        with patch(f"{__name__}.PEN", (36, 52, 88, 104)):
            _shown, (before, after), _got = self.draw("影", "red apple", painter=Pale, kind="塗り残し", spoil=spoil)
        moved = redpen_local.moved(before, after)
        far = np.abs(np.asarray(self.under, int) - source[0]).max(axis=2) > 40
        self.assertEqual(int((far & ~moved).sum()), 0)   # 道具が変えていない画素へ、残った線の黒を写さない


if __name__ == "__main__":
    unittest.main()
