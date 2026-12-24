"""Pro を途中で止めて続けたとき、済んだ描き直しを模型にもう一度描かせないこと。

アタリの中の手の直しは、1 か所を 4 つの強さで描き直す。続きは工程を入り口からやり直すので、前は 4 段目で止まると
済んだ 3 段も描き直した（本物の模型を CPU で描くと 1 段 41〜56 分）。模型への頼みの並びが、止めずに描いた回と同じかで確かめる"""
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from atelier.ai import phases  # noqa: E402
from atelier.bench.hires_bench import PROMPT, CleanChecks, FakePainter  # noqa: E402
from atelier.files import pause_keep  # noqa: E402


class BadHand(CleanChecks):
    """何度描き直しても、手 1 つの崩れが残る検品"""

    @staticmethod
    def hands(image, prompt):
        w, h = image.size
        flaw = "palm 0.81（0.85〜1.35）"
        box = [int(w * .25), int(h * .46), int(w * .35), int(h * .54)]
        return {"readable": True, "bad": [f"手 1: {flaw}"], "hands": [{"box": box, "bad": [flaw], "seen": True}], "feet": [], "faces": []}


class Painter(FakePainter):
    """模型が描いた頼みを控える。crash_at 本目の描き直しは落ち、pause_at 本を描いたら「途中を残して止める」を立てる"""
    crash_at = pause_at = None
    stop = False

    def __init__(self):
        self.drawn = []

    @property
    def stop_and_keep(self):
        return self.pause_at is not None and len(self.drawn) >= self.pause_at

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        if self.crash_at == len(self.drawn) + 1:
            raise TimeoutError("進みが止まりました")
        self.drawn.append((seed, kw.get("strength"), mask.getbbox(), hashlib.md5(image.tobytes()).hexdigest()))
        return super().redraw(prompt, seed, image, mask, on_step, **kw)


class PauseKeepsRedraws(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(setattr, pause_keep, "ROOT", pause_keep.ROOT)
        pause_keep.ROOT = Path(self.dir.name) / "paused"

    def draw(self, painter, key, resume=False):
        """アタリが済み、描き込みラフに入ったら利用者の「止める」で終える"""
        from atelier.ai.engine import Stopped

        def say(text):
            if text.startswith("工程") and "描き込みラフ／描く" in text:
                painter.stop = True
        try:
            phases.draw(painter, PROMPT, 7, (416, 608), Path(self.dir.name) / key, say=say, checks=BadHand, pause_key=key, pause_job={},
                        resume=resume, prefer_quality=True, original_request=PROMPT, thinker_model=None)
        except Stopped:
            pass

    def test_same_redraws_as_without_a_pause(self):
        whole = Painter()
        self.draw(whole, "whole")
        self.assertEqual([strength for _s, strength, _b, _i in whole.drawn][:4], list(phases.FIXES))

        parts = Painter()
        parts.crash_at = 3   # 3 段目で進みが止まって一時停止
        with self.assertRaises(pause_keep.Paused):
            self.draw(parts, "parts")
        parts.crash_at, parts.pause_at = None, 4   # 続きは 4 段目を描いた所で、途中を残して止める
        with self.assertRaises(pause_keep.Paused):
            self.draw(parts, "parts", resume=True)
        parts.pause_at = None
        self.draw(parts, "parts", resume=True)
        self.assertEqual(parts.drawn, whole.drawn)


if __name__ == "__main__":
    unittest.main()
