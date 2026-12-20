"""Pro の色の工程の塗り方と、清書の線の扱いを、本物の窓の工程の立て方（_tool_prepare）と Canvas・ToolPlayer で数える試験。

- 色の工程は人の塗り方の運び（atelier/paint/human_paint.py）で、太い筆から細い筆へ重ねて塗る。前は Plus の塗りの運びで
  区画を縁から帯で埋め切ってから次へ移り、最後に 1 画素の筆で残りを拾った（プリンターのような動き）
- 線は下絵。清書の線のレイヤーは色のレイヤーの下に置き（decisions.md 2026-12-05 の順）、色で消えてよい。色のレイヤーは
  線の下も面として塗る（線の形の穴を開けない）。色の筆は線をなぞらない（線を消しに行く動きを見せない）。
  描いた線のレイヤーは、どの画風でも消さない・隠さない（0.1.308）。線を強調する画風は、一番上の「線の重ね」が線を見せる
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 描く様子は高速モード（16 倍）で流す。見るのは筆の動き・レイヤー・出来た絵で、速さではない

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from tests import test_pro_draw_with_tools as T  # noqa: E402

BOX = ([20, 15, 108, 100], [35, 100, 93, 180])


def _lines(size):
    """清書の線（黒、太さ 3）を透明の上に置いた絵"""
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    g = ImageDraw.Draw(im)
    g.ellipse(BOX[0], outline=(0, 0, 0, 255), width=3)
    g.rectangle(BOX[1], outline=(0, 0, 0, 255), width=3)
    return im


def _flat(size):
    """線の無い固有色の手本（模型の塗りの絵が線を描かなかった形）"""
    im = Image.new("RGB", size, "white")
    g = ImageDraw.Draw(im)
    g.ellipse(BOX[0], fill=(240, 200, 170))
    g.rectangle(BOX[1], fill=(80, 90, 200))
    return im


class ProColorPhaseTest(unittest.TestCase):
    setUp = T.ProWindowDrawsWithToolsTest.setUp
    _close = T.ProWindowDrawsWithToolsTest._close

    def _paint(self, keep_lines):
        from atelier.app.window.image_convert import qimage_from_pil, qimage_to_pil, qimage_to_pil_rgba
        from atelier.paint.tool_player import ToolPlayer
        w = self.w
        w._pro_keep_lines = keep_lines
        w._pro_keep_ink = keep_lines   # 線の重ねを置く回か（_pro_line_overlay が読む）
        size = w.canvas.size_px()
        line = _lines(size)
        w._tool_prepare(line.convert("RGB"), "清書", "gpen")
        w._run_layers()["清書"].image = qimage_from_pil(line)   # 清書は描き終えた形で置く（試験が見るのは塗りの工程）
        w.canvas.rebuild()
        index, job = w._tool_prepare(_flat(size), "塗り", "brush")
        p = ToolPlayer(w.canvas, threaded=False)
        # 1 歩は 3 コマ（0.05 秒 × 60 × 1）。塗る所の少ない工程は大きい筆の数本で塗り終えるので、速すぎると 1 歩で塗り終わり、
        # 塗っている途中のコマ（筆先の丸を見るコマ）が残らなかった。筆は人の筆の tool_motion.PRO_SPEED 倍（4 倍）で進むので、
        # 1 歩に進む道のりは前の rate 2（筆が人の 2 倍のとき）と同じ
        p.rate = 1.0
        p.start(job, index)
        steps = []   # 筆が画素を置いたコマごとの (置いた区切り, 増えた画素)
        prev = np.asarray(qimage_to_pil_rgba(w.canvas.layers[index].image)).copy()
        # 筆が画素を置いたコマごとに、筆の印（brush_tip.TipView の丸と柄）が見えたか、筆の大きさの円（show_detail）を渡したかを数える
        self.tip_frames = self.tip_shown = self.detail_fed = 0
        fed = []
        real_detail = w.canvas.show_detail

        def detail(*a, **k):
            fed.append(a)
            return real_detail(*a, **k)
        w.canvas.show_detail = detail
        while p.active():
            del fed[:]
            p.step(0.05)
            if job.dabs and not job.done:
                tv = getattr(w.canvas, "_tool_tip", None)
                self.tip_frames += 1
                self.tip_shown += int(tv is not None and any(x.isVisible() for x in (tv.ring, tv.anchor, tv.shaft)))
                self.detail_fed += int(bool(fed))
            now = np.asarray(qimage_to_pil_rgba(w.canvas.layers[index].image)).copy()
            changed = (now != prev).any(axis=2)
            if changed.any() or job.dabs:
                steps.append((list(job.dabs), changed))
            prev = now
        w.canvas.show_detail = real_detail
        self.assertIsNone(p.error)
        core = np.asarray(line)[..., 3] >= 128
        out = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB")).astype(int)
        paint = np.asarray(qimage_to_pil_rgba(w._run_layers()["塗り"].image)).astype(int)
        return p, core, out, paint, steps

    def _order(self):
        names = [x.name for x in self.w.canvas.layers]
        return names.index("清書") < names.index("塗り")

    def test_strong_line_style_keeps_the_clean_lines(self):
        """線を強調する画風: 清書は塗りの下（表の順）。描き終えたあとの線の重ね（一番上）で、清書の線の芯が見える"""
        from atelier.app.window.image_convert import qimage_to_pil
        p, core, out, paint, _steps = self._paint(True)
        self.assertTrue(self._order(), "清書のレイヤーが塗りの下に無い")
        flat = np.asarray(_flat(out.shape[1::-1])).astype(int)
        far = ~core & (flat.min(axis=2) < 250)
        self.assertEqual(0, int((np.abs(out - flat).max(axis=2) > FINISH)[far].sum()), "線の外の塗る所が手本と違う")
        self.w._tool_prepare(_flat(self.w.canvas.size_px()), "影", "brush")
        self.assertTrue(self.w._run_layers()["清書"].visible, "線を強調する画風で清書を隠した")
        self.w._pro_line_overlay()
        names = [x.name for x in self.w.canvas.layers]
        self.assertEqual(names[-1], "線の重ね")
        self.assertLess(names.index("清書"), names.index("塗り"))
        self.assertLess(names.index("塗り"), names.index("影"))
        # 線の重ね（周りの色を暗くした色トレス。pro.TRACE_DARK）は、清書の線の芯を全部、濃い画素で受け持つ
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        over = np.asarray(qimage_to_pil_rgba(self.w._run_layers()["線の重ね"].image))
        kept = float((over[..., 3][core] >= 128).mean())
        self.assertGreaterEqual(kept, 0.99, f"清書の線の芯のうち線の重ねが受け持つ割合 {kept:.3f}")
        shown = np.asarray(qimage_to_pil(self.w.canvas.flatten()).convert("RGB")).astype(int)
        self.assertLess(float(shown[core].mean()), float(flat[core].mean()) * 0.8, "線の重ねの線が見え方で暗くなっていない")

    def test_default_style_follows_the_painting(self):
        """線を強調しない画風: 塗りのレイヤーは線の下も面として塗り（穴が無い）、清書は塗りの下（色で消えてよい）。
        色の工程の途中（影）でも、描き終えたあと（_tool_lines_to_sketch）でも清書のレイヤーを隠さない・消さない。
        見え方は線の外で手本と FINISH の内で同じ"""
        p, core, out, paint, _steps = self._paint(False)
        flat = np.asarray(_flat(out.shape[1::-1])).astype(int)
        self.assertTrue(self._order(), "清書のレイヤーが塗りの下に無い")
        body = (255 - flat).max(axis=2) > FINISH   # 紙と FINISH より違う、塗る所（それより小さい差は筆で塗らずに残す）
        self.assertTrue((paint[..., 3][core & body] == 255).all(), "塗りのレイヤーに線の形の穴がある")
        self.assertEqual(0, int((paint[..., :3].max(axis=2) < 90)[core & body].sum()), "塗りのレイヤーが線の下を線の色で塗った")
        self.w._tool_prepare(_flat(self.w.canvas.size_px()), "影", "brush")
        self.assertTrue(self.w._run_layers()["清書"].visible, "描き終える前に清書を隠した（絵の線が一度に消える）")
        self.w._tool_lines_to_sketch()
        self.assertTrue(self.w._run_layers()["清書"].visible, "描き終えたあとに清書を隠した（描いた線を消さない）")
        from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
        # 清書のレイヤーは隠さないが、塗りの下にあるので、見え方は線の外で手本と FINISH の内で同じ（線の所は塗りの面の色）
        shown = np.asarray(qimage_to_pil(self.w.canvas.flatten()).convert("RGB")).astype(int)
        # 線の下とみる所は、清書の線の芯を 1 画素広げた所（_ink_core。線の下を面の色で埋める所）
        line = np.asarray(_lines(out.shape[1::-1]).filter(ImageFilter.MaxFilter(3)))[..., 3] > 0
        self.assertEqual(0, int((np.abs(shown - flat).max(axis=2) > FINISH)[~line].sum()), "線の外の見え方が手本と違う")
        ink = np.asarray(qimage_to_pil_rgba(self.w._run_layers()["清書"].image))[..., 3] >= 128
        self.assertTrue((ink == core).all(), "清書のレイヤーの線を消した・変えた")

    def test_color_phase_paints_with_layered_brush_strokes(self):
        """太い筆から細い筆へ重ねて塗る。置いた画素はどのコマも、そのコマの筆の区切りの中（最後に一度に置く所が無い）"""
        p, core, out, paint, steps = self._paint(False)
        self.assertGreater(p.strokes_done, 0)
        h, w = core.shape
        yy, xx = np.mgrid[0:h, 0:w]
        outside = 0
        radii = []
        for dabs, changed in steps:
            inside = np.zeros_like(changed)
            for a, b, r in dabs:
                dx, dy = b[0] - a[0], b[1] - a[1]
                n = dx * dx + dy * dy
                t = np.clip(((xx - a[0]) * dx + (yy - a[1]) * dy) / n, 0, 1) if n else 0.0
                inside |= (xx - (a[0] + t * dx)) ** 2 + (yy - (a[1] + t * dy)) ** 2 <= (r + 1) ** 2
                radii.append(r)
            outside += int((changed & ~inside).sum())
        self.assertEqual(0, outside, "筆の区切りの外で画素が変わった（一度に置いた所がある）")
        self.assertGreater(self.tip_frames, 0)
        self.assertEqual(0, self.tip_shown, "色の工程のコマで筆の印（ペンの絵の丸と柄）を出した（F103）")
        self.assertEqual(self.tip_frames, self.detail_fed, "色の工程のコマで筆の大きさの円を渡していない（F104）")
        self.assertGreater(radii[0], radii[-1], "太い筆から細い筆の順に塗っていない")

    def test_shadow_layer_only_darkens_and_keeps_the_paint(self):
        """影は塗りの上の別のレイヤーに、暗くする所だけを置く。影のレイヤーの画素は半透明（下の塗りを隠さない）で、
        重ねた見え方は下の見え方より明るくならない。筆が塗る間、どのコマも見え方が手本から遠ざからず、白く戻らず、線の画素も変わらない"""
        from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
        from atelier.paint.tool_player import ToolPlayer
        p, core, out, paint, _steps = self._paint(False)
        w = self.w
        size = w.canvas.size_px()
        shade = np.asarray(_flat(size)).astype(np.float32)
        shade[:, size[0] // 2:] *= 0.7   # 右半分に影
        shade = Image.fromarray(shade.astype(np.uint8))
        before = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB")).astype(int)
        index, job = w._tool_prepare(shade, "影", "brush")
        pl = ToolPlayer(w.canvas, threaded=False)
        pl.rate = 50.0
        pl.start(job, index)
        prev = before
        away = white = moved = 0
        while pl.active():
            pl.step(0.05)
            now = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB")).astype(int)
            if job.after is not None and job._started:
                goal = np.asarray(job.after).astype(int)
                e0, e1 = np.abs(prev - goal).max(axis=2), np.abs(now - goal).max(axis=2)
                away += int(((e1 > e0 + 2) & ~core).sum())
                white += int(((prev.min(axis=2) < 250) & (now.min(axis=2) >= 250)).sum())
                moved += int(((np.abs(now - prev).max(axis=2) > 2) & core).sum())
            prev = now
        self.assertIsNone(pl.error)
        self.assertEqual((0, 0, 0), (away, white, moved), "手本から遠ざかった画素、白く戻った画素、線の画素が変わった数")
        layer = np.asarray(qimage_to_pil_rgba(w._run_layers()["影"].image)).astype(int)
        drawn = layer[..., 3] > 0
        self.assertGreater(int(drawn.sum()), 0, "影を塗っていない")
        self.assertTrue((layer[..., 3][drawn] < 255).all(), "影のレイヤーが不透明な画素で下の塗りを隠した")
        near = np.asarray(_lines(size).filter(ImageFilter.MaxFilter(7)))[..., 3] > 0   # 線の下と縁は上の清書に隠れる
        self.assertFalse((drawn & ~near)[:, : size[0] // 2 - 4].any(), "影の無い所に影のレイヤーが色を置いた")
        luma = np.array([0.299, 0.587, 0.114])
        self.assertTrue(((prev @ luma) <= (before @ luma) + 1)[~core].all(), "影の工程で見え方が明るくなった")

    def test_second_underpaint_after_check_keeps_the_paint(self):
        """確かめる工程のあとに下塗り（塗り）の絵がもう一度来ても、描いた塗りのレイヤーの画素は 1 つも消さない・変えない。
        直しは塗りのすぐ上の「塗り（直し）」に、直した囲み（直しの絵が前の絵と違う所）の中だけ重ねて塗る。囲みの外の見え方は
        1 画素も変えず、見え方は白く戻らない"""
        from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
        from atelier.paint.tool_player import ToolPlayer
        p, core, out, paint, _steps = self._paint(False)
        w = self.w
        size = w.canvas.size_px()
        again = _flat(size)
        g = ImageDraw.Draw(again)
        g.ellipse(BOX[0], fill=(230, 180, 150))           # 顔の色を直した絵
        g.rectangle((0, 0, size[0], 12), fill="white")   # 紙の白に戻す所（描いた色を消す向き。塗らない）
        held = np.asarray(qimage_to_pil_rgba(w._run_layers()["塗り"].image)).copy()
        shown0 = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB")).astype(int)
        index, job = w._tool_prepare(again, "塗り", "brush", previous=_flat(size))
        self.assertEqual("塗り（直し）", w.canvas.layers[index].name)
        pl = ToolPlayer(w.canvas, threaded=False)
        pl.rate = 50.0
        pl.start(job, index)
        prev, white = shown0, 0
        while pl.active():
            pl.step(0.05)
            now = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB")).astype(int)
            white += int(((prev.min(axis=2) < 250) & (now.min(axis=2) >= 250)).sum())
            prev = now
        self.assertIsNone(pl.error)
        after = np.asarray(qimage_to_pil_rgba(w._run_layers()["塗り"].image))
        self.assertEqual(0, int((after != held).any(axis=2).sum()), "確かめのあとに塗りのレイヤーの画素を変えた")
        self.assertEqual(0, white, "確かめのあとに見え方が白く戻った")
        outside = (np.asarray(again).astype(int) == np.asarray(_flat(size)).astype(int)).all(axis=2)
        outside[:20] = False   # 紙の白にした帯の縁のにじみ（_mend_box が囲みを広げる幅）は囲みの中
        grow = outside.copy()
        for _ in range(4):
            grow[1:-1, 1:-1] = grow[1:-1, 1:-1] & grow[:-2, 1:-1] & grow[2:, 1:-1] & grow[1:-1, :-2] & grow[1:-1, 2:]
        self.assertEqual(0, int(((np.abs(prev - shown0).max(axis=2) > 0) & grow).sum()), "直しの囲みの外の見え方が変わった")
        names = [x.name for x in w.canvas.layers]
        self.assertLess(names.index("清書"), names.index("塗り"))
        self.assertLess(names.index("塗り"), names.index("塗り（直し）"))
        mend = np.asarray(qimage_to_pil_rgba(w._run_layers()["塗り（直し）"].image))
        face = np.zeros(core.shape, bool)
        face[40:80, 40:90] = True
        self.assertGreater(int((mend[..., 3] > 0)[face & ~core].sum()), 0, "直しの絵の顔の色を重ねて塗っていない")


FINISH = 8   # refine_ops.FINISH_TOL（細い筆で塗り終える手本との差）


if __name__ == "__main__":
    unittest.main()
