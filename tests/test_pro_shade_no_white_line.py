"""影から後の明度の膜が、外の線の所に白い線を置かないことを、窓の経路で数える試験（B-457）。

影の工程の絵は、人物の外の紙まで灰色に暗くすることがある（ここでは右半分を 0.8 倍にした絵）。その灰色は紙ほど明るくないので、
色の手本の線の芯を周りの色で埋めるとき（pro_layers.fill_under_lines）に「色のある隣」に選ばれ、外の線の下を面より明るい灰色で埋めた。
影・明暗のレイヤーは明度の膜なので、下の紺の服の上に、その灰色まで明るくする白い膜（不透明度 192）を置き、外の線の所に白い線が出た
（128×192 の絵で、影のあと 29 画素、見張りが捨てた明暗の代わりの絵を直しで重ねたあと 69 画素。0.1.489〜0.1.491 も同じ数）。

数え方は hires-bench と同じ（atelier/bench/hires_bench.defects の white_line_px）。工程ごとに、その工程の手本と比べて 0 であること。
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from atelier.bench.hires_bench import defects  # noqa: E402
from atelier.paint import pro_layers as pro  # noqa: E402
from tests.test_pro_rejected_stage_canvas import _Window, base, shade, W, H  # noqa: E402
from tests.test_pro_tool_layers import figure  # noqa: E402


class ShadeNoWhiteLineTest(_Window):
    def white(self, target) -> int:
        f = np.asarray(self.flat().convert("RGB").resize((W, H)))
        return defects(f, np.asarray(target.convert("RGB")))["white_line_px"]

    def test_light_films_leave_no_white_line_on_the_outer_line(self):
        """清書・下塗り・影・明暗（捨てる出力と、代わりの前の絵）・ハイライトを窓の経路で描き、工程ごとに白い線を数える"""
        self.begin_run()
        self.send("清書", figure(4, (0, 0, 0)), 1)
        got = {}
        self.send("下塗り", base(), 2)
        got["下塗り"] = self.white(base())
        accepted = shade(base())
        self.send("影", accepted, 3, {"layer": "影", "tool": "brush"})
        got["影"] = self.white(accepted)
        rejected = shade(base(scarf=(120, 70, 60), skirt=(80, 80, 100)))
        self.send("明暗", rejected, 4, {"layer": "明暗", "tool": "brush"})
        got["明暗"] = self.white(rejected)
        # 印の無い前の絵（確かめの塗り直しと直しのレイヤーの経路。canvas_confirm）
        self.send("明暗", accepted, 4, {"layer": "明暗", "tool": "brush"})
        got["明暗の直し"] = self.white(accepted)
        self.send("ハイライト", accepted, 5, {"layer": "ハイライト", "tool": "brush"})
        got["ハイライト"] = self.white(accepted)
        print("white_line_px", got)
        self.assertEqual(got, {k: 0 for k in got})


class FillUnderLinesUnderTest(unittest.TestCase):
    def test_line_core_is_filled_from_the_same_face_below(self):
        """下の見え方を渡すと、線の芯は下が同じ面の色の隣から埋め、外の灰色の紙からは埋めない"""
        pic = np.full((9, 12, 3), 204, np.uint8)       # 工程の絵: 外は灰色に暗くした紙
        pic[:, :5] = (32, 36, 72)                     # 面（影の付いた紺）
        pic[:, 5:8] = 16                              # 線
        below = np.full((9, 12, 3), 249, np.uint8)    # 下の見え方: 外は紙
        below[:, :8] = (40, 45, 90)                   # 塗りは線の下まで紺
        ink = np.zeros((9, 12), bool)
        ink[:, 5:8] = True
        plain = np.asarray(pro.fill_under_lines(Image.fromarray(pic), ink))
        self.assertGreater(int(plain[4, 7].min()), 150)   # 隣を選ばないと、外寄りの線の芯が灰色（面より明るい）で埋まる
        got = np.asarray(pro.fill_under_lines(Image.fromarray(pic), ink, under=below))
        self.assertTrue((got[:, 5:8] == (32, 36, 72)).all(), got[4])


if __name__ == "__main__":
    unittest.main()
