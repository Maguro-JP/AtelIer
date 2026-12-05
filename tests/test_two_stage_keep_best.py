"""2 段で描く回（構図と仕上げを分ける）の描き直しで段が落ちても、先に描けた崩れの一番少ない絵を渡すこと。

engine._draw_two は検品を通るまで種を変えて段を回し、通らなかったときは崩れの一番少ない回の絵を渡す作り。
前は 2 回目以降の段が落ちる（子の処理のメモリ不足などで「仕上げの段で止まりました」）と、その例外を受けずに抜けていた。
1 回目の絵は .stages に残るだけで捨てられ、draw_anyway が小さい大きさ・別の模型・別の種で 2 段を最初から描き直すか、
全部落ちれば「試した順に…」で描けなかったことになっていた。描けた絵を捨てない（「描けませんでした」で終えない）決まりに戻す。
段の処理（run_stages）と検品の部品だけを偽物にし、_draw_two と draw_anyway は本物を通す"""
import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402

FLAW = "左手の指が 6 本"


class TwoStageKeepBestTest(unittest.TestCase):
    def setup(self, fail_from):
        """fail_from 回目（0 から数える）以降の段が落ちる 2 段の描き方を用意する。1 回目より前の回は、
        絵と通らない検品の結果（崩れ 1 件）を残す"""
        from atelier.ai import engine
        from atelier.ai import two_stage as ts
        from atelier.qc import hand_check
        engine.STOP.clear()
        p = self.enterContext
        p(mock.patch.object(hand_check, "check", lambda image, asked="", **k: {"readable": True, "bad": [], "hands": []}))
        self.calls = []

        def run_stages(sentence, tags, seed, comp, render, size, keep, variant, say=print, stopped=lambda: False, negative=""):
            self.calls.append((seed, tuple(size)))
            if len(self.calls) - 1 >= fail_from:
                raise RuntimeError("仕上げの段で止まりました: CUDA out of memory")
            keep.mkdir(parents=True, exist_ok=True)
            out = keep / f"3-{variant['name']}-s{seed}.png"
            Image.new("RGB", (64, 64), "red").save(out)
            (keep / f"result-{variant['name']}.json").write_text(json.dumps(
                {"passed": False, "checked": True, "bad": [FLAW], "missing": []}), encoding="utf-8")
            return out
        p(mock.patch.object(ts, "run_stages", run_stages))
        comp = SimpleNamespace(name="comp", repo="comp/repo")
        render = SimpleNamespace(name="render", repo="render/repo")
        p(mock.patch.object(Studio, "_two_stage_models", lambda self, *a, **k: (comp, render)))
        self.dir = Path(self.enterContext(TemporaryDirectory()))
        st = Studio(FakeWords(), FakePainter(), self.dir)
        st.way = "two"
        return st

    def test_later_round_failure_gives_the_best_drawn_image(self):
        st = self.setup(fail_from=1)
        said = []
        # 窓の「描く」（app/window/jobs.py の _draw_one）と同じ入口から描く
        _prompt, path = st.draw_anyway("赤いマフラーの女の子", 10, on_status=said.append, size=(64, 64))
        # 1 回目に描けた絵を保存して渡す（.stages の中の途中の絵ではなく、保存した絵）
        self.assertNotIn(".stages", Path(path).parts)
        from atelier.ai.finishers import KEY
        image = Image.open(path)
        meta = json.loads(image.text[KEY])
        self.assertEqual(image.convert("RGB").getpixel((0, 0)), (255, 0, 0))
        self.assertEqual(meta["way"], "two")
        self.assertEqual(meta["seed"], 10)
        # 検品を通っていない絵なので、通ったことにはしない。残った崩れを知らせ、窓にも渡す
        self.assertFalse(meta["passed"])
        self.assertEqual([r["seed"] for r in meta["redraws"]], [10])
        self.assertFalse(st.last_passed)
        self.assertIn(FLAW, st.last_left)
        self.assertTrue(any("落ちました" in s for s in said), said)
        self.assertTrue(any("残った崩れ" in s and FLAW in s for s in said), said)
        # 描けた絵を捨てて、小さい大きさ・別の種で 2 段を最初から描き直さない
        self.assertEqual(self.calls, [(10, (64, 64)), (1010, (64, 64))])

    def test_first_round_failure_is_still_raised(self):
        # 描けた絵が 1 枚も無いときは、今までどおり例外を上げて draw_anyway の段を下げた描き直しに任せる
        st = self.setup(fail_from=0)
        with self.assertRaises(RuntimeError):
            st._draw_two("赤いマフラーの女の子", 10, st._two_stage_models(), "", (64, 64), lambda m: None, None)


if __name__ == "__main__":
    unittest.main()
