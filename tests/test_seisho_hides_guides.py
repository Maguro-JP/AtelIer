"""清書の工程では、構図ラフとアタリを隠し、清書がなぞる元を線画と描き終わりの絵だけにする。

前は清書のあいだも構図ラフとアタリが見えたままで、清書が構図ラフとアタリの線まで清書しようとし、下塗りの間も構図ラフと線画が見え続けた。
- 窓: 線画が終わって清書に入ったら（工程の知らせか清書の絵の、移り目に 1 回）、構図ラフとアタリのレイヤーを隠す。選んだレイヤーは動かさない。
  清書から後（塗り、描き終わり）で表示に戻さない。利用者が出し直したレイヤーは、同じ工程の中で隠し直さない
- 窓: 下塗りの間に見えるのは、清書の線と色のレイヤーだけ（構図ラフ・アタリ・線画は隠れ、それらにしか無い線は見えている絵に無い）
- 工程: 構図ラフとアタリにだけ印の線を足して Pro の 1 回を流し、清書のストロークと清書の絵が印の線の上を通らないことを数える。
  印が構図ラフとアタリに届いていることも数え、印の無いまま通る試験にしない
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases  # noqa: E402

W, H = 128, 192
# 印の線: 人物の絵の空（一色で縁の無い所）を横切る線。線画が描く物（人物・地面の縁）とは重ならない
MARK_Y, MARK_X0, MARK_X1 = 20, 10, 80
MARK_NEAR = 4   # 印の線からこの画素の内を、印の線の上とみる


def lines(width, gray):
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([20, 15, 108, 100], outline=(gray,) * 3, width=width)
    g.rectangle([35, 100, 93, 180], outline=(gray,) * 3, width=width)
    return im


class WindowHidesGuidesTest(unittest.TestCase):
    """本物の窓（offscreen）に、phases.draw の Pro が渡すのと同じ印の工程の絵を順に渡す"""

    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        self.qapp = app()
        self.d = Path(self.enterContext(TemporaryDirectory()))
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.tour_first = lambda *a, **k: False
        self.w.PRO_TOOL_DRAW = False
        self.w.resize(1100, 760)
        self.w.show()
        self.qapp.processEvents()
        self.addCleanup(self._close)

    def _close(self):
        player = getattr(self.w, "_phase_player", None)
        if player is not None:
            player.finish()
        self.w.thread = None
        self.w.dirty = False
        self.w.close()

    def layer(self, name):
        return next(x for x in self.w.canvas.layers if x.name == name)

    def put(self, phase, img):
        self.w.show_phase_work(img, {"phase": phase, "layer": phases.layer_of(phase), "draw_on_layer": True})
        self.w._phase_player.finish()
        self.qapp.processEvents()

    def guides_and_line(self):
        w = self.w
        w.canvas.new_canvas(W, H)
        w._pro_reset()
        self.put("構図ラフ", lines(2, 150))
        self.put("アタリ", lines(2, 90))
        self.put("線画", lines(3, 20))
        self.assertTrue(self.layer("構図ラフ").visible)
        self.assertTrue(self.layer("アタリ").visible)

    def test_clean_hides_rough_and_atari_and_keeps_selection(self):
        """清書の始めに構図ラフとアタリが隠れる。選んだレイヤーとキャンバスの位置は動かない。塗りと描き終わりのあとも表示に戻らない"""
        w = self.w
        self.guides_and_line()
        c = w.canvas
        rough, atari = self.layer("構図ラフ"), self.layer("アタリ")
        c.current = next(i for i, x in enumerate(c.layers) if x is atari)   # 利用者がアタリを選んでいる
        view = c.views()[0] if hasattr(c, "views") and c.views() else None
        scroll = (view.horizontalScrollBar().value(), view.verticalScrollBar().value()) if view is not None else None
        pixels = (rough.image.copy(), atari.image.copy())
        seen = []
        real = w._pro_put

        def spy(img, kind, **k):
            seen.append((kind, rough.visible, atari.visible))   # 清書の絵を置く時点の表示
            return real(img, kind, **k)
        with mock.patch.object(w, "_pro_put", side_effect=spy):
            self.put("清書", lines(4, 10))
        self.assertEqual(seen, [("清書", False, False)], "清書の絵を置く前に構図ラフとアタリが隠れていない")
        self.assertFalse(rough.visible)
        self.assertFalse(atari.visible)
        self.assertIs(c.layers[c.current], atari, "利用者の選んだレイヤーが動いた")
        if view is not None:
            self.assertEqual((view.horizontalScrollBar().value(), view.verticalScrollBar().value()), scroll)
        self.assertEqual((rough.image, atari.image), pixels, "隠すだけで、構図ラフとアタリの画素は変えない")
        # 清書の直し・塗り・描き終わりのあとも、表示に戻らない
        self.put("清書", lines(5, 10))
        paint = Image.new("RGB", (W, H), "white")
        ImageDraw.Draw(paint).rectangle((35, 35, 88, 170), fill=(183, 147, 132))
        self.put("下塗り", paint)
        path = self.d / "final.png"
        paint.save(path)
        w._put_pro_final(str(path), replace=False)
        self.qapp.processEvents()
        self.assertFalse(rough.visible, "清書のあとに構図ラフが表示に戻った")
        self.assertFalse(atari.visible, "清書のあとにアタリが表示に戻った")
        self.assertIs(c.layers[c.current], atari)

    def test_user_shown_guide_stays_shown(self):
        """表示に戻すのは利用者だけ。清書の途中で利用者が出したアタリを、清書の直しと塗りが隠し直さない"""
        self.guides_and_line()
        self.put("清書", lines(4, 10))
        atari = self.layer("アタリ")
        self.assertFalse(atari.visible)
        atari.visible = True   # 利用者がレイヤーの欄で出した
        self.put("清書", lines(5, 10))
        self.assertTrue(atari.visible)

    def test_color_phase_shows_only_clean_and_paint(self):
        """下塗りに入ったら（絵が届く前の工程の知らせで）、見えるのは清書の線と色のレイヤーだけ。構図ラフ・アタリ・線画にしか無い線は
        見えている絵に 1 画素も無い。下塗りの絵が届いたあとも同じ"""
        from atelier.app.window.image_convert import qimage_to_pil
        w = self.w
        w.canvas.new_canvas(W, H)
        w._pro_reset()

        def marked(img):   # ラフ画・アタリ・線画にだけ引く印の横線（清書と色には無い）
            img = img.copy()
            ImageDraw.Draw(img).line((10, 8, 110, 8), fill=(30, 30, 30), width=3)
            return img
        with mock.patch.object(w, "_pro_drawing", return_value=True):
            for phase, img in (("構図ラフ", lines(2, 150)), ("アタリ", lines(2, 90)), ("線画", lines(3, 20))):
                w.on_status(f"工程 1/9「{phase}／描く」: ")
                self.put(phase, marked(img))
            w.on_status("工程 4/9「清書／描く」: ")
            self.assertFalse(self.layer("構図ラフ").visible, "線画が終わって清書に入ったのに、構図ラフが見えている")
            self.assertFalse(self.layer("アタリ").visible, "線画が終わって清書に入ったのに、アタリが見えている")
            self.put("清書", lines(4, 10))
            w.on_status("工程 5/9「下塗り／描く」: ")
            visible = {x.name for x in w.canvas.layers if x.visible}
            self.assertFalse(visible & {"構図ラフ", "アタリ", "線画"}, f"下塗りの間に見えているレイヤー: {visible}")
            self.assertIn("清書", visible)

            def guide_row():
                row = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("L"))[6:11, 12:108]
                return int((row < 200).sum())
            self.assertEqual(guide_row(), 0, "下塗りの間の見えている絵に、構図ラフ・アタリ・線画の線がある")
            paint = Image.new("RGB", (W, H), "white")
            ImageDraw.Draw(paint).rectangle((35, 35, 88, 170), fill=(183, 147, 132))
            self.put("下塗り", paint)
            visible = {x.name for x in w.canvas.layers if x.visible}
            self.assertFalse(visible & {"構図ラフ", "アタリ", "線画"}, f"下塗りの絵のあとに見えているレイヤー: {visible}")
            self.assertTrue({"清書", "塗り"} <= visible, visible)
            self.assertEqual(guide_row(), 0)

    def test_tool_way_hides_before_drawing_clean(self):
        """道具で描く経路でも、清書を描き始める前に構図ラフとアタリを隠す"""
        w = self.w
        w.canvas.new_canvas(W, H)
        w._pro_reset()
        live = w._run_layers()
        for kind, img in (("構図ラフ", lines(2, 150)), ("アタリ", lines(2, 90)), ("線画", lines(3, 20))):
            w._tool_prepare(img, kind, "pen", live)
        self.assertTrue(live["構図ラフ"].visible and live["アタリ"].visible)
        w._tool_prepare(lines(4, 10), "清書", "gpen", live)
        self.assertFalse(live["構図ラフ"].visible)
        self.assertFalse(live["アタリ"].visible)


def _figure():
    """人物の形の色の絵（空・地面・人物）。印の線は空の一色の所に引く"""
    ref = Image.new("RGB", (256, 384), "#cfe3f0")
    d = ImageDraw.Draw(ref)
    d.rectangle([0, 300, 256, 384], fill="#7a9a5a")
    d.ellipse([98, 40, 158, 104], fill="#f1d2b4", outline="#3a2a20", width=2)
    d.polygon([(100, 108), (156, 108), (176, 230), (80, 230)], fill="#c84a5a", outline="#3a2020")
    d.rectangle([104, 230, 120, 320], fill="#f1d2b4")
    d.rectangle([136, 230, 152, 320], fill="#f1d2b4")
    return ref


class CleanTracesOnlyInkTest(unittest.TestCase):
    """本物の Pro の描く道（phases.draw）を通し、構図ラフとアタリにだけ印の線を足して、清書が印の線をなぞらないことを数える"""

    def test_clean_strokes_avoid_guide_only_lines(self):
        from atelier.ai import atari_strokes, rough_strokes, stroke_shapes
        from tests.test_phase_tools import Clean

        ref = _figure()

        class Painter:
            def paint(self, *_args, **_kwargs):
                return ref.copy()

        def with_mark(real, tool, what="中心線"):
            # ラフ画は rough_strokes.outline_plan(base)、アタリは atari_strokes.strokes(base, frame, ...) で作る
            def wrapped(base, *a, **k):
                got, info = real(base, *a, **k)
                w, h = base.size
                sx, sy = w / ref.width, h / ref.height
                mark = stroke_shapes.stroke(tool, (20, 20, 20), 3.0, [(MARK_X0 * sx, MARK_Y * sy), (MARK_X1 * sx, MARK_Y * sy)],
                                            what, w, h, flat=1.0)
                return list(got) + [mark], info
            return wrapped

        got = {}

        def keep(image):
            tag = image.info.get(phases.PHASE_TAG) or {}
            got.setdefault(tag.get("layer"), []).append((image.copy(), list(tag.get("strokes") or [])))

        with TemporaryDirectory() as folder, \
                mock.patch.object(rough_strokes, "outline_plan", with_mark(rough_strokes.outline_plan, "pencil", "輪郭")), \
                mock.patch.object(atari_strokes, "strokes", with_mark(atari_strokes.strokes, "color_pencil")):
            phases.draw(Painter(), "a girl standing in a meadow", 7, ref.size, Path(folder), checks=Clean, only_draw=True,
                        prefer_quality=True, original_request="a girl standing in a meadow", on_preview=keep)

        def on_mark(image):
            a = np.asarray(image.convert("L").resize(ref.size))
            band = a[MARK_Y - MARK_NEAR:MARK_Y + MARK_NEAR + 1, MARK_X0 + MARK_NEAR:MARK_X1 - MARK_NEAR]
            return int((band < 200).sum())

        # 印がラフ画かアタリに届いている（届かないまま通る試験にしない）
        for lay in ("構図ラフ", "アタリ"):   # 両方に届いている（片方の差し込みが空振りしたまま通る試験にしない）
            guide = [on_mark(im) for im, _s in got.get(lay, [])]
            self.assertTrue(guide and max(guide) > 0, f"印の線が{lay}に届いていない: {guide}")
        cleans = got.get("清書", [])
        self.assertTrue(cleans, f"清書の絵が窓に渡っていない: {list(got)}")
        for image, strokes in cleans:
            self.assertEqual(on_mark(image), 0, "清書の絵に、構図ラフとアタリにしか無い線がある")
            self.assertTrue(strokes, "清書のストロークが渡っていない")
            sx, sy = ref.width / image.width, ref.height / image.height
            hits = [(round(x * sx), round(y * sy)) for line in strokes for x, y, *_p in line["points"]
                    if abs(y * sy - MARK_Y) <= MARK_NEAR and MARK_X0 + MARK_NEAR <= x * sx <= MARK_X1 - MARK_NEAR]
            self.assertEqual(hits, [], "清書のストロークが、構図ラフとアタリにしか無い線の上を通った")


    def test_line_art_exit_never_becomes_the_rough_copy(self):
        """線画の出口の形・数の見張りが崩れを読んでも、線画を入り口の鉛筆の下描き（構図ラフとアタリから作った絵）に戻さない。
        前は戻していて、線画のレイヤーが下描きの写しになり、清書が構図ラフとアタリの写しをなぞった。
        構図ラフにだけ形の線（下描きに写る線）の印を足し、見張りが線画の出口でだけ崩れを読むようにして流す"""
        import sys as _sys
        from atelier.ai import rough_strokes, stroke_shapes
        from tests.test_phase_tools import Clean

        ref = _figure()

        class Painter:
            def paint(self, *_args, **_kwargs):
                return ref.copy()

        def with_mark(real):
            # ラフ画の線は描き終わりの絵の輪郭（rough_strokes.outline_plan、0.1.227 から）。印はその並びに足す
            def wrapped(base, *a, **k):
                got, info = real(base, *a, **k)
                w, h = base.size
                sx, sy = w / ref.width, h / ref.height
                mark = stroke_shapes.stroke("pencil", (20, 20, 20), 3.0, [(MARK_X0 * sx, MARK_Y * sy), (MARK_X1 * sx, MARK_Y * sy)],
                                            "輪郭", w, h, flat=1.0)
                return list(got) + [mark], info
            return wrapped

        inks, got, flagged = set(), {}, []

        def keep(image):
            tag = image.info.get(phases.PHASE_TAG) or {}
            if tag.get("layer") == "線画":
                inks.add(image.tobytes())
            got.setdefault(tag.get("layer"), []).append(image.copy())

        class Checks(Clean):
            @staticmethod
            def request(image, prompt):
                frames = []
                f = _sys._getframe(1)
                while f is not None:
                    frames.append(f.f_code.co_name)
                    f = f.f_back
                if "shape_of" in frames and image.tobytes() in inks:
                    flagged.append(True)   # 線画の出口の見張りだけが、ペンの線に新しい崩れを読む
                    return {"readable": True, "missing": [], "extra": ["red balloon"], "read": []}
                return Clean.request(image, prompt)

        with TemporaryDirectory() as folder, \
                mock.patch.object(rough_strokes, "outline_plan", with_mark(rough_strokes.outline_plan)), \
                mock.patch.object(phases, "SAME_CHECKS", ("body", "points", "pose", "hands")):   # 頼みの検品の使い回しを外し、見張りの呼び出しを届かせる
            phases.draw(Painter(), "a girl standing in a meadow", 7, ref.size, Path(folder), checks=Checks,
                        prefer_quality=True, original_request="a girl standing in a meadow", on_preview=keep)

        def on_mark(image):
            a = np.asarray(image.convert("L").resize(ref.size))
            return int((a[MARK_Y - MARK_NEAR:MARK_Y + MARK_NEAR + 1, MARK_X0 + MARK_NEAR:MARK_X1 - MARK_NEAR] < 200).sum())

        self.assertTrue(flagged, "線画の出口の見張りが崩れを読んでいない（試験の前提が崩れている）")
        self.assertTrue(any(on_mark(im) for im in got.get("構図ラフ", [])), "印の線が構図ラフに届いていない")
        for lay in ("線画", "清書"):
            self.assertTrue(got.get(lay), f"{lay}の絵が窓に渡っていない: {list(got)}")
            for im in got[lay]:
                self.assertEqual(on_mark(im), 0, f"{lay}に、構図ラフにしか無い線がある（下描きの写し）")


if __name__ == "__main__":
    unittest.main()
