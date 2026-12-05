"""手・足・顔の囲みの直しに渡す言葉の試験。

囲みの直しも、模型に渡すのは頼みの訳（線の工程ではその工程の画材の言葉を付けた物）と、利用者の禁止ワードだけにする。
決まった直しの言葉（five fingers など）に置き換えると、頼みの物（手袋・靴・持ち物）が囲みの中で消える。
崩れの打ち消し（extra fingers など）も利用者が書いていないので足さない。
思考の模型が答えたときだけ、AI の補完の指示を利用者の言葉の後ろに足し、記録の words とは別の欄（complement）に残す。

担い手は Pro モードの工程（atelier/ai/phases.py）と、2 段で描く仕上げの手の直し（atelier/ai/two_stage.fix_hands）。
模型は読まない。2 段の直しは torch と diffusers を偽物に替えて、torch の無い機械でも流れるようにする。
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
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.ai import two_stage as twostage  # noqa: E402
from atelier.files import sent  # noqa: E402
from atelier.qc import hand_check as handcheck  # noqa: E402
from tests.test_phases import RecordingPainter, hand_only_checks  # noqa: E402

FIXED = ("five fingers", "five toes", "correct hand", "anatomically correct")   # 前に囲みの直しを置き換えていた決まった言葉


class Reply:
    """決まった答えを返す思考の模型"""

    def __init__(self, text):
        self.text = text

    def ask(self, system, text, max_tokens=64, one_line=True):
        return self.text


def draw_pro(prompt, thinker_model=None):
    """Pro モードを手の崩れだけの偽の検品で通し、(結果, 画家) を返す。
    サムネイルで形を確かめる作り（THUMB_SHAPE）は手の崩れをサムネイルで使い切るので切り、囲みの直しまで届かせる"""
    painter = RecordingPainter()
    with TemporaryDirectory() as d, mock.patch.object(phases, "THUMB_SHAPE", False), \
            mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", checks=hand_only_checks(bad_times=5),
                          thinker_model=thinker_model)
    return got, painter


def hand_mends(got):
    """手の囲みの直しの記録"""
    return [m for r in got["history"] for m in r.get("mends", []) if m.get("item") == "手" and m.get("words")]


class ProRegionMendWords(unittest.TestCase):
    """Pro モードの手・足・顔の囲みの直し。思考の模型が無いときに頼みの訳だけが渡ることは、
    tests/test_phases.py の MendFixTest と tests/test_quality.py の FixWordsForRegions が見る"""

    def test_thinker_complement_goes_after_request_and_apart(self):
        """思考の模型が答えたときは、補完の言葉を利用者の言葉の後ろに足して描く模型に渡し、記録の words には混ぜない。
        決まった直しの言葉で利用者の言葉を置き換えない"""
        prompt = "1girl, white gloves"
        model = Reply('{"area": "regions", "how": "erase_redraw", "words": "five fingers", "strength": 0.5}')
        got, painter = draw_pro(prompt, thinker_model=model)
        mends = [m for m in hand_mends(got) if (m.get("complement") or {}).get("source") == "thinker"]
        self.assertTrue(mends, hand_mends(got))
        prompts = [p for (p, _c, _s) in painter.redraw_calls]
        for m in mends:
            extra = m["complement"]["words"]
            self.assertIn("five fingers", extra)   # 補完は別の欄に残る
            for w in m["words"]:
                self.assertIn("white gloves", w)   # 頼みの物を囲みの中で消さない
                for x in FIXED:   # 記録の words には補完も決まった直しの言葉も混ぜない
                    self.assertNotIn(x, w)
                # 描く模型には、利用者の言葉を先頭に、補完をその後ろに足した言葉が渡った
                self.assertTrue([p for p in prompts if p.startswith(w + ", ") and "five fingers" in p], (w, prompts))


class FakeGenerator:
    """torch.Generator の代わり。種を受け取るだけ"""

    def __init__(self, *_a, **_k):
        pass

    def manual_seed(self, _seed):
        return self


class TwoStageFixHandsWords(unittest.TestCase):
    """2 段で描く仕上げの手の直し（two_stage.fix_hands）"""

    def test_request_and_user_negative_only(self):
        """手の直しに渡すのは頼みの訳と利用者の禁止ワードだけ。決まった直しの言葉も、崩れの打ち消しも足さない"""
        prompt, negative = "1girl, red scarf, school uniform", "hat"
        calls = []

        class FakeInpaint:
            def __init__(self, **kw):
                pass

            def __call__(self, image, mask_image, width, height, **kw):
                calls.append(kw)
                return types.SimpleNamespace(images=[Image.new("RGB", image.size, (255, 255, 255))])

        diffusers = types.ModuleType("diffusers")
        diffusers.StableDiffusionXLInpaintPipeline = FakeInpaint
        torch = types.ModuleType("torch")
        torch.Generator = FakeGenerator
        box = [30, 40, 60, 70]

        def check(image, asked=""):
            return {"readable": True, "bad": ["手 1: x"], "hands": [{"box": box, "bad": ["x"], "seen": True}],
                    "feet": [], "faces": []}
        src = Image.fromarray(np.random.RandomState(0).randint(0, 255, (128, 96, 3), dtype=np.uint8))
        sent.clear()
        with TemporaryDirectory() as t, mock.patch.dict(sys.modules, {"diffusers": diffusers, "torch": torch}), \
                mock.patch.object(handcheck, "check", side_effect=check), mock.patch.object(twostage, "STALL", 2):
            twostage.fix_hands(types.SimpleNamespace(components={}), src, prompt, negative, 1, 4, 5.0, Path(t), "v")
        self.assertTrue(calls)   # 手の直しが実際に走った
        for kw in calls:
            self.assertEqual(kw["prompt"], prompt)
            self.assertEqual(kw["negative_prompt"], negative)
        records = [e for e in sent.last() if e["where"] == "手の直し"]
        self.assertTrue(records)
        for e in records:   # 欄のツールチップに見せる記録も、模型に渡した言葉と同じ
            self.assertEqual(e["prompt"], prompt)
            self.assertEqual(e["negative"], negative)


if __name__ == "__main__":
    unittest.main()
