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


# 832×1216 の灰色の紙の手本を窓の経路で描いたとき、影の工程で白い筋が残った画素 (505, 532) の周りの明るさ（5×5）
SHADE_EDGE_STAGE = [[10, 24, 70, 120, 153], [23, 51, 107, 161, 184], [52, 94, 147, 193, 201], [79, 136, 183, 206, 203],
                    [111, 168, 203, 209, 197]]   # 影の工程の絵（暗い面の縁のぼけ）
SHADE_EDGE_BELOW = [[27, 27, 27, 27, 27], [27, 27, 27, 27, 27], [27, 27, 249, 27, 249], [27, 249, 249, 249, 249],
                    [27, 249, 249, 249, 249]]   # 下の見え方（下塗りの暗い面と白い面の境の階段）


class ShadeEdgeTest(unittest.TestCase):
    """影の手本は、下塗りの面の境が手本の面の縁からずれた所でも、手本が下より大きく暗い画素を暗くする（B-466）。
    前はならした明るさだけで比べ、周りの下の暗い画素で下のならした明るさが下がり、手本が下より 102 暗い画素を白い面のまま残した"""

    @staticmethod
    def _gray(m, dark, light):
        big = np.zeros((15, 15), np.uint8)
        big[:5], big[5:], big[:, :5] = dark, light, dark
        big[5:10, 5:10] = np.array(m, np.uint8)
        return Image.fromarray(np.repeat(big[..., None], 3, axis=2))

    def test_shade_darkens_the_white_step_beside_a_dark_face(self):
        from atelier.paint.replay_job import ReplayJob
        stage, below = self._gray(SHADE_EDGE_STAGE, 10, 205), self._gray(SHADE_EDGE_BELOW, 27, 249)
        target = pro.layer_target("影", stage, below).convert("RGB")
        job = ReplayJob(below, target, np.zeros((15, 15, 4), np.uint8), below=below, light=True)
        v = job._layer_values(target).reshape(15, 15, 4).astype(np.float32)
        a = v[..., 3:4] / 255.0
        seen = np.asarray(below, np.float32) * (1 - a) + v[..., :3] * a
        self.assertEqual(int(np.asarray(target)[7, 7, 0]), 147)   # 前は 249（白い面のまま）
        self.assertLessEqual(abs(float(seen[7, 7, 0]) - 147), 2)

    # 同じ手本の明暗で、白い面の画素 1 つが暗い面へ出た所（9×9 の明るさ。真ん中が下 221、手本 151）
    DIR_TARGET = [[236, 200, 147, 104, 82, 74, 71, 69, 49], [246, 221, 182, 134, 91, 66, 62, 68, 49],
                  [251, 236, 206, 159, 108, 49, 60, 65, 49], [255, 251, 227, 183, 133, 49, 71, 67, 69],
                  [252, 252, 235, 199, 151, 107, 79, 70, 68], [215, 214, 203, 179, 141, 49, 79, 67, 49],
                  [146, 141, 135, 123, 103, 80, 66, 49, 48], [75, 68, 68, 66, 60, 54, 49, 47, 45], [36, 31, 32, 33, 34, 37, 41, 45, 44]]
    DIR_BELOW = [[221, 200, 146, 102, 49, 49, 49, 49, 49], [221, 221, 183, 136, 49, 49, 49, 49, 49],
                 [221, 221, 204, 160, 49, 49, 49, 49, 49], [221, 221, 221, 183, 49, 49, 49, 49, 49],
                 [221, 221, 221, 197, 221, 49, 49, 49, 49], [221, 221, 200, 177, 221, 49, 49, 49, 49],
                 [146, 142, 136, 49, 49, 49, 49, 49, 48], [76, 65, 65, 65, 58, 49, 49, 47, 44], [38, 33, 33, 33, 33, 43, 41, 45, 44]]

    def test_light_film_darkens_a_white_pixel_poking_into_a_dark_face(self):
        """明度の膜は、手本が下より大きく暗い画素を、周りのならした向きが明るい向きでも暗くする（前は膜を置かず 221 の白のまま）"""
        from atelier.paint.replay_job import ReplayJob
        t, b = (Image.fromarray(np.repeat(np.array(m, np.uint8)[..., None], 3, axis=2)) for m in (self.DIR_TARGET, self.DIR_BELOW))
        job = ReplayJob(b, t, np.zeros((9, 9, 4), np.uint8), below=b, light=True)
        v = job._layer_values(t).reshape(9, 9, 4).astype(np.float32)
        a = v[4, 4, 3] / 255.0
        seen = 221 * (1 - a) + v[4, 4, 0] * a
        self.assertLessEqual(abs(seen - 151), 2, v[4, 4])


if __name__ == "__main__":
    unittest.main()
