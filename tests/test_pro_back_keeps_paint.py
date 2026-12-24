"""見張りが捨てた工程の絵を、工程の入り口の絵の色へ塗り戻さず、次に届いた絵との違いだけを上から 1 回で塗る（B-532）。

前の版は、入り口の絵（back の印）が届くと、キャンバスをその絵の色へ塗り戻し、そのあと届いた絵をもう一度塗った。塗って消す動きに見え、
筆の時間も 2 回ぶんかかった。ただし塗り戻しを外すだけでは、影・明暗の明るさの膜で色味を直せず、前の工程からのずれた色が残る（B-455、B-460）。

確かめること（捨てたあとの 3 通り: 同じ工程の直した絵が届く、見送って次の工程の絵が届く、最後の工程を見送って回が終わる）:
- 入り口の絵が届いても、描いた画素は動かない
- 次の絵が届いたら、色味も含めてその絵の色になる（明るさの膜だけで終えない）。消しゴムを使わず、レイヤーも外さない
- まだ筆が描き始めていない捨てた絵は、描かない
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

from atelier.ai import phases  # noqa: E402
from tests.test_pro_rejected_stage_canvas import _Window, base, shade  # noqa: E402
from tests.test_pro_tool_layers import figure, W, H  # noqa: E402

FACE_IN = (45, 35, 85, 80)   # 顔の内側（線とマフラーを除いた所。x0, y0, x1, y1）
CLOSE = 12   # 顔の内側の色の差の平均がこれ以下なら、手本の色になったとみる（test_pro_rejected_stage_canvas と同じ物差し）
BROWN, GRAY = (120, 70, 60), (80, 80, 100)   # 見張りが捨てる絵のマフラーとスカート


def off_face() -> Image.Image:
    """下塗りの筆が塗り終えた顔の色を、手本の肌色から少しずらした絵（差は 30 ほどで、canvas_confirm の DIFF より小さい。
    影の明るさの膜では色味を戻せない）"""
    im = base()
    ImageDraw.Draw(im).ellipse([24, 19, 104, 92], fill=(238, 172, 146))
    return im


class BackKeepsPaintTest(_Window):
    def pixels(self) -> np.ndarray:
        return np.asarray(self.flat().convert("RGB").resize((W, H)), np.int16)

    def face_gap(self, target) -> float:
        x0, y0, x1, y1 = FACE_IN
        t = np.asarray(target, np.int16)[y0:y1, x0:x1]
        return float(np.abs(self.pixels()[y0:y1, x0:x1] - t).max(axis=2).mean())

    def start(self, fill) -> Image.Image:
        self.begin_run()
        self.send("清書", figure(4, (0, 0, 0)), 1)
        self.send("下塗り", fill, 2)
        accepted = shade(base())
        self.send("影", accepted, 3, {"layer": "影", "tool": "brush"})
        return accepted

    def reject(self, stage, entry, no):
        """入り口の絵を届け、その間に描いた画素が 1 つも動かないことを見る"""
        before, layers = self.pixels(), [x.name for x in self.w.canvas.layers]
        self.assertEqual(self.send(stage, entry, no, {"layer": stage, "tool": "brush", "back": True}), [])
        self.assertEqual(int((self.pixels() != before).any(axis=2).sum()), 0, "描いた所を、入り口の絵の色へ塗り戻しました")
        self.assertEqual([x.name for x in self.w.canvas.layers], layers)

    def test_mended_picture_of_the_same_stage_is_painted_once(self):
        accepted = self.start(off_face())
        self.send("明暗", shade(base(scarf=BROWN), 0.7), 4, {"layer": "明暗", "tool": "brush"})
        self.reject("明暗", accepted, 4)
        mended = shade(base(), 0.7)
        self.send("明暗", mended, 4, {"layer": "明暗", "tool": "brush"})
        self.assertLessEqual(self.face_gap(mended), CLOSE)
        self.assertLessEqual(self.scarf_gap(mended), CLOSE)

    def test_next_stage_takes_over_the_rejected_paint(self):
        accepted = self.start(off_face())
        self.send("明暗", shade(base(scarf=BROWN, skirt=GRAY), 0.7), 4, {"layer": "明暗", "tool": "brush"})
        self.reject("明暗", accepted, 4)
        self.send("ハイライト", accepted, 5, {"layer": "ハイライト", "tool": "brush"})
        self.assertLessEqual(self.face_gap(accepted), CLOSE)
        self.assertLessEqual(self.scarf_gap(accepted), CLOSE)

    def test_run_ending_on_a_rejected_finish_fixes_only_what_can_be_seen(self):
        """仕上げを捨てたまま回が終わる。違う色の所（マフラー）だけを直し、見分けにくい差の所（顔）は塗り戻さない"""
        accepted = self.start(base())
        finish = shade(base(scarf=BROWN))
        a = np.asarray(finish).copy()
        x0, y0, x1, y1 = FACE_IN
        a[y0:y1, x0:x1] = np.clip(a[y0:y1, x0:x1].astype(int) - 8, 0, 255)
        self.send("仕上げ", Image.fromarray(a), 6, {"layer": "仕上げ", "tool": "brush"})
        self.reject("仕上げ", accepted, 6)
        face = self.pixels()[y0 + 3:y1 - 3, x0 + 3:x1 - 3]
        self.w._pro_draw_on_layer = True
        path = self.d / "end.png"
        accepted.save(path)
        self.w._put_pro_final(str(path), replace=False)
        self.drain()
        self.assertLessEqual(self.scarf_gap(accepted), CLOSE)
        self.assertEqual(int((self.pixels()[y0 + 3:y1 - 3, x0 + 3:x1 - 3] != face).sum()), 0)

    def test_rejected_picture_not_yet_drawn_is_skipped(self):
        accepted = self.start(base())
        queue = self.w._tool_queue()
        queue.pause()   # 筆が前の工程に追いついていない間に、明暗の絵と、見張りが捨てた知らせが続けて届く
        for img, extra in ((shade(base(scarf=BROWN)), {}), (accepted, {"back": True})):
            img = img.copy()
            img.info[phases.PHASE_TAG] = {"phase": "明暗", "no": 4, "need": 6, "total": 4, "layer": "明暗", "tool": "brush", **extra}
            self.w.show_preview(img)
        self.assertFalse(queue.items)
        queue.resume()
        self.send("ハイライト", accepted, 5, {"layer": "ハイライト", "tool": "brush"})
        self.assertNotIn("明暗", [x.name for x in self.w.canvas.layers])
        self.assertLessEqual(self.scarf_gap(accepted), CLOSE)

    def test_rejected_cast_shadow_does_not_stay(self):
        """影と落ち影に分けた絵を捨て、分けない直した絵が届いた回。捨てた落ち影を残さない"""
        self.begin_run()
        self.send("清書", figure(4, (0, 0, 0)), 1)
        self.send("下塗り", base(), 2)
        form = shade(base())
        cast = np.asarray(form).copy()
        x0, y0, x1, y1 = FACE_IN
        cast[y0:y1, x0:x1] = cast[y0:y1, x0:x1] * 0.5
        tag = {"tool": "brush"}
        self.send("影", form, 3, {**tag, "layer": "影", "split": True})
        self.send("影", Image.fromarray(cast), 3, {**tag, "layer": "落ち影"})
        self.send("影", base(), 3, {**tag, "layer": "影", "split": True, "back": True})
        self.send("影", base(), 3, {**tag, "layer": "落ち影", "back": True})
        self.send("影", form, 3, {**tag, "layer": "影"})
        self.assertLessEqual(self.face_gap(form), CLOSE)


if __name__ == "__main__":
    unittest.main()
