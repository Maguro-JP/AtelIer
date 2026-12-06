"""Pro モード（工程に分けて描く）で線画で終えるのは、線画を頼んだときだけ。
線画はスタートラインで、指定が無いのに線画で終えない（頼んだ通りに描く）。作風「アニメ」のタグ（clean lineart を含む）、
プリセット「モノクロ」の足す言葉、頼みの白黒・モノクロは線画の頼みではないので、色（灰色の陰影）の工程まで描く。
線画を頼んだときは、作風を選んでいても線の仕上げで終える。
偽の画家と、全部の検品が通る偽の検品で、本物の phases.draw と Studio の Pro モードの経路を流す"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai.engine import Studio  # noqa: E402
from atelier.panels.ai_panel import PROMPT_SUFFIX, STYLE_TAGS  # noqa: E402
from tests.test_draw import FakeWords  # noqa: E402
from tests.test_phases import Painter, hand_only_checks  # noqa: E402

LINE_FINISH = ["目的", "サムネイル", "アタリ", "線画", "線の仕上げ"]   # 線画を頼んだときの工程
NO_GAP = {"readable": True, "gap": 0.0}   # 外の輪郭の途切れは無い（線の検品で工程が増えないように）


def clean_checks():
    return hand_only_checks(bad_times=0)   # 体・構図・依頼物・手の検品が全部通る


def draw_direct(prompt, colored_share=None):
    """phases.draw を直に流し、工程の名前の並びと知らせを返す"""
    said = []
    patches = [mock.patch.object(pt, "lines", lambda _im: dict(NO_GAP))]
    if colored_share is not None:
        patches.append(mock.patch.object(pt, "colored_share", colored_share))
    with TemporaryDirectory() as d:
        for p in patches:
            p.start()
        try:
            got = phases.draw(Painter(), prompt, 5, (64, 96), Path(d) / "k", say=said.append, checks=clean_checks())
        finally:
            for p in reversed(patches):
                p.stop()
    return [r["phase"] for r in got["history"]], said


def draw_studio(text, style, colored_share=None):
    """アプリと同じく Studio の Pro モード（way="phases"）で、作風のタグを付けて描く。模型に渡した言葉、工程の名前、知らせを返す"""
    C = clean_checks()
    said = []
    patches = [mock.patch.object(pt, "lines", lambda _im: dict(NO_GAP))]
    patches += [mock.patch.object(phases.Checks, name, staticmethod(getattr(C, name)))
                for name in ("request", "body", "points", "pose", "hands")]
    if colored_share is not None:
        patches.append(mock.patch.object(pt, "colored_share", colored_share))
    with TemporaryDirectory() as d:
        for p in patches:
            p.start()
        try:
            s = Studio(FakeWords(), Painter(), Path(d))
            s.way = "phases"
            prompt, _path = s.draw(text, 7, said.append, style=style)
            names = [r["phase"] for r in s.last_phases]
        finally:
            for p in reversed(patches):
                p.stop()
    return prompt, names, said


def first_uncolored():
    """下塗りの 1 回目の色の検品だけ、主役に色が全く付いていない絵として測らせる。呼ばれた回数も返す"""
    real = pt.colored_share
    n = {"c": 0}

    def share(img, *a, **k):
        n["c"] += 1
        return 0.0 if n["c"] == 1 else real(img, *a, **k)
    return share, n


class MonochromeIsNotLineArtTest(unittest.TestCase):
    """白黒・モノクロは色の決め方で、線画の頼みではない。灰色の陰影の工程（下塗り〜仕上げ）まで描き、
    陰影の無い線画を完成として渡さない（プリセット「モノクロ」は「白黒の線と影で」描く）"""

    def test_monochrome_request_draws_grey_shading(self):
        for prompt in ("1girl, red scarf, " + PROMPT_SUFFIX["モノクロ"], "1girl, red scarf, 白黒", "1girl, red scarf, モノクロ"):
            with self.subTest(prompt=prompt):
                self.assertFalse(phases.wants_line_art(prompt))
                names, _said = draw_direct(prompt)
                self.assertNotIn("線の仕上げ", names)
                for name in ("下塗り", "影", "ハイライト"):
                    self.assertIn(name, names)
                self.assertEqual(names[-1], "仕上げ")

    def test_line_art_request_still_ends_at_line_finish(self):
        """線画を頼んだときは、色の工程を置かず線の仕上げで完成にする（こちらは変えない）"""
        for prompt in ("1girl, red scarf, 線画", "1girl, red scarf, lineart", "1girl, red scarf, line art", "1girl, 線だけ"):
            with self.subTest(prompt=prompt):
                self.assertTrue(phases.wants_line_art(prompt))
                names, _said = draw_direct(prompt)
                self.assertEqual(names, LINE_FINISH)


class StyleTagsAreNotLineArtTest(unittest.TestCase):
    """作風のタグとプリセットの足す言葉は画風で、線画の頼みではない。Pro モードで頼みの後ろに足しても、
    色の工程まで全部描く。作風の言葉は消さずに模型へ渡す"""

    def test_anime_style_and_monochrome_preset_draw_every_phase(self):
        for style in (STYLE_TAGS["アニメ"], PROMPT_SUFFIX["モノクロ"]):
            with self.subTest(style=style):
                prompt, names, _said = draw_studio("赤いマフラーの子", style)
                self.assertIn(style, prompt)
                self.assertEqual(names, phases.NAMES)

    def test_line_art_request_with_anime_style_ends_at_line_finish(self):
        """頼みに線画があれば、作風「アニメ」を選んでいても線の仕上げで終える"""
        prompt, names, _said = draw_studio("1girl, red scarf, lineart", STYLE_TAGS["アニメ"])
        self.assertIn(STYLE_TAGS["アニメ"], prompt)
        self.assertEqual(names, LINE_FINISH)

    def test_anime_style_still_checks_color(self):
        """作風「アニメ」の clean lineart は色を付ける頼み。下塗りで色が付いていない絵を崩れとして見つける。
        見つけないのは、灰色の陰影で描く白黒・モノクロの頼みだけ"""
        share, n = first_uncolored()
        _prompt, _names, said = draw_studio("赤いマフラーの子", STYLE_TAGS["アニメ"], colored_share=share)
        self.assertGreaterEqual(n["c"], 1, "下塗りの色の検品が流れていない")
        self.assertTrue([s for s in said if "色が付いていない" in s], said)

        share, n = first_uncolored()
        _prompt, _names, said = draw_studio("赤いマフラーの子", PROMPT_SUFFIX["モノクロ"], colored_share=share)
        self.assertGreaterEqual(n["c"], 1, "下塗りの色の検品が流れていない")
        self.assertEqual([s for s in said if "色が付いていない" in s], [])


if __name__ == "__main__":
    unittest.main()
