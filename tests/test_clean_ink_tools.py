"""清書（ペン入れ）は線の役目で道具を使い分ける（利用者の指摘「清書って全部の線を太くすれば良いわけじゃ無い。細い線でも良い。
普通の細ペンも使って良い」）。

- 描く側（scene_strokes._gpen_ink）: 外の輪郭と中の長い線は G ペン（入り抜きのある太めの線）、細部と髪の流れは細いペン
  （筆圧で太さの変わらない細い線）
- 窓（pro_layers.tool_parts と ToolJob の parts）: 1 つの工程の中で、印のストロークの道具ごとに受け持ちの画素を分け、
  G ペンの線は G ペンで、細いペンの線は細いペンで描く。前は工程の画材（G ペン）1 つで全部の線を描いた
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402


def _paths():
    outer = [(40.0 + k, 40.0) for k in range(160)] + [(199.0, 40.0 + k) for k in range(1, 160)]
    inner = [(70.0 + k, 120.0) for k in range(100)]
    detail = [(90.0 + k, 80.0 + 0.2 * k) for k in range(18)]
    return [outer, inner, detail], 2


class CleanInkUsesTwoPens(unittest.TestCase):
    def test_detail_lines_use_the_fine_pen(self):
        from atelier.ai import scene_strokes

        paths, major = _paths()
        strokes = scene_strokes.ink(Image.new("RGB", (240, 240), "white"), paths, "gpen", major_count=major)
        tools = [s["tool"] for s in strokes]
        self.assertEqual(tools[0], "gpen", tools)    # 外の輪郭
        self.assertEqual(tools[-1], "pen", tools)    # 細部
        fine = strokes[-1]
        # 細いペンの胴は筆圧一定に近く、離れた端の抜きも FINE_LOW より細らない（短い線が浮いた切れ端にならない）。
        # 太さの 4 倍より長い線の離れた端だけを払う（2026-12-13、入り抜きのある線にする）
        pr = [p[2] for p in fine["points"]]
        self.assertGreaterEqual(min(pr), scene_strokes.FINE_LOW - 1e-6, pr)
        self.assertGreaterEqual(pr[len(pr) // 2], 0.9, pr)
        self.assertLess(fine["width"], strokes[0]["width"])

    def test_hairpin_does_not_pool_ink(self):
        """折り返す細い線（前髪の先、手の小さな曲がり。間 6〜8 画素で戻る道）を G ペンで引いても、両側の線の間に紙の白が残る。
        前は輪郭の太さ（9 画素）のまま引いて両側が重なり、丸い塊（インクだまり）になった（剣士の設定画の正面の前髪の先）"""
        import math
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])
        from atelier.ai import scene_strokes
        from atelier.paint.stroke_render import render
        size = (600, 2000)   # 剣士の設定画の人物と同じ大きさ（輪郭の太さが 9 画素になる）
        for gap in (6, 8):
            down = [(300.0, 100.0 + k) for k in range(0, 301, 3)]
            tip = [(300 + gap / 2 - gap / 2 * math.cos(t / 8 * math.pi), 400 + gap / 2 * math.sin(t / 8 * math.pi)) for t in range(1, 8)]
            up = [(300.0 + gap, 400.0 - k) for k in range(0, 301, 3)]
            strokes = scene_strokes.ink(Image.new("RGB", size, "white"), [down + tip + up], "gpen", major_count=1)
            self.assertGreater(strokes[0]["width"], gap)   # 折り返しを細くしなければ両側が重なる太さ
            img = np.asarray(render(strokes, size).convert("L"))
            for y in (150, 250, 350, 390):
                self.assertGreater(int(img[y, 300 + gap // 2]), 200, (gap, y))

    def test_window_draws_each_part_with_its_own_tool(self):
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])
        from atelier.ai import scene_strokes
        from atelier.paint import pro_layers as pro
        from atelier.paint.stroke_render import render
        from atelier.paint.tool_player import ToolJob

        paths, major = _paths()
        strokes = scene_strokes.ink(Image.new("RGB", (240, 240), "white"), paths, "gpen", major_count=major)
        img = render(strokes, (240, 240))
        tag = {"layer": "清書", "phase": "清書", "tool": "gpen", "strokes": strokes}
        parts = pro.tool_parts(tag, img.size, (240, 240))
        self.assertEqual([t for t, _ in parts], ["gpen", "pen"])
        self.assertFalse((parts[0][1] & parts[1][1]).any())   # 受け持ちは重ならない
        ops = ToolJob(np.asarray(img), "line", "gpen", parts=parts).first_ops()
        used = [op.tool for op in ops]
        self.assertIn("gpen", used)
        self.assertIn("pen", used)
        # 細部の線の所を描くのは細いペン
        pen_pts = np.concatenate([op.points for op in ops if op.tool == "pen"])
        self.assertTrue(((np.abs(pen_pts[:, 1] - 82.0) < 6) & (pen_pts[:, 0] > 85) & (pen_pts[:, 0] < 112)).any())
        # 印に道具が 1 つだけなら、今までどおり工程の画材だけで描く
        one = {"layer": "清書", "tool": "gpen", "strokes": [s for s in strokes if s["tool"] == "gpen"]}
        self.assertIsNone(pro.tool_parts(one, img.size, (240, 240)))


if __name__ == "__main__":
    unittest.main()
