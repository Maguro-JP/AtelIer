"""清書で見つけた線の強弱の崩れを、清書の中で直しきり、清書の出口に残さないこと。

前は清書の確かめに線の強弱があるのに、清書の検品が測っている項目（covers）に線の強弱が入っていなかった。
確かめ直しで直ったと分かっても持ち越した崩れが外れず、清書の出口で「残った崩れ」になり、そのあと誰も測らないまま
最後の結果から黙って消えた。描き手と検品の流れは本物の Pro の道を通す（偽の描き手の細い線は、清書で線の強弱を求められる）"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop


class ProSeishoWeightTest(unittest.TestCase):
    def test_line_weight_is_fixed_inside_seisho(self):
        log = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            result = pro_stop.draw(Rec(), "red apple", 7, (64, 96), Path(d) / "k",
                                   checks=Clean, prefer_quality=True, say=log.append, pause_key="weight")
        row = next(r for r in result["phases"] if r["phase"] == "清書")
        self.assertTrue(any("線の強弱" in f for f in row.get("found") or []), row)   # 清書で線の強弱を見つける回を確かめている
        self.assertEqual(row.get("after"), [], row)        # 清書の中で直しきった（出口に残った崩れが無い）
        self.assertEqual(row.get("deferred") or [], [], row)   # 後ろの工程へ回していない
        self.assertFalse([m for m in log if "「清書」の検品: 残った崩れ" in m])
        self.assertTrue(result.get("complete"), result.get("left"))

    def test_background_lines_do_not_make_a_thick_outline_thin(self):
        """背景の線がある絵で、太く引いた外の輪郭を「線の強弱が無い」と数えず、細いままの輪郭は無いと数える（B-503）"""
        from PIL import Image, ImageDraw
        from atelier.ai import phase_tools as pt

        def scene(width):
            im = Image.new("RGB", (832, 1216), "white")
            d = ImageDraw.Draw(im)
            d.ellipse((300, 80, 520, 330), outline="black", width=width)
            d.rectangle((320, 330, 500, 1100), outline="black", width=width)
            for y in range(280, 1180, 110):   # 人物の左右に続く、床と柵の線
                d.line((0, y, 230, y + 6), fill="black", width=2)
                d.line((590, y + 40, 831, y + 30), fill="black", width=2)
            for x in (20, 60, 100, 700, 760):
                d.line((x, 300, x, 1000), fill="black", width=2)
            return im
        thick, thin = scene(5), scene(2)
        self.assertLess(pt.outline_weight(thick), pt.LINE_WEIGHT_LEAST)   # 割合だけでは、太い輪郭も足りないと出る絵で確かめている
        self.assertTrue(pt.lines(thick)["strong"])
        self.assertTrue(pt.outline_strong(thick))
        self.assertFalse(pt.lines(thin)["strong"])
        self.assertFalse(pt.outline_strong(thin))


if __name__ == "__main__":
    unittest.main()
