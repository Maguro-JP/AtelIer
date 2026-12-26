"""下塗りの計算が崩した絵を、塗り直しの繰り返しにせず、線だけの絵へも戻さず、元の絵の色で 1 回塗り重ねて影へ進むこと。

前は下塗りの塗り方を替えて 3 回塗り直し、崩れの所だけを直す段をさらに上がった。塗り直すたびに線だけの絵へ戻り、
本物の回では下塗りを 4 回塗って 3 時間 16 分を使った（B-830）。偽の下塗りは絵の全体を赤く塗りつぶす。毎回 1 画素だけ違う形と、
検品が最後まで同じ崩れを読み続ける形でも、同じ直しを繰り返さず、崩れを隠さずに描き終わることを見る"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from atelier.ai import scene_strokes
from atelier.files import pause_keep
from tests import pro_stop
from tests.test_phase_tools import Clean, Rec

RED = (221, 35, 41)


class ProUnderpaintStallTest(unittest.TestCase):
    def run_with(self, always_bad=False, wobble=False):
        fills, log, base = [], [], []

        class ShapeCheck(Clean):
            @staticmethod
            def request(image, prompt):
                base.append(image) if not base else None
                bad = image.convert("RGB").getpixel((18, 36)) == RED or (always_bad and bool(fills) and image is not base[0])
                return {"readable": True, "missing": ["apple"] if bad else [], "extra": [], "read": {}}

        def fill(_reference, size, **_kw):
            fills.append(1)
            if len(fills) > 5:
                raise AssertionError("下塗りの描き直しが終わりません")
            out = Image.new("RGB", size, RED)
            if wobble:
                out.putpixel((len(fills), size[1] - 1), (len(fills) * 7, 0, 0))
            return out, 1

        with TemporaryDirectory() as d, patch.object(scene_strokes, "flat_color", side_effect=fill), \
                patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            got = pro_stop.draw(Rec(), "red apple", 7, (64, 96), Path(d) / "k", checks=ShapeCheck,
                                prefer_quality=True, say=log.append, pause_key="stall")
            layer = Image.open(sorted((Path(d) / "k").glob("layer-*-下塗り.png"))[-1]).convert("RGB").copy()
            inks = list((Path(d) / "k").glob("layer-*-清書.png"))
        self.assertEqual(len(fills), 1, "下塗りを塗り直した")
        self.assertFalse([m for m in log if "保留" in m or "清書に戻します" in m or "へ戻り、" in m])
        self.assertTrue(any(s["name"].startswith("影／") and s["status"] == "done" for s in got["plan"]), log[-10:])
        self.assertTrue(inks)   # 清書の線のレイヤーは残したまま
        return got, layer

    def test_a_ruined_underpaint_is_painted_over_once(self):
        for wobble in (False, True):
            with self.subTest(wobble=wobble):
                got, layer = self.run_with(wobble=wobble)
                self.assertNotEqual(layer.getpixel((18, 36)), RED)
                self.assertFalse([f for f in got["left"] if "apple" in str(f)], got["left"])

    def test_a_reading_that_never_clears_ends_and_is_reported(self):
        got, _layer = self.run_with(always_bad=True)
        self.assertEqual(sum("apple" in str(f) for f in got["left"]), 1, got["left"])
        self.assertFalse(got["complete"])


if __name__ == "__main__":
    unittest.main()
