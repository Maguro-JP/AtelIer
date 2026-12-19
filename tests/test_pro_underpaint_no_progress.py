"""下塗りの直しが崩れを減らさないとき、同じ直し方を終わりなく繰り返さないこと（Pro の塗りの直しの無限ループ）。

筆の塗りや直しの工程は、塗り直すたびに数画素だけ違う絵を出すことがある。前は「同じ絵と同じ崩れ」のときだけ進みが
止まったとみたので、絵が少しでも違うと、同じ崩れのまま同じ直し方（線を手がかりにする）を終わりなく繰り返した。
崩れが前より減らないまま同じ直し方に戻ったら進みが止まったとみて、影へは進まずに下塗りで保留にすることを見る。
回数では切らない（崩れが減っている間は続ける）"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from atelier.ai import scene_strokes
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop


class ProUnderpaintNoProgressTest(unittest.TestCase):
    def test_same_flaw_with_slightly_different_paint_holds(self):
        red = (221, 35, 41)
        options, log = [], []

        class ShapeCheck(Clean):
            @staticmethod
            def request(image, prompt):
                missing = ["apple"] if image.getpixel((18, 36)) == red else []
                return {"readable": True, "missing": missing, "extra": [], "read": {}}

        def fill(_reference, size, *, stop, parts=None, figure=False, **kw):
            options.append((bool(kw.get("protect_edges")), kw.get("ink_guide") is not None))
            if len(options) > 30:
                raise AssertionError("下塗りの直しが終わりません")
            out = Image.new("RGB", size, red)
            # 塗るたびに隅の 1 画素だけが違う（崩れは変わらない）
            out.putpixel((len(options) % size[0], size[1] - 1), (len(options) * 7 % 255, 0, 0))
            return out, 1

        with TemporaryDirectory() as d, patch.object(scene_strokes, "flat_color", side_effect=fill), \
                patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            with self.assertRaises(pause_keep.Paused):
                pro_stop.draw(Rec(), "red apple", 7, (64, 96), Path(d) / "k",
                              checks=ShapeCheck, prefer_quality=True, say=log.append, pause_key="noprog")
        # 直し方 3 つを 1 回ずつ試し、崩れが減らないまま同じ直し方に戻った所で止める
        self.assertEqual(options, [(False, False), (True, False), (True, True), (True, True)], log[-10:])
        steps = [m for m in log if m.startswith("工程 ")]
        self.assertFalse(any(k in m for m in steps for k in ("「影／", "「明暗／", "「光源／")), steps)
        self.assertTrue(any("下塗り" in m and "保留" in m for m in log), log[-10:])


if __name__ == "__main__":
    unittest.main()
