"""AI モードの直しの向きの試験。

検品の数だけ見て直しを採ると、囲みの中を平らに塗りつぶして形を無くした直しでも
「崩れが減った」ことになって採られ、化け物が量産された（2026-12-02 の利用者の指摘）。
ここでは模型と検品を偽物にして、直しの向きを数字で確かめる。

- 形を壊す直し（平らな塗りつぶし）は、検品の数が減っても採らない
- 形を残す直し（切れた線をつなぐ）は採る
- 囲みは検品の枠に沿い、枠の外を大きく塗り直さない
- 直しの強さは Pro モードの直しと同じ上限（0.7）を超えない
- 2 段の直しも、囲みの中にはその囲みの直す内容の言葉だけを渡し、形を壊す直しは採らない

模型は読まない（描く所と検品は偽物に替える）。
"""
import os
import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT / "tools" / "gen"))
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import engine
from atelier.ai import two_stage as twostage
from atelier.qc import hand_check as handcheck

SDXL = "Laxhar/noobai-XL-Vpred-1.0"   # 範囲の直しができる世代（sdxl）の模型
SKIN = (232, 184, 152)
BOX = [80, 70, 180, 190]   # 手の枠（100 x 120）


def synth_hand(gap=False):
    """ノイズのある背景に、指の縞 5 本のある手の枠を描いた作り絵。
    gap=True なら 3 本目の指の線の真ん中に白い切れ目を入れる（切れた指）"""
    rng = np.random.RandomState(3)
    base = np.clip(205 + rng.randint(-14, 14, (256, 256, 1)), 0, 255).astype(np.uint8)
    img = Image.fromarray(np.repeat(base, 3, axis=2))
    d = ImageDraw.Draw(img)
    d.rectangle(BOX, fill=SKIN)
    for i in range(5):
        x = 96 + i * 18
        d.line([(x, 120), (x, 182)], fill=(70, 45, 40), width=3)
    if gap:
        d.rectangle([129, 142, 135, 156], fill=SKIN)   # 3 本目（x=132）の線を切る
    return img


def stripes(img):
    """指の縞の数（枠の下半分で、暗い画素の列の塊を数える）"""
    g = np.asarray(img.convert("L"))[BOX[1] + 60:BOX[3], BOX[0]:BOX[2]]
    col = (g < 110).sum(axis=0) > 20
    n, on = 0, False
    for v in col:
        if v and not on:
            n += 1
        on = bool(v)
    return n


def gap_left(img):
    """3 本目の指の切れ目が残っているか（切れ目の窓の中の暗い画素が少ない）"""
    g = np.asarray(img.convert("L"))[140:158, 128:137]
    return int((g < 110).sum()) < 10


class FlatPainter:
    """囲みの中を平らに塗りつぶして返す偽の模型（形を壊す直しの再現）。呼ばれた強さを記録する"""
    model = SDXL
    stop = False
    avoid = ""

    def __init__(self):
        self.strengths = []

    def redraw(self, prompt, seed, image, mask, strength=0.45, **kw):
        self.strengths.append(strength)
        return Image.composite(Image.new("RGB", image.size, SKIN), image, mask)


def gaming_check(image, asked=""):
    """指の縞が残っていれば崩れ 2 件、平らになって指が消えれば崩れ 0 件と返す偽の検品。
    数だけ見ると、形を壊す直しほど「直った」ことになる"""
    bad = ["手 1: 指の形が崩れている"] * 2 if stripes(image) >= 4 else []
    return {"readable": True, "bad": bad,
            "hands": [{"box": list(BOX), "bad": bad, "seen": True}], "feet": [], "faces": []}


class FlatRedrawRejected(unittest.TestCase):
    def test_flat_fill_is_not_adopted_even_when_count_drops(self):
        painter = FlatPainter()
        studio = engine.Studio(painter=painter, out=Path("."))
        img = synth_hand()
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), \
                mock.patch.object(handcheck, "check", side_effect=gaming_check):
            out = studio._fix_hands(img, "1girl", 1, lambda m: None)
        self.assertTrue(np.array_equal(np.asarray(out), np.asarray(img)))   # 塗りつぶしは採らず、元の絵のまま
        self.assertEqual(stripes(out), 5)                                    # 指は残っている
        self.assertEqual(len(studio.hand_rounds[-1]["bad"]), 2)              # 崩れが減ったことにもしない


class GoodRedrawAdopted(unittest.TestCase):
    def test_line_repair_is_adopted(self):
        fixed = synth_hand(gap=False)

        class RepairPainter:
            model = SDXL
            stop = False
            avoid = ""

            def redraw(self, prompt, seed, image, mask, strength=0.45, **kw):
                return Image.composite(fixed, image, mask)   # 切れた線をつないだ絵を返す

        def check(image, asked=""):
            bad = ["手 1: 指の線が切れている"] * 2 if gap_left(image) else []
            return {"readable": True, "bad": bad,
                    "hands": [{"box": list(BOX), "bad": bad, "seen": True}], "feet": [], "faces": []}

        studio = engine.Studio(painter=RepairPainter(), out=Path("."))
        img = synth_hand(gap=True)
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), \
                mock.patch.object(handcheck, "check", side_effect=check):
            out = studio._fix_hands(img, "1girl", 1, lambda m: None)
        self.assertFalse(gap_left(out))                    # 切れ目はつながった
        self.assertEqual(stripes(out), 5)                  # 指の形は残っている
        self.assertEqual(studio.hand_rounds[-1]["bad"], [])


class RegionMaskFitsBox(unittest.TestCase):
    def test_elongated_box_is_not_ballooned(self):
        # 足のような縦長の枠（60 x 140）。前の囲み（長い辺の 0.6 倍の円）は枠の 2.6 倍の面積を塗り直した
        mask = engine.region_mask((256, 256), [([100, 40, 160, 180], "foot")])
        m = np.asarray(mask) > 0
        box_area = 60 * 140
        self.assertLessEqual(int(m.sum()), box_area * 1.15)
        ys, xs = np.where(m)
        self.assertGreaterEqual(xs.min(), 100 - 14)   # 枠から大きくはみ出さない
        self.assertLessEqual(xs.max(), 160 + 14)
        self.assertGreaterEqual(ys.min(), 40 - 14)
        self.assertLessEqual(ys.max(), 180 + 14)


class StrengthCapped(unittest.TestCase):
    def test_strengths_follow_the_mend_ladder(self):
        class StubbornPainter:
            model = SDXL
            stop = False
            avoid = ""

            def __init__(self):
                self.strengths = []

            def redraw(self, prompt, seed, image, mask, strength=0.45, **kw):
                self.strengths.append(strength)
                brighter = Image.fromarray(np.clip(np.asarray(image).astype(int) + 3, 0, 255).astype(np.uint8))
                return Image.composite(brighter, image, mask)   # 形は残すが、崩れは消えない直し

        def check(image, asked=""):
            bad = ["手 1: 指の形が崩れている"] * 2
            return {"readable": True, "bad": bad,
                    "hands": [{"box": list(BOX), "bad": bad, "seen": True}], "feet": [], "faces": []}

        painter = StubbornPainter()
        studio = engine.Studio(painter=painter, out=Path("."))
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), \
                mock.patch.object(handcheck, "check", side_effect=check):
            studio._fix_hands(synth_hand(), "1girl", 1, lambda m: None)
        self.assertTrue(painter.strengths)
        self.assertEqual(painter.strengths[0], 0.45)          # Pro モードの直し（phases.MEND）と同じ梯子
        self.assertLessEqual(max(painter.strengths), 0.7)     # 0.85 や 0.95 まで上げて形を作り直さない


class TwoStageMendDirection(unittest.TestCase):
    """2 段の直し（twostage.fix_hands）も、囲みの言葉と採用の門を AI モード本体とそろえる"""

    def test_fix_words_and_flat_rejected(self):
        try:
            import torch  # noqa: F401
        except ImportError:
            self.skipTest("torch が無い")
        src = Image.fromarray(np.random.RandomState(0).randint(0, 255, (128, 96, 3), dtype=np.uint8))
        calls = []

        class FakeInpaint:
            def __init__(self, **kw):
                pass

            def __call__(self, image, mask_image, width, height, **kw):
                calls.append(kw)
                return types.SimpleNamespace(images=[Image.new("RGB", image.size, (255, 255, 255))])

        diffusers = types.ModuleType("diffusers")
        diffusers.StableDiffusionXLInpaintPipeline = FakeInpaint
        pipe = types.SimpleNamespace(components={})
        box = [30, 40, 60, 70]
        seen = []

        def check(image, asked=""):
            seen.append(image)
            return {"readable": True, "bad": ["手 1: x"], "hands": [{"box": box, "bad": ["x"], "seen": True}],
                    "feet": [], "faces": []}
        with TemporaryDirectory() as t, mock.patch.dict(sys.modules, {"diffusers": diffusers}), \
                mock.patch.object(handcheck, "check", side_effect=check), mock.patch.object(twostage, "STALL", 2):
            out = twostage.fix_hands(pipe, src, "1girl, red scarf, school uniform", "", 1, 4, 5.0, Path(t), "v")
        self.assertIs(out, src)
        self.assertTrue(calls)
        for kw in calls:   # 囲みの中には、その囲みの直す内容の言葉だけ。場面の文は渡さない
            self.assertIn("five fingers", kw["prompt"])
            self.assertNotIn("red scarf", kw["prompt"])
            self.assertLessEqual(kw["strength"], 0.7)
        # 平らな塗りつぶしは採らないので、次の検品にも元の絵が渡る
        self.assertTrue(np.array_equal(np.asarray(seen[1]), np.asarray(src)))


if __name__ == "__main__":
    unittest.main()
