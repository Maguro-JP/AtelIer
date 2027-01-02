"""直した所と、囲みの外の続きがつながっているか（atelier/ai/mend_joins.py が測り、edge_joins.py がつなぐ）。
囲みの中だけを差し替えると、正しい所へ動いた線がどれも囲みの縁で切れ、線画の段差が最後の絵まで残った。"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import edge_joins, line_steps, mend_joins  # noqa: E402

SIZE = (600, 460)


def room(left=200, right=200, ink=(40, 30, 30), paper=(250, 246, 238)):
    """床と柱のある部屋。横の線は、真ん中から左が left 行目、右が right 行目を通る"""
    im = Image.new("RGB", SIZE, paper)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 380, 600, 460], fill=(150, 120, 100))
    d.line([0, 380, 600, 380], fill=ink, width=4)
    d.line([120, 20, 120, 380], fill=ink, width=4)
    d.line([0, left, 300, left], fill=ink, width=5)
    d.line([300, right, 600, right], fill=ink, width=5)
    return im


def ring(box=(210, 120, 390, 290)):
    m = Image.new("L", SIZE, 0)
    ImageDraw.Draw(m).ellipse(box, fill=255)
    return m


def slid(im, dx, dy):
    """絵の全部を (dx, dy) だけずらした物（端は端の画素）"""
    a = np.asarray(im)
    ys = np.clip(np.arange(a.shape[0]) - dy, 0, a.shape[0] - 1)
    xs = np.clip(np.arange(a.shape[1]) - dx, 0, a.shape[1] - 1)
    return Image.fromarray(a[ys][:, xs])


def rows(im, x):
    """x 列目の、床より上の濃い画素の行"""
    return [int(y) for y in np.nonzero(np.asarray(im.convert("L"))[150:300, x] < 120)[0] + 150]


class Measure(unittest.TestCase):
    def test_a_step_at_the_edge_is_found_in_lines_and_in_color(self):
        color = room(paper=(214, 180, 150))
        ImageDraw.Draw(color).rectangle([0, 203, 600, 378], fill=(120, 150, 190))
        for name, im in (("線画", room()), ("色", color)):
            for dy in (3, 7, 14):
                for box in ((210, 120, 390, 290), (270, 165, 330, 225)):
                    with self.subTest(name=name, dy=dy, box=box):
                        pasted = Image.composite(slid(im, 0, dy), im, ring(box))
                        got = mend_joins.measure(im, pasted, ring(box))
                        self.assertTrue(got["cuts"] or got["steps"], "段差を見逃した")

    def test_a_picture_without_a_step_is_quiet(self):
        im = room()
        self.assertFalse(any(mend_joins.measure(im, im, ring())[k] for k in ("cuts", "steps")))
        # 囲みの中に、縁に触らない物を描き足した直し
        more = im.copy()
        ImageDraw.Draw(more).ellipse([270, 220, 330, 270], fill=(200, 60, 60), outline=(40, 30, 30), width=4)
        self.assertFalse(any(mend_joins.measure(im, more, ring())[k] for k in ("cuts", "steps")))

    def test_a_step_along_an_old_mend_is_found_without_the_picture_before_it(self):
        """あとの工程には直す前の絵が無い。前の直しの縁に沿って、できあがった絵だけから食い違いを見つける"""
        im = Image.new("RGB", SIZE, (240, 230, 214))
        d = ImageDraw.Draw(im)
        for k in range(6):
            d.line([0, 130 + 28 * k, 600, 110 + 28 * k + 6 * (k % 3)], fill=(60, 40, 40), width=4)
        for dx, dy in ((0, 5), (0, 9), (6, 11)):
            pasted = Image.composite(slid(im, dx, dy), im, ring())
            self.assertGreater(len(mend_joins.slips(pasted, ring())), 1, (dx, dy))
        self.assertEqual(mend_joins.slips(im, ring()), [])
        self.assertEqual(mend_joins.slips(room(), ring()), [])

    def test_a_small_picture_is_told_unreadable(self):
        small = room().resize((150, 115))
        self.assertFalse(mend_joins.measure(small, small, ring().resize(small.size))["readable"])


class Connect(unittest.TestCase):
    def test_a_line_broken_by_14_pixels_becomes_one_straight_line(self):
        broken, mask = room(200, 214), ring()
        drawn = Image.composite(room(), broken, edge_joins.grown(mask))   # 模型は、囲みの中に正しい線を描いた
        pasted = mend_joins.measure(broken, Image.composite(drawn, broken, mask), mask)
        self.assertTrue(pasted["cuts"], "貼っただけでは切れるはず")
        got = edge_joins.connect(broken, drawn, mask)
        self.assertEqual(got["left"], 0)
        for x in (20, 250, 300, 380, 395, 410, 480, 590):
            y = rows(got["image"], x)
            self.assertTrue(y and 196 <= min(y) and max(y) <= 204, (x, y))
        # つながりに関係の無い所（床、柱、線から離れた壁）は 1 画素も変わらない
        a, b = np.asarray(got["image"]), np.asarray(broken)
        for where in (np.s_[300:, 400:], np.s_[:, :200], np.s_[:120, :]):
            self.assertTrue((a[where] == b[where]).all())

    def test_a_redraw_shifted_as_a_whole_joins_without_touching_the_outside(self):
        im, mask = room(), ring()
        got = edge_joins.connect(im, Image.composite(slid(im, 0, 8), im, edge_joins.grown(mask)), mask)
        self.assertEqual(got["left"], 0)
        self.assertFalse(any(mend_joins.measure(im, got["image"], got["seam"])[k] for k in ("cuts", "steps")))

    def test_still_never_moves_the_outside(self):
        im, mask = room(), ring()
        got = edge_joins.connect(im, slid(im, 0, 8), mask, still=True)
        a, b, k = np.asarray(got["image"]), np.asarray(im), np.asarray(mask) == 0
        self.assertTrue((a[k] == b[k]).all())

    def test_what_is_left_is_drawn_again_only_around_the_cut(self):
        """つなげきれない所は、そのまわりだけを描き足す。1 回目の絵は線の足りない絵、2 回目は正しい線を描く模型"""
        im, mask, asked = room(), ring(), []
        blank = im.copy()
        ImageDraw.Draw(blank).rectangle([190, 100, 410, 310], fill=(250, 246, 238))   # 囲みの中の線を消してしまった絵

        def draw(image, where, turn):
            asked.append(np.asarray(where).astype(bool))
            return Image.composite(blank if turn == 0 else room(), image, where)
        got = edge_joins.settle(im, mask, draw)
        self.assertGreater(len(asked), 1, "切れた直しを、そのまま採った")
        ys = np.nonzero(asked[1].any(axis=1))[0]    # 切れた横線（200 行目）のまわりだけ。囲みの上と下は描き直さない
        self.assertTrue(140 <= ys.min() and ys.max() <= 260 and asked[1].sum() < asked[0].sum() * 0.6, (ys.min(), ys.max()))
        self.assertEqual(len(got["spots"]) == 0, got["left"] == 0)

    def test_drawing_on_stops_when_it_does_not_help(self):
        """描き足しても切れが減らない模型では、worse 回で終える（本物の回で、効かない描き足しの 2 回目に 37 分使った）"""
        im, mask, asked, real = room(), ring(), [], edge_joins.connect

        def draw(image, where, turn):
            asked.append(turn)
            return Image.composite(im, image, where)

        def cut(*args, **kw):   # 何度描いても、同じ所の線がつながらない
            return {**real(*args, **kw), "left": 1, "spots": [(190, 200)]}
        with patch.object(edge_joins, "connect", cut):
            for worse in (1, edge_joins.WORSE):
                asked.clear()
                got = edge_joins.settle(im, mask, draw, worse=worse)
                self.assertEqual(([0] + [1] * worse, 1), (asked, got["left"]))

    def test_a_slip_that_goes_on_outside_is_followed_to_its_end(self):
        """囲みの外まで続く食い違い。外の線を曲げて寄せると縁の外で波打ったので、続きを先へたどって描き足し、どの線もまっすぐにする"""
        right = Image.new("RGB", SIZE, "white")
        d = ImageDraw.Draw(right)
        for y in (150, 172, 200, 222, 250):
            d.line([0, y, 600, y], fill="black", width=3)
        a, broken = np.asarray(right), np.asarray(right).copy()
        for x in range(300, 480):                       # 真ん中から右が 9 画素ずれ、右へ行くほど戻る
            broken[:, x] = np.roll(a[:, x], round(9 * min(1, (480 - x) / 90)), axis=0)
        mask, asked = ring((250, 130, 350, 270)), []

        def draw(image, where, turn):
            asked.append(where)
            return Image.composite(right, image, where)
        got = edge_joins.settle(Image.fromarray(broken), mask, draw)
        self.assertEqual(got["left"], 0)
        self.assertGreater(len(asked), 1)
        out = np.asarray(got["image"].convert("L"), float)
        for y in (150, 172, 200, 222, 250):
            band = 255 - out[y - 9:y + 10, 200:560]
            at = (band * np.arange(-9, 10)[:, None]).sum(axis=0) / np.maximum(band.sum(axis=0), 1)
            self.assertLess(np.abs(np.diff(at[::8])).max(), 2.5, y)     # 折れない
        self.assertTrue((out[:, :200] == np.asarray(right.convert("L"))[:, :200]).all())


class LineSteps(unittest.TestCase):
    """囲みの分からない段差を、線の絵 1 枚から見つけてつなぐ（線画と清書の工程の検品）"""

    def test_a_shifted_line_is_found_and_becomes_one_line(self):
        for dy in (3, 4, 5):
            with self.subTest(dy=dy):
                im = room(200, 200 + dy)
                self.assertEqual(len(line_steps.find(im)), 1)
                out, n = line_steps.mend(im)
                self.assertEqual((n, line_steps.find(out)), (1, []))
                ys = [np.mean(rows(out, x)) for x in range(230, 372, 2)]
                self.assertLess(np.abs(np.diff(ys)).max(), 1.1)
                a, b = np.asarray(out), np.asarray(im)
                self.assertTrue((a[250:] == b[250:]).all() and (a[:, :240] == b[:, :240]).all())

    def test_right_lines_are_left_alone(self):
        im = Image.new("RGB", SIZE, "white")
        d = ImageDraw.Draw(im)
        d.line([60, 20, 60, 440], fill="black", width=4)
        d.ellipse([200, 60, 420, 280], outline="black", width=4)       # 曲がった線
        for k in range(8):                                             # 段を替えて並ぶ斜線
            d.line([100 + 14 * k, 330, 90 + 14 * k, 352], fill="black", width=2)
            d.line([94 + 14 * k, 354, 84 + 14 * k, 376], fill="black", width=2)
        d.line([440, 100, 520, 100], fill="black", width=3)            # 手前の柱の両側で食い違う、後ろの線
        d.line([520, 40, 520, 160], fill="black", width=4)
        d.line([520, 104, 590, 104], fill="black", width=3)
        self.assertEqual(line_steps.find(im), [])
        self.assertIs(line_steps.mend(im)[0], im)


    def test_lines_that_meet_are_not_pulled_together(self):
        """3 本の線が出会う所（髪と襟、棚の角）を寄せると、付いていた線が離れるか、黒い塊になった"""
        im = Image.new("RGB", SIZE, "white")
        d = ImageDraw.Draw(im)
        d.line([300, 60, 300, 200], fill="black", width=4)
        d.line([304, 200, 304, 380], fill="black", width=4)
        self.assertEqual(line_steps.mend(im)[1], 1)
        d.line([160, 198, 300, 198], fill="black", width=4)
        d.line([304, 204, 440, 214], fill="black", width=4)
        self.assertEqual(line_steps.mend(im)[1], 0)


class RedPen(unittest.TestCase):
    """今の赤ペン（engine.Studio.fix）を、偽の模型で最後まで通す"""

    def fix(self, picture, answer):
        from atelier.ai.engine import Studio, hires_inpaint
        from tests.test_draw import FakePainter, FakeWords

        class Draws(FakePainter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.calls.append(mask)

                def run(base, _mask):   # base は 8 の倍数へ端を足した大きさ
                    out = base.copy()
                    out.paste(answer, (0, 0))
                    return out
                return hires_inpaint(image, mask, run, 1)
        self.painter = Draws()
        with TemporaryDirectory() as d:
            studio = Studio(FakeWords(), self.painter, Path(d))
            _words, path = studio.fix(picture, [(ring(), "線を直して")], 5)
            layer = Image.open(path).convert("RGBA")
            layer.load()
        under = picture.convert("RGBA")
        under.alpha_composite(layer)
        return studio, layer, under.convert("RGB")

    def test_the_fix_joins_the_lines_outside_the_circle(self):
        studio, layer, seen = self.fix(room(200, 214), room())
        self.assertEqual(studio.last_seam[0]["left"], 0)
        self.assertGreater(studio.last_seam[0]["outside"], 0)
        for x in (250, 380, 395, 500, 590):
            y = rows(seen, x)
            self.assertTrue(y and 196 <= min(y) and max(y) <= 204, (x, y))
        self.assertEqual(layer.getpixel((300, 40))[3], 0)       # 関係の無い所は、レイヤーに載せない
        self.assertEqual(layer.getpixel((560, 214))[3], 255)    # 続きを合わせた所は、同じレイヤーに載る（消せば 1 回で元に戻る）

    def test_a_fix_that_cuts_the_lines_never_reaches_the_picture(self):
        blank = Image.new("RGB", SIZE, (250, 246, 238))
        studio, layer, seen = self.fix(room(), blank)
        self.assertEqual(seen.tobytes(), room().tobytes())
        self.assertIn("つながらない", " ".join(studio.last_flaws))
        self.assertGreater(len(self.painter.calls), 3)   # 1 回で諦めない


class ProRedPen(unittest.TestCase):
    """Pro の途中の赤ペン。ゴミと塗り残しでない崩れ（切れた横線）を囲んでも、直して外とつなぎ、あとの工程にも残す"""
    SIZE = (320, 448)

    def picture(self, right):
        im = Image.new("RGB", self.SIZE, (236, 214, 190))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 330, 320, 448], fill=(150, 110, 90))
        d.line([0, 180, 160, 180], fill=(50, 34, 34), width=6)
        d.line([160, right, 320, right], fill=(50, 34, 34), width=6)
        return im

    def test_a_broken_line_in_the_circle_is_joined_and_stays_joined(self):
        from unittest.mock import patch
        from atelier.ai import phase_plan, phases
        from atelier.ai.engine import hires_inpaint
        from atelier.files import pause_keep
        from tests import pro_stop
        from tests.test_phase_tools import Clean, Rec
        broken, right, shown = self.picture(194), self.picture(180), []

        class Draws(Rec):
            def paint(self, *a, **kw):
                super().paint(*a, **kw)
                return broken.copy()

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

                def run(base, _mask):
                    out = base.copy()
                    out.paste(right, (0, 0))
                    return out
                return hires_inpaint(image, mask, run, 1)

        initial, at = phase_plan.Plan.initial.__func__, phases.NAMES.index("下塗り")

        def with_ask(cls, *a, **kw):
            plan = initial(cls, *a, **kw)
            k = next(k for k, s in enumerate(plan.steps) if s["phase"] == at and s["kind"] == "draw") + 1
            plan.steps.insert(k, phase_plan.step("ask", at, "線の切れ", flaws=["線が切れている"], why="試験"))
            return plan

        def seen(im):
            if phases.PHASE_TAG in im.info:
                shown.append(im.convert("RGB").copy())

        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(phase_plan.Plan, "initial", classmethod(with_ask)):
            pen = Image.new("L", self.SIZE)
            ImageDraw.Draw(pen).ellipse((95, 120, 225, 250), fill=255)
            pen.save(Path(d) / "pen.png")
            kw = dict(checks=Clean, prefer_quality=True, pause_key="pen", on_preview=seen)
            self.assertTrue(pro_stop.draw(Draws(), "red apple on a shelf", 7, self.SIZE, Path(d) / "k", **kw)["asked"])
            shown.clear()
            got = pro_stop.draw(Draws(), "red apple on a shelf", 7, self.SIZE, Path(d) / "k", resume=True,
                                answer=(phases.REDPEN, str(Path(d) / "pen.png")), **kw)
        a = np.asarray(got["image"].convert("L"), int)[150:220]
        middle = [float(np.average(np.arange(len(a)), weights=np.clip(a[:, x].max() - 40 - a[:, x], 0, None) + 1e-9)) + 150 for x in range(4, 316, 4)]
        self.assertLess(max(middle) - min(middle), 4, [round(m) for m in middle])

    def test_a_step_along_an_old_mend_is_mended_in_the_color_stages(self):
        """前の直しの縁に残った食い違いを、塗りの工程の検品が見つけ、線の続きを描き足してつなぐ"""
        from unittest.mock import patch
        from atelier.ai import phase_plan, phases
        from atelier.ai.engine import hires_inpaint
        from atelier.files import pause_keep
        from tests import pro_stop
        from tests.test_phase_tools import Clean, Rec
        right = Image.new("RGB", self.SIZE, (236, 214, 190))
        d = ImageDraw.Draw(right)
        for y in (150, 180, 210, 240):
            d.line([0, y, 320, y], fill=(50, 34, 34), width=5)
        d.rectangle([0, 360, 320, 448], fill=(150, 110, 90))
        old = Image.new("L", self.SIZE)
        ImageDraw.Draw(old).ellipse((90, 125, 230, 265), fill=255)
        broken, said, real = Image.composite(slid(right, 0, 8), right, old), [], mend_joins.slips

        class Draws(Rec):
            def paint(self, *a, **kw):
                super().paint(*a, **kw)
                return broken.copy()

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

                def run(base, _mask):
                    out = base.copy()
                    out.paste(right, (0, 0))
                    return out
                return hires_inpaint(image, mask, run, 1)
        first, at = phase_plan.Plan.initial.__func__, phases.NAMES.index("下塗り")

        def with_ask(cls, *a, **kw):   # 赤ペンで床の隅を直させて、縁の覚えを 1 つ作る
            plan = first(cls, *a, **kw)
            k = next(k for k, s in enumerate(plan.steps) if s["phase"] == at and s["kind"] == "draw") + 1
            plan.steps.insert(k, phase_plan.step("ask", at, "線の切れ", flaws=["線が切れている"], why="試験"))
            return plan
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(phase_plan.Plan, "initial", classmethod(with_ask)), \
                patch.object(mend_joins, "slips", lambda img, seam, good=None: real(img, old)):
            pen = Image.new("L", self.SIZE)
            ImageDraw.Draw(pen).ellipse((40, 135, 80, 165), fill=255)
            broken.paste((236, 214, 190), (50, 145, 70, 156))   # 赤ペンで囲む、切れた線
            pen.save(Path(d) / "pen.png")
            kw = dict(checks=Clean, prefer_quality=True, pause_key="pen", say=said.append)
            pro_stop.draw(Draws(), "red apple on a shelf", 7, self.SIZE, Path(d) / "k", **kw)
            got = pro_stop.draw(Draws(), "red apple on a shelf", 7, self.SIZE, Path(d) / "k", resume=True,
                                answer=(phases.REDPEN, str(Path(d) / "pen.png")), **kw)
        self.assertTrue(any("直しの縁で線がずれている" in m for m in said), said[-12:])
        self.assertTrue(any("縁で食い違っていた線をつなぎました" in m for m in said), said[-12:])
        self.assertEqual(real(got["image"], old), [])

    def test_a_step_in_the_line_art_is_mended_before_the_paint(self):
        """元の絵にある 4 画素の段差を、線画と清書の検品が見つけ、線の絵の中でつなぐ"""
        from atelier.ai import phases
        from tests import pro_stop
        from tests.test_phase_tools import Clean, Rec
        broken, said, lines = Image.new("RGB", self.SIZE, (236, 214, 190)), [], {}
        floor = ImageDraw.Draw(broken)
        floor.rectangle([0, 240, 160, 448], fill=(120, 80, 60))
        floor.rectangle([161, 244, 320, 448], fill=(120, 80, 60))

        class Draws(Rec):
            def paint(self, *a, **kw):
                super().paint(*a, **kw)
                return broken.copy()

        def seen(im):
            if phases.PHASE_TAG in im.info:
                lines[im.info[phases.PHASE_TAG]["phase"]] = im.convert("RGB").copy()
        with TemporaryDirectory() as d:
            pro_stop.draw(Draws(), "red apple on a shelf", 7, self.SIZE, Path(d) / "k", say=said.append,
                          checks=Clean, prefer_quality=True, on_preview=seen)
        self.assertTrue(any("線に段差がある" in m for m in said), said[-5:])
        for name in ("線画", "清書"):
            near = [m for m, _way, _side in line_steps.find(lines[name]) if abs(m[0] - 160) < 20]
            self.assertEqual(near, [], name)


if __name__ == "__main__":
    unittest.main()
