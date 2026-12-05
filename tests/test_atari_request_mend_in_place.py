"""アタリで描かれていない頼んだ物・架空の物の直しを、絵全体（アタリ全体）の描き直しにしない。

利用者の決まり: AI の直しは修正・微調整にし、囲んだ所の中だけを少しずつ直す。囲みの外は 1 画素も変えず、絵全体を
描き直さない（CLAUDE.md の「ユーザーの決めたこと」、docs/knowledge/decisions.md の 2026-10-24・11-23・11-28）。
頼んだ物は、アタリで土台（色の絵）の置き場の囲みの中だけを描く（思考の模型が置き場を答えないときは服・髪・持ち物の所）。
色の絵の囲みは先に消さない（囲みを丸ごと消して描くと、肌色の四角や白い塊のまま返った。消してから描くのは線の絵の上の間違った線だけ）。
前はアタリの頼んだ物・架空の物の直しが、模型の絵から絵（refine）でアタリ全体を描き直し、赤いマフラー 1 つのために
姿勢・顔・手・構図ごと描き替えていた。

もう 1 つの決まり: 頼みを正確に模型へ渡し、勝手に変えない（並べ替えもしない）。前は描かれていない物を言葉の頭へ
並べ替え、同じ語を二重に渡していた（"red scarf, 1girl, red scarf, ..."）。囲みの直しへ移っても、この形を持ち込まない。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests.test_phases import CLEAN_HAND, RecordingPainter, missing_item_checks  # noqa: E402


def fictional_checks():
    """頼んだ架空の物（検出器が探して見つからなかった物）だけをいつも欠かす検品"""
    class C:
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": [], "fictional": ["dragon"], "extra": [], "people": [], "body": []}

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


class MaskRecordingPainter(RecordingPainter):
    """囲みの描き直し（redraw）に渡った囲みも、言葉と組にして残す画家。親の画家（tests/test_phases.py の Painter）の
    masks は言葉と組になっていないので、頼んだ物を描いた囲みだけを選べるよう、別の名前で残す"""

    def __init__(self):
        super().__init__()
        self.worded_masks = []   # (prompt, mask)

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.worded_masks.append((prompt, mask.convert("L").copy()))
        return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)


class AtariRequestMendInPlaceTest(unittest.TestCase):
    def run_draw(self, prompt, checks):
        painter = MaskRecordingPainter()   # 絵から絵（refine）も描ける模型。前はこの模型でアタリ全体を描き直していた
        with TemporaryDirectory() as d, mock.patch.object(phases, "THUMB_SHAPE", False), \
                mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", checks=checks)
        return painter, got

    @staticmethod
    def atari_mends(got, item):
        return [m for r in got["history"] if r["phase"] == "アタリ" for m in r.get("mends", []) if m.get("item") == item]

    def assert_in_place(self, painter, mends, word):
        self.assertTrue(mends)
        # 絵全体の描き直し（full）が 1 回も無く、どの直しも囲みの外の差が 0
        self.assertFalse(any(m.get("full") for m in mends), mends)
        # 土台に入れた直しは囲みの外の差が 0。入れなかった手（空振り・使えない手）は何も変えていないので外の差を持たない
        self.assertTrue(any(m.get("changed") for m in mends), mends)
        self.assertTrue(all((m.get("outside") == 0) if m.get("changed") else (m.get("outside") is None and m.get("image") is None)
                            for m in mends), [(m.get("changed"), m.get("outside")) for m in mends])
        # 頼んだ物を描く直しは、土台の囲みの描き直し（redraw）。色の絵の囲みは先に消さない（消すと肌色の四角や白い塊のまま返った）
        redraws = [(p, c) for (p, c, _s) in painter.redraw_calls if word in p]
        self.assertTrue(redraws, painter.redraw_calls)
        self.assertFalse(any(c for (_p, c) in redraws), redraws)
        self.assertFalse([s_ for (_p, s_) in painter.refine_calls if s_ in phases.MEND], painter.refine_calls)   # 絵全体を描き重ねない
        # 頼んだ物を描いた囲みは、絵の半分を超えない（絵全体を囲んで描き直すのと同じにしない）
        masks = [m for (p, m) in painter.worded_masks if word in p]
        self.assertEqual(len(masks), len(redraws))
        for m in masks:
            self.assertGreater(_share(m), 0.0)
            self.assertLessEqual(_share(m), phases.GROW_MOST)

    def assert_words_kept(self, mends, word):
        for m in mends:
            for words in m.get("words", []):
                tags = [t.strip() for t in words.split(",") if t.strip()]
                self.assertEqual(tags.count(word), 1, words)            # 同じ語を二重に渡さない
                self.assertLess(tags.index("1girl"), tags.index(word), words)   # 頼みの並びのまま（頭へ並べ替えない）

    def test_missing_item_is_mended_inside_the_box(self):
        painter, got = self.run_draw("1girl, red scarf", missing_item_checks())
        mends = self.atari_mends(got, "描かれていない物")
        self.assert_in_place(painter, mends, "red scarf")
        self.assert_words_kept(mends, "red scarf")

    def test_fictional_item_is_mended_inside_the_box(self):
        painter, got = self.run_draw("1girl, dragon", fictional_checks())
        mends = self.atari_mends(got, "架空の物")
        self.assert_in_place(painter, mends, "dragon")
        self.assert_words_kept(mends, "dragon")


def _share(mask):
    import numpy as np
    return float((np.asarray(mask.convert("L")) > 0).mean())


if __name__ == "__main__":
    unittest.main()
