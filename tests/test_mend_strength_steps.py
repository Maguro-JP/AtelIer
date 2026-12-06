"""囲みの直しの強さは、工程の段（phases の MEND など）のとおり 0.45 から少しずつ上げることを確かめる。

利用者の決めた直し方は「元の絵を土台に、囲んだ所の中だけを少しずつ直す。強さ 0.45 で直し、足りなければ
同じ所をもう一度直す」。思考の模型の役目は間違いの直しの言葉（AI の補完の指示）を考えることだけなので、
思考の模型が答えた強さ（0.2〜0.85）で段を置き換えると、1 回目から 0.85 で人物の半分を描き直し、
段が進んでも少しずつ上がらなくなる。思考の模型の強さは記録（complement）にだけ残す"""
import json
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

from tests import test_phases as tp  # noqa: E402

THINKER_STRENGTH = 0.85   # 思考の模型が答えられる強さの幅の上の端（thinker.STRENGTH）。段の MEND には無い値


class Thinker:
    """いつも強さ 0.85 を答える思考の模型。言葉は頼みにある語だけにして、照らし合わせで捨てられないようにする"""
    def ask(self, system, text, max_tokens=64, one_line=True):
        return json.dumps({"area": "person", "how": "erase_redraw", "words": "red scarf", "strength": THINKER_STRENGTH})


class Rec(tp.Painter):
    def __init__(self):
        super().__init__()
        self.redraws = []

    def redraw(self, words, seed, image, mask, strength=0.45, clean=False, **kw):
        self.redraws.append(strength)
        return super().redraw(words, seed, image, mask, strength=strength, clean=clean, **kw)


def draw_with(model):
    """影が薄いと出続ける偽の検品で描き、影の工程の囲みの直し（影の側）を走らせる"""
    painter = Rec()
    with TemporaryDirectory() as d, \
            mock.patch.object(tp.pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
            mock.patch.object(tp.pt, "shadows", lambda *_a, **_k: {"readable": True, "shade_minus_lit": 5}):
        got = tp.phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                             checks=tp.hand_only_checks(bad_times=0), thinker_model=model)
    mends = [m for r in got["history"] for m in r.get("mends", [])
             if isinstance(m.get("mend"), int) and not m.get("full")]
    return painter, mends


class MendStrengthStepsTest(unittest.TestCase):
    def test_thinker_strength_does_not_replace_steps(self):
        """思考の模型が強さ 0.85 を答えても、囲みの直しは段の強さ（MEND の k 段目）で描き、0.85 では描かない"""
        painter, mends = draw_with(Thinker())
        shadow = [m for m in mends if m.get("phase") == "影"]
        self.assertTrue(shadow, mends)   # 影の側の囲みの直しが走った（この試験の前提）
        thought = [m for m in shadow if (m.get("complement") or {}).get("source") == "thinker"]
        self.assertTrue(thought, shadow)   # 思考の模型が答えた直しがある（この試験の前提）
        for m in shadow:
            want = tp.phases.MEND[min(m["mend"] - 1, len(tp.phases.MEND) - 1)]
            self.assertEqual(m["strength"], want, m)
        self.assertNotIn(THINKER_STRENGTH, painter.redraws)
        self.assertTrue(all(s <= max(tp.phases.MEND) for s in painter.redraws), painter.redraws)

    def test_thinker_strength_kept_only_in_record(self):
        """思考の模型の強さは、直しの記録の complement にだけ残る"""
        _painter, mends = draw_with(Thinker())
        thought = [m for m in mends if (m.get("complement") or {}).get("source") == "thinker"]
        self.assertTrue(thought, mends)
        for m in thought:
            self.assertEqual(m["complement"]["strength"], THINKER_STRENGTH)
            self.assertNotEqual(m["strength"], THINKER_STRENGTH)


if __name__ == "__main__":
    unittest.main()
