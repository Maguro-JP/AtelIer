"""AI モードの手・足・顔の直し（Studio._fix_hands）の試験。

AI モードも 1 回描いて終わりにしない。描いた絵の手・足・顔を検品し、崩れた枠の中だけを直して、
もう一度検品する。崩れが消えるまで回し、回数では切らず、崩れが減らない直しが続いたら止める（Stall）。
ここでは模型と検品を偽物にして、次を数字で確かめる。

- 崩れが消えるまで直しと検品を回し、通ったあとは手・足・顔の細部を 1 回だけ描き直す
- いつまでも同じ崩れを返す検品でも、回数ではなく進みの見張りで止まる
- 形を壊す直し（平らな塗りつぶし）は、検品の数が減っても採らない。形を残す直しは採る
- 直しの強さは Pro モードの直しと同じ梯子（0.45 から 0.7 まで）の中
- 崩れが増えた直しは使わず、崩れの一番少ない絵を返す
- 読めない検品を「崩れ 0 件の回」として記録しない
- 囲みの中に渡すのは、その囲みの直す内容の言葉だけ（依頼の文を渡さない）
- 主役の絵に重ならない検品の枠は直さない

模型は読まない（描く所と検品は偽物に替える）。
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT / "tools" / "gen"))
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import engine  # noqa: E402
from atelier.qc import hand_check as handcheck  # noqa: E402

SDXL = "Laxhar/noobai-XL-Vpred-1.0"   # 範囲の直しができる世代（sdxl）の模型
SKIN = (232, 184, 152)
BOX = [80, 70, 180, 190]   # 手の枠（100 x 120）


def synth_hand(gap=False):
    """ノイズのある背景に、指の縞 5 本のある手の枠を描いた作り絵。
    gap=True なら 3 本目の指の線の真ん中に切れ目を入れる（切れた指）"""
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


def gaming_check(image, asked=""):
    """指の縞が残っていれば崩れ 2 件、平らになって指が消えれば崩れ 0 件と返す偽の検品。
    数だけ見ると、形を壊す直しほど「直った」ことになる"""
    bad = ["手 1: 指の形が崩れている"] * 2 if stripes(image) >= 4 else []
    return {"readable": True, "bad": bad,
            "hands": [{"box": list(BOX), "bad": bad, "seen": True}], "feet": [], "faces": []}


def hand_result(n):
    return {"readable": True, "bad": [f"手 1: 崩れ {i}" for i in range(n)],
            "hands": [{"box": [10, 10, 30, 30], "bad": ["x"] * n, "seen": True}] if n else
                     [{"box": [10, 10, 30, 30], "bad": [], "seen": True}], "feet": [], "faces": []}


class FakePainter:
    """直すたびに緑の値が 1 ずつ増える新しい絵を返す偽の模型（どの回の絵かを色で見分ける）"""
    model = SDXL
    stop = False
    avoid = ""

    def __init__(self):
        self.prompts, self.redraws = [], 0

    def paint(self, prompt, seed, **kw):
        self.prompts.append((prompt, seed))
        return Image.new("RGB", (64, 64), (seed % 255, 0, 0))

    def redraw(self, prompt, seed, image, mask, strength=0.45, **kw):
        self.redraws += 1
        return Image.new("RGB", image.size, (0, self.redraws, 0))


class FlatPainter:
    """囲みの中を平らに塗りつぶして返す偽の模型（形を壊す直しの再現）"""
    model = SDXL
    stop = False
    avoid = ""

    def redraw(self, prompt, seed, image, mask, strength=0.45, **kw):
        return Image.composite(Image.new("RGB", image.size, SKIN), image, mask)


class RoundsUntilClean(unittest.TestCase):
    def test_rounds_until_clean(self):
        studio = engine.Studio(painter=engine.Painter("cagliostrolab/animagine-xl-4.0"), out=Path("."))
        results = iter([
            {"readable": True, "bad": ["手 1: 指が多い"], "hands": [{"box": [10, 10, 40, 40], "seen": True, "bad": ["指が多い"]}]},
            {"readable": True, "bad": ["手 1: 指が多い"], "hands": [{"box": [10, 10, 40, 40], "seen": True, "bad": ["指が多い"]}]},
            {"readable": True, "bad": [], "hands": [{"box": [10, 10, 40, 40], "seen": True, "bad": []}]},
            {"readable": True, "bad": [], "hands": [{"box": [10, 10, 40, 40], "seen": True, "bad": []}]},   # 細部の描き直しのあと
        ])
        calls = []
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), \
                mock.patch.object(handcheck, "check", side_effect=lambda im, **k: next(results)), \
                mock.patch.object(studio.painter, "redraw", side_effect=lambda p, seed, im, mask, strength: calls.append(seed) or im.copy()):
            studio._fix_hands(Image.new("RGB", (64, 64)), "1girl", 7, lambda m: None)
        self.assertEqual(len(calls), 3)          # 2 回直して崩れが消え、通ったあとも細部を 1 回描き直した
        self.assertTrue(studio.hand_rounds[-1].get("detail"))
        self.assertEqual(studio.hand_rounds[-1]["bad"], [])


class FakeHands:
    """いつまでも同じ崩れを返す検品"""
    def __init__(self):
        self.calls = 0

    def check(self, image, asked=""):
        self.calls += 1
        return {"bad": ["指が 6 本"], "readable": True}

    @staticmethod
    def bad_regions(res):
        return [((0, 0, 8, 8), "hand")]

    @staticmethod
    def detail_regions(res):
        return []


class EndlessFlawEnds(unittest.TestCase):
    def test_fix_hands_with_endless_flaw_terminates(self):
        from atelier.ai import phase_tools

        class Painter:
            model, stop, redraws = "x", False, 0

            def redraw(self, prompt, seed, image, mask, strength=0.5):
                self.redraws += 1
                return image

        studio = engine.Studio.__new__(engine.Studio)
        studio.painter = Painter()
        fake = FakeHands()
        img = Image.new("RGB", (16, 16))
        with mock.patch.object(handcheck, "check", fake.check), \
                mock.patch.object(handcheck, "bad_regions", fake.bad_regions), \
                mock.patch.object(handcheck, "detail_regions", fake.detail_regions), \
                mock.patch.object(phase_tools, "on_subject_regions", lambda im, r: r), \
                mock.patch("atelier.models.catalog.family", lambda f: type("F", (), {"inpaint": True})()), \
                mock.patch("atelier.models.catalog.image_model", lambda m: type("M", (), {"family": "sdxl"})()), \
                mock.patch.dict("os.environ", {"ATELIER_CHECK": "on"}):   # 試験の流し役（scripts/run_tests.py）は検品を切って流すので、ここだけ戻す
            studio._fix_hands(img, "1girl", 1, lambda m: None)
        # 崩れが減らないので、STALL 回の直しのあとに止まる（回数の上限ではなく、進みが止まったことで止まる）
        self.assertEqual(studio.painter.redraws, engine.Studio.STALL)


class MendDirection(unittest.TestCase):
    def test_flat_fill_is_not_adopted_even_when_count_drops(self):
        studio = engine.Studio(painter=FlatPainter(), out=Path("."))
        img = synth_hand()
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), \
                mock.patch.object(handcheck, "check", side_effect=gaming_check):
            out = studio._fix_hands(img, "1girl", 1, lambda m: None)
        self.assertTrue(np.array_equal(np.asarray(out), np.asarray(img)))   # 塗りつぶしは採らず、元の絵のまま
        self.assertEqual(stripes(out), 5)                                    # 指は残っている
        self.assertEqual(len(studio.hand_rounds[-1]["bad"]), 2)              # 崩れが減ったことにもしない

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


class KeepsBest(unittest.TestCase):
    def test_worse_fix_is_undone(self):
        # 描いた絵は崩れ 2 件。直すと 5 件に増え、その次からは 3 件のまま。崩れ 2 件の元の絵を返す
        painter = FakePainter()
        studio = engine.Studio(painter=painter, out=Path("."))
        counts = {}

        def check(image, asked=""):
            key = image.getpixel((0, 0))
            if key not in counts:
                counts[key] = 2 if not counts else (5 if len(counts) == 1 else 3)
            return hand_result(counts[key])
        first = Image.new("RGB", (64, 64), (9, 9, 9))
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), mock.patch.object(handcheck, "check", side_effect=check):
            out = studio._fix_hands(first, "1girl", 1, lambda m: None)
        self.assertIs(out, first)
        self.assertEqual(studio.hand_rounds[-1]["bad"], hand_result(2)["bad"])
        self.assertEqual(painter.redraws, studio.STALL)   # 崩れが減らない直しが STALL 回続いて止まる

    def test_better_fix_is_used(self):
        painter = FakePainter()
        studio = engine.Studio(painter=painter, out=Path("."))

        def check(image, asked=""):
            return hand_result(0 if image.getpixel((0, 0))[1] >= 1 else 2)
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), mock.patch.object(handcheck, "check", side_effect=check):
            out = studio._fix_hands(Image.new("RGB", (64, 64)), "1girl", 1, lambda m: None)
        self.assertGreaterEqual(out.getpixel((0, 0))[1], 1)   # 直した絵（崩れ 0 のあとの細部の描き直しを含む）
        self.assertEqual(studio.hand_rounds[-1]["bad"], [])

    def test_unreadable_hand_check_records_no_round(self):
        """手の検品が読めない（部品が無い）とき、「崩れ 0 件の回」を記録せず、絵をそのまま返す。
        読めなかった回が hand_rounds に残ると、draw が直った物として検品し直し、最初に見つけた崩れが消えて通ったことになる"""
        painter = FakePainter()
        studio = engine.Studio(painter=painter, out=Path("."))
        first = Image.new("RGB", (64, 64), (9, 9, 9))
        unreadable = {"readable": False, "bad": [], "hands": [], "feet": [], "faces": [],
                      "reason": "検品の部品がありません"}
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), \
                mock.patch.object(handcheck, "check", return_value=unreadable):
            out = studio._fix_hands(first, "1girl", 1, lambda m: None)
        self.assertIs(out, first)
        self.assertEqual(studio.hand_rounds, [])
        self.assertEqual(painter.redraws, 0)


class WordsAndRegions(unittest.TestCase):
    def test_redraw_gets_the_request_not_fixed_words(self):
        """囲みの中にも頼みの訳をそのまま渡す。決まった直しの言葉（five fingers など）に置き換えると、
        頼みの服や持ち物が囲みの中に渡らず消える（Pro モードの tests/test_quality.py の FixWordsForRegions と同じ決まり）"""
        painter = FakePainter()
        seen_prompts = []
        orig_redraw = painter.redraw

        def redraw(prompt, seed, image, mask, strength=0.45, **kw):
            seen_prompts.append(prompt)
            return orig_redraw(prompt, seed, image, mask, strength=strength, **kw)
        painter.redraw = redraw
        studio = engine.Studio(painter=painter, out=Path("."))

        def check(image, asked=""):
            return hand_result(0 if painter.redraws else 2)
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), mock.patch.object(handcheck, "check", side_effect=check):
            studio._fix_hands(Image.new("RGB", (64, 64)), "1girl, red scarf, school uniform", 1, lambda m: None)
        self.assertTrue(seen_prompts)
        for p in seen_prompts:
            self.assertIn("1girl, red scarf, school uniform", p)   # 頼みの訳を渡す
            self.assertNotIn("five fingers", p)                    # 決まった直しの言葉に置き換えない・足さない
            self.assertNotIn("correct hand", p)

    def test_region_outside_subject_is_not_redrawn(self):
        """主役の絵に全く重ならない検品の枠は直さない。背景の何も無い所を囲んで描き直すと、
        直しがそこに手を描いてしまう（Pro モードと同じ欠陥）"""
        painter = FakePainter()
        studio = engine.Studio(painter=painter, out=Path("."))
        img = Image.new("RGB", (64, 64), (255, 255, 255))
        d = ImageDraw.Draw(img)
        d.rectangle([22, 16, 42, 60], fill=(60, 60, 80))   # 主役の体。隅 (0,0)-(8,8) は白い紙

        def check(image, asked=""):
            return {"readable": True, "bad": ["手 1: 指が 6 本"],
                    "hands": [{"box": [0, 0, 8, 8], "bad": ["指が 6 本"], "seen": True}],
                    "feet": [], "faces": []}

        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), mock.patch.object(handcheck, "check", side_effect=check):
            studio._fix_hands(img, "1girl", 1, lambda m: None)
        self.assertEqual(painter.redraws, 0)   # 隅の白い所を囲んだ直しは一度も走らない


if __name__ == "__main__":
    unittest.main()
