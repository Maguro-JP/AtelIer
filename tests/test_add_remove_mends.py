"""「描かれていない物を足す直し」と「余分な人を消す直し」の試験（工程・phases 側）。

検品（request_check）は欠けた物と人数違いを見つけていたのに、直しは
手・足・顔の枠しか無く、この 2 つは報告だけで残っていた（2026-12-02 の申し送り）。
AI モード本体（engine の _fix_found）の直しは tests/test_ai_mode_found_mends.py が確かめ、
ここでは工程（phases）の直しを確かめる。ここでは模型と検品を偽物にして、直しの向きを数字で確かめる。

- 欠けた物は、言葉の前の方に置いて描き足され、囲みの外は変わらない
- 余分な人は小さい塊だけが消え、頼まれた人（一番大きい塊）は変わらない
- 検品が見つけていなければ、どちらも描き直しを呼ばない
- 形を壊す直し（平らな塗りつぶし）は、質感の見張りで戻される

模型は読まない（描く所は偽物に替える）。
"""
import os
import sys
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
from scipy import ndimage  # noqa: E402

from atelier.ai import phase_tools as pt
from atelier.ai import phases
from tests.test_phases import CLEAN_HAND, Painter

PROMPT = "1girl, red scarf, school uniform"
BIG = (0.35, 0.25, 0.65, 0.95)     # 頼まれた人（一番大きい塊）の範囲（割合）
SMALL = (0.72, 0.62, 0.94, 0.95)   # 余分な人（小さい塊）の範囲（割合）


def scene_image(scene, size=(64, 96)):
    """白い紙に人物を描いた作り絵。scene="two" なら右下に小さい人（余分な人）も描く。
    体には縞を入れる（平らな塗りつぶしと見分けられる質感にする）"""
    w, h = size
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    d.rectangle([w * 0.35, h * 0.25, w * 0.5, h * 0.95], fill=(60, 60, 80))
    d.rectangle([w * 0.5, h * 0.25, w * 0.65, h * 0.95], fill=(150, 150, 170))
    d.ellipse([w * 0.38, h * 0.05, w * 0.62, h * 0.25], fill=(120, 100, 90))
    for x in range(int(w * 0.38), int(w * 0.62), 6):
        d.line([x, h * 0.35, x, h * 0.9], fill=(30, 30, 40), width=2)
    r = max(1, int(min(w, h) * 0.025))
    for x in (w * 0.45, w * 0.55):
        d.ellipse([x - r, h * 0.15 - r, x + r, h * 0.15 + r], fill=(255, 255, 255))
    if scene == "two":
        d.rectangle([w * SMALL[0], h * SMALL[1], w * SMALL[2], h * SMALL[3]], fill=(40, 40, 60))
    return im


def person_blobs(img):
    """主役の形のうち、人として数える大きさの塊の数"""
    m = pt.subject_mask(img)
    lab, n = ndimage.label(m)
    if n == 0:
        return 0
    sizes = ndimage.sum(m, lab, range(1, n + 1))
    return int((sizes >= max(50, int(m.size * 0.002))).sum())


def rect_of(img, frac):
    w, h = img.size
    return np.asarray(img)[int(h * frac[1]):int(h * frac[3]), int(w * frac[0]):int(w * frac[2])]


class ScenePainter(Painter):
    """場面の絵を返し、直しの描き直しを記録する描き手。
    mend_fill があればそれを描き直しの絵にし、無ければ質感を残す描き足しを返す"""

    def __init__(self, scene="one", mend_fill=None):
        super().__init__()
        self.scene = scene
        self.mend_fill = mend_fill
        self.mend_calls = []
        self.scarf_drawn = False

    def paint(self, prompt, seed, on_step=None, **kw):
        self.log.append(("paint", seed, self.steps, kw.get("base") is not None, kw.get("size")))
        return scene_image(self.scene, kw.get("size") or (64, 96))

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.log.append(("redraw", seed, kw.get("strength")))
        self.masks = getattr(self, "masks", []) + [mask]
        self.mend_calls.append({"prompt": prompt, "mask": mask, "strength": kw.get("strength")})
        if "red scarf" in prompt:
            self.scarf_drawn = True
        if self.mend_fill is not None:
            return self.mend_fill(image, mask)
        # 既定の描き直し: 質感（縞）は残したまま少し明るくし、胸の所に赤いマフラーの帯を描き足す
        from PIL import ImageChops
        fixed = ImageChops.add(image.convert("RGB"), image.convert("RGB").point(lambda _v: 8))
        d = ImageDraw.Draw(fixed)
        w, h = image.size
        d.rectangle([w * 0.3, h * 0.28, w * 0.7, h * 0.36], fill=(215, 30, 30))
        return Image.composite(fixed, image, mask)


def make_checks(painter, missing_mode="never", people_mode="never"):
    """体・構図・手は合格させ、頼んだ物の検品だけを指示どおりにする偽の検品。
    missing_mode="until_drawn": マフラーが描き足されるまで「描かれていない」を返す。"always": 常に返す。
    people_mode="from_image": 絵の塊の数が 2 以上なら人数違いを返す。"always": 絵によらず人数違いを返す"""
    class C:
        @staticmethod
        def request(image, prompt):
            missing = ["red scarf"] if missing_mode == "always" or (missing_mode == "until_drawn" and not painter.scarf_drawn) else []
            if people_mode == "from_image":
                people = ["2girls: 頼んだ人数と違う"] if person_blobs(image) >= 2 else []
            elif people_mode == "always":
                people = ["2girls: 頼んだ人数と違う"]
            else:
                people = []
            return {"readable": True, "missing": missing, "extra": [], "people": people, "body": []}

        @staticmethod
        def body(image, prompt, tags=None):
            return {"readable": True, "bad": [], "avoid": []}

        @staticmethod
        def points(image):
            w, h = image.size
            return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                    "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15), "right_ear": (w * .6, h * .15),
                    "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

        @staticmethod
        def pose(image):
            return {"readable": True, "bad": [], "map": image}

        @staticmethod
        def hands(image, prompt):
            return dict(CLEAN_HAND)
    return C


def run(painter, checks, prompt=PROMPT):
    said = []
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", say=said.append, checks=checks)
    return got, said


def mends_of(got, item):
    return [m for r in got["history"] for m in r.get("mends", []) if m.get("item") == item]


class MissingItemAdded(unittest.TestCase):
    def test_missing_item_is_drawn_in(self):
        painter = ScenePainter("one")
        got, _said = run(painter, make_checks(painter, missing_mode="until_drawn"))
        # 描かれていない物は、アタリで土台の置き場の囲みの中だけに頼みの言葉で描く（項目の名前は「描かれていない物」）
        mends = [m for m in mends_of(got, "描かれていない物") if m["changed"]]
        self.assertTrue(mends, mends_of(got, "描かれていない物"))   # 欠けた物の直しが実際に走って土台に入った
        words = mends[0]["words"][0]
        self.assertLess(words.index("red scarf"), words.index("school uniform"))   # 欠けた物は言葉の前の方（頼みの並びのまま）
        self.assertIn("school uniform", words)                                      # 場面の言葉も残る
        self.assertTrue(all(m["strength"] <= 0.7 for m in mends))                   # 強さは共有の梯子の中
        self.assertTrue(all(m["outside"] == 0 for m in mends))                      # 囲みの外は 1 画素も変わらない
        self.assertTrue([e for e in got["edits"] if e["item"] == "描かれていない物"], got["edits"])
        self.assertFalse(any("描かれていない: red scarf" in f for f in got["left"]), got["left"])   # 直した絵では検品が通る


class ExtraPersonRemoved(unittest.TestCase):
    def test_extra_person_is_removed_requested_person_untouched(self):
        def erase(image, mask):
            return Image.composite(Image.new("RGB", image.size, (238, 238, 238)), image, mask)   # 囲みの中を紙の色で消す

        painter = ScenePainter("two", mend_fill=erase)
        self.assertEqual(person_blobs(scene_image("two")), 2)   # 直す前は 2 人
        got, _said = run(painter, make_checks(painter, people_mode="from_image"))
        self.assertTrue(mends_of(got, "人数"))   # 人数の直しが実際に走った
        out = got["image"]
        before = scene_image("two", out.size)

        def dark(frac_img, frac):
            a = rect_of(frac_img, frac).astype(int)
            return int((a.sum(axis=2) < 400).sum())
        self.assertGreater(dark(out, BIG), dark(before, BIG) * 0.5)   # 頼まれた人は残っている（後の工程の塗りで画素は変わる）
        self.assertLess(dark(out, SMALL), dark(before, SMALL) * 0.2)  # 余分な人は消えた
        self.assertEqual(person_blobs(out), 1)                          # 直した絵では人数が合う
        # 直しの囲みは小さい塊だけを覆い、頼まれた人には掛からない
        w, h = out.size
        big_mask = np.zeros((h, w), dtype=bool)
        big_mask[int(h * BIG[1]):int(h * BIG[3]), int(w * BIG[0]):int(w * BIG[2])] = True
        small_mask = np.zeros((h, w), dtype=bool)
        small_mask[int(h * SMALL[1]):int(h * SMALL[3]), int(w * SMALL[0]):int(w * SMALL[2])] = True
        # 囲みは土台に入れた人数の直しの枠で見る（背景が平らなら模型で描かずに消すので、模型に渡った囲みが無いこともある）
        edits = [e for e in got["edits"] if e["item"] == "人数" and e.get("box")]
        self.assertTrue(edits, got["edits"])
        hit = []
        for e in edits:
            x0, y0, x1, y1 = e["box"]
            m = np.zeros((h, w), dtype=bool)
            m[y0:y1, x0:x1] = True
            hit.append(m)
        self.assertTrue(any(m[small_mask].any() and not m[big_mask].any() for m in hit), [e["box"] for e in edits])


class NoFindingNoMend(unittest.TestCase):
    def test_nothing_found_nothing_redrawn(self):
        painter = ScenePainter("two")   # 絵には 2 人いるが、検品が見つけていない
        got, _said = run(painter, make_checks(painter))
        self.assertFalse(mends_of(got, "頼んだ物"))
        self.assertFalse(mends_of(got, "人数"))
        # 頼んだ物の検品由来の崩れは残らない（作り絵への別の検品の結果は、この試験の対象ではない）
        self.assertFalse(any("描かれていない" in f or "人数が違う" in f for f in got["left"]), got["left"])

    def test_single_person_is_never_removed(self):
        painter = ScenePainter("one")   # 人は 1 人だけ
        got, _said = run(painter, make_checks(painter, people_mode="always"))   # 検品が誤って人数違いを返しても
        w, h = got["image"].size
        person = np.zeros((h, w), dtype=bool)
        person[int(h * 0.35):int(h * 0.9), int(w * 0.4):int(w * 0.6)] = True
        for mk in getattr(painter, "masks", []):   # 塊が 1 つなら囲めないので、人の所を囲んだ直しは走らない
            self.assertFalse((np.asarray(mk) > 0)[person].any())
        self.assertTrue(any("人数が違う" in f for f in got["left"]), got["left"])   # 消さず、残った崩れとして返す
        self.assertFalse(got["complete"])


class FlatFillReverted(unittest.TestCase):
    def test_flat_missing_mend_is_reverted(self):
        def flat(image, mask):
            return Image.composite(Image.new("RGB", image.size, (180, 180, 180)), image, mask)

        painter = ScenePainter("one", mend_fill=flat)
        got, said = run(painter, make_checks(painter, missing_mode="always"))
        self.assertTrue(painter.mend_calls)   # 直しは試みた
        # 平らな塗りは土台に入れない。直しはアタリで土台（色の絵）に掛けるので、土台に入った直しが無いことで見る
        # （直らない形・数の崩れはアタリで止めて聞くので、最後の絵はアタリの線の絵になり、色の縞では見られない）
        self.assertTrue(any("描かれていない物" in s and "塗りつぶしたので、採用しません" in s for s in said), said[-20:])
        self.assertFalse([e for e in got["edits"] if e["item"] == "描かれていない物"], got["edits"])
        self.assertTrue(mends_of(got, "描かれていない物"))
        self.assertFalse([m for m in mends_of(got, "描かれていない物") if m["changed"]], mends_of(got, "描かれていない物"))
        self.assertTrue(any("描かれていない: red scarf" in f for f in got["left"]), got["left"])   # その直しの失敗として残る
        self.assertFalse(got["complete"])


if __name__ == "__main__":
    unittest.main()
