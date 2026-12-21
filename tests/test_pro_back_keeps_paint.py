"""見張りが捨てた工程の前の絵（back）が届いたあと、キャンバスがその前の絵の見え方になっている（B-459）。

前の絵は、工程の入り口の絵（その前の工程が採った出力）。窓は捨てた工程のレイヤーを消して外す（B-455）が、外しただけでは
キャンバスは「その前の工程を筆で描き終えた見え方」に戻るだけで、前の絵にはならない。影・明暗の筆は明るさの膜しか置けないので、
下塗りの色が手本と少し違う所は、影の手本が肌色でも違う色のまま残り、ハイライトの筆が肌色に塗り直していた。
そのハイライトを捨てて外すと、仕上げまでの間、キャンバスは違う色の顔のまま見えた（Actions の hires-bench の本物の工程の絵を
同じ順で流すと、ハイライトの前の絵が届いたあとの手本との差の平均が 10.04 → 14.85、30 より違う画素が 1,198 → 3,233）。

確かめること:
- ハイライトの前の絵が届いたあと、顔の色が前の絵の肌色に近い（明るさの膜だけで終えない）
- 捨てた明暗とハイライトのレイヤーは残らない（B-455 のまま）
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
from PIL import Image, ImageDraw  # noqa: E402

from tests.test_pro_rejected_stage_canvas import _Window, base, shade  # noqa: E402
from tests.test_pro_tool_layers import figure, W, H  # noqa: E402

FACE_IN = (45, 35, 85, 80)   # 顔の内側（線とマフラーを除いた所。x0, y0, x1, y1）
CLOSE = 12   # 顔の内側の色の差の平均がこれ以下なら、前の絵の色になったとみる（test_pro_rejected_stage_canvas と同じ物差し）


def off_face() -> Image.Image:
    """下塗りの筆が塗り終えた顔の色を、手本の肌色から少しずらした絵（差は 30 ほどで、canvas_confirm の DIFF より小さい。
    影の明るさの膜では色味を戻せず、ハイライトの筆だけが手本の色へ塗り直す）"""
    im = base()
    ImageDraw.Draw(im).ellipse([24, 19, 104, 92], fill=(238, 172, 146))
    return im


class BackKeepsPaintTest(_Window):
    def face_gap(self, target) -> float:
        x0, y0, x1, y1 = FACE_IN
        f = np.asarray(self.flat().convert("RGB").resize((W, H)), np.float32)[y0:y1, x0:x1]
        t = np.asarray(target, np.float32)[y0:y1, x0:x1]
        return float(np.abs(f - t).max(axis=2).mean())

    def test_canvas_shows_the_back_picture(self):
        self.begin_run()
        self.send("清書", figure(4, (0, 0, 0)), 1)
        self.send("下塗り", off_face(), 2)
        accepted = shade(base())   # 影が採った出力（顔は肌色）。明暗とハイライトの前の絵はこの絵
        self.send("影", accepted, 3, {"layer": "影", "tool": "brush"})
        self.send("明暗", shade(base(), 0.7), 4, {"layer": "明暗", "tool": "brush"})
        self.send("明暗", accepted, 4, {"layer": "明暗", "tool": "brush", "back": True})
        self.send("ハイライト", accepted, 5, {"layer": "ハイライト", "tool": "brush"})
        lit = self.face_gap(accepted)
        self.send("ハイライト", accepted, 5, {"layer": "ハイライト", "tool": "brush", "back": True})
        names = [layer.name for layer in self.w.canvas.layers]
        self.assertFalse([n for n in names if n.startswith(("明暗", "ハイライト"))], names)   # 捨てた工程のレイヤーは残さない
        gap = self.face_gap(accepted)
        self.assertLessEqual(gap, CLOSE, f"前の絵が届いたあとの顔の差 {gap:.1f}（捨てる前のハイライトで {lit:.1f}）: {names}")


if __name__ == "__main__":
    unittest.main()
