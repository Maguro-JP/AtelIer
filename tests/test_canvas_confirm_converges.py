"""Pro の色の工程の確かめ（canvas_confirm）が、塗り直しを止まらずに繰り返さないことを止める試験。

確かめは、キャンバスを工程の筆が目指した見え方（aimed）と工程の絵（stage）の両方に比べる。ハイライトの aimed は「工程の絵のうち
下より明るい所だけ、ほかは下の見え方」なので、工程の絵が下より暗い所では aimed と工程の絵が食い違う。前は、その所を aimed へ
塗り直すと次の確かめが工程の絵と違うと見つけ、工程の絵へ塗り直すと次は aimed と違うと見つけ、2 つの手本の間を行き来した
（285×350 の剣士の絵の窓の経路で、ハイライトの確かめが 9 回、毎回 200〜285 本の筆で同じ所を塗り直し、違う画素は 1,632 → 1,273 と
ほとんど減らなかった）。

確かめること: 確かめが返した直す先（target）の通りに塗れたキャンバスを、もう一度確かめると、直す所が残らない（直す先が動かない）。
回数や秒では切らない。直す先どうしが食い違わなければ、塗り直しは進んで終わる。

塗り直す所の形も見る。確かめの窓や囲みを広げる窓は四角なので、窓の形のまま塗ると、直しが四角いブロックで現れる（B-610）。
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

SAMPLE = ROOT / "tests" / "fixtures" / "swordswoman-front.png"   # 模型が描いた実寸の人物の絵


def settle(kind, canvas, aimed, stage, rounds):
    """確かめて、直す先の通りに塗れたとして、また確かめる。直す所の画素の数の並びを返す（直す所が無くなったら終える）"""
    from atelier.paint import canvas_confirm
    seen = []
    for _ in range(rounds):
        found = canvas_confirm.inspect(kind, canvas, aimed, stage)
        seen.append(found["px"])
        if not found["regions"]:
            break
        canvas = Image.fromarray(found["target"])
    return seen


class CanvasConfirmConvergesTest(unittest.TestCase):
    def setUp(self):
        from atelier.paint import pro_layers as pro
        with Image.open(SAMPLE) as im:
            self.stage = im.convert("RGB").crop((0, 0, 285, 350))
        # 下の見え方: 塗りの工程の固有色（陰の無い面）。ハイライトの筆の手本（aimed）は、工程の絵のうち下より明るい所だけ
        self.below = pro.layer_target("塗り", self.stage, Image.new("RGB", self.stage.size, "white")).convert("RGB")
        self.pro = pro

    def test_highlight_target_is_a_fixed_point(self):
        """ハイライトの直す先の通りに塗ったキャンバスは、もう一度確かめても直す所が無い。
        前は aimed と工程の絵の食い違う所が、確かめるたびに 2 つの手本の間で入れ替わり、直す所が 0 にならなかった"""
        aimed = self.pro.layer_target("ハイライト", self.stage, self.below).convert("RGB")
        seen = settle("ハイライト", aimed, aimed, self.stage, rounds=6)
        self.assertEqual(seen[-1], 0, seen)
        self.assertLessEqual(len(seen), 3, seen)   # 1 回塗り直せば直す所が無くなる（2 回目の確かめで 0）

    def test_shade_target_is_a_fixed_point(self):
        """影から後の色味の比べも、直す先が動かない"""
        aimed = self.pro.layer_target("明暗", self.stage, self.below).convert("RGB")
        seen = settle("明暗", self.below, aimed, self.stage, rounds=6)
        self.assertEqual(seen[-1], 0, seen)
        self.assertLessEqual(len(seen), 3, seen)

    def test_wrong_lower_color_is_still_found(self):
        """下のレイヤーの色が工程の絵と違う所（捨てた工程の膜が残ったマフラー。B-455）は、食い違いを除いたあとも見つけて工程の絵の色へ直す"""
        from atelier.paint import canvas_confirm
        c = np.asarray(self.stage, np.uint8).copy()
        c[200:240, 100:180] = (120, 70, 60)
        canvas = Image.fromarray(c)
        aimed = self.pro.layer_target("ハイライト", self.stage, canvas).convert("RGB")
        found = canvas_confirm.inspect("ハイライト", canvas, aimed, self.stage)
        m = found["mask"][200:240, 100:180]
        self.assertGreater(m.mean(), 0.5, found["px"])
        t = found["target"][200:240, 100:180].astype(int)
        s = np.asarray(self.stage, int)[200:240, 100:180]
        self.assertLess(np.abs(t - s).max(axis=2)[m].mean(), 12)


class RepairShapeTest(unittest.TestCase):
    """塗り直す所は、違う所そのものの形か丸く広げた形で、四角いブロックにならない（B-610）"""

    def test_confirm_repaints_the_whole_wrong_shape_not_blocks(self):
        """斜めの縁の違う所（ひし形）を、窓の四角の集まりでなく、角まで同じ形で塗り直す。
        前は実寸の絵で、ひし形の 4 つの角（181 画素のうち 16 画素）が違う色のまま残り、直した所が四角い段になった"""
        from atelier.paint import canvas_confirm
        y, x = np.mgrid[0:832, 0:832]
        wrong = np.abs(x - 80) + np.abs(y - 80) <= 9
        stage = np.full((832, 832, 3), (236, 214, 200), np.uint8)
        canvas = stage.copy()
        canvas[wrong] = (90, 60, 150)
        found = canvas_confirm.inspect("ハイライト", Image.fromarray(canvas), None, Image.fromarray(stage))
        left = (found["target"] != stage).any(axis=2)
        self.assertLessEqual(int(left.sum()), 0.02 * wrong.sum(), f"違う所の {wrong.sum()} 画素のうち {left.sum()} 画素が、窓の四角の外に残った")

    def test_a_small_mend_is_not_a_square(self):
        """小さな直し（目のハイライトの点）の囲みは丸く広がる。前は 15×15 画素の四角になった"""
        from atelier.app.window.pro_tool_draw import ProToolDrawMixin
        a = np.full((120, 120, 3), 200, np.uint8)
        b = a.copy()
        b[60, 60] = 0
        box = ProToolDrawMixin()._mend_box(Image.fromarray(a), Image.fromarray(b), (120, 120))
        ys, xs = np.nonzero(box)
        self.assertTrue(box[60, 60])
        fill = box.sum() / ((np.ptp(ys) + 1) * (np.ptp(xs) + 1))
        self.assertLess(fill, 0.9, f"直しの囲みが {np.ptp(xs) + 1}×{np.ptp(ys) + 1} 画素の四角（{fill:.2f}）")


if __name__ == "__main__":
    unittest.main()
