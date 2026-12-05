"""Pro モードの土台（頼みの言葉そのままの一発の絵）は内側の基準だけに使い、画面にも工程の絵にも出さない
（docs/knowledge/decisions.md の 2026-11-26 の決まり。0.1.107 で土台を画面に出した変更を戻して確かめ直した）。

下塗りの出力を門（汚れ）・形の門（shape_guard）・線の門（line_guard）が採らないとき、前は土台の絵そのものを
下塗りの工程の絵にして、筆で画面に出し、工程の絵として保存していた。土台は比べる相手にだけ使うことを確かめる。
汚れた下塗りと形を崩した下塗りは、ほかの工程の門と同じく採らずに入り口の絵（線画）のまま進め、色を塗れなかったことを
最後に知らせる。線が減った下塗りは土台に描き重ねた色の絵のまま進める（線は色で消えてよく、線を強調する画風では
出口の確かめが清書の線を戻す）。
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
from tests.test_atari_first import base_checks  # noqa: E402
from tests.test_line_keep import LinePainter, painted  # noqa: E402
from tests.test_phases import CLEAN_HAND  # noqa: E402

SIZE = (256, 384)
BAD_HAND = {"readable": True, "bad": ["手 1: 指が 6 本"], "hands": [], "feet": [], "faces": []}
MARK = (61, 70, 160)   # 形を崩した下塗りの印（下の服の色を 1 だけ替える。汚れの物差しには掛からない）。手の検品はこの色の絵にだけ崩れを返す


def specked(size):
    """土台に描き重ねた下塗りが、斑点をまいて汚した絵"""
    a = np.asarray(painted(size)).copy()
    rng = np.random.default_rng(7)
    for _ in range(1500):
        x, y = int(rng.integers(2, size[0] - 3)), int(rng.integers(2, size[1] - 3))
        a[y:y + 2, x:x + 2] = (0, 0, 0)
    return Image.fromarray(a)


def wiped(size):
    """土台に描き重ねた下塗りが、線を周りの色で塗りつぶした絵"""
    im = painted(size)
    a = np.asarray(im).copy()
    a[np.asarray(pt.luminance(im)) < 80] = (200, 60, 60)
    return Image.fromarray(a)


def reshaped(size):
    """土台に描き重ねた下塗りが、形（手）を崩した絵。汚れは増やさない（下の服の色を見分けの印に替えるだけ）"""
    im = painted(size)
    a = np.asarray(im).copy()
    a[(a[..., 0] == 60) & (a[..., 1] == 70) & (a[..., 2] == 160)] = MARK
    return Image.fromarray(a)


def _marked(image):
    w, h = image.size
    return image.convert("RGB").getpixel((w // 2, int(h * .75))) == MARK


class CoatPainter(LinePainter):
    """土台は色の絵、ラフ・線は線の絵。下塗りの描き重ね（土台に重ねる強さ BASE_OVER）だけ coat の絵を返す"""

    def __init__(self, coat):
        super().__init__()
        self.coat = coat

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        if strength == phases.BASE_OVER:
            self.log.append(("refine", seed, strength, prompt))
            return self.coat(image.size)
        return super().refine(prompt, seed, image, strength, on_step, on_preview)


def _same(a, b):
    return a.size == b.size and not np.any(np.asarray(a.convert("RGB"), np.int16) - np.asarray(b.convert("RGB"), np.int16))


class BaseNotShownAsCoatTest(unittest.TestCase):
    def _run(self, coat, hands=lambda _im: dict(CLEAN_HAND)):
        said, shown = [], []
        base = painted(SIZE)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "parts", lambda _im: None):
            got = phases.draw(CoatPainter(coat), "1girl, red dress", 5, SIZE, Path(d) / "k", say=said.append,
                              checks=base_checks(hands), on_preview=shown.append)
            files = {p.name: Image.open(p).convert("RGB") for p in sorted((Path(d) / "k").glob("[0-9]*.png"))}
        return got, said, shown, files, base

    def _assert_base_hidden(self, got, said, shown, files, base):
        self.assertEqual([n for n, im in files.items() if _same(im, base)], [], "土台が工程の絵として保存された")
        self.assertEqual([(im.info.get(phases.PHASE_TAG) or {}).get("phase") for im in shown if _same(im, base)], [],
                         "土台が筆で描く絵として窓に渡った")
        coat = next(r for r in got["phases"] if r["phase"] == "下塗り")
        if coat.get("image"):
            self.assertFalse(_same(files[Path(coat["image"]).name], base), "下塗りの工程の絵が土台そのもの")

    def test_dirty_coat_keeps_the_line_drawing_not_the_base(self):
        """汚れの門が下塗りを採らないとき、土台を下塗りにせず、入り口の絵（線画）のまま進む"""
        got, said, shown, files, base = self._run(specked)
        self.assertTrue([m for m in said if m.startswith("下塗り: ") and "汚れが増える" in m], said)   # 門が下塗りを採らなかった
        self._assert_base_hidden(got, said, shown, files, base)
        coat = next(r for r in got["phases"] if r["phase"] == "下塗り")
        self.assertFalse(coat.get("changed"), "採らなかった下塗りの代わりの絵を、下塗りの工程の絵として出した")
        self.assertTrue([f for f in got["left"] if f.startswith("下塗り: ")], got["left"])   # 色を塗れなかったことを最後に知らせる
        self.assertFalse(got["complete"])

    def test_reshaped_coat_goes_back_to_the_line_drawing_not_the_base(self):
        """形の門が下塗りで新しい崩れを見つけたとき、土台を下塗りにせず、入り口の絵（線画）へ戻して最後に知らせる"""
        got, said, shown, files, base = self._run(reshaped, hands=lambda im: dict(BAD_HAND if _marked(im) else CLEAN_HAND))
        self.assertTrue([m for m in said if "「下塗り」で形・数の崩れが新しく出たので" in m], said)   # 形の門が採らなかった
        self._assert_base_hidden(got, said, shown, files, base)
        coat = next(r for r in got["phases"] if r["phase"] == "下塗り")
        self.assertIn("下塗り-前の絵", coat["image"])
        self.assertTrue(pt.line_like(files[Path(coat["image"]).name]), "戻した先が線画ではない")
        self.assertTrue([f for f in got["left"] if f.startswith("下塗り: ") and "指が 6 本" in f], got["left"])
        self.assertFalse(got["complete"])

    def test_wiped_coat_does_not_become_the_base(self):
        """線の門が下塗りで線の減りを見つけたときも、土台を下塗りにしない（線を強調しない画風では門が働かない形でもよい）"""
        got, said, shown, files, base = self._run(wiped)
        self._assert_base_hidden(got, said, shown, files, base)
        self.assertEqual([n for n in files if "下塗り-前の絵" in n], [])
        coat = next(r for r in got["phases"] if r["phase"] == "下塗り")
        self.assertFalse(pt.line_like(files[Path(coat["image"]).name]), "色を塗った下塗りが採られていない")

    def test_wiped_coat_message_matches_the_style(self):
        """線が減った下塗りを採ったまま進むときの知らせは、画風どおりの動きを言う。線を強調しない画風では出口の
        線の確かめ（line_integrity）は走らないので、線をそちらに任せるとは言わない（線は色で消えてよい）"""
        got, said, shown, files, base = self._run(wiped)
        self.assertFalse(phases.wants_strong_lines("1girl, red dress"))   # この試験の前提: 線を強調しない画風
        told = [m for m in said if "「下塗り」で線画の線が残る割合が下がりました" in m]
        self.assertTrue(told, said)
        self.assertFalse([m for m in told if "出口の確かめ" in m], told)
        self.assertTrue(all("線は色で消えてよい" in m for m in told), told)


if __name__ == "__main__":
    unittest.main()
