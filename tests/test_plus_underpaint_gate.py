"""Plus で、塗り（下塗り）が確かめ（stage_check）に落ちたまま影・明暗へ進まないこと（#450）。

前は塗りの確かめが落ちても影・明暗・ハイライト・仕上げを全部描いてから、最後に「工程の確かめ（塗り）」として崩れにまとめていた。
今は、塗りの崩れた画素（隣の物へ流れた色）だけを生成した絵の色に直して確かめ直し、通ってから影へ進む。
直しても通らなければ、塗りまでを見せたうえで未完了として止め、影から先は描かない"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import light_steps  # noqa: E402

REAL_SPLIT = light_steps.split_finish   # 差し替えた split_finish から呼んでも回り込まないよう、読み込んだ時の物を使う


class Painter:
    model = "fake"

    def __init__(self, image):
        self.image = image

    def paint(self, *_a, **_k):
        return self.image.copy()


def guide():
    box = Image.new("RGB", (200, 160), "ivory")
    ImageDraw.Draw(box).rectangle((40, 30, 160, 130), fill="#234b7e", outline="#191414", width=6)
    return box


def leaking_split(picture):
    """塗りの色が、手本の暗い輪郭（L < 30）の上へ明るく流れた分け方。影から先は生成した絵に近づく正しい段"""
    steps = REAL_SPLIT(picture)
    fill = np.asarray(steps["塗り"]).copy()
    fill[30:36, 40:161] = (250, 250, 240)   # 上の輪郭を消した塗り（液漏れ）
    steps["塗り"] = Image.fromarray(fill)
    return steps


def run(split, *, check=None):
    from atelier.ai import plus_pipeline
    rows, said = [], []
    patches = [patch.object(light_steps, "split_finish", side_effect=split)]
    if check is not None:
        patches.append(patch.object(plus_pipeline, "stage_check", side_effect=check))
    with TemporaryDirectory() as folder:
        for p in patches:
            p.start()
        try:
            got = plus_pipeline.run(Painter(guide()), "a blue box on a table", 7, (200, 160), Path(folder),
                                    be_inspected=lambda *_a: plus_pipeline.Inspection(),
                                    say=said.append, on_stage=lambda _im, row: rows.append(row))
            error = None
        except plus_pipeline.PlusReplayIncomplete as e:
            got, error = None, e
        finally:
            for p in patches:
                p.stop()
    return got, error, rows, said


def layers(rows):
    return [r["numbers"].get("display_layer") for r in rows if r["numbers"].get("display_layer")]


class PlusUnderpaintGateTest(unittest.TestCase):
    def test_leaking_fill_is_mended_and_checked_before_shadow(self):
        got, error, rows, _said = run(leaking_split)
        self.assertIsNone(error)
        fill = next(r for r in rows if r["numbers"].get("display_layer") == "塗り")
        check = fill["numbers"]["check"]
        self.assertEqual(check["problems"], [])            # 直した塗りを確かめ直して通った
        self.assertTrue(check["mended_before"])            # 直す前の崩れは記録に残す（隠さない）
        self.assertGreater(check["mended_px"], 0)
        self.assertLessEqual(check["mended_px"], 6 * 121)  # 直したのは流れた画素だけ（塗り全体を写し直さない）
        self.assertIn("影", layers(rows))
        self.assertLess(layers(rows).index("塗り"), layers(rows).index("影"))
        self.assertFalse([d for d in got["review"]["defects"] if "（塗り）" in d], got["review"]["defects"])

    def test_fill_that_cannot_be_mended_stops_before_shadow(self):
        from atelier.ai import plus_pipeline
        real = plus_pipeline.stage_check

        def failing(layer, frame, ops, reference, **kw):
            got = real(layer, frame, ops, reference, **kw)
            if layer == "塗り":
                got["problems"] = ["塗りの色が隣の物へ流れています（試験）"]
            return got

        got, error, rows, said = run(leaking_split, check=failing)
        self.assertIsNone(got)
        self.assertIsNotNone(error)
        self.assertIn("塗り", str(error))
        self.assertEqual(layers(rows)[-1], "塗り")         # 塗りまでは見せる（線画・途中の色を保つ）
        self.assertNotIn("影", layers(rows))               # 影・明暗・ハイライト・仕上げは描かない
        self.assertFalse([m for m in said if "「下絵なぞり・影」" in m])
        self.assertIsNotNone(error.partial)

    def test_clean_fill_goes_on_unchanged(self):
        """崩れの無い塗りは直さずにそのまま影へ進む"""
        got, error, rows, _said = run(REAL_SPLIT)
        self.assertIsNone(error)
        fill = next(r for r in rows if r["numbers"].get("display_layer") == "塗り")
        self.assertNotIn("mended_px", fill["numbers"]["check"])
        self.assertEqual(layers(rows)[-5:], ["塗り", "影", "明暗", "ハイライト", "仕上げ"])


if __name__ == "__main__":
    unittest.main()
