"""AI モードの「描かれていない物を足す直し」と「余分な人を消す直し」の試験。

検品（request_check）は欠けた物と人数違いを見つけていたのに、AI モードの直しは
_fix_hands（手・足・顔の枠）しか無く、この 2 つは報告だけで残っていた（2026-12-02 の申し送り）。
ここでは模型と検品を偽物にして、直しの向きを数字で確かめる。

- 欠けた物は、言葉の先頭に置いて描き足され、囲みの外は変わらない
- 余分な人は小さい塊だけが消え、頼まれた人（一番大きい塊）は変わらない。
  消し方は消してから背景だけの言葉で描く（人の言葉は渡さない）
- 検品が見つけていなければ、どちらも描き直しを呼ばない
- 形を壊す直し（平らな塗りつぶし）は、flaws の門で戻される

模型は読まない（描く所は偽物に替える）。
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
from scipy import ndimage  # noqa: E402

from atelier.ai import engine
from atelier.ai import phase_tools as pt

SDXL = "Laxhar/noobai-XL-Vpred-1.0"   # 範囲の直しができる世代（sdxl）の模型
SKIN = (232, 184, 152)
BLUE = (90, 120, 200)
BOX = [80, 70, 180, 190]        # 欠けた物の試験の主役の枠（100 x 120）
BIG = [30, 60, 110, 200]        # 頼まれた人（一番大きい塊）
SMALL = [170, 80, 215, 170]     # 余分な人（小さい塊）


def paper(seed=3):
    rng = np.random.RandomState(seed)
    base = np.clip(205 + rng.randint(-14, 14, (256, 256, 1)), 0, 255).astype(np.uint8)
    return Image.fromarray(np.repeat(base, 3, axis=2))


def synth_subject():
    """ノイズのある紙に、縞のある主役を描いた作り絵（マフラーは無い）"""
    img = paper()
    d = ImageDraw.Draw(img)
    d.rectangle(BOX, fill=SKIN)
    for i in range(5):
        x = 96 + i * 18
        d.line([(x, 120), (x, 182)], fill=(70, 45, 40), width=3)
    return img


def synth_two_people():
    """大きい人（頼まれた人）と小さい人（余分な人）がいる作り絵"""
    img = paper()
    d = ImageDraw.Draw(img)
    d.rectangle(BIG, fill=SKIN)
    for i in range(4):
        x = BIG[0] + 12 + i * 18
        d.line([(x, BIG[1] + 30), (x, BIG[3] - 18)], fill=(70, 45, 40), width=3)
    d.rectangle(SMALL, fill=BLUE)
    for i in range(2):
        x = SMALL[0] + 10 + i * 18
        d.line([(x, SMALL[1] + 20), (x, SMALL[3] - 14)], fill=(30, 40, 90), width=3)
    return img


def scarf_missing(img):
    """偽の検品: 主役の所に赤いマフラーの帯が無ければ「描かれていない」"""
    a = np.asarray(img.convert("RGB")).astype(int)
    red = (a[..., 0] > 150) & (a[..., 1] < 80) & (a[..., 2] < 80)
    return int(red[BOX[1]:BOX[3], BOX[0]:BOX[2]].sum()) < 100


def person_blobs(img):
    """主役の形のうち、人として数える大きさの塊の数"""
    m = pt.subject_mask(img)
    lab, n = ndimage.label(m)
    if n == 0:
        return 0
    sizes = ndimage.sum(m, lab, range(1, n + 1))
    return int((sizes >= max(50, int(m.size * 0.002))).sum())


def studio_with(painter):
    studio = engine.Studio(painter=painter, out=Path("."))
    studio.hand_rounds = []
    return studio


class AddPainter:
    """囲みの中に赤いマフラーの帯を描き足して返す偽の模型。呼ばれた言葉と囲みと強さを記録する"""
    model = SDXL
    stop = False
    avoid = ""

    def __init__(self):
        self.calls = []

    def redraw(self, prompt, seed, image, mask, strength=0.45, **kw):
        self.calls.append({"prompt": prompt, "mask": mask, "strength": strength})
        fixed = image.copy()
        d = ImageDraw.Draw(fixed)
        d.rectangle([BOX[0] + 6, 128, BOX[2] - 6, 142], fill=(215, 30, 30))
        return Image.composite(fixed, image, mask)


class MissingItemAdded(unittest.TestCase):
    def test_missing_item_is_drawn_in(self):
        painter = AddPainter()
        studio = studio_with(painter)
        img = synth_subject()
        self.assertTrue(scarf_missing(img))   # 直す前は検品が見つける
        asked = {"missing": ["red scarf"], "people": []}
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}):
            out = studio._fix_found(img, asked, "1girl, school uniform", 1, lambda m: None)
        self.assertTrue(painter.calls)
        call = painter.calls[0]
        self.assertTrue(call["prompt"].startswith("red scarf"))   # 欠けた物は言葉の先頭
        self.assertIn("school uniform", call["prompt"])           # 場面の言葉も残る
        self.assertLessEqual(call["strength"], 0.7)               # 強さは共有の梯子の中
        mask = np.asarray(call["mask"]) > 0
        before = np.asarray(img)
        after = np.asarray(out)
        self.assertTrue(np.array_equal(after[~mask], before[~mask]))   # 囲みの外は 1 画素も変わらない
        self.assertFalse(np.array_equal(after[mask], before[mask]))    # 中は描き足された
        self.assertFalse(scarf_missing(out))                           # 直した絵では検品が通る
        self.assertEqual(studio.hand_rounds[-1], {"round": "missing", "bad": []})


class BgPainter:
    """囲みの中を紙のノイズで埋めて返す偽の模型（背景の描き直し）。呼ばれた言葉を記録する"""
    model = SDXL
    stop = False
    avoid = ""

    def __init__(self):
        self.calls = []

    def redraw(self, prompt, seed, image, mask, strength=0.45, **kw):
        self.calls.append({"prompt": prompt, "mask": mask, "strength": strength})
        return Image.composite(paper(seed=7), image, mask)


class ExtraPersonRemoved(unittest.TestCase):
    def test_extra_person_is_removed_requested_person_untouched(self):
        painter = BgPainter()
        studio = studio_with(painter)
        img = synth_two_people()
        self.assertEqual(person_blobs(img), 2)   # 直す前は 2 人
        asked = {"missing": [], "people": ["2girls: 頼んだ人数と違う"]}
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}):
            out = studio._fix_found(img, asked, "1girl, red scarf, outdoors, garden", 1, lambda m: None)
        self.assertTrue(painter.calls)
        call = painter.calls[0]
        self.assertIn("outdoors", call["prompt"])        # 背景の言葉だけ
        self.assertIn("garden", call["prompt"])
        self.assertNotIn("1girl", call["prompt"])        # 人の言葉は渡さない（消した所に人を描き戻さない）
        self.assertNotIn("scarf", call["prompt"])
        before = np.asarray(img)
        after = np.asarray(out)
        self.assertTrue(np.array_equal(after[BIG[1]:BIG[3], BIG[0]:BIG[2]],
                                       before[BIG[1]:BIG[3], BIG[0]:BIG[2]]))   # 頼まれた人は変わらない
        self.assertFalse(np.array_equal(after[SMALL[1]:SMALL[3], SMALL[0]:SMALL[2]],
                                        before[SMALL[1]:SMALL[3], SMALL[0]:SMALL[2]]))   # 余分な人は消えた
        self.assertEqual(person_blobs(out), 1)           # 直した絵では人数が合う
        self.assertEqual(studio.hand_rounds[-1], {"round": "extra_people", "bad": []})


class NoFindingNoMend(unittest.TestCase):
    def test_nothing_found_nothing_redrawn(self):
        class ExplodingPainter:
            model = SDXL
            stop = False
            avoid = ""

            def redraw(self, *a, **kw):
                raise AssertionError("検品が見つけていないのに描き直した")

        studio = studio_with(ExplodingPainter())
        img = synth_two_people()
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}):
            out = studio._fix_found(img, {"missing": [], "people": []}, "1girl", 1, lambda m: None)
        self.assertIs(out, img)
        self.assertEqual(studio.hand_rounds, [])

    def test_single_person_is_never_removed(self):
        painter = BgPainter()
        studio = studio_with(painter)
        img = synth_subject()   # 人は 1 人だけ
        asked = {"missing": [], "people": ["2girls: 頼んだ人数と違う"]}   # 検品が誤っても、塊が 1 つなら消さない
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}):
            out = studio._fix_found(img, asked, "1girl, outdoors", 1, lambda m: None)
        self.assertFalse(painter.calls)
        self.assertTrue(np.array_equal(np.asarray(out), np.asarray(img)))


class FlatPainter:
    """囲みの中を平らに塗りつぶして返す偽の模型（形を壊す直し）。呼ばれた強さを記録する"""
    model = SDXL
    stop = False
    avoid = ""

    def __init__(self):
        self.strengths = []

    def redraw(self, prompt, seed, image, mask, strength=0.45, **kw):
        self.strengths.append(strength)
        return Image.composite(Image.new("RGB", image.size, (180, 180, 180)), image, mask)


class FlatFillReverted(unittest.TestCase):
    def test_flat_missing_mend_is_reverted(self):
        painter = FlatPainter()
        studio = studio_with(painter)
        img = synth_subject()
        asked = {"missing": ["red scarf"], "people": []}
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}):
            out = studio._fix_found(img, asked, "1girl, school uniform", 1, lambda m: None)
        self.assertTrue(np.array_equal(np.asarray(out), np.asarray(img)))   # 門で戻され、元の絵のまま
        self.assertTrue(studio.hand_rounds[-1]["bad"])                      # その直しの失敗として記録される
        self.assertEqual(studio.hand_rounds[-1]["round"], "missing")
        self.assertEqual(painter.strengths[0], engine.FIX_STRENGTHS[0])     # 梯子を下から試す
        self.assertLessEqual(max(painter.strengths), 0.7)

    def test_flat_extra_people_mend_is_reverted(self):
        painter = FlatPainter()
        studio = studio_with(painter)
        img = synth_two_people()
        asked = {"missing": [], "people": ["2girls: 頼んだ人数と違う"]}
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}):
            out = studio._fix_found(img, asked, "1girl, outdoors, garden", 1, lambda m: None)
        self.assertTrue(np.array_equal(np.asarray(out), np.asarray(img)))   # 平らな塗りは採らず、元の絵のまま
        self.assertEqual(person_blobs(out), 2)
        self.assertTrue(studio.hand_rounds[-1]["bad"])
        self.assertEqual(studio.hand_rounds[-1]["round"], "extra_people")


class StoppedPainter:
    """stop が先に立っている偽の模型。描き直しが呼ばれたら試験を落とす"""
    model = SDXL
    stop = True
    avoid = ""

    def redraw(self, *a, **kw):
        raise AssertionError("止められているのに描き直した")


class StoppedBeforeMend(unittest.TestCase):
    """止められていて直しが 1 回も走らなかった回を、成功（bad が空）として記録しない。
    前は stop でループを抜けると made が空のまま {"bad": []} が残り、成功した直しと
    見分けが付かないまま PNG のメタデータと学習側に渡っていた"""

    def test_stopped_missing_mend_leaves_no_success_record(self):
        studio = studio_with(StoppedPainter())
        img = synth_subject()
        asked = {"missing": ["red scarf"], "people": []}
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}):
            out = studio._fix_found(img, asked, "1girl, school uniform", 1, lambda m: None)
        self.assertTrue(np.array_equal(np.asarray(out), np.asarray(img)))   # 絵はそのまま
        self.assertEqual(studio.hand_rounds, [])                             # 直していない回は記録しない

    def test_stopped_extra_people_mend_leaves_no_success_record(self):
        studio = studio_with(StoppedPainter())
        img = synth_two_people()
        asked = {"missing": [], "people": ["2girls: 頼んだ人数と違う"]}
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}):
            out = studio._fix_found(img, asked, "1girl, outdoors, garden", 1, lambda m: None)
        self.assertTrue(np.array_equal(np.asarray(out), np.asarray(img)))
        self.assertEqual(person_blobs(out), 2)                               # 余分な人は残っている
        self.assertEqual(studio.hand_rounds, [])


class FlatThenStopPainter(FlatPainter):
    """1 回だけ平らな直しをして、その直後に止められる偽の模型"""

    def redraw(self, *a, **kw):
        out = super().redraw(*a, **kw)
        self.stop = True
        return out


class StoppedAfterAttemptStillRecordsFailure(unittest.TestCase):
    """1 回でも直しが走って失敗した回は、止められてもその失敗を記録する（記録を消すのは 0 回のときだけ）"""

    def test_missing_mend_stopped_after_failed_attempt(self):
        painter = FlatThenStopPainter()
        studio = studio_with(painter)
        img = synth_subject()
        asked = {"missing": ["red scarf"], "people": []}
        with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}):
            out = studio._fix_found(img, asked, "1girl, school uniform", 1, lambda m: None)
        self.assertTrue(np.array_equal(np.asarray(out), np.asarray(img)))
        self.assertEqual(len(painter.strengths), 1)                          # 直しは 1 回だけ走った
        self.assertEqual(studio.hand_rounds[-1]["round"], "missing")
        self.assertTrue(studio.hand_rounds[-1]["bad"])                       # 失敗として記録が残る


if __name__ == "__main__":
    unittest.main()
