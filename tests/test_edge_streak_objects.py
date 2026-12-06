"""端の縦の筋の検品が、端にある背景の物（窓の枠、手すり）を筋と言わないことの確かめ（帳簿 B-180）。

本物の Pro モードの回（768x1152、種 7）の最後の絵で、左端の手すりと窓の枠の区画を「画面の端に縦の筋がある（筋の割合 0.488）」と読み、
ならす直しを 3 回かけて 3 回とも戻し、残った崩れにしていた。見本は、その絵の左下（x 0〜140、y 700〜1152）を切り出した帯で、
元の大きさの地に同じ位置で貼り直して測る。描画の筋（列ごとに色が変わる、細い線の並び）は今まで通り捕まえる"""
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.qc import picture_flaws as pf  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "edge-streak"


def placed(name: str) -> Image.Image:
    """切り出した帯を、元の絵と同じ大きさ・同じ位置に戻す（地は帯の右の列の色）"""
    band = np.asarray(Image.open(FIX / name).convert("RGB"))
    a = np.empty((1152, 768, 3), np.uint8)
    a[:] = np.median(band[:, -1], axis=0).astype(np.uint8)
    a[700:700 + band.shape[0], :band.shape[1]] = band
    return Image.fromarray(a)


def wall(h=1152, w=768):
    g = np.repeat(np.linspace(120, 200, h)[:, None], w, 1)
    return np.stack([g, g * 0.9, g * 0.8], 2)


class EdgeStreakObjectsTest(unittest.TestCase):
    def test_railing_and_window_frame_are_not_streaks(self):
        for name in ("railing-final.png", "railing-undercoat.png"):
            got = pf.edge_streaks(placed(name))
            self.assertTrue(got["readable"], name)
            self.assertEqual(got["boxes"], [], (name, got))

    def test_drawn_streaks_are_still_found(self):
        rng = np.random.default_rng(3)
        cases = {
            "列ごとに明るさの違う筋": lambda a: a[200:800, :92].__iadd__(rng.uniform(-40, 40, (1, 92, 1))),
            "薄い筋": lambda a: a[200:800, -120:].__iadd__(rng.uniform(-12, 12, (1, 120, 1))),
        }
        for name, put in cases.items():
            a = wall()
            put(a)
            got = pf.edge_streaks(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)))
            self.assertTrue(got["boxes"], (name, got))
        # 幅 1〜3 画素のくっきりした線の並び（バーコードの形）
        a = wall()
        v = []
        while len(v) < 92:
            v += [rng.uniform(90, 230)] * int(rng.integers(1, 4))
        a[300:900, :92] = np.array(v[:92])[None, :, None]
        got = pf.edge_streaks(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)))
        self.assertTrue(got["boxes"], got)

    def test_soft_wide_streak_is_still_found(self):
        """幅 1〜8 画素の薄い筋は、縁がゆるく間を空けて並ぶので手すりと形が似る。上下に同じ色で続く（縦の変化が無い）ので筋のまま"""
        for seed in (2, 8, 10):   # 縦の変化を見ないと、3 つとも背景の物と読んで見逃す種
            rng = np.random.default_rng(seed)
            a = wall()
            v = []
            while len(v) < 120:
                v += [rng.uniform(140, 200)] * int(rng.integers(1, 9))
            a[400:900, -120:] = np.array(v[:120])[None, :, None]
            got = pf.edge_streaks(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)))
            self.assertTrue(got["boxes"], (seed, got))
            self.assertEqual(got["objects"], [], (seed, got))

    def test_streak_over_the_railing_is_found(self):
        """背景の物の上に筋が乗った区画は、筋として捕まえる（背景の物があるからと通さない）"""
        a = np.asarray(placed("railing-final.png")).astype(float)
        a[850:1010, :92] += np.random.default_rng(4).uniform(-40, 40, (1, 92, 1))
        got = pf.edge_streaks(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)))
        self.assertTrue(got["boxes"], got)


if __name__ == "__main__":
    unittest.main()
