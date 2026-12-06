"""ラフ画を模型が鉛筆（頼みに画材の指定があればその画材）で描くこと（B-144）。

v0.1.25〜v0.1.29 はラフ画を模型がラフの画材の言葉で描いていた（v0.1.28:atelier/ai/phases.py:660）。v0.1.30 で
白紙から描くのをやめ、土台から機械で抜いたラフ（rough_from）だけにしたので、ラフ画の工程で模型が鉛筆で描かなくなり、
頼みの画材の指定もラフ画に効かなくなった。白紙から描くと灰色の紙に破線の絵になり土台と別の構図になったので、
抜いたラフを下敷きに 1 回だけ描き重ねる形で戻す。ここでは偽の描き手で、呼ぶ順と回数と言葉と守りを確かめる。
"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests.test_phases import Painter, hand_only_checks  # noqa: E402

PROMPT = "1girl, red scarf"


class RefinePainter(Painter):
    """描き重ねのできる偽の描き手。呼んだ順に (種類, 言葉, 種, 強さ) を残す。ラフの言葉の描き重ねは線を少し濃くする"""

    wash = False   # True なら、ラフの描き重ねが紙を灰色にする（白紙から描いた v0.1.29 までの壊れ方）

    def __init__(self):
        super().__init__()
        self.trace = []

    def paint(self, prompt, seed, on_step=None, **kw):
        self.trace.append(("paint", prompt, seed, kw.get("strength"), kw.get("base") is not None))
        return super().paint(prompt, seed, on_step=on_step, **kw)

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        self.trace.append(("refine", prompt, seed, strength, image.convert("RGB").tobytes()))
        from PIL import Image, ImageChops
        if strength == phases.REFINE and "sketch" in prompt:
            if self.wash:   # 線の消えた灰色の紙（色合わせでは戻らない）
                return Image.new("RGB", image.size, (150, 150, 150))
            return ImageChops.subtract(image.convert("RGB"), image.convert("RGB").point(lambda v: 12 if v < 250 else 0))
        return image.convert("RGB").copy()


class RoughPencilTest(unittest.TestCase):
    def run_draw(self, painter, prompt):
        said, shown = [], []

        def say(text):
            said.append(text)
            painter.trace.append(("say", text))

        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", say=say,
                              checks=hand_only_checks(bad_times=0), on_preview=shown.append)
        return got, said, shown

    @staticmethod
    def rough_phase(calls):
        """ラフ画の工程の中の呼び出し（土台を描き始める知らせから「ラフ画を直接描きました」まで）"""
        start = next(k for k, c in enumerate(calls) if c[0] == "say"
                     and c[1].startswith(("ラフ画を描いています", "土台の絵を描いています")))
        end = next(k for k, c in enumerate(calls) if c[0] == "say" and c[1].startswith("ラフ画を直接描きました"))
        return [c for c in calls[start:end] if c[0] != "say"]

    def test_rough_phase_overdraws_once_with_pencil_after_the_base(self):
        painter = RefinePainter()
        got, _said, _shown = self.run_draw(painter, PROMPT)
        inside = self.rough_phase(painter.trace)
        self.assertEqual(inside[0][:2], ("paint", PROMPT))   # 土台は頼みの言葉そのまま（語を足さない・変えない）
        self.assertFalse(inside[0][4])
        pencil = f"{PROMPT}, {phases.ROUGH_WORDS}"
        overs = [c for c in inside if c[0] == "refine" and c[1] == pencil and c[3] == phases.REFINE]
        self.assertEqual(len(overs), 1, inside)   # 描き重ねは 1 回だけ（描き直しの輪にしない）
        self.assertEqual(len(inside), 2, inside)   # ラフ画で模型を呼ぶのは土台と鉛筆の 2 回だけ
        # アタリの下描きは、ラフ画の絵に描き重ねる（同じ絵に同じ描き重ねを 2 度しない）
        same = [c for c in painter.trace if c[0] == "refine" and c[1] == pencil and c[2] == overs[0][2] and c[3] == phases.REFINE]
        self.assertEqual(len({c[4] for c in same}), len(same), "同じ絵に同じ描き重ねをしている")
        row = next(r for r in got["history"] if r["phase"] == "ラフ画")
        self.assertIn(pencil, row["words"])
        self.assertTrue(row["numbers"]["rough"]["drawn"])
        self.assertTrue(row["numbers"]["rough"]["adopted"])
        self.assertEqual(row["numbers"]["brush"], "pencil")

    def test_rough_picture_goes_to_the_rough_layer_with_the_pencil(self):
        painter = RefinePainter()
        _got, _said, shown = self.run_draw(painter, PROMPT)
        first = next(im for im in shown if im.info.get(phases.PHASE_TAG, {}).get("phase") == "ラフ画")
        tag = first.info[phases.PHASE_TAG]
        self.assertEqual((tag["layer"], tag["tool"]), ("ラフ画", "pencil"))

    def test_medium_in_the_request_draws_the_rough_with_that_medium(self):
        painter = RefinePainter()
        prompt = "1girl, red scarf, watercolor"
        got, _said, shown = self.run_draw(painter, prompt)
        inside = self.rough_phase(painter.trace)
        self.assertEqual(inside[0][:2], ("paint", prompt))
        water = f"{prompt}, {phases.WATERCOLOR_WORDS}"
        self.assertEqual([c[1] for c in inside if c[0] == "refine"], [water])
        row = next(r for r in got["history"] if r["phase"] == "ラフ画")
        self.assertEqual(row["numbers"]["brush"], "watercolor")
        tag = next(im for im in shown if im.info.get(phases.PHASE_TAG, {}).get("phase") == "ラフ画").info[phases.PHASE_TAG]
        self.assertEqual((tag["layer"], tag["tool"]), ("ラフ画", "watercolor"))

    def test_grey_overdraw_is_not_taken_and_the_extracted_rough_is_kept(self):
        painter = RefinePainter()
        painter.wash = True
        bases = []
        orig = pt.rough_from

        def spy(image):
            out = orig(image)
            bases.append(out)
            return out

        with mock.patch.object(pt, "rough_from", spy):
            got, said, shown = self.run_draw(painter, PROMPT)
        row = next(r for r in got["history"] if r["phase"] == "ラフ画")
        self.assertTrue(row["numbers"]["rough"]["drawn"])
        self.assertFalse(row["numbers"]["rough"]["adopted"])
        first = next(im for im in shown if im.info.get(phases.PHASE_TAG, {}).get("phase") == "ラフ画")
        # 見せるラフ画は、鉛筆のストロークを白い紙に描いた絵（F97）。採らなかった灰色の描き重ねも、土台から抜いた線の絵も見せない。
        # 抜いたラフは内側の下描きとして残る（下の、同じ描き重ねを 2 度しない確かめが見る）
        from atelier.paint import stroke_render
        strokes = first.info[phases.PHASE_TAG].get("strokes")
        self.assertTrue(strokes, "ラフ画の印にストロークが無い")
        self.assertEqual(first.tobytes(), stroke_render.render(strokes, first.size).tobytes())
        self.assertNotEqual(first.convert("RGB").tobytes(), Image.new("RGB", first.size, (150, 150, 150)).tobytes())
        self.assertTrue(bases, "土台から抜いたラフを作っていない")
        # 後の工程に持ち回す内部の下描きは、採らなかった灰色の絵ではなく抜いたラフ（次の描き重ねの土台が抜いたラフそのもの）
        grey = Image.new("RGB", bases[0].size, (150, 150, 150)).tobytes()
        later = [c for c in painter.trace if c[0] == "refine"][1:]
        self.assertTrue(later, "ラフ画のあとの描き重ねが無い")
        self.assertFalse(any(c[4] == grey for c in later), "採らなかった灰色の絵を後の工程に持ち回している")
        self.assertEqual(later[0][4], bases[0].convert("RGB").tobytes())
        self.assertTrue(any(t.startswith("ラフ画: ") for t in said), said)
        # アタリの下描きは、採らなかった描き重ね（同じ抜いたラフ・同じ言葉・同じ種・同じ強さ）をもう一度しない
        pencil = f"{PROMPT}, {phases.ROUGH_WORDS}"
        same = [c for c in painter.trace if c[0] == "refine" and c[1] == pencil and c[2] == 5 and c[3] == phases.REFINE]
        self.assertEqual(len(same), 1, [c[:4] for c in painter.trace if c[0] != "say"])


if __name__ == "__main__":
    unittest.main()
