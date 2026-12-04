"""赤ペンの直し（利用者の囲みと指示）にも責任判定を効かせる（2026-12-03 の裁定で、
自動の直しと同じ門を利用者の直しにも広げた）。

直しで別の所が壊れたら、その直しの失敗として直す前の絵に戻し、戻したことを知らせる。
崩れが出なければ直しはそのまま残る。直し自体は 1 回で終える（崩れを理由に直し続けない）。
前は崩れた直しを「崩れあり」と知らせるだけで、そのまま残していた"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import engine
from atelier.ai.engine import Studio


class FakeWords:
    def ready(self):
        return True

    def to_prompt(self, text, tags=True):
        jp = any("\u3040" <= c <= "\u30ff" or "\u4e00" <= c <= "\u9fff" for c in text)
        return "1girl, red scarf" if jp else text


class FakePainter:
    """囲みの中を、その絵の平均に近い色で平らに描き直す（継ぎ目は出ない。本物は模型で描き直す）"""
    model = "fake"
    stop = False

    def __init__(self):
        self.calls = []

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.calls.append(("redraw", prompt, seed))
        out = image.copy()
        out.paste(Image.new("RGB", image.size, (130, 130, 130)), (0, 0), mask)
        return out


def _picture():
    w, h = 120, 90
    grad = np.tile(np.linspace(120, 140, h, dtype=np.uint8)[:, None, None], (1, w, 3))
    im = Image.fromarray(grad, "RGB")
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rectangle([30, 20, 90, 70], fill=255)
    return im, mask


class FixResponsibilityTest(unittest.TestCase):
    def _fix(self, flaws_found):
        im, mask = _picture()
        said = []
        painter = FakePainter()
        with TemporaryDirectory() as d:
            studio = Studio(FakeWords(), painter, Path(d))
            with mock.patch.object(engine, "flaws", lambda *a, **k: list(flaws_found)):
                _prompts, path = studio.fix(im, [(mask, "目を閉じて")], 3,
                                            on_status=said.append, source="1girl, red scarf")
            layer = Image.open(path).convert("RGB")
        return im, mask, studio, painter, said, layer

    def test_fix_that_breaks_is_reverted_and_reported(self):
        im, mask, studio, painter, said, layer = self._fix(["1 か所目: 線が切れた"])
        a, o, m = np.asarray(layer), np.asarray(im), np.asarray(mask) > 127
        self.assertTrue(np.array_equal(a[m], o[m]))                     # 囲みの中は直す前の画素に戻っている
        self.assertTrue(any("戻しました" in s for s in said), said)     # 戻したことを知らせる
        self.assertEqual(studio.last_flaws, [])                         # 残った崩れとしては数えない
        self.assertTrue(studio.last_reverted)                           # 戻した崩れは記録に残る
        self.assertEqual(len(painter.calls), 1)                         # 崩れを理由に直し続けない（直しは 1 回）

    def test_fix_without_flaws_is_kept(self):
        from PIL import ImageFilter
        im, mask, studio, painter, said, layer = self._fix([])
        a = np.asarray(layer)
        core = np.asarray(mask.filter(ImageFilter.MinFilter(15))) > 127   # 縁の帯は境目の調整が入るので、内側深くで見る
        inner = a[core].reshape(-1, 3)
        self.assertTrue((inner == [130, 130, 130]).all())               # 直しがそのまま残る
        self.assertFalse(any("戻しました" in s for s in said), said)
        self.assertEqual(studio.last_reverted, [])


if __name__ == "__main__":
    unittest.main()
