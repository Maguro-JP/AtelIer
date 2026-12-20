"""下塗りの直しが崩れを減らさないとき、保留で止めずに、直し方の段を上げて直しきり、影へ進むこと。

筆の塗りや直しの工程は、塗り直すたびに数画素だけ違う絵を出すことがある。0.1.384 からは、同じ直し方で崩れが
軽くならないと下塗りで保留にしたので、直しきらずに止まり、影より先へ進まず絵が描き終わらなかった。
進みが止まった直し方は捨てて、次の段（崩れの所だけを塗る → 広げる → 元絵の色を置く → その所だけ描き直す）へ
必ず上がり、同じ段へは戻らない（同じ絵と同じ直し方の終わらない繰り返しを作らない）。回数や秒では切らない"""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from PIL import Image

from atelier.ai import scene_strokes, underpaint_mend
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop

RED = (221, 35, 41)


class ShapeCheck(Clean):
    @staticmethod
    def request(image, prompt):
        missing = ["apple"] if image.getpixel((18, 36)) == RED else []
        return {"readable": True, "missing": missing, "extra": [], "read": {}}


def run(fill, log, keep):
    with patch.object(scene_strokes, "flat_color", side_effect=fill), \
            patch.object(pause_keep, "ROOT", keep.parent / "paused"):
        return pro_stop.draw(Rec(), "red apple", 7, (64, 96), keep,
                             checks=ShapeCheck, prefer_quality=True, say=log.append, pause_key="noprog")


class ProUnderpaintNoProgressTest(unittest.TestCase):
    def fill_counter(self, options):
        def fill(_reference, size, *, stop, parts=None, figure=False, **kw):
            options.append((bool(kw.get("protect_edges")), kw.get("ink_guide") is not None))
            if len(options) > 30:
                raise AssertionError("下塗りの直しが終わりません")
            out = Image.new("RGB", size, RED)
            # 塗るたびに隅の 1 画素だけが違う（崩れは変わらない）
            out.putpixel((len(options) % size[0], size[1] - 1), (len(options) * 7 % 255, 0, 0))
            return out, 1
        return fill

    def assert_reached_shadow(self, log, keep):
        steps = [m for m in log if m.startswith("工程 ")]
        self.assertTrue(any("「影／描く」" in m for m in steps), log[-10:])
        self.assertFalse(any("下塗り" in m and "保留" in m for m in log), [m for m in log if "保留" in m])
        report = json.loads((keep / "progress.json").read_text(encoding="utf-8"))
        self.assertNotEqual(report.get("state"), "paused")

    def test_same_flaw_with_slightly_different_paint_finishes_and_moves_on(self):
        options, log = [], []
        with TemporaryDirectory() as d:
            keep = Path(d) / "k"
            run(self.fill_counter(options), log, keep)
            # 塗り分け 3 つ（面に分ける・縁を守る・線でも分ける）を 1 回ずつ。同じ塗り分けは同じ絵しか出さないので、崩れの所を直す段へ上がり、元絵の色を置く段で崩れが消えて影へ進む
            self.assertEqual(options, [(False, False), (True, False), (True, True)], log[-10:])
            self.assertTrue(any(underpaint_mend.SAY["元の色を置く"] in m for m in log), log[-20:])
            self.assertTrue(any("「下塗り」の検品: 崩れは見つかりませんでした" in m for m in log), log[-20:])
            self.assertFalse(any("検品の読み違い" in m for m in log))
            self.assert_reached_shadow(log, keep)
            layer = sorted(keep.glob("layer-*-下塗り.png"))
            self.assertTrue(layer, list(keep.iterdir()))
            self.assertNotEqual(Image.open(layer[-1]).convert("RGB").getpixel((18, 36)), RED)

    def test_every_rung_fails_by_one_pixel_still_moves_on_without_loop(self):
        """どの段の直しも 1 画素だけ違う崩れた絵を返す（直しが効かない）。全部の段を 1 回ずつ上がり、
        同じ段へ戻らずに先へ進む（保留にしない）"""
        options, log, used = [], [], []

        def mend(fill, reference, method):
            used.append(method)
            if len(used) > 40:
                raise AssertionError("下塗りの直しが終わりません")
            out = fill.convert("RGB").copy()
            out.putpixel((len(used) % out.size[0], out.size[1] - 2), (len(used) * 5 % 255, 0, 0))
            return out

        with TemporaryDirectory() as d, patch.object(underpaint_mend, "mend", side_effect=mend):
            keep = Path(d) / "k"
            run(self.fill_counter(options), log, keep)
            self.assertEqual(options, [(False, False), (True, False), (True, True)], log[-10:])
            moved = [m for m in log if "別の直し方に移ります" in m]
            said = [next(k for k, v in underpaint_mend.SAY.items() if v in m) for m in moved]
            self.assertEqual(said, list(underpaint_mend.METHODS), moved)   # 段は必ず上がり、同じ段へ戻らない
            self.assertTrue(any("検品の読み違い" in m for m in log), log[-10:])
            self.assert_reached_shadow(log, keep)


if __name__ == "__main__":
    unittest.main()
