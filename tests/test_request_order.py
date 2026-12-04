"""頼みのタグを、書かれた順のまま絵の模型へ渡すことを確かめる。

学んだ記録（atelier/words/learning.py の adjust）で描かれにくいとされたタグも、検品で描かれていないとされたタグ
（atelier/ai/engine.py の emphasize）も、言葉の頭へ動かさない。模型は前の言葉ほど強く効かせるので、並びを
動かすと頼みの効き方が変わり、頼みを勝手に変えることになる（CLAUDE.md の「頼んでいない言葉を勝手に足さない・
変えない・消さない」、依頼の一覧の R1。並べ替えは流用元の 0.5.24 と 0.5.29 で外した物）。
見るのは模型が受け取った言葉で、経路は AI モードで描く・2 段の描き直し・Pro モードの服と持ち物の直しの 3 つ。
Pro モードの土台の言葉（_draw_phases）は tests/test_phases.py の AskedOrderKeptTest が見る"""
import json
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
sys.path.insert(0, str(ROOT))

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from atelier.ai.engine import Studio  # noqa: E402
from tests.test_atari_first import BasePainter, atari_only_missing  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402


def tags(prompt):
    return [t.strip() for t in prompt.split(",") if t.strip()]


def asked_order(prompt, asked):
    """prompt の中の頼みのタグを、出てきた順に並べる（足した画材の言葉は除く）"""
    want = set(tags(asked))
    return [t for t in tags(prompt) if t in want]


class AIModeOrderTest(unittest.TestCase):
    """AI モード（1 つの模型で描く）は、学んだ記録があっても頼みの並びを変えずに描く"""

    ASKED = "1girl, red dress, smiling, holding umbrella, park"

    def test_learning_does_not_reorder_request(self):
        from atelier.words import learning as wordlearn
        painter = FakePainter()
        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"ATELIER_HOME": d}), \
                mock.patch("atelier.words.learning.random", mock.Mock(random=lambda: 0.99)):   # 学びを使わない回（EXPLORE）に当てない
            for i in range(12):   # 傘を持つ所が描かれなかった記録を溜め、学びが描かれにくいタグと数える状態にする
                wordlearn.record(f"/x/{i}.png", self.ASKED, "fake", 1, ["holding umbrella"], False)
            self.assertGreaterEqual(wordlearn.weight("holding umbrella"), wordlearn.MIN_WEIGHT)
            s = Studio(FakeWords(), painter, Path(d))
            s.way = "one"
            for _ in range(3):
                s.draw(self.ASKED, 7, lambda m: None)
        drawn = [c[0] for c in painter.calls if c[0] != "redraw"]
        self.assertEqual(drawn, [self.ASKED] * 3)   # 3 回とも、頼みを書かれた順のまま渡す


class TwoStageRedrawOrderTest(unittest.TestCase):
    """2 段で描く流れで、検品が「描かれていない」と返したあとの描き直しも、頼みの並びのまま仕上げの模型へ渡す"""

    ASKED = "1girl, smile, red dress"

    def test_missing_tag_is_not_moved_forward(self):
        from PIL import Image
        from atelier.ai import two_stage as twostage
        calls = []

        def run(sentence, tags_, seed, comp, render, size, keep, variant, say=None, stopped=None, negative=""):
            calls.append(tags_)
            keep.mkdir(parents=True, exist_ok=True)
            p = keep / f"3-{variant['name']}-s{seed}.png"
            Image.new("RGB", (32, 32)).save(p)
            passed = len(calls) == 2
            (keep / f"result-{variant['name']}.json").write_text(json.dumps(
                {"passed": passed, "checked": True, "bad": [], "missing": [] if passed else ["red dress"]}), encoding="utf-8")
            return p
        two = (types.SimpleNamespace(name="c", repo="c/c"), types.SimpleNamespace(name="r", repo="r/r"))
        with TemporaryDirectory() as t:
            studio = Studio(painter=FakePainter(), out=Path(t))
            with mock.patch.object(twostage, "run_stages", side_effect=run), mock.patch.object(studio, "_inspect"):
                studio._draw_two(self.ASKED, 10, two, "", None, lambda m: None, None)
        self.assertEqual(len(calls), 2)   # 1 回目に描かれていない物があり、描き直した
        self.assertEqual(calls, [self.ASKED, self.ASKED])   # 描き直しでも red dress を頭へ動かさない


class ProWearMendOrderTest(unittest.TestCase):
    """Pro モードのアタリで頼んだ物が描かれていないとき、服・髪・持ち物の所の直し（囲みの中だけの描き直し）に渡す言葉も、
    頼みの並びのまま。描き直しの言葉は、頼みの訳にラフの画材の言葉を足した物だけ"""

    ASKED = "1girl, smile, red scarf"

    def test_wear_mend_keeps_asked_order(self):
        class Recorder(BasePainter):
            """枠の中だけを直す描き手（refine を持たないので、頼んだ物は服・髪・持ち物の囲みで直す）。受け取った言葉を残す"""

            def __init__(self):
                super().__init__()
                self.redrawn = []

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.redrawn.append(prompt)
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        painter = Recorder()
        self.assertFalse(hasattr(painter, "refine"))
        C, seen = atari_only_missing(painter, 2)
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            phases.draw(painter, self.ASKED, 5, (64, 96), Path(d) / "k", say=said.append, checks=C)
        self.assertGreaterEqual(seen["n"], 2, said)   # アタリで頼んだ物が描かれていないと検品が返した
        mends = [w for w in painter.redrawn if "red scarf" in w]
        self.assertTrue(mends, said)   # その直しで、頼みの言葉を描き直しに渡した
        for w in mends + [p for p, _s in painter.calls if isinstance(p, str)]:
            self.assertEqual(asked_order(w, self.ASKED), tags(self.ASKED), w)   # red scarf を smile の前へ動かさない


if __name__ == "__main__":
    unittest.main()
