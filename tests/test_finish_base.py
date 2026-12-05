"""土台（頼みの言葉そのままの一発の絵）の手・足・顔の崩れは、種を替えて土台を描き直さずに、線画で土台の囲みの中だけを直す
（手・足・顔はラフ画とアタリでは確かめず、線画・ディテール・仕上げで確かめて直す。利用者の決まり、2026-12-05）。

前は崩れた土台を種を替えて描き直していた（くじの引き直し）。描き直すたびに頼んだ物や手の形まで別の絵に変わり、
ラフ画とアタリの間を行き来して終わらなかった。今は描くのはラフ画の頭の 1 回だけで、崩れた手は、手の枠を広げた囲みの中だけを
直し、囲みの外は土台も線画も変えない。直らない手は、同じ直しが同じ結果を返したらその手は尽きたとみて、残った崩れとして次の工程へ進む。

偽の描き手は、描いた絵と、囲みの直しに渡された絵・囲み・言葉を覚える。偽の検品は、手の枠の真ん中の画素が初めの土台のままなら
手の崩れを返す（囲みの中を直せば消える。本物の検品と同じく、同じ絵には同じ答えを返す）"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from atelier.ai import phase_items as items  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.ai.engine import Stopped  # noqa: E402
from tests import test_phases as tp  # noqa: E402

PROMPT = "1girl, red scarf"
SEED = 5
HAND_AT = (26, 16)   # 偽の検品の手の枠 [10, 10, 30, 30] の中で、人物の画素がある所（紙の白は描き直しても白のまま）


class SeedPainter(tp.Painter):
    """白紙から描いた絵（土台）と、囲みの直しに渡された絵・囲み・言葉を覚える描き手"""

    def __init__(self):
        super().__init__()
        self.first = None
        self.prompts = []
        self.redraws = []   # (言葉, 渡された絵, 囲み, 返した絵)

    def paint(self, prompt, seed, on_step=None, **kw):
        scratch = kw.get("base") is None
        im = super().paint(prompt, seed, on_step=on_step, **kw)
        if scratch:
            self.prompts.append(prompt)
            if self.first is None:
                self.first = im
        return im

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        out = super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
        self.redraws.append((prompt, image, mask, out))
        return out


def hand_checks(painter, never=False, seen=None):
    """色の絵の手の枠の真ん中が初めの土台の画素のままなら、手の崩れを返す検品。never なら直しても崩れのまま"""
    C = tp.hand_only_checks(bad_times=0)

    def hands(image, prompt):
        first = painter.first
        if first is None or image.size != first.size or pt.line_like(image):
            return dict(tp.CLEAN_HAND)
        if seen is not None:
            seen.append(image)
        same = image.convert("RGB").getpixel(HAND_AT) == first.convert("RGB").getpixel(HAND_AT)
        return dict(tp.HAND) if (never or same) else dict(tp.CLEAN_HAND)
    C.hands = staticmethod(hands)
    return C


def scratch_paints(painter):
    return [x for x in painter.log if x[0] == "paint" and not x[3]]


def outside(a, b, mask):
    x = np.asarray(a.convert("RGB")).astype(int)
    y = np.asarray(b.convert("RGB")).astype(int)
    m = np.asarray(mask.convert("L")) > 0
    return int(np.abs(x - y).max(axis=2)[~m].max()) if (~m).any() else 0


def grow(mask, r):
    from scipy import ndimage
    m = np.asarray(mask.convert("L")) > 0
    from PIL import Image
    return Image.fromarray((ndimage.binary_dilation(m, iterations=r) * 255).astype("uint8"))


class FixBaseInPlaceTest(unittest.TestCase):
    def draw(self, painter, C, prompt=PROMPT, files=None):
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, prompt, SEED, (64, 96), Path(d) / "k", checks=C, say=said.append)
            if files is not None:
                from PIL import Image
                for f in sorted((Path(d) / "k").glob("*.png")):
                    files[f.name] = Image.open(f).convert("RGB")
        return got, said

    def test_broken_hand_is_fixed_inside_the_hand_box(self):
        """崩れた手は、線画で、手の枠を広げた囲みの中だけで直る。白紙から描くのはラフ画の 1 回だけで、
        土台は囲みの外が 1 画素も変わらず、線画は囲みを広げた所（線を抜き直す所）の外が 1 画素も変わらない"""
        painter = SeedPainter()
        seen, files = [], {}
        got, said = self.draw(painter, hand_checks(painter, seen=seen), files=files)
        self.assertEqual([x[1] for x in scratch_paints(painter)], [SEED], painter.log)
        hand_edits = [e for e in got["edits"] if e["item"] == "手"]
        self.assertEqual(len(hand_edits), 1, got["edits"])
        self.assertEqual(hand_edits[0]["phase"], "線画")
        self.assertTrue(got["complete"], got["left"])
        # 直した囲みは手の枠（[10, 10, 30, 30]）を含み、絵の半分より小さい
        prompt_, before, mask, _out = painter.redraws[0]
        box = mask.getbbox()
        self.assertTrue(box[0] <= 10 and box[1] <= 10 and box[2] >= 30 and box[3] >= 30, box)
        self.assertLess(float((np.asarray(mask) > 0).mean()), phases.GROW_MOST)
        # 土台: 直す前の土台と直した後の土台は、囲みの外で 1 画素も違わない
        after = next(im for im in seen if im is not before and im.getpixel(HAND_AT) != before.getpixel(HAND_AT))
        self.assertEqual(outside(before, after, mask), 0)
        # 線画: 直す前の線画と直したあとの線画は、囲みを広げた所（線を抜き直す所）の外で 1 画素も違わない
        lines = files[next(k for k in files if k.endswith("-04-線画.png"))]
        fixed = files[next(k for k in files if k.endswith("-04-線画-直し.png"))]
        # phases は囲みを四角に 2 画素広げる。ここの grow は十字に広げるので、四角の 2 画素を含む 4 画素で見る
        self.assertEqual(outside(lines, fixed, grow(mask, 4)), 0)
        self.assertNotEqual(np.asarray(lines).tolist(), np.asarray(fixed).tolist())   # 囲みの中の線は直した土台から抜き直した
        self.assertFalse(any("種を替えて" in m and "描き直" in m for m in said), said)

    def test_unasked_thing_drawn_every_time_is_counted_not_passed(self):
        """消しても描かれ続ける頼んでいない物は、通したことにせず崩れとして数え続け、最後まで残った崩れに残る。
        種を替えて土台を描き直して消そうとしない（白紙から描くのは 1 回だけ）。頼みの言葉は変えない。
        前は 2 枚続けて描かれた物を通し、その回の全工程と最終の確かめでも数えなくなっていた（検品のすり抜け）"""
        painter = SeedPainter()
        painter.avoid = "text"
        C = hand_checks(painter)
        C.request = staticmethod(lambda image, prompt: {"readable": True, "missing": [], "extra": ["skirt"], "people": [], "body": []})
        got, said = self.draw(painter, C)
        left = list(got["left"]) + list((got.get("asked") or {}).get("left") or [])
        self.assertTrue(any("頼んでいない: skirt" in f for f in left), left)   # 最後まで数え続け、残った崩れに残る
        self.assertFalse(got["complete"])
        self.assertFalse([x for x in said if "として通します" in x], said)   # 通したことにする知らせは出ない
        self.assertEqual(painter.prompts, [PROMPT])   # 白紙から描くのは 1 回だけで、頼みの言葉は変えない
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)

    def test_hand_that_never_gets_fixed_stops_at_atari(self):
        """直らない手は、アタリでは直さず止まらない。線画・ディテール・仕上げのそれぞれで、表の手（囲みを広げる手を含む）を
        試し、同じ囲みの手が同じ結果を 2 回返したらその手は尽きたとみる。手が尽きたら残った崩れとして次の工程へ進み、
        最後まで描く（完成とは出さない）。白紙から描くのは 1 回だけ"""
        painter = SeedPainter()
        got, said = self.draw(painter, hand_checks(painter, never=True))
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)
        self.assertIsNone(got["asked"])
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")
        self.assertTrue(any("指が 6 本" in f for f in got["left"]), got["left"])
        self.assertFalse(got["complete"])
        hand = [m for r in got["history"] for m in r.get("mends", []) if m.get("item") == "手"]
        self.assertFalse([m for m in hand if m["phase"] == "アタリ"], hand)
        for name in ("線画", "ディテール", "仕上げ"):
            reach = [m.get("grown") for m in hand if m["phase"] == name]
            self.assertTrue(1 <= len(reach) <= phases.LATE_HANDS, (name, hand))
            self.assertTrue(all(reach.count(r) <= 2 for r in reach), (name, reach))   # 同じ囲みの手は 2 回まで
        self.assertEqual(got["edits"], [])   # 進まなかった直しは採らないので、土台は初めのまま
        self.assertFalse(any("描けませんでした" in m for m in said))

    def test_model_that_ignores_the_seed_tries_each_hand_once_and_does_not_repaint(self):
        """種を替えても同じ絵しか描けない模型（囲みの直しが、渡した種によらず同じ絵を返す）でも、同じ囲みの手の同じ結果は工程ごとに
        2 回で尽き、表の数で必ず終わって最後の工程まで進む。同じ絵が返ることを理由に、種を替えて土台を白紙から描き直さない。
        前は土台を種を替えて描き直し、前と同じ絵が返ったら 1 枚で止めてラフ画の描き直しへ回していた"""
        from PIL import ImageChops

        class SameEveryTime(SeedPainter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.log.append(("redraw", seed, kw.get("strength")))
                out = ImageChops.add(image.convert("RGB"), image.convert("RGB").point(lambda _v: 5))   # 種を見ない
                self.redraws.append((prompt, image, mask, out))
                return out

        painter = SameEveryTime()
        got, said = self.draw(painter, hand_checks(painter, never=True))
        self.assertEqual([x[1] for x in scratch_paints(painter)], [SEED], painter.log)   # 白紙から描くのは初めの種の 1 回だけ
        hand = [m for r in got["history"] for m in r.get("mends", []) if m.get("item") == "手"]
        for name in ("線画", "ディテール", "仕上げ"):
            reach = [m.get("grown") for m in hand if m["phase"] == name]
            self.assertTrue(1 <= len(reach) <= phases.LATE_HANDS, (name, hand))
            self.assertTrue(all(reach.count(r) <= 2 for r in reach), (name, reach))   # 同じ囲みの同じ結果は 2 回で尽きる
        seeds = [x[1] for x in painter.log if x[0] == "redraw"]
        self.assertNotIn(SEED, seeds, painter.log)   # 直しの種は初めの種と別（初めの種を書き換えない）
        self.assertIsNone(got["asked"])
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")
        self.assertEqual(got["edits"], [])   # 進まなかった直しは採らない（土台は初めのまま）
        self.assertFalse(got["complete"])
        self.assertFalse(any("ラフ画を描き直します" in m or "土台を描き直しています" in m for m in said), said)

    def test_unjudged_unasked_thing_is_counted_not_passed(self):
        """頼みの一部かを思考の模型が判断できなかった物（judged が False）も、突き合わせのまま崩れとして数える。
        判断できなかったことを理由に通すと、判断の模型が落ちた回は頼んでいない物が検品をすり抜ける"""
        painter = SeedPainter()
        C = hand_checks(painter)
        C.request = staticmethod(lambda image, prompt: {"readable": True, "missing": [], "extra": ["skirt"], "judged": False,
                                                         "people": [], "body": []})
        got, said = self.draw(painter, C)
        self.assertIn("頼んでいない: skirt", got["base"]["flaws"])   # 土台（白紙から描いた 1 枚）の崩れにも数える
        left = list(got["left"]) + list((got.get("asked") or {}).get("left") or [])
        self.assertTrue(any("頼んでいない: skirt" in f for f in left), left)
        self.assertFalse([x for x in said if "として通します" in x], said)
        self.assertEqual(phases._extra({"readable": True, "extra": ["skirt"], "judged": False}), ["頼んでいない: skirt"])
        self.assertEqual(phases._extra({"readable": True, "extra": ["skirt", "bag"]}), ["頼んでいない: skirt", "頼んでいない: bag"])

    def test_words_are_not_changed(self):
        """頼みの言葉は書き換えない。囲みの直しに渡る言葉は頼みの言葉で始まる（直す内容の言葉だけを渡して頼みを外さない）"""
        painter = SeedPainter()
        got, _said = self.draw(painter, hand_checks(painter))
        self.assertEqual(painter.prompts, [PROMPT])
        self.assertEqual(got["request_words"], PROMPT)
        self.assertTrue(painter.redraws)
        for words, *_rest in painter.redraws:
            self.assertTrue(words.startswith(PROMPT), words)

    def test_stop_ends_the_fixing(self):
        """直している途中でも、止めるで止まる。止めたあとは 1 枚も描かない"""
        painter = SeedPainter()
        C = hand_checks(painter, never=True)
        real = painter.redraw

        def redraw(*a, **k):
            if len(painter.redraws) >= 2:
                painter.stop = True   # 2 回直した所で、利用者が止める
            return real(*a, **k)
        painter.redraw = redraw
        with TemporaryDirectory() as d:
            with self.assertRaises(Stopped):
                phases.draw(painter, PROMPT, SEED, (64, 96), Path(d) / "k", checks=C)
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)   # 止めたあとは 1 枚も描かない
        self.assertLessEqual(len(painter.redraws), 3)

    def test_same_flaw_in_a_row_keeps_steps_and_does_not_reseed(self):
        """同じ崩れが続いても、描く工程の数は増やさず、種を替えて土台を描き直しもしない
        （増やすと崩れが続くほど 1 枚が遅くなる。速さの直しは tests/test_base_speed.py が見る）。
        直すのは手の囲みの中だけで、白紙から描くのは 1 回だけ"""
        painter = SeedPainter()
        got, said = self.draw(painter, hand_checks(painter, never=True))
        steps = [x[2] for x in scratch_paints(painter)]
        self.assertEqual(steps, [max(4, int(20 * phases.EARLY_STEPS))], steps)   # 土台はラフ画の割った工程数のまま 1 枚だけ
        self.assertFalse(any("描く工程の数を" in s and "増やします" in s for s in said), said)
        self.assertFalse(any("替える物: 種" in s for s in said), said)
        self.assertEqual(painter.steps, 20)   # 土台のあとの工程には持ち越さない
        self.assertTrue(painter.redraws)   # 直しは囲みの中で試す
        self.assertFalse(got["complete"])

    def test_broken_checker_does_not_redraw(self):
        """手の検品そのものが例外で落ちるときは、絵を直しても読めない。直さずに未検品として残し、描き直さない"""
        painter = SeedPainter()
        C = tp.hand_only_checks(bad_times=0)

        def hands(image, prompt):
            raise RuntimeError("手の模型がありません")
        C.hands = staticmethod(hands)
        got, said = self.draw(painter, C)
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)
        self.assertFalse([r for r in painter.redraws], painter.redraws)
        self.assertTrue(any("検品の故障は絵を直しても直らない" in s for s in said), said)
        self.assertFalse(got["complete"])

    def test_unreadable_parts_are_a_flaw(self):
        """検品が動いて読めなかった手・足・顔は崩れとして扱い、手の枠の中を直す（読めないのを「崩れが無い」にしない）"""
        painter = SeedPainter()
        C = hand_checks(painter)

        def hands(image, prompt):
            first = painter.first
            if first is None or image.size != first.size or pt.line_like(image):
                return dict(tp.CLEAN_HAND)
            same = image.convert("RGB").getpixel(HAND_AT) == first.convert("RGB").getpixel(HAND_AT)
            return {"readable": False, "bad": [], "hands": [{"box": [10, 10, 30, 30]}], "feet": [], "faces": []} if same else dict(tp.CLEAN_HAND)
        C.hands = staticmethod(hands)
        got, said = self.draw(painter, C)
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)
        self.assertTrue(painter.redraws, said[-30:])
        self.assertTrue([e for e in got["edits"] if e["item"] == items.READABLE], got["edits"])

    def test_object_subject_is_not_checked_for_hands(self):
        painter = SeedPainter()
        calls = []
        C = hand_checks(painter, seen=calls)
        self.draw(painter, C, prompt="red car")
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)   # 物・風景は手・足・顔を見ない
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
