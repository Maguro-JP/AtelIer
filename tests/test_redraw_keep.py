"""囲みの描き直しは、消してから描く指定（clean）でも、囲みを丸ごと消さずに元の絵を土台にする。

直しは鉛筆と消しゴムと同じで、間違えた線だけを消し、そこだけを描き直す。広く消すと物が変わる
（CLAUDE.md の「ユーザーの決めたこと」、decisions.md の 2026-10-24 と 2026-11-28）。
run 46166441393: 丸ごと消して 0.45 で描くと頭が肌色の四角になり、0.9 に上げると髪の色が変わり囲みの縁が
見えた。消さずに 0.45 で描き直した絵だけが、元の髪・目のまま顔を描き直した。
模型に渡る土台と強さを本物の _redraw の道で見る試験は test_redraw_original_base。
囲みの中を消す erase そのものは、利用者が囲んだ所を消す加工（edit_tools.erase）で使い続けている"""
import ast
import inspect
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import engine


class RedrawKeepsTheOriginalTest(unittest.TestCase):
    def _picture(self):
        im = Image.new("RGB", (64, 96), (160, 150, 150))
        d = ImageDraw.Draw(im)
        d.ellipse([16, 8, 48, 40], fill=(30, 30, 50))       # 髪
        d.ellipse([22, 16, 42, 38], fill=(240, 210, 190))   # 顔
        mask = Image.new("L", im.size, 0)
        ImageDraw.Draw(mask).rectangle([12, 4, 52, 44], fill=255)
        return im, mask

    def test_without_clean_the_base_is_the_picture(self):
        im, mask = self._picture()
        base = engine.redraw_base(im, mask, False)
        self.assertTrue(np.array_equal(np.asarray(base), np.asarray(im)))

    def test_clean_keeps_inside_and_outside(self):
        """消してから描く指定でも、囲みの外も中も 1 画素も変えずに土台にする（中の髪と顔を消さない）"""
        im, mask = self._picture()
        base = engine.redraw_base(im, mask, True)
        a, o, m = np.asarray(base), np.asarray(im), np.asarray(mask) > 127
        self.assertTrue(np.array_equal(a[~m], o[~m]))                            # 囲みの外は 1 画素も変えない
        self.assertTrue(np.array_equal(a[m], o[m]))                              # 囲みの中も丸ごと消さない
        inside = a[m].reshape(-1, 3)
        self.assertTrue(any((c == [30, 30, 50]).all() for c in inside))         # 髪の色が残る
        self.assertTrue(any((c == [240, 210, 190]).all() for c in inside))      # 顔の色も残る

    def test_erase_tool_spreads_the_surroundings(self):
        """囲んだ所を消す加工（edit_tools.erase が使う engine.erase）は、消した物の色で平らに塗らず、
        周りの色を内へ広げる。描き直しの土台には使わない（test_clean_keeps_inside_and_outside）"""
        im = Image.new("RGB", (64, 96), (200, 200, 200))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 31, 95], fill=(60, 60, 90))      # 左半分は暗い色
        d.ellipse([22, 16, 42, 38], fill=(240, 210, 190))   # 顔
        mask = Image.new("L", im.size, 0)
        ImageDraw.Draw(mask).rectangle([16, 8, 48, 44], fill=255)
        base = engine.erase(im, mask)
        a, m = np.asarray(base), np.asarray(mask) > 127
        inside = a[m]
        self.assertGreater(len(np.unique(inside.reshape(-1, 3), axis=0)), 1)    # 1 色の平らな塗りではない
        rows = inside.reshape(37, 33, 3)
        self.assertLess(rows[:, :8].reshape(-1, 3).mean(), rows[:, -8:].reshape(-1, 3).mean())   # 左は暗く右は明るい（周りが広がっている）

    def test_redraw_does_not_raise_strength_for_clean(self):
        """描き直しの道が、clean のときに囲みを丸ごと消す erase も、強さの引き上げも掛けていない"""
        src = inspect.getsource(engine.Painter._redraw)
        self.assertIn("redraw_base(", src)
        self.assertNotIn("erase(image, mask)", src)
        self.assertFalse(hasattr(engine, "CLEAN_STRENGTH"))


class PhasesMendKeepsTheOriginalTest(unittest.TestCase):
    def test_atari_mends_do_not_wipe_the_box(self):
        """精度優先のアタリの直し（土台の囲みの中の描き直し・回して空いた角・継ぎ目の帯）も、囲みを先に消さない（clean=False を渡す）。
        色の絵の囲みを丸ごと消して描くと、肌色の四角や白い塊のまま返った（上の run と同じ）"""
        from atelier.ai import phases
        tree = ast.parse(Path(phases.__file__).read_text(encoding="utf-8"))
        funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
        for name in ("redraw_base", "fill_holes", "seam_redraw"):
            calls = [c for c in ast.walk(funcs[name]) if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
                     and c.func.attr == "redraw" and isinstance(c.func.value, ast.Name) and c.func.value.id == "painter"]
            self.assertTrue(calls, name)
            for c in calls:
                clean = [k.value for k in c.keywords if k.arg == "clean"]
                self.assertTrue(clean and isinstance(clean[0], ast.Constant) and clean[0].value is False, name)


if __name__ == "__main__":
    unittest.main()
