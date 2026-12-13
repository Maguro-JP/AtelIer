"""下塗りの確かめが、同じ崩れを同じ直し方で直せないまま終わりなく塗り直さないこと（下塗りの無限ループ）。

偽の模型の下塗りは、何度塗っても同じ絵で、同じ崩れ（頼んだ物が消える）を出す。利用者が止めなくても、
直し方を使い切って同じ絵と同じ崩れが出た所で進みが止まったとみて、残った崩れを付けて影へ進むことを見る"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from atelier.ai import scene_strokes
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop


class ProUnderpaintStallTest(unittest.TestCase):
    def test_same_flaw_same_method_stops_retrying_and_moves_on(self):
        red = (221, 35, 41)
        options, log = [], []

        class ShapeCheck(Clean):
            @staticmethod
            def request(image, prompt):
                missing = ["apple"] if image.getpixel((18, 36)) == red else []
                return {"readable": True, "missing": missing, "extra": [], "read": {}}

        def fill(_reference, size, *, stop, parts=None, figure=False, **kw):
            options.append((bool(kw.get("protect_edges")), kw.get("ink_guide") is not None))
            if len(options) > 20:
                raise AssertionError("下塗りの描き直しが終わりません")
            return Image.new("RGB", size, red), 1

        with TemporaryDirectory() as d, patch.object(scene_strokes, "flat_color", side_effect=fill), \
                patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            result = pro_stop.draw(Rec(), "red apple", 7, (64, 96), Path(d) / "k",
                                   checks=ShapeCheck, prefer_quality=True, say=log.append, pause_key="stall")
        # 直し方 3 つ（そのまま・縁を守る・線を手がかりにする）を 1 回ずつ試し、同じ直し方で同じ絵と同じ崩れが出た所で止める
        self.assertEqual(options, [(False, False), (True, False), (True, True), (True, True)], log[-20:])
        self.assertTrue(any("進みが止まったので" in m and "下塗り" in m for m in log), log[-20:])
        self.assertTrue(any(s["name"].startswith("影／") and s["status"] == "done" for s in result["plan"]), log[-20:])


if __name__ == "__main__":
    unittest.main()
