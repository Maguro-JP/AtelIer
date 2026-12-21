"""Pro の色の工程の確かめ（canvas_confirm）が、塗り直しを止まらずに繰り返さないことを止める試験。

確かめは、キャンバスを工程の筆が目指した見え方（aimed）と工程の絵（stage）の両方に比べる。ハイライトの aimed は「工程の絵のうち
下より明るい所だけ、ほかは下の見え方」なので、工程の絵が下より暗い所では aimed と工程の絵が食い違う。前は、その所を aimed へ
塗り直すと次の確かめが工程の絵と違うと見つけ、工程の絵へ塗り直すと次は aimed と違うと見つけ、2 つの手本の間を行き来した
（285×350 の剣士の絵の窓の経路で、ハイライトの確かめが 9 回、毎回 200〜285 本の筆で同じ所を塗り直し、違う画素は 1,632 → 1,273 と
ほとんど減らなかった）。

確かめること: 確かめが返した直す先（target）の通りに塗れたキャンバスを、もう一度確かめると、直す所が残らない（直す先が動かない）。
回数や秒では切らない。直す先どうしが食い違わなければ、塗り直しは進んで終わる。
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


if __name__ == "__main__":
    unittest.main()
