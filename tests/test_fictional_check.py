"""架空の物の検品（台帳 #5）: 頼んだ物のうち、タグの模型が知らない物（架空の生き物・架空の道具など）が、
描けたことになっていた穴を塞ぐ。

頼んでいない物（extra）は「タガーが名前を読めた、頼みに無い実在の物」で、タガーが知らない語は
missing にも extra にも入らず、黙って通っていた。ここでは、タガーが知らない頼みの語のうち
「物や生き物を指す語」を思考の模型にその回の頼みで判断させ（検品側に固定の定義を持たない）、
部品があるときだけ文字で物を探す検出器（tools/gen/pieces）で描かれているか確かめる。
検出器が探して見つからなければ「架空の物が描かれていない」崩れ。検出器が無ければ
「確かめられていない物」として結果と知らせに残す（黙って合格にしない）。
頼みにも現実にも無い、名前の付けられない物が描かれた側は、今の部品では捉えられない
（タガーも検出器も、名前の無い物は探せない）。捉えるのは頼んだ架空の物の側"""
import os
import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "gen"))

from PIL import Image  # noqa: E402

import tagger  # noqa: E402  tools/gen/tagger.py
from atelier.ai import phase_items as items  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.qc import request_check as requestcheck  # noqa: E402
from tests import test_phases as tp  # noqa: E402

VOCAB = {"1girl", "solo", "red scarf", "scarf", "wings", "sword", "knight"}


class Reply:
    def __init__(self, text):
        self.text = text

    def ask(self, system, user, **kw):
        return self.text


class Boom:
    def ask(self, system, user, **kw):
        raise RuntimeError("模型が落ちた")


def run_check(tags, got, model=None):
    fake = types.SimpleNamespace(read=lambda path, threshold=0.35: dict(got),
                                 missing=lambda prompt, g: [],
                                 extras=tagger.extras,
                                 duplicates=tagger.duplicates,
                                 unknown=lambda prompt: tagger.unknown(prompt, VOCAB))
    with mock.patch.object(requestcheck, "_tagger", lambda fetch: fake), \
            mock.patch.dict("os.environ", {"ATELIER_CHECK": ""}):
        return requestcheck.check(Image.new("RGB", (8, 8), "white"), tags, model=model)


class TaggerUnknownTest(unittest.TestCase):
    def test_words_outside_the_vocabulary(self):
        self.assertEqual(tagger.unknown("1girl, gryphon, red scarf", VOCAB), ["gryphon"])

    def test_style_and_quality_words_are_not_things(self):
        # 物でない言葉（画風・品質・動き）は、語彙に無くても物の候補にしない
        self.assertEqual(tagger.unknown("1girl, masterpiece, best quality, running", VOCAB), [])


class FictionalCheckTest(unittest.TestCase):
    def test_undrawn_fictional_thing_is_a_flaw(self):
        # 思考の模型が物と判断し、検出器が探して見つからなければ、描かれていない物として数える
        with mock.patch.object(requestcheck, "_detector_find", lambda path, word: False):
            res = run_check("1girl, gryphon", {"1girl": 0.9}, model=Reply('["gryphon"]'))
        self.assertEqual(res["fictional"], ["gryphon"])
        self.assertEqual(res["missing"], [], "タガーが知らない物は missing には入らない（別に数える）")
        self.assertEqual(res["extra"], [])
        self.assertEqual(requestcheck.counted_fictional(res), ["gryphon"])

    def test_drawn_fictional_thing_passes(self):
        with mock.patch.object(requestcheck, "_detector_find", lambda path, word: True):
            res = run_check("1girl, gryphon", {"1girl": 0.9}, model=Reply('["gryphon"]'))
        self.assertEqual(res["fictional"], [])
        self.assertEqual(res["unknown_drawn"], ["gryphon"])

    def test_no_detector_leaves_it_unverified_not_passed(self):
        # 検出器が無ければ確かめられない。崩れにはしないが、確かめられていない物として残す
        with mock.patch.object(requestcheck, "_detector_find", lambda path, word: None):
            res = run_check("1girl, gryphon", {"1girl": 0.9}, model=Reply('["gryphon"]'))
        self.assertEqual(res["fictional"], [])
        self.assertEqual(res["unknown_unverified"], ["gryphon"])
        self.assertIn("gryphon", requestcheck.summary(res), "知らせにも残す（黙って合格にしない）")

    def test_word_judged_not_a_thing_is_not_checked(self):
        with mock.patch.object(requestcheck, "_detector_find", lambda path, word: False):
            res = run_check("1girl, zentangle", {"1girl": 0.9}, model=Reply("[]"))
        self.assertEqual(res["fictional"], [])
        self.assertEqual(res["unknown_unverified"], [])

    def test_unjudged_word_is_still_verified_by_the_detector(self):
        # 思考の模型が判断できなくても、検出器が実際に探して見つからなければ数える
        with mock.patch.object(requestcheck, "_detector_find", lambda path, word: False):
            res = run_check("1girl, gryphon", {"1girl": 0.9}, model=Boom())
        self.assertEqual(res["fictional"], ["gryphon"])

    def test_phases_words_and_items(self):
        with mock.patch.object(requestcheck, "_detector_find", lambda path, word: False):
            res = run_check("1girl, gryphon", {"1girl": 0.9}, model=Reply('["gryphon"]'))
        self.assertEqual(phases._fictional(res), ["架空の物が描かれていない: gryphon"])
        self.assertEqual(items.item_of("架空の物が描かれていない: gryphon"), "架空の物",
                         "「描かれていない」だけで頼んだ物に振り分けない")
        self.assertIn("架空の物", items.SHAPE_ITEMS)
        self.assertIn("架空の物", items.PHASE_ITEMS[2])


class FictionalRunTest(unittest.TestCase):
    """工程を通す試験: 架空の物が最後まで崩れとして残り、アタリでは土台の置き場の囲みの中だけに描く
    （思考の模型が置き場を答えないときは服・髪・持ち物の所。色の絵の囲みは先に消さない）。
    絵全体（アタリ全体）は描き直さず、頼みの言葉は並びのまま渡す（頭へ並べ替えない・二重に渡さない。利用者の決まり）"""

    def test_fictional_thing_stays_counted_and_is_redrawn_at_atari(self):
        class RecPainter(tp.Painter):
            def __init__(self):
                super().__init__()
                self.refined = []
                self.redrawn = []

            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.refined.append(prompt)
                from PIL import ImageChops
                return ImageChops.add(image.convert("RGB"), image.convert("RGB").point(lambda _v: 5 + seed % 7))

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.redrawn.append((prompt, kw.get("clean")))
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        painter = RecPainter()
        C = tp.hand_only_checks(bad_times=0)
        req = {"readable": True, "missing": [], "extra": [], "fictional": ["gryphon"], "people": [], "body": []}
        C.request = staticmethod(lambda image, prompt: dict(req))
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, gryphon", 5, (64, 96), Path(d) / "k", checks=C, say=said.append)
        self.assertTrue(any("架空の物が描かれていない: gryphon" in f for f in got["left"]), got["left"])
        mended = [m["item"] for r in got["history"] for m in r.get("mends", [])]
        self.assertIn("架空の物", mended, got["history"])
        atari = [m for r in got["history"] if r["phase"] == "アタリ" for m in r.get("mends", []) if m["item"] == "架空の物"]
        self.assertTrue(atari, got["history"])
        self.assertFalse(any(m.get("full") for m in atari), atari)   # アタリ全体の描き直しではない
        # 囲みの外は変えていない。土台に入れなかった手（空振り・使えない手）は何も変えていないので外の差を持たない
        self.assertTrue(any(m.get("changed") for m in atari), atari)
        self.assertTrue(all((m.get("outside") == 0) if m.get("changed") else (m.get("outside") is None and m.get("image") is None)
                            for m in atari), atari)
        drawn = [(w, c) for (w, c) in painter.redrawn if "gryphon" in w]
        self.assertTrue(drawn, painter.redrawn)   # 囲みの描き直しで描く
        self.assertFalse(any(c for (_w, c) in drawn), drawn)   # 色の絵の囲みは先に消さない（消すと肌色の四角や白い塊のまま返った）
        self.assertFalse(any(w.startswith("gryphon,") for w in painter.refined), painter.refined)
        for w, _c in drawn:
            tags = [t.strip() for t in w.split(",") if t.strip()]
            self.assertEqual(tags.count("gryphon"), 1, w)   # 二重に渡さない
            self.assertLess(tags.index("1girl"), tags.index("gryphon"), w)   # 頼みの並びのまま


if __name__ == "__main__":
    unittest.main()
