"""赤ペンの直し（利用者の囲みと指示）は利用者の指示なので、直したあとの検品で崩れが見つかっても、
直しを捨てて直す前の絵に戻さない（docs/knowledge/decisions.md の 2026-10-24「直したあとに崩れの検査を通す」と
2026-12-01「赤ペンの直しは門に掛けない」）。

崩れが残れば種を替えて直し直し、崩れが減らなくなったら止めて、残った崩れ（last_flaws）として知らせる
（CLAUDE.md の「ユーザーの決めたこと」: 崩れた所を全部直しきる。出来たかどうかは利用者が決める）。崩れで直しを捨てると、利用者の指示が AI の検品の判定で無効になり、
中身が元の絵と同じ直しが「直した」ように見えてしまう"""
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

    def test_fix_with_flaws_is_kept_and_reported(self):
        from PIL import ImageFilter
        im, mask, studio, painter, said, layer = self._fix(["1 か所目: 線が切れた"])
        a = np.asarray(layer)
        core = np.asarray(mask.filter(ImageFilter.MinFilter(15))) > 127   # 縁の帯は境目の調整が入るので、内側深くで見る
        inner = a[core].reshape(-1, 3)
        self.assertTrue((inner == [130, 130, 130]).all())               # 崩れがあっても直しは捨てずに残る
        self.assertEqual(studio.last_flaws, ["1 か所目: 線が切れた"])    # 残った崩れとして窓に渡す
        self.assertTrue(any("崩れが見つかりました" in s and "線が切れた" in s for s in said), said)
        self.assertFalse(any("戻しました" in s for s in said), said)    # 直す前の絵に戻さない
        self.assertEqual(len(painter.calls), 2)                         # 直し直したが崩れが減らないので止めた

    def test_fix_retries_while_flaws_go_down(self):
        """崩れが減る間は直し直し、崩れが消えたら止める（残った崩れは無い）"""
        rounds = [["1 か所目: 線が切れた", "1 か所目: 平らな塗り"], ["1 か所目: 線が切れた"], []]
        im, mask = _picture()
        painter = FakePainter()
        with TemporaryDirectory() as d:
            studio = Studio(FakeWords(), painter, Path(d))
            with mock.patch.object(engine, "flaws", lambda *a, **k: list(rounds.pop(0))):
                studio.fix(im, [(mask, "目を閉じて")], 3, source="1girl, red scarf")
        self.assertEqual(len(painter.calls), 3)
        self.assertEqual(len({c[2] for c in painter.calls}), 3)          # 種を替えて直し直す
        self.assertEqual(studio.last_flaws, [])

    def test_fix_without_flaws_is_kept(self):
        from PIL import ImageFilter
        im, mask, studio, painter, said, layer = self._fix([])
        a = np.asarray(layer)
        core = np.asarray(mask.filter(ImageFilter.MinFilter(15))) > 127   # 縁の帯は境目の調整が入るので、内側深くで見る
        inner = a[core].reshape(-1, 3)
        self.assertTrue((inner == [130, 130, 130]).all())               # 直しがそのまま残る
        self.assertFalse(any("戻しました" in s for s in said), said)
        self.assertEqual(studio.last_flaws, [])                         # 崩れが無ければ残った崩れも無い


if __name__ == "__main__":
    unittest.main()
