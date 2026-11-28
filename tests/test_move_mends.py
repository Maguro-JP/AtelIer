"""アタリのずれは描き直さずに絵を動かして直し、消すときは消しゴムで線をなぞって消す（利用者の決まり）"""
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image, ImageDraw  # noqa: E402
import numpy as np  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication(sys.argv)


class StrokeEraserTest(unittest.TestCase):
    def setUp(self):
        _app()

    def _picture(self):
        im = Image.new("RGB", (64, 96), "white")
        d = ImageDraw.Draw(im)
        d.line([(32, 10), (32, 85)], fill=0, width=3)   # 残す線
        d.line([(10, 40), (20, 50)], fill=0, width=2)   # 消す線
        mk = Image.new("L", (64, 96), 0)
        ImageDraw.Draw(mk).rectangle([5, 35, 25, 55], fill=255)
        return im, mk

    def test_eraser_tool_is_used_along_the_line(self):
        """アプリの消しゴムの点（paint.brush の Dabs）が使われ、線に沿ったストローク 1 本で消える"""
        from atelier.paint import brush
        im, mk = self._picture()
        calls = []
        real = brush.Dabs.get

        def spy(self_, *a, **k):
            calls.append(a[0])
            return real(self_, *a, **k)
        with mock.patch.object(brush.Dabs, "get", spy):
            out, strokes, px = pt.stroke_erase(im, mk, way="qt")
        self.assertEqual(strokes, 1)
        self.assertTrue(calls, "アプリの消しゴムの点が使われていない")
        self.assertGreater(px, 0)

    def test_table_tips_are_the_app_eraser(self):
        """表に保存した点の形は、アプリの消しゴムの点と 1 画素も違わない"""
        for d in range(1, pt.ERASER_TIP_MOST + 1):
            self.assertTrue(np.array_equal(pt._qt_tip(d), pt._table_tip(d)), d)

    def test_both_ways_erase_the_same_pixels(self):
        """Qt の道と表の道（Qt の無い機械）で、同じ画素を消す"""
        rng = np.random.default_rng(3)
        for _ in range(10):
            im = Image.new("RGB", (120, 160), "white")
            d = ImageDraw.Draw(im)
            for _k in range(4):
                d.line([tuple(int(v) for v in rng.integers(0, 120, 2)), tuple(int(v) for v in rng.integers(0, 160, 2))],
                       fill=0, width=int(rng.integers(1, 9)))
            mk = Image.new("L", im.size, 255)
            a = pt.stroke_erase(im, mk, way="qt")
            b = pt.stroke_erase(im, mk, way="numpy")
            self.assertEqual(a[1:], b[1:])
            self.assertTrue(np.array_equal(np.asarray(a[0]), np.asarray(b[0])))

    def test_without_qt_the_table_way_is_used(self):
        """Qt の絵が作れない機械でも、黙って面で消さずに、同じ点の形で消しゴムを掛ける"""
        im, mk = self._picture()
        want = pt.stroke_erase(im, mk, way="qt")
        with mock.patch.object(pt, "_qt_tip", side_effect=ImportError("libEGL.so.1")):
            got = pt.stroke_erase(im, mk)
        self.assertTrue(np.array_equal(np.asarray(want[0]), np.asarray(got[0])))

    def test_eraser_removes_only_the_line_and_nothing_outside(self):
        """消しゴムは効いて線が消え、囲みの外も、線から離れた紙も 1 画素も変わらない（面で塗りつぶさない）"""
        im, mk = self._picture()
        out, _s, px = pt.stroke_erase(im, mk)
        a, b = np.asarray(im), np.asarray(out)
        changed = (a != b).any(2)
        inside = np.asarray(mk) > 0
        self.assertEqual(int((changed & ~inside).sum()), 0)
        self.assertEqual(int((np.asarray(out.convert("L"))[35:56, 5:26] < 100).sum()), 0, "線が消えていない")
        self.assertLess(int(changed.sum()), int(inside.sum()) // 4, "囲みを丸ごと塗りつぶしている")
        self.assertLess(np.asarray(out.convert("L"))[50, 32], 100, "残す線まで消えた")


class EraseNoteTest(unittest.TestCase):
    """消しゴムで消せずに面で消したときは、黙らずに進み具合と直しの記録に出す"""

    def test_note_is_said_and_recorded(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from atelier.ai import phases
        from tests import test_phases as tp

        class P(tp.Painter):
            def redraw(self, prompt, seed, image, mask, **kw):
                self.last_erase_note = "消しゴムで消せなかったので、囲みを面で消してから描きました（試験）" if kw.get("clean") else None
                return image.copy()
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(P(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=tp.hand_only_checks(bad_times=1),
                              say=said.append)
        self.assertTrue(any("消しゴムで消せなかった" in m for m in said), said[-10:])
        notes = [m.get("erase_note") for r in got["history"] for m in r.get("mends", []) if m.get("erase_note")]
        self.assertTrue(notes, "直しの記録に残っていない")


class LineStageHandCheckTest(unittest.TestCase):
    """線の絵（ラフ・アタリ）では手・足の指を読めない（検証 46162261285: ラフで手 2 つとも読めない、線画で手の色の崩れ 4 件）。
    アタリが土台と同じ構図の間は、土台の色の絵で指を測る。靴を履いているかのタグも渡す（渡さないと靴の先を指と数えた）"""

    def test_atari_fingers_are_measured_on_the_color_base_with_tags(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from atelier.ai import phases
        from tests import test_phases as tp
        C = tp.hand_only_checks(bad_times=0)
        calls = []
        base_seen = []

        class P(tp.Painter):
            def paint(self, prompt, seed, on_step=None, **kw):
                im = super().paint(prompt, seed, on_step=on_step, **kw)
                if not base_seen:
                    base_seen.append(im)
                return im

        def hands(image, prompt, tags=None):
            calls.append((image, tags))
            return dict(tp.CLEAN_HAND)

        def request(image, prompt):
            return {"readable": True, "missing": [], "extra": [], "people": [], "body": [], "read": {"loafers": 0.9}}
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(C, "hands", staticmethod(hands)), mock.patch.object(C, "request", staticmethod(request)):
            phases.draw(P(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C)
        self.assertTrue(calls)
        self.assertTrue(all(t == {"loafers": 0.9} for _im, t in calls), [t for _im, t in calls])
        # 土台の計測と、アタリの確かめの両方で、土台の色の絵が渡っている（線の絵を手の模型に渡していない）
        base = base_seen[0]
        same = [im for im, _t in calls if np.array_equal(np.asarray(im.convert("RGB")), np.asarray(base.convert("RGB")))]
        self.assertGreaterEqual(len(same), 2, len(calls))


class MoveMendsTest(unittest.TestCase):
    def test_lean_rotates_the_body_over_the_feet(self):
        im = Image.new("RGB", (64, 96), "white")
        ImageDraw.Draw(im).polygon([(28, 90), (36, 90), (50, 20), (42, 20)], fill=0)
        before = pt.balance(im)["balance"]
        out, angle = pt.lean_fix(im)
        self.assertNotEqual(angle, 0.0)
        self.assertLess(pt.balance(out)["balance"], before / 3)

    def test_recenter_moves_the_picture(self):
        im = Image.new("RGB", (64, 96), "white")
        ImageDraw.Draw(im).rectangle([2, 10, 20, 90], fill=0)
        out, dx = pt.recenter(im)
        self.assertGreater(dx, 0)
        self.assertLess(pt.thumb_weight(out)["weight_x"], pt.WEIGHT_MOST)

    def test_reattach_cuts_and_pastes_the_detached_part(self):
        im = Image.new("RGB", (64, 96), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([28, 10, 36, 90], fill=0)
        d.rectangle([42, 40, 48, 50], fill=0)
        self.assertEqual(pt.detached(im)["count"], 1)
        out, n = pt.reattach(im)
        self.assertEqual(n, 1)
        self.assertEqual(pt.detached(out)["count"], 0)
        dark = (np.asarray(out.convert("L")) < 100).sum()
        self.assertEqual(int(dark), int((np.asarray(im.convert("L")) < 100).sum()), "切り貼りで線の量が変わった（描き直していない）")


if __name__ == "__main__":
    unittest.main()
