"""Pro モードで描いている途中にアタリ（とその前のラフ）を窓に出さない（docs/reports/user-requests.md の F7、
docs/knowledge/decisions.md の 2026-12-01 SHOW_FROM）。

線画のペンなぞりを門が採らないと、線画の絵はアタリの線を黒くそろえただけの絵になる。前はそれを「線画」の工程の絵として
筆で窓に描き込んでいた。形の門が線画の出力を採らずアタリへ戻したときも、アタリそのものを線画の工程の絵として窓に渡していた。
線画をアタリへ戻した回に、下塗りの門も入り口の絵へ戻すと、アタリそのものが「下塗り」の工程の絵として窓に渡っていた
（アタリが出る工程が線画から下塗りへ移っただけ）。そのときの知らせも、進んだ絵はアタリなのに「線画のまま」と言っていた。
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
from tests import test_base_not_shown_as_coat as tb  # noqa: E402
from tests import test_phases as tp  # noqa: E402
from tests.test_atari_first import base_checks  # noqa: E402
from tests.test_line_keep import LinePainter  # noqa: E402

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


def pencil(size):
    """鉛筆の灰色の線で描いたアタリ（紙は白）"""
    from PIL import ImageDraw
    w, h = size
    im = Image.new("RGB", size, "white")
    d, g = ImageDraw.Draw(im), (120, 120, 120)
    d.ellipse([w * .35, h * .05, w * .65, h * .25], outline=g, width=2)
    d.rectangle([w * .3, h * .25, w * .7, h * .9], outline=g, width=2)
    d.line([w * .3, h * .55, w * .7, h * .55], fill=g, width=2)
    return im


def _pencil_lines(image):
    """鉛筆の灰色の線だけの絵（アタリ）。ペンでそろえた線画と、色を塗った絵は当たらない"""
    return pt.line_like(image) and image.convert("L").getextrema()[0] >= 30


class AtariPainter(LinePainter):
    """土台は色の絵。アタリは鉛筆の灰色の線、ペンなぞりはその線を黒くし紙を白にした線、下塗りの描き重ね（BASE_OVER）は coat の絵"""

    def __init__(self, coat):
        super().__init__()
        self.coat = coat

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        self.log.append(("refine", seed, strength, prompt))
        if strength == phases.BASE_OVER:
            return self.coat(image.size)
        if prompt.endswith(phases.PEN_WORDS):
            a = np.asarray(image.convert("RGB")).copy()
            return Image.fromarray(np.where(a < 150, (a * 0.2).astype(np.uint8), 255).astype(np.uint8))
        return pencil(image.size)


def back_checks():
    """ペンでそろえた線画にだけ人数の崩れを、形を崩した下塗り（tb の印の色）にだけ手の崩れを返す検品。
    線画の形の門が線画をアタリへ戻し、形を崩した下塗りなら下塗りの形の門も入り口の絵（アタリ）へ戻す"""
    base = base_checks(lambda im: dict(tb.BAD_HAND if tb._marked(im) else tp.CLEAN_HAND))

    class C(base):
        @staticmethod
        def request(image, prompt):
            got = base.request(image, prompt)
            return dict(got, people=["2girls"]) if _inked(image) else got
    return C


def _draw_back(coat):
    """線画がアタリへ戻された回の下塗りを、coat の絵で流す"""
    said, shown = [], []
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
            mock.patch.object(pt, "parts", lambda _im: None):
        got = phases.draw(AtariPainter(coat), "1girl, red dress", 5, tb.SIZE, Path(d) / "k", say=said.append,
                          checks=back_checks(), on_preview=shown.append)
        files = {p.name: Image.open(p).convert("RGB") for p in sorted((Path(d) / "k").glob("[0-9]*.png"))}
    return got, said, shown, files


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

    def test_atari_is_not_shown_when_the_coat_goes_back(self):
        """線画をアタリへ戻した回に下塗りの形の門も入り口の絵へ戻すとき、アタリを下塗りの工程の絵として窓に渡さない"""
        got, said, shown, files = _draw_back(tb.reshaped)
        self.assertTrue([m for m in said if "「線画」で形・数の崩れが新しく出た" in m], said)   # 線画をアタリへ戻した
        self.assertTrue([m for m in said if "「下塗り」で形・数の崩れが新しく出た" in m], said)   # 下塗りも入り口の絵へ戻した
        coat = next(r for r in got["phases"] if r["phase"] == "下塗り")
        atari = files[Path(coat["image"]).name]
        self.assertTrue(_pencil_lines(atari), "下塗りの戻した先がアタリではない（この試験の前提が崩れた）")
        tags = [(im.info.get(phases.PHASE_TAG) or {}).get("phase") for im in shown]
        self.assertEqual([t for im, t in zip(shown, tags) if tb._same(im, atari)], [], "アタリが工程の絵として窓に渡った")
        self.assertEqual([t for im, t in zip(shown, tags) if _pencil_lines(im)], [], "鉛筆の線の絵（アタリ）が窓に渡った")

    def test_message_names_the_atari_when_the_coat_goes_back(self):
        """線画をアタリへ戻した回に下塗りを採らなかったとき、知らせは進んだ絵（アタリ）の名前で言う（線画と言わない）"""
        for coat in (tb.reshaped, tb.specked):
            with self.subTest(coat=coat.__name__):
                got, said, shown, files = _draw_back(coat)
                left = [f for f in got["left"] if f.startswith("下塗り: ") and "のまま進みました" in f]   # 門が採らなかった知らせ
                self.assertTrue(left, got["left"])
                self.assertTrue(all("アタリのまま" in f for f in left), left)
                self.assertFalse([f for f in left if "線画のまま" in f], left)
                self.assertFalse(got["complete"])


if __name__ == "__main__":
    unittest.main()
