"""アタリの手・足の指は、アタリの絵そのもので測る。

アタリは土台の上に模型が描き重ねた別の絵なので、アタリを描いたときに指の数が変わることがある。土台（画面に出さない一発の絵）の
計測で代わりにすると、アタリで崩れた指を見逃して線画より後へ持ち越す（形・数の崩れはアタリまでに直しきる。F58・F64）。
アタリで手が読めなければ、崩れが無いとは扱わず、崩れとして直す（読めない手は崩れ。検品から崩れを逃がさない）"""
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

import numpy as np  # noqa: E402

from atelier.ai import phase_items as items  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_phases import CLEAN_HAND, HAND, Painter, hand_only_checks  # noqa: E402

PROMPT = "1girl, red scarf"
UNREAD_HAND = {"readable": False, "bad": [], "hands": [], "feet": [], "faces": []}


def _same(a, b) -> bool:
    return a.size == b.size and np.array_equal(np.asarray(a.convert("RGB")), np.asarray(b.convert("RGB")))


def run(first_other):
    """手の検品は、土台（最初に手を測った絵）には崩れの無い結果を返し、土台と違う絵を初めて測ったときだけ first_other を返す
    （そのあとは崩れ無し。試験を必ず終わらせる）。土台には崩れが無いので、土台の計測を使い回すとアタリの崩れは見つからない"""
    C = hand_only_checks(bad_times=0)
    seen = []
    told = []

    def hands(image, prompt):
        seen.append(image)
        if _same(image, seen[0]):
            return dict(CLEAN_HAND)
        if not told:
            told.append(image)
            return dict(first_other)
        return dict(CLEAN_HAND)

    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
            mock.patch.object(C, "hands", staticmethod(hands)):
        got = phases.draw(Painter(), PROMPT, 5, (64, 96), Path(d) / "k", say=lambda m: None, checks=C)
    return got, seen, told


def atari_found(got):
    """アタリ（工程 2）の確かめで見つけた崩れ"""
    return [f for s in got["plan"] if s["phase"] == 2 and s["kind"] in ("check", "recheck") for f in (s.get("found") or [])]


class AtariFingersOnAtariTest(unittest.TestCase):
    def test_broken_fingers_drawn_at_atari_are_found_at_atari(self):
        """土台の指は 5 本でも、アタリで 6 本に描かれたら、アタリの確かめで崩れとして見つける"""
        got, seen, told = run(HAND)
        self.assertTrue(seen)
        self.assertTrue(told, "土台と違う絵（アタリ）の手を一度も測っていない")
        self.assertIn("手 1: 指が 6 本", atari_found(got), [r["phase"] for r in got["history"]])

    def test_unreadable_hands_at_atari_are_a_flaw(self):
        """アタリで手が読めなければ、土台の読めた計測で埋めず、読めない絵として崩れに数える"""
        got, _seen, told = run(UNREAD_HAND)
        self.assertTrue(told, "土台と違う絵（アタリ）の手を一度も測っていない")
        self.assertIn(items.UNREADABLE, atari_found(got))


if __name__ == "__main__":
    unittest.main()
