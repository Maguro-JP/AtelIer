"""構図ラフ工程の成果は、鉛筆のストロークで描いた絵であること。

構図ラフは「何を何処に描くか」を描く工程。土台の生成絵は内側の基準で、そこから何が描かれているかを
読み取り、構図としてストロークで描いた絵が工程の成果になる。検品が測るのもその描いた絵で、
アタリはその絵に描き重ねる。土台から機械で抜いた絵（phase_tools.rough_from）は、構図の読み取りの
参考として内側で使うことはあっても、工程の成果として下流へ渡したり、検品に測らせたりしない。
模型が生成するのは最初の土台の 1 回だけ。ここでは偽の描き手で、成果の絵・検品が測る絵・
アタリへ渡る絵・構図ラフの中で模型を呼ぶ回数を確かめる。
"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.paint import stroke_render  # noqa: E402
from tests.test_phases import hand_only_checks  # noqa: E402
from tests.test_rough_pencil import RefinePainter  # noqa: E402

PROMPT = "1girl, red scarf"


class RoughDrawnProductTest(unittest.TestCase):
    def run_draw(self):
        painter = RefinePainter()
        said, shown, bases, measured = [], [], [], []
        products = {}
        base_checks = hand_only_checks(bad_times=0)

        class Checks(base_checks):
            @staticmethod
            def request(image, prompt):
                measured.append(image.convert("RGB").tobytes())
                return base_checks.request(image, prompt)

        def say(text):
            said.append(text)
            painter.trace.append(("say", text))

        def confirm(i, name, image, row):
            if name == "構図ラフ" and image is not None:
                products["rough"] = image.convert("RGB").tobytes()
            return phases.GO

        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, PROMPT, 5, (64, 96), Path(d) / "k", say=say, checks=Checks,
                              on_preview=shown.append, on_base=lambda im: bases.append(im.copy()),
                              confirm=confirm)
        return painter, got, said, shown, bases, measured, products

    @staticmethod
    def drawn_rough(shown):
        """窓へ渡った構図ラフ（鉛筆のストロークで描いた絵）の画素とストローク"""
        first = next(im for im in shown if im.info.get(phases.PHASE_TAG, {}).get("phase") == "構図ラフ")
        strokes = first.info[phases.PHASE_TAG].get("strokes")
        return first.convert("RGB").tobytes(), strokes

    def test_product_and_checks_use_the_drawn_picture(self):
        _painter, _got, _said, shown, bases, measured, products = self.run_draw()
        drawn, strokes = self.drawn_rough(shown)
        self.assertTrue(strokes, "構図ラフの印にストロークが無い")
        self.assertEqual(drawn, stroke_render.render(strokes, (64, 96)).tobytes())   # 見せる絵はストロークを描いた絵そのもの
        # 工程の成果（工程の終わりに渡る絵）は、抜いた絵でも描き重ねた絵でもなく、ストロークで描いた絵
        self.assertEqual(products.get("rough"), drawn, "構図ラフ工程の成果がストロークで描いた絵でない")
        # 検品が測るのも描いた絵。土台から抜いた絵は検品に渡らない
        self.assertIn(drawn, measured, "検品が構図ラフの描いた絵を測っていない")
        self.assertTrue(bases, "土台が渡ってこない")
        extracted = pt.rough_from(bases[0]).convert("RGB").tobytes()
        self.assertNotEqual(drawn, extracted)
        self.assertNotIn(extracted, measured, "検品が土台から抜いた絵を測っている")

    def test_atari_draws_over_the_drawn_rough(self):
        painter, _got, _said, shown, _bases, _measured, _products = self.run_draw()
        drawn, _strokes = self.drawn_rough(shown)
        end = next(k for k, c in enumerate(painter.trace)
                   if c[0] == "say" and c[1].startswith("構図ラフを直接描きました"))
        pencil = f"{PROMPT}, {phases.ROUGH_WORDS}"
        overs = [c for c in painter.trace[end:] if c[0] == "refine" and c[1] == pencil]
        self.assertTrue(overs, "アタリが構図ラフに描き重ねていない")
        # アタリへ渡るのは鉛筆画の形の線（輪郭）だけ。当たり・細部・調子の斜線はラフ画のレイヤーにだけ置く（0.1.281 の設計）
        _drawn, strokes = self.drawn_rough(shown)
        only = [s for s in strokes if s.get("what") in ("当たり", "細部", "調子")]
        base = overs[0][4]
        if not only:
            self.assertEqual(base, drawn, "アタリの下描きの土台が、構図ラフで描いた絵でない")
        else:
            self.assertNotEqual(base, drawn, "調子の斜線までアタリの土台に渡っている")
            self.assertGreaterEqual(sum(base), sum(drawn), "アタリの土台に構図ラフに無い線が足されている")

    def test_model_is_called_once_in_the_rough_phase(self):
        painter, _got, _said, _shown, _bases, _measured, _products = self.run_draw()
        start = next(k for k, c in enumerate(painter.trace) if c[0] == "paint")
        end = next(k for k, c in enumerate(painter.trace)
                   if c[0] == "say" and c[1].startswith("構図ラフを直接描きました"))
        inside = [c for c in painter.trace[start:end] if c[0] in ("paint", "refine")]
        self.assertEqual([(c[0], c[1]) for c in inside], [("paint", PROMPT)],
                         "構図ラフの中で模型を呼ぶのは土台の 1 回だけ（生成は最初の 1 回だけ）")


if __name__ == "__main__":
    unittest.main()
