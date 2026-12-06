"""読み違いを確かめていない動きの言葉は、頼んだ物の検品（タグの模型）から外さない。

タグの模型の読み違いを確かめたのは waving だけ（precise-real run 46222795049。手を上げる動きは体の点で測る）。
指さす・拍手する・蹴るなどを確かめずに「読めない動き」として外すと、その動きが描かれていない絵でも直されずに完成になる
（一番の問題は頼んだ通りに描かないこと。検品から崩れを逃がさない）"""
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

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_phases import Painter, hand_only_checks  # noqa: E402

UNCONFIRMED = ("clapping", "pointing", "stretching", "spinning", "kicking", "punching", "throwing")


class MendCountingPainter(Painter):
    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.mended = getattr(self, "mended", 0) + 1
        return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)


class UnconfirmedMotionStaysCheckedTest(unittest.TestCase):
    def test_undrawn_unconfirmed_motions_are_flaws_at_atari(self):
        """タグの模型が「描かれていない」と読んだ動き（読み違いを確かめていない物）は、アタリで崩れとして見つけて直しに回す。
        「この検品は読めていません」で通さない。偽の検品は、直しが 1 回入るまで描かれていないと返す（試験を必ず終わらせる）"""
        painter = MendCountingPainter()
        C = hand_only_checks(bad_times=0)

        def request(image, prompt):
            miss = [] if getattr(painter, "mended", 0) else list(UNCONFIRMED)
            return {"readable": True, "missing": miss, "extra": [], "people": [], "body": []}

        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(C, "request", staticmethod(request)):
            got = phases.draw(painter, "1girl, " + ", ".join(UNCONFIRMED), 5, (64, 96), Path(d) / "k", checks=C, say=said.append)
        found = [f for s in got["plan"] if s["phase"] == 2 and s["kind"] in ("check", "recheck") for f in (s.get("found") or [])]
        for word in UNCONFIRMED:
            with self.subTest(word=word):
                self.assertIn(f"描かれていない: {word}", found)
                self.assertFalse(any(f"動きの言葉: {word}" in m for m in said), [m for m in said if "動きの言葉" in m])
        self.assertTrue(getattr(painter, "mended", 0), "描かれていない動きを直しに回していない")


if __name__ == "__main__":
    unittest.main()
