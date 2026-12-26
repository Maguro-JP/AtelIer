"""描いている間に、描けている正しい画素を消さない（薄くしない）ことを、窓の道具の立て方で最後まで描き、コマごとに数える（B-820〜B-822）。

「消えた」は、手本と合って見えていた画素が、あとのコマで手本から離れて見えること。道具の種類は問わない（紙の色で覆う、薄い灰色の線を
重ねる、下のレイヤーを薄くする、のどれも同じ）。塗りは上から塗り重ねて直すので、塗り重ねの筆が掛かる画素は
数えず、隠す・薄くする・透明に戻す動きが無いことを見る。
消さないために直しそのものを省くと、間違えた線が残る。なので、どの場面でも、足す所が描けて、消える線が消えることも一緒に確かめる。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 見るのは途中のコマに見えている画素で、速さではない

import numpy as np  # noqa: E402

SIZE = (416, 608)
INK, PAPER = 128, 170   # 線が見えている明るさと、消えて見える明るさ


def line(y, width=5.0, color=(20, 20, 20), x0=60, x1=360):
    pts = [(float(x), float(y), 1.0) for x in range(x0, x1 + 1, 10)]
    return {"tool": "gpen", "color": color, "width": width, "points": pts, "what": "line"}


def picture(lines):
    from atelier.paint import stroke_render
    return stroke_render.render(lines, SIZE).convert("RGB")


def shown(canvas):
    from atelier.app.window.image_convert import qimage_to_pil
    return np.asarray(qimage_to_pil(canvas.flatten()).convert("L")).astype(int)


def cuts(mask):
    """線が切れて見える画素の数。目に見えない 1〜2 画素の点（線の端の角など）は、直しの対象にもしない（refine_ops.SPECK）ので数えない"""
    from atelier.paint.line_mend_job import to_cover
    return int(to_cover(mask).sum())


class Stage:
    """小さな窓で、線の工程の絵を順に描く"""

    def __init__(self):
        from tests.test_pro_draw_with_tools import make_canvas
        from tests.test_pro_line_mend_real_size import window
        self.canvas = make_canvas(*SIZE)
        self.win = window(self.canvas)
        self.previous, self.rounds = None, 0
        self.on_frame = None

    def draw(self, case, lines, strokes=True, kind="清書", tool="gpen", image=None):
        """lines を描く。返りは (描く前の見え方, 描き終わりの見え方, 手本, 描けていたのに途中で消えて見えた画素)"""
        from atelier.paint import tool_player as tp
        img = image if image is not None else picture(lines)
        goal = np.asarray(img.convert("L")).astype(int)
        tag = {"phase": kind, "no": 1, "need": 5, "total": 1, "layer": kind, "tool": tool, **({"strokes": lines} if strokes else {})}
        before = shown(self.canvas)
        right, lost = (goal < INK) & (before < INK), np.zeros(goal.shape, bool)
        self.frames = []

        def look():
            nonlocal right, lost
            now = shown(self.canvas)
            lost |= right & (now >= PAPER)
            right |= (goal < INK) & (now < INK)
            self.frames.append(cuts(right & (now >= PAPER)))
            if callable(self.on_frame):
                self.on_frame(now)
        index, job = self.win._tool_prepare(img, kind, tool, parts_tag=tag, previous=self.previous, rounds=self.rounds)
        look()
        player = tp.ToolPlayer(self.canvas, threaded=False)
        player.paced = False
        player.start(job, index)
        while player.active():
            player.step(0.05)
            look()
        case.assertFalse(player.error, player.error)
        if hasattr(self.win, "_under_end"):
            self.win._under_end()   # 窓では、工程を描き終えた知らせ（_tool_phase_changed）が呼ぶ
        look()
        self.previous, self.rounds = img, self.rounds + 1
        return before, shown(self.canvas), goal, lost


class LineMendTest(unittest.TestCase):
    """直しの回。揺れただけの線、太さだけの直し、細く戻す直し、消える線、動いた線、足した線"""

    FIRST = [line(60), line(120), line(180, 3.0), line(240, 9.0), line(300), line(360), line(366, x0=200), line(480)]
    #        揺れる     そのまま   太くする         細く戻す         消える     12 画素動く / 隣の線に触れたまま消える / そのまま
    SECOND = [line(61), line(120), line(180, 7.0), line(240, 4.0), line(372), line(480), line(540)]

    def check(self, strokes):
        stage = Stage()
        stage.draw(self, self.FIRST, strokes)
        before, end, goal, lost = stage.draw(self, self.SECOND, strokes)
        self.assertEqual(0, int(lost.sum()), "描けていた正しい線が、直している間に消えた")
        from scipy.ndimage import binary_dilation
        want, was, now = goal < INK, before < INK, end < INK
        thick = np.zeros(goal.shape, bool)
        thick[170:191] = True
        new = thick & want & ~was
        self.assertGreater(int(new.sum()), 800, "見本に、太くする所が無い")
        self.assertGreater((new & now).sum() / new.sum(), 0.9, "太さだけの直しが描けていない")
        thin = np.zeros(goal.shape, bool)
        thin[230:251] = True
        old = thin & was & ~want
        self.assertGreater(int(old.sum()), 1000, "見本に、細く戻す所が無い")
        self.assertLess((old & now).sum() / old.sum(), 0.1, "太すぎた線が残った")
        gone = was & ~binary_dilation(want, iterations=1)
        self.assertGreater(int(gone.sum()), 1500)
        self.assertLess((gone & now).sum() / gone.sum(), 0.02, "消える線が残った")
        added = want & ~was
        self.assertGreater((added & now).sum() / added.sum(), 0.9, "足す線が描けていない")

    def test_with_strokes(self):
        self.check(True)

    def test_without_strokes(self):
        self.check(False)


class CleanInkTest(unittest.TestCase):
    def test_light_pen_does_not_cut_dark_lines(self):
        """清書の初回。薄い灰色と紙の白の線が、描けている黒い線の上を通っても、黒い線を削らない"""
        dark = [line(200, 7.0), line(300, 7.0)]
        light = [line(203, 9.0, (205, 205, 205)), line(297, 9.0, (255, 255, 255))]
        stage = Stage()
        # 手本は黒い線が上に見える絵。引く順は黒が先
        _b, end, goal, lost = stage.draw(self, dark + light, image=picture(light + dark))
        self.assertGreater(int((goal < INK).sum()), 3000)
        self.assertEqual(0, int(lost.sum()), "薄い色のペンが、描けている黒い線を削った")
        self.assertGreater(((goal < INK) & (end < INK)).sum() / (goal < INK).sum(), 0.9)

    def test_line_art_fades_where_the_pen_has_passed(self):
        """清書を始めても、まだ清書していない線画の線は濃いまま。描き終えたら線画のレイヤーは決まりの濃さになる"""
        from atelier.paint import pro_layers as pro
        lines = [line(y) for y in range(80, 560, 60)]
        stage = Stage()
        stage.draw(self, lines, kind="線画", tool="pen")
        stage.previous, stage.rounds = None, 0
        before, end, goal, lost = stage.draw(self, lines)
        self.assertGreater(int(((goal < INK) & (before < INK)).sum()), 5000, "線画が描けていない")
        self.assertEqual(0, max(stage.frames), "描けていた線画の線が、清書の途中のコマで薄くなって消えて見えた")
        self.assertEqual(0, cuts(lost))
        live = {x.name: x for x in stage.canvas.layers}
        self.assertAlmostEqual(pro.FADE["清書"]["線画"], live["線画"].opacity, places=2)
        self.assertIsNone(live["線画"].mask, "描いている間だけの薄めが、レイヤーマスクに残った")
        self.assertIsNone(live["線画"].veil, "描いている間だけの薄めが残った")

    def test_dropped_line_art_is_erased_one_by_one(self):
        """清書で無くした線画の線は、描き終わりの 1 コマでまとめて消えず、途中で 1 本ずつ消える。増える本数は、その線の分だけ"""
        kept = [line(y) for y in (60, 560)]
        dropped = [line(y) for y in range(140, 500, 60)]
        stage = Stage()
        stage.draw(self, kept + dropped, kind="線画", tool="pen")
        stage.previous, stage.rounds = None, 0
        dark = []

        def look(now):
            dark.append(int((now[110:510] < INK).sum()))
        look(shown(stage.canvas))
        one = dark[0] / len(dropped)
        self.assertGreater(one, 800, "線画が描けていない")
        stage.on_frame = look
        begun = []
        import atelier.paint.canvas as cmod
        real = cmod.Canvas.tool_stroke_begin

        def begin(canvas, *a, **k):
            begun.append(tuple(a[3])[:3])
            return real(canvas, *a, **k)
        cmod.Canvas.tool_stroke_begin = begin
        try:
            _b, end, goal, lost = stage.draw(self, kept)
        finally:
            cmod.Canvas.tool_stroke_begin = real
        self.assertEqual(0, dark[-1], "清書で無くした線が残った")
        self.assertLess(max(a - b for a, b in zip(dark, dark[1:])), one * 1.2, "無くした線が、1 コマで何本も消えた")
        self.assertEqual(0, cuts(lost))
        self.assertEqual(len(dropped), begun.count((255, 255, 255)), "無くした線を、1 本につき 1 回で消していない")
        alpha = {x.name: x for x in stage.canvas.layers}["清書"].image
        self.assertEqual(0, alpha.pixelColor(200, 260).alpha(), "下の線を消す 1 本が、清書のレイヤーに紙の色を置いた")

    def test_stopping_and_resuming_leaves_the_line_art_whole(self):
        """清書を途中で止めた回・失敗した回・途中の控えに、描いている間の薄めを残さない。再開して描き終えた線画を出し直しても、穴が無い"""
        lines = [line(y) for y in range(80, 560, 60)]
        for how in ("止める", "失敗"):
            with self.subTest(how):
                stage = Stage()
                stage.draw(self, lines, kind="線画", tool="pen")
                whole = shown(stage.canvas)
                art = next(x for x in stage.canvas.layers if x.name == "線画")
                moved = [line(y + 6, 3.0) for y in range(80, 560, 60)]
                tag = {"phase": "清書", "no": 1, "need": 5, "total": 1, "layer": "清書", "tool": "gpen", "strokes": moved}
                # 本物の窓の知らせの経路（_tool_phase_changed）を通す。帯の文とタイムラプスだけは、この小さな窓に無いので受け流す
                stage.win._tool_progress = stage.win._tool_failed = stage.win._tool_wait = lambda *a: None
                stage.win._tool_idle = stage.win._tool_painted = lambda *a: None
                stage.win.recorder = type("Recorder", (), {"add_presented": lambda self, img: None})()
                queue = stage.win._tool_queue()
                queue.threaded = queue.player.threaded = queue.player.paced = False
                queue.add("清書", lambda: stage.win._tool_prepare(picture(moved), "清書", "gpen", parts_tag=tag, previous=None, rounds=0))
                queue.player.timer.stop()
                while queue.active() and queue.player.strokes_done < 3:
                    queue.step(0.05)
                self.assertIsNotNone(art.veil, "清書を引いても、下の線画が薄くならない")
                self.assertIsNone(art.share().veil, "元に戻すの控えに、途中の薄めが入った")
                self.assertIsNone(art.mask, "途中の薄めがレイヤーマスクに入った（作業ファイルに保存される）")
                if how == "失敗":
                    queue.player.job.refine = None   # 次の比べの計算が失敗する
                    while queue.active():
                        queue.step(0.05)
                    self.assertTrue(queue.failures)
                else:
                    queue.finish()
                self.assertEqual((None, None, True, 1.0), (art.veil, art.mask, art.visible, art.opacity))
                self.assertEqual(0, int(((whole < INK) & (shown(stage.canvas) >= PAPER)).sum()), "止めたあとの線画に穴が残った")
                stage.previous, stage.rounds = None, 0
                stage.draw(self, moved)
                self.assertEqual((None, None, False), (art.veil, art.mask, art.visible))
                for x in stage.canvas.layers:
                    if x.name.startswith("清書"):
                        x.visible = False
                art.visible, art.opacity = True, 1.0
                stage.canvas.rebuild()
                self.assertEqual(0, int((shown(stage.canvas) != whole).sum()), "表示に戻した線画が、描いた時と違う")

    def test_moved_line_art_is_faded_near_the_pen(self):
        """清書が線画から 4 画素ずれて引かれたとき、描いた所の下の線画は、描き終わりを待たずに薄くなる（線が 2 本に見えない）"""
        from atelier.paint import tool_player as tp
        stage = Stage()
        stage.draw(self, [line(200, 3.0), line(500, 3.0)], kind="線画", tool="pen")
        clean = [line(206, 3.0), line(506, 3.0)]
        tag = {"phase": "清書", "no": 1, "need": 5, "total": 1, "layer": "清書", "tool": "gpen", "strokes": clean}
        index, job = stage.win._tool_prepare(picture(clean), "清書", "gpen", parts_tag=tag, previous=None, rounds=0)
        player = tp.ToolPlayer(stage.canvas, threaded=False)
        player.paced = False
        player.start(job, index)
        while player.active() and player.strokes_done < 1:
            player.step(0.05)
        now = shown(stage.canvas)
        a, b = int(now[199:202, 100:320].mean()), int(now[499:502, 100:320].mean())
        first, other = max(a, b), min(a, b)
        self.assertGreater(first, 150, "清書の線を引いた所の下に、ずれた線画が濃いまま見えている")
        self.assertLess(other, INK, "まだ清書していない所の線画まで薄くした")
        player.stop()


class ColorStageTest(unittest.TestCase):
    def test_painting_never_hides_fades_or_erases(self):
        """塗りの初回と直しの回。前からあるレイヤーは、表示・濃さ・マスク・画素のどれも変わらず、塗りに入る 1 コマで見え方も変わらない。
        塗ったレイヤーの画素は透明に戻らない。線画にだけある線は、塗りに入る前（清書を描き終えたとき）に消えている"""
        from PIL import Image, ImageDraw
        from atelier.paint import tool_player as tp
        stage = Stage()
        lines = [line(y, x1=200) for y in (80, 160, 240)]
        stage.draw(self, lines + [line(400, x1=200)], kind="線画", tool="pen")
        stage.previous, stage.rounds = None, 0
        _b, end, _g, lost = stage.draw(self, lines)
        self.assertEqual(0, cuts(lost))
        self.assertEqual(0, int((end[390:411] < 230).sum()), "清書に無い線画の線が、清書を描き終えても見えている")

        def look():
            return {id(x): (x.name, x.visible, x.opacity, None if x.mask is None else x.mask.cacheKey(), x.veil is None, x.image.cacheKey())
                    for x in stage.canvas.layers}
        first = Image.new("RGB", SIZE, "white")
        ImageDraw.Draw(first).rectangle((60, 60, 220, 260), fill=(200, 120, 90))
        second = first.copy()
        ImageDraw.Draw(second).rectangle((60, 180, 220, 300), fill=(250, 210, 190))
        previous = None
        for rounds, img in enumerate((first, second)):
            kept, before = look(), shown(stage.canvas)
            tag = {"phase": "下塗り", "no": 5, "need": 9, "total": 9, "layer": "塗り", "tool": "brush"}
            index, job = stage.win._tool_prepare(img, "塗り", "brush", parts_tag=tag, previous=previous, rounds=rounds)
            self.assertEqual(0, int((shown(stage.canvas) != before).sum()), "塗りに入る 1 コマで、見え方が変わった")
            work = stage.canvas.layers[index]
            self.assertNotIn(id(work), kept, "描いたレイヤーを使い回して塗り替えた")
            player = tp.ToolPlayer(stage.canvas, threaded=False)
            player.paced = False
            player.start(job, index)
            most, painted = np.zeros(SIZE[::-1], int), 0
            while player.active():
                player.step(0.05)
                alpha = tp.layer_rgba(stage.canvas, index)[..., 3].astype(int)
                self.assertFalse(((most > 0) & (alpha == 0)).any(), "塗った画素を透明に戻した")
                most = np.maximum(most, alpha)
                now = look()
                self.assertEqual(kept, {k: now.get(k) for k in kept}, "塗りの間に、前からあるレイヤーを変えた")
            self.assertFalse(player.error, player.error)
            painted = int((most > 0).sum())
            self.assertGreater(painted, 10000, "塗りを通っていない")
            previous = img
        got = shown(stage.canvas)[280:295, 80:200]
        self.assertLess(abs(float(got.mean()) - float(np.asarray(second.convert("L"))[280:295, 80:200].mean())), 12, "直しの色が塗れていない")

    def test_undercoat_still_splits_faces_by_thin_lines(self):
        """線画は清書を描き終えたときに隠れるが、下塗りの面は、清書の細い線の所でも分かれる。線画を見ないで分けると、半透明の細い線を
        線とみなせず、隣の面と 1 つにまとまって、下塗りの色が工程の絵から離れた"""
        from PIL import Image
        stage = Stage()
        stage.draw(self, [line(y) for y in (60, 280, 500)], kind="線画", tool="pen")
        stage.previous, stage.rounds = None, 0
        stage.draw(self, [line(60), line(280, 1.0, (80, 80, 80)), line(500)])
        self.assertFalse(stage.win.live["線画"].visible)
        # 上の面から下の面へ、線のまわりでなだらかに 20 暗くなる
        img = np.full((*SIZE[::-1], 3), (236, 220, 200), float)
        img[60:501, 60:361] = np.array([150, 100, 90.0]) - (np.clip(np.arange(60, 501) - 240, 0, 80) / 4.0)[:, None, None]
        tag = {"phase": "下塗り", "no": 5, "need": 9, "total": 9, "layer": "塗り", "tool": "brush"}
        _index, job = stage.win._tool_prepare(Image.fromarray(img.astype(np.uint8)), "塗り", "brush", parts_tag=tag, previous=None, rounds=0)
        off = float(np.abs(np.asarray(job._make(), float) - img)[60:500, 60:360].mean())
        self.assertLess(off, 0.6, "細い線の両側の面が、下塗りで 1 つにまとまった")


class CoverOrderTest(unittest.TestCase):
    def test_covers_are_not_laid_first(self):
        """間違えた線をまとめて消してから描かない。離れた所で消えるだけの線も、近くの線を引く直前に 1 本ずつ消す"""
        from atelier.paint.line_mend_job import woven
        from atelier.paint.tool_ops import Op

        def op(y, color):
            return Op("pen", color, 4.0, np.array([[60.0, y], [360.0, y]]), [1.0, 1.0], "line")
        covers = [op(y + 60.0, (255, 255, 255)) for y in (50, 250, 450)]
        draws = [op(float(y), (20, 20, 20)) for y in (50, 250, 450)]
        order = ["消す" if o.color == (255, 255, 255) else "描く" for o in woven(covers, draws)]
        self.assertEqual(["消す", "描く"] * 3, order)


if __name__ == "__main__":
    unittest.main()
