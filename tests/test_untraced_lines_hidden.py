"""Pro モードで描いている途中にアタリ（とその前のラフ）を窓に出さない（docs/reports/user-requests.md の F7、
docs/knowledge/decisions.md の 2026-12-01 SHOW_FROM）。

線画のペンなぞりを門が採らないと、線画の絵はアタリの線を黒くそろえただけの絵になる。前はそれを「線画」の工程の絵として
筆で窓に描き込んでいた。形の門が線画の出力を採らずアタリへ戻したときも、アタリそのものを線画の工程の絵として窓に渡していた。
なぞれた回の線画は、これまでどおり筆で見せることも確かめる（線画から先は描き込む様子を見せる決まり、F22）。
門は短い辺が 200 画素未満の絵を比べないので（phase_dirt.SIDE_LEAST）、本物に近い大きさで流す。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests import test_phases as tp  # noqa: E402

SIZE = (256, 320)


class PenPainter(tp.Painter):
    """ペンでなぞる描き重ね（線画の言葉と下の絵を渡された描き）だけを trace で作る描き手"""

    def __init__(self, trace):
        super().__init__()
        self.trace = trace
        self.traced = 0

    def paint(self, prompt, seed, on_step=None, **kw):
        im = super().paint(prompt, seed, on_step=on_step, **kw)
        if prompt.endswith(", " + phases.PEN_WORDS) and kw.get("base") is not None:
            self.traced += 1
            return self.trace(np.asarray(kw["base"].convert("RGB")).copy())
        return im


def clean_trace(base):
    """鉛筆の線を、濃いペンの線にしてなぞった絵"""
    return Image.fromarray(np.where(base < 200, (base * 0.3).astype(np.uint8), 255).astype(np.uint8))


def dirty_trace(base):
    """なぞった線のまわりに、孤立した黒い斑点をまいた絵（門が採らない）"""
    rng = np.random.default_rng(1)
    hh, ww = base.shape[:2]
    for _ in range(120):
        y, x = int(rng.integers(2, hh - 4)), int(rng.integers(2, ww - 4))
        base[y:y + 2, x:x + 2] = 0
    return Image.fromarray(base)


def _inked(image):
    """ペンでそろえた線画（紙に真っ黒な線）。アタリは鉛筆の灰色の線なので当たらない"""
    return pt.line_like(image) and image.convert("L").getextrema()[0] < 30


def people_checks():
    """ペンでそろえた線画にだけ人数の崩れを返す検品（線画で形が新しく崩れた役）"""
    base = tp.checks(False)[0]

    class C(base):
        @staticmethod
        def request(image, prompt):
            got = base.request(image, prompt)
            return dict(got, people=["2girls"]) if _inked(image) else got
    return C


def _draw(painter, checks):
    said, shown = [], []
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(painter, "red hair, 1girl", 1, SIZE, Path(d) / "k", say=said.append, checks=checks, on_preview=shown.append)
    lines = [im for im in shown if (im.info.get(phases.PHASE_TAG) or {}).get("phase") == "線画"]
    return got, said, lines


class UntracedLinesHiddenTest(unittest.TestCase):
    def test_rejected_trace_is_not_shown_as_lines(self):
        """ペンなぞりを門が採らない回は、アタリから作った線画の絵を窓に渡さない"""
        painter = PenPainter(dirty_trace)
        got, said, lines = _draw(painter, tp.checks(False)[0])
        self.assertGreater(painter.traced, 0)
        self.assertTrue([m for m in said if m.startswith("線画: 前の絵より汚れが増える")], said)   # 門がなぞりを採らなかった
        self.assertEqual(len(lines), 0, "なぞれなかった線画（アタリを黒くそろえた絵）が窓に渡った")

    def test_traced_lines_are_still_shown(self):
        """なぞれた回の線画は、筆で描き込む絵として窓に渡す"""
        painter = PenPainter(clean_trace)
        got, said, lines = _draw(painter, tp.checks(False)[0])
        self.assertGreater(painter.traced, 0)
        self.assertEqual([m for m in said if m.startswith("線画: 前の絵より汚れが増える")], [])
        self.assertGreaterEqual(len(lines), 1, "なぞれた線画が窓に渡らない")

    def test_lines_sent_back_to_atari_are_not_shown(self):
        """形の門が線画の出力を採らずアタリへ戻したとき、アタリを線画の工程の絵として窓に渡さない"""
        painter = PenPainter(clean_trace)
        got, said, lines = _draw(painter, people_checks())
        self.assertTrue([m for m in said if "「線画」で形・数の崩れが新しく出た" in m], said)   # 形の門が採らなかった
        self.assertFalse([im for im in lines if not _inked(im)], "アタリが線画の工程の絵として窓に渡った")


if __name__ == "__main__":
    unittest.main()
