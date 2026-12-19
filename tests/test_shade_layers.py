"""影・明暗・ハイライトを、塗りのあとにそれぞれ別のレイヤーに筆で描く（Pro と Plus。利用者の決まり、2026-12-12）。

確かめること:
- 工程の順は 清書 → 下塗り（塗り）→ 影 → 明暗 → ハイライト → 仕上げ で、「工程 i/N 名前」に 影・明暗・ハイライト が出る
- 描き終わると、窓に「影」「明暗」「ハイライト」の 3 枚が別々にあり、どれも中身がある（Pro は本物の窓、Plus は工程の絵）
- 塗りのレイヤーには影・明暗・ハイライトを混ぜない（3 枚を隠すと、塗りの工程の絵の見え方に戻る）
- 影の色は影のレイヤーにだけ描く。Pro の線画のレイヤーには影・明暗のペンの斜線を描き、清書には描かない。Plus の線画と清書には描かない
- 塗りは塗りだけで完成している。影・明暗・ハイライト・仕上げを隠すと、肌は 1 色の肌の色で、ハイライトの所に跡が無く、
  人物の中に紙の見える穴が無い（Pro は本物の窓で道具が描いたレイヤー、Plus は塗りの段の絵）
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import light_steps, phases  # noqa: E402
from tests.test_phase_tools import Clean, Rec  # noqa: E402

W, H = 160, 240
SHADES = ("影", "明暗", "ハイライト")
SHADOW_WHAT = "線で入れる影"   # 線画の影・明暗のペンの斜線のストロークの名前（atelier/ai/ink_shadow.py）


def shadow_pixels(strokes, size) -> int:
    """影の斜線のストロークが描く画素の数（0 なら線のレイヤーに影は無い）"""
    from atelier.paint.stroke_render import render

    marks = [s for s in strokes or () if s.get("what") == SHADOW_WHAT]
    if not marks:
        return 0
    return int((np.asarray(render(marks, size).convert("L")) < 250).sum())


def shaded(size=(W, H)):
    """色の土台の手本: 顔と服に、影の側の暗い面と光の点がある人物"""
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([40, 20, 120, 100], fill=(235, 200, 170), outline=(20, 20, 20), width=2)
    g.rectangle([45, 100, 115, 220], fill=(70, 90, 200), outline=(20, 20, 20), width=2)
    g.rectangle([47, 102, 78, 218], fill=(35, 45, 120))
    g.pieslice([42, 22, 118, 98], 90, 270, fill=(185, 150, 125))
    g.ellipse([95, 40, 105, 50], fill=(255, 245, 235))
    return im.resize(tuple(size)) if tuple(size) != (W, H) else im


class ShadedPainter(Rec):
    """白紙から描くと、陰影のある色の人物を返す偽の描き手"""

    def paint(self, prompt, seed, on_step=None, **kw):
        super().paint(prompt, seed, on_step=on_step, **kw)
        return shaded(kw.get("size") or (W, H))


class Seen(Clean):
    """崩れを返さず、目と肩の点も読める偽の検品。点が無いと仕上げの検品が「検品できません」になり、
    検品を通るまで直しの工程を足し続ける（工程の数に上限は無い）ので、描き終わらない"""

    @staticmethod
    def points(image):
        w, h = image.size
        return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15), "right_ear": (w * .6, h * .15),
                "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}


def changed(a, b) -> int:
    x = np.asarray(a.convert("RGB"), np.int16)
    y = np.asarray(b.convert("RGB").resize(a.size), np.int16)
    return int((np.abs(x - y).max(axis=2) > 0).sum())


def pro_run():
    shown, said = [], []
    with TemporaryDirectory() as d:
        got = phases.draw(ShadedPainter(), "1girl, school uniform", 7, (W, H), Path(d) / "k", say=said.append,
                          checks=Seen, prefer_quality=True,
                          on_preview=lambda im: shown.append(im.copy()) if phases.PHASE_TAG in im.info else None)
    return got, shown, said


class SplitTest(unittest.TestCase):
    def test_plus_split_keeps_the_picture_and_fills_each_layer(self):
        """Plus: 生成の絵を 塗り・細部・影・明暗・ハイライト の積み重ねに分ける（細部は #493）。影から先の段は前の段と違い、最後は元の絵そのもの"""
        im = shaded()
        steps = light_steps.split(im)
        self.assertEqual(list(steps), ["塗り", "細部", "影", "明暗", "ハイライト"])
        self.assertGreater(changed(steps["塗り"], im), 0)   # 塗りは陰影を抜いた固有色
        for prev, name in zip(("細部", "影", "明暗"), SHADES):
            self.assertGreater(changed(steps[name], steps[prev]), 0, name)
        self.assertEqual(steps["ハイライト"].tobytes(), im.tobytes())


class ProShadeLayersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.got, cls.shown, cls.said = pro_run()

    def tags(self):
        return [im.info[phases.PHASE_TAG] for im in self.shown]

    def test_order_and_progress_names(self):
        """工程の順は 清書 → 下塗り → 影 → 明暗 → ハイライト → 仕上げ。「工程 i/N 名前」に 3 つの工程が出る"""
        at = [phases.NAMES.index(n) for n in ("清書", "下塗り", "影", "明暗", "ハイライト", "仕上げ")]
        self.assertEqual(at, sorted(at))
        for name in SHADES:
            self.assertTrue(any(m.startswith("工程 ") and f"「{name}／描く」" in m for m in self.said), name)
            self.assertEqual(phases.layer_of(name), name)
        self.assertEqual(phases.layer_of("下塗り"), "塗り")
        self.assertEqual(phases.layer_of("仕上げ"), "仕上げ")

    def test_each_shade_goes_to_its_own_layer_with_content(self):
        """影・明暗・ハイライトの絵は、それぞれ同じ名前のレイヤーへ筆（brush）で渡り、3 つで前の工程の絵を変える。
        Pro は手本（模型が描いた絵）の明るさの形から描くので、塗りがもう手本と同じ明るさの所（この平らな手本のハイライトの点）は
        描き足さない。どの工程も手本から遠ざけない（窓の 3 枚に中身があることは test_window_keeps_three_separate_layers が見る）"""
        tags = self.tags()
        ref = np.asarray(shaded(), np.int16)
        total = 0
        for name in SHADES:
            k = next(i for i, t in enumerate(tags) if t["layer"] == name)
            self.assertEqual(tags[k]["phase"], name)
            self.assertEqual(tags[k]["tool"], "brush")
            total += changed(self.shown[k], self.shown[k - 1])
            now = np.abs(np.asarray(self.shown[k].convert("RGB"), np.int16) - ref).mean()
            before = np.abs(np.asarray(self.shown[k - 1].convert("RGB"), np.int16) - ref).mean()
            self.assertLessEqual(now, before, name)
        self.assertGreater(total, 0)
        layers = [t["layer"] for t in tags]
        self.assertLess(layers.index("塗り"), layers.index("影"))
        self.assertLess(layers.index("影"), layers.index("明暗"))
        self.assertLess(layers.index("明暗"), layers.index("ハイライト"))

    def test_line_art_has_pen_shading_and_clean_ink_has_none(self):
        """Pro の線画の工程の絵には、影・明暗のペンの斜線（線で入れる影）がある。0.1.270 で線画から外して消えた（デグレ）ので戻した。
        清書は線画の道（影の線を含まない）からなぞるので、清書の工程の絵には影の斜線が無い"""
        rows = {r["phase"]: r for r in self.got["phases"]}
        self.assertGreater(rows["線画"]["numbers"].get("shadow_strokes", 0), 0)
        self.assertNotIn("shadow_strokes", rows["清書"]["numbers"])
        seen = {}
        for im in self.shown:
            tag = im.info[phases.PHASE_TAG]
            if tag["layer"] in ("線画", "清書"):
                seen[tag["layer"]] = shadow_pixels(tag.get("strokes"), im.size)
        self.assertEqual(set(seen), {"線画", "清書"})
        self.assertGreater(seen["線画"], 0)
        self.assertEqual(seen["清書"], 0)

    def test_window_keeps_three_separate_layers(self):
        """本物の窓に Pro の工程の絵を流すと、影・明暗・ハイライトの 3 枚が別々にあり、どれも中身がある。
        3 枚を隠すと塗りの工程の絵の見え方に戻る（塗りに混ぜていない）。
        利用者の選んだレイヤーは動かさない"""
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app

        qapp = app()
        d = Path(self.enterContext(TemporaryDirectory()))
        w = Window(Studio(FakeWords(), FakePainter(), d))
        w.tour_first = lambda *a, **k: False
        w.resize(1100, 760)
        w.show()
        qapp.processEvents()
        w.PRO_TOOL_THREADED = False   # 道具のコマは試験が進める（tests/test_pro_draw_with_tools.py の drain）
        w.canvas.new_canvas(W, H)
        chosen = w.canvas.layers[w.canvas.current]
        from tests.test_pro_draw_with_tools import drain
        w.thread = object()   # 描いている間だけ受け取る
        try:
            paint_seen = None
            for im in self.shown:
                w.show_preview(im)
                qapp.processEvents()
                if im.info[phases.PHASE_TAG]["layer"] == "塗り":
                    paint_seen = im
            w.thread = None
            drain(w)
            qapp.processEvents()
            layers = {l.name: l for l in w.canvas.layers}
            for name in SHADES:
                self.assertIn(name, layers)
                alpha = np.asarray(qimage_to_pil_rgba(layers[name].image))[..., 3]
                self.assertGreater(int((alpha > 0).sum()), 0, f"{name} のレイヤーが空")
            self.assertEqual([n for n in (l.name for l in w.canvas.layers) if n in SHADES], list(SHADES))
            names = [l.name for l in w.canvas.layers]
            self.assertLess(names.index("塗り"), names.index("影"))
            self.assertIs(w.canvas.layers[w.canvas.current], chosen)
            # 3 枚と仕上げを隠すと、塗りの工程の絵と同じ見え方（塗りに影を混ぜていない）
            for name in SHADES + ("細部", "仕上げ"):   # 塗りだけの見え方（#453 で細部は塗りの上の自分のレイヤーに描く）
                if name in layers:
                    layers[name].visible = False
            w.canvas.rebuild()
            # 道具（筆）で描くので画素は工程の絵と同じにはならない。影のレイヤーのある画素で、隠した見え方が
            # 影の工程の絵より塗りの工程の絵に近ければ、影は塗りに混ざっていない
            shadow_seen = next(im for im in self.shown if im.info[phases.PHASE_TAG]["layer"] == "影")
            at = np.asarray(qimage_to_pil_rgba(layers["影"].image))[..., 3] > 0
            hidden = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB"), np.float32)[at]
            to_paint = float(np.abs(hidden - np.asarray(paint_seen.convert("RGB"), np.float32)[at]).mean())
            to_shadow = float(np.abs(hidden - np.asarray(shadow_seen.convert("RGB"), np.float32)[at]).mean())
            self.assertLess(to_paint, to_shadow, (to_paint, to_shadow))
        finally:
            pl = getattr(w, "_phase_player", None)
            if pl is not None:
                pl.finish()
            w.thread = None
            w.dirty = False
            w.close()


def fill_alone_numbers(view, paint=None) -> dict:
    """影・明暗・ハイライトを隠した見え方（塗りだけ）の数。手本（shaded）の肌の面で測る。
    - trace: ハイライトの点の所の平均の色と、点のまわり（光の側の肌）の平均の色の差（各色の差の最大）
    - spread: 肌の影の側と光の側の平均の色の差（各色の差の最大。肌が 1 色なら小さい）
    - holes: 人物の中（塗りの工程の絵 paint で紙でない所を、中の白い点ごと埋めて、外の線の縁の 3 画素を除いた所。paint が無ければ手本）で、
      紙の白が見えている画素の数。外の線の外側のぼけ（灰色の縁）は紙の側なので数えない"""
    from scipy import ndimage
    v = np.asarray(view.convert("RGB"), np.int16)
    yy, xx = np.mgrid[:H, :W]
    skin = ((xx - 80) / 36.0) ** 2 + ((yy - 60) / 36.0) ** 2 <= 1.0           # 肌の楕円の内側（線から 4 画素離す）
    spot = ((xx - 100) / 4.0) ** 2 + ((yy - 45) / 4.0) ** 2 <= 1.0
    ring = ndimage.binary_dilation(spot, iterations=5) & ~ndimage.binary_dilation(spot, iterations=2) & skin & (xx > 84)
    lit, dark = skin & (xx > 84) & ~ndimage.binary_dilation(spot, iterations=2), skin & (xx < 76)
    mean = lambda m: v[m].mean(axis=0)   # noqa: E731
    figure = np.asarray((paint or shaded()).convert("RGB").resize((W, H))).min(axis=2) < 250
    figure = ndimage.binary_erosion(ndimage.binary_fill_holes(figure), iterations=3)
    return {"trace": float(np.abs(mean(spot) - mean(ring)).max()), "spread": float(np.abs(mean(lit) - mean(dark)).max()),
            "holes": int((figure & (v.min(axis=2) >= 250)).sum())}


FILL_TOL = 8   # 塗りだけの見え方で、同じ肌の面の中の色の差の上限（refine_ops.FINISH_TOL と同じ、目で見分けにくい差）


class FillAloneTest(unittest.TestCase):
    """塗りは塗りで完成させる。影・明暗・ハイライトを外すと、肌にハイライトの跡や影の色が残り、穴が開くことが無い"""

    def test_plus_paint_step_is_one_skin_color_without_holes(self):
        """Plus の塗りの段（light_steps.split の 塗り）。前は周りの明るさにそろえただけで、ハイライトの点が紙の色のまま残った"""
        got = fill_alone_numbers(light_steps.split(shaded())["塗り"])
        self.assertLessEqual(got["trace"], FILL_TOL, got)
        self.assertLessEqual(got["spread"], FILL_TOL, got)
        self.assertEqual(0, got["holes"], got)

    def test_pro_window_paint_layer_alone_is_one_skin_color_without_holes(self):
        """Pro の本物の窓で、道具が描き終えたレイヤーのうち、影・明暗・ハイライト・仕上げを隠した見え方。
        前は塗りのレイヤーに塗りの工程の絵（陰影の入った絵）をそのまま描いていた。全部を重ねた見え方は、最後の工程の絵と
        画素ごとに FINISH_TOL の内に収まったまま（重ねた見え方は悪くしない）"""
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.paint.refine_ops import FINISH_TOL
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        from tests.test_pro_draw_with_tools import drain

        _got, shown, _said = pro_run()
        qapp = app()
        d = Path(self.enterContext(TemporaryDirectory()))
        w = Window(Studio(FakeWords(), FakePainter(), d))
        w.tour_first = lambda *a, **k: False
        w.resize(1100, 760)
        w.show()
        qapp.processEvents()
        w.PRO_TOOL_THREADED = False
        w.canvas.new_canvas(W, H)
        w.thread = object()
        try:
            for im in shown:
                w.show_preview(im)
                qapp.processEvents()
            w.thread = None
            drain(w)
            qapp.processEvents()
            whole = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB"), np.int16)
            # 線は下絵で、色で消えてよい（decisions.md「線は下絵として扱い」。線を強調する画風だけ線の重ねが線を見せる）。
            # 色の工程は、手本の線の芯（清書の線の所で、手本が線の色の画素）を周りの面の色で埋めた絵に合わせるので（pro.fill_under_lines）、
            # 比べる相手も同じく埋めた最後の工程の絵にする。前は線の所まで最後の工程の絵と同じであることを求め、
            # 設計どおりに消えた線（この絵で 909 画素）と、白い紙にはみ出した線の縁と塗りの縁（592 画素。仕上げで白を置いて直した）を区別しなかった
            from atelier.paint import pro_layers
            ink = w._ink_core()
            target = shown[-1].convert("RGB") if ink is None else pro_layers.fill_under_lines(shown[-1], *ink)
            last = np.asarray(target, np.int16)
            self.assertEqual(0, int((np.abs(whole - last).max(axis=2) > FINISH_TOL).sum()))
            layers = {l.name: l for l in w.canvas.layers}
            for name in SHADES + ("細部", "仕上げ"):   # 塗りだけの見え方（#453 で細部は塗りの上の自分のレイヤーに描く）
                if name in layers:
                    layers[name].visible = False
            paint = next(im for im in reversed(shown) if im.info[phases.PHASE_TAG]["layer"] == "塗り")
            view = qimage_to_pil(w.canvas.flatten())
            got = fill_alone_numbers(view, paint)
            self.assertLessEqual(got["trace"], FILL_TOL, got)
            self.assertLessEqual(got["spread"], FILL_TOL, got)
            self.assertEqual(0, got["holes"], got)
        finally:
            pl = getattr(w, "_phase_player", None)
            if pl is not None:
                pl.finish()
            w.thread = None
            w.dirty = False
            w.close()


class PlusShadeStagesTest(unittest.TestCase):
    def test_plus_stages_put_shades_on_their_own_layers_and_none_on_ink(self):
        """Plus: 塗りのあとに 影・明暗・ハイライト の段がそれぞれの表示レイヤーで渡り、どれも前の段と違う。
        線画と清書の段には影の斜線が 1 本も無い（直す前は 18 本 383 画素と 18 本 392 画素）"""
        from atelier.ai import plus_pipeline

        stages = []
        with TemporaryDirectory() as d:
            plus_pipeline.run(ShadedPainter(), "1girl, school uniform", 7, (W, H), Path(d) / "k",
                              be_inspected=lambda im, p: None,
                              on_stage=lambda im, row: stages.append((row["numbers"].get("display_layer"), im, row)))
        shown = [(layer, im, row) for layer, im, row in stages if layer]
        layers = [s[0] for s in shown]
        for name in ("塗り",) + SHADES:
            self.assertIn(name, layers)
        k = layers.index("塗り")
        # この絵は影と光の点だけで、塗り分ける細部が無いので、細部の段は外れて下塗りの次が影になる（#493）
        self.assertNotIn("細部", layers)
        self.assertEqual(layers[k:k + 4], ["塗り", "影", "明暗", "ハイライト"])
        for j in range(k + 1, k + 4):
            self.assertGreater(changed(shown[j][1], shown[j - 1][1]), 0, layers[j])
        inks = [(layer, im, row) for layer, im, row in shown if layer in ("線画", "清書")]
        self.assertEqual({layer for layer, _im, _row in inks}, {"線画", "清書"})
        for layer, im, row in inks:
            self.assertEqual(shadow_pixels(row.get("drawing_strokes"), im.size), 0, layer)


if __name__ == "__main__":
    unittest.main()
