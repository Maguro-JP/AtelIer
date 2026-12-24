"""見張りが捨てた工程の出力を、キャンバスに残さない（B-455）。

工程の出口の見張り（phases の shape_guard・line_guard）が工程の出力を捨てると、工程の入り口の絵（前の絵）を同じ工程の絵として窓に渡す。
窓はそれを同じ工程の直しとして、捨てた出力を描いたレイヤーの上に明るさの膜で重ねたので、捨てた出力の色がキャンバスに残った
（832×1216 の hires-bench で、手本は赤いマフラーなのにキャンバスは茶色）。明るさの膜では下の色を手本の色に戻せない。

確かめること:
- phases は前の絵に「戻した」の印（back）を付けて窓に渡す
- 窓は back の絵を受けても、描いた所を消さず、レイヤーも外さない（B-512）。入り口の絵の色へも塗り戻さず、次に届いた絵と違う所だけを
  上から塗る（B-532。3 通りの確かめは tests/test_pro_back_keeps_paint.py）
- 印が無くても（前の版の描く側）、工程を描き終えたあとのキャンバスと手本の確かめ（canvas_confirm）が違う塊を見つけ、
  その工程の中で塗り直す
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases  # noqa: E402
from tests import test_pro_tool_layers as tool_layers  # noqa: E402   ProToolLayersTest を名前で持つと、その試験まで流れる
from tests.test_pro_tool_layers import figure, W, H  # noqa: E402

SCARF = (235, 40, 50)
SCARF_IN = (40, 95, 88, 105)   # マフラーの内側（線を除いた所。x0, y0, x1, y1）
CLOSE = 12   # マフラーの内側の色の差の平均がこれ以下なら、手本の色に戻ったとみる（筆の 1 色の揺れ。私の推測）


def base(scarf=SCARF, skirt=(195, 190, 210)) -> Image.Image:
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([20, 15, 108, 100], fill=(240, 200, 170), outline=(20, 20, 20), width=3)
    g.rectangle([35, 100, 93, 140], fill=(40, 45, 90), outline=(20, 20, 20), width=3)
    g.rectangle([35, 140, 93, 180], fill=skirt, outline=(20, 20, 20), width=3)
    g.rectangle([30, 92, 98, 108], fill=scarf, outline=(20, 20, 20), width=2)
    return im


def shade(im: Image.Image, k: float = 0.8) -> Image.Image:
    a = np.asarray(im).astype(float)
    a[15:180, 60:108] *= k
    return Image.fromarray(a.clip(0, 255).astype(np.uint8))


class _Window(unittest.TestCase):
    setUp = tool_layers.ProToolLayersTest.setUp
    _close = tool_layers.ProToolLayersTest._close
    flat = tool_layers.ProToolLayersTest.flat
    begin_run = tool_layers.ProToolLayersTest.begin_run
    drain = tool_layers.ProToolLayersTest.drain
    strokes = tool_layers.ProToolLayersTest.strokes
    send = tool_layers.ProToolLayersTest.send

    def run_rejected(self, back: bool):
        """清書・下塗り・影を描き、明暗の出力（マフラーを茶色に変えた絵）を描いたあとで、見張りが捨てて影の絵（前の絵）が届く"""
        self.begin_run()
        self.send("清書", figure(4, (0, 0, 0)), 1)
        self.send("下塗り", base(), 2)
        accepted = shade(base())
        self.send("影", accepted, 3, {"layer": "影", "tool": "brush"})
        rejected = shade(base(scarf=(120, 70, 60), skirt=(80, 80, 100)))
        self.send("明暗", rejected, 4, {"layer": "明暗", "tool": "brush"})
        self.send("明暗", accepted, 4, {"layer": "明暗", "tool": "brush", **({"back": True} if back else {})})
        self.send("ハイライト", accepted, 5, {"layer": "ハイライト", "tool": "brush"})
        return accepted

    def scarf_gap(self, target) -> float:
        x0, y0, x1, y1 = SCARF_IN
        f = np.asarray(self.flat().convert("RGB").resize((W, H)), np.float32)[y0:y1, x0:x1]
        t = np.asarray(target, np.float32)[y0:y1, x0:x1]
        return float(np.abs(f - t).max(axis=2).mean())


class RejectedStageWindowTest(_Window):
    def test_back_picture_is_painted_over_without_erasing(self):
        target = self.run_rejected(back=True)
        self.assertIn("明暗", [layer.name for layer in self.w.canvas.layers])   # 描いた明暗は消さずに残る
        self.assertLessEqual(self.scarf_gap(target), CLOSE)

    def test_rejected_underpaint_is_never_wiped(self):
        """下塗りが捨てられても、塗った面を消しゴムで消して回らない。塗り直しの絵が届いたら、違う所（マフラー）だけを上から塗る"""
        self.begin_run()
        ink = figure(4, (0, 0, 0))
        self.send("清書", ink, 1)
        self.send("下塗り", base(scarf=(120, 70, 60)), 2)

        def painted():
            a = np.asarray(self.flat().convert("RGB"), np.int16)
            return int(((255 - a).max(axis=2) > 24).sum())
        least = [painted()]
        first = least[0]
        layer = next(x for x in self.w.canvas.layers if x.name == "塗り")
        queue = self.w._tool_queue()
        step = queue.player.step

        def watched(dt):
            got = step(dt)
            least[0] = min(least[0], painted())
            return got
        queue.player.step = watched
        self.send("下塗り", ink, 2, {"back": True})
        self.assertTrue(any(x is layer for x in self.w.canvas.layers))
        self.send("下塗り", base(), 2)
        self.assertGreaterEqual(least[0], first * 0.99, "塗った面が消えました")
        self.assertLessEqual(self.scarf_gap(base()), CLOSE)

    def test_canvas_confirm_repaints_a_region_that_differs_from_the_target(self):
        """印の無い前の版の描く側でも、確かめがマフラーの塊を見つけて、その工程の中で手本の色へ塗り直す"""
        target = self.run_rejected(back=False)
        log = getattr(self.w, "_pro_confirm", [])
        found = [e for e in log if e.get("regions") and "明暗" in e["say"]]
        self.assertTrue(found, log)
        x0, y0, x1, y1 = SCARF_IN
        self.assertTrue(any(r["box"][0] <= x1 and r["box"][2] >= x0 and r["box"][1] <= y1 and r["box"][3] >= y0
                            for e in found for r in e["regions"]), found)
        self.assertLessEqual(self.scarf_gap(target), CLOSE)


class RejectedStageTagTest(unittest.TestCase):
    def test_rejected_stage_picture_carries_back_tag(self):
        """phases が見張りで捨てた工程の代わりに窓へ渡す前の絵には、back の印が付く"""
        from atelier.ai import phase_dirt, phase_tools as pt, scene_strokes
        from atelier.files import pause_keep
        from tests.test_phase_tools import Clean, Rec
        from tests import pro_stop
        bad = (189, 77, 185)

        def corrupted(image):
            return (np.asarray(image.convert("RGB").crop((24, 34, 40, 55))) == bad).all(axis=2).sum() > 30

        class Checks(Clean):
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": ["red apple"] if corrupted(image) else [], "extra": [], "read": {}}

        def flat(reference, size, **kwargs):
            out = reference.resize(size).convert("RGB")
            ImageDraw.Draw(out).rectangle((24, 34, 39, 54), fill=bad)
            return out, 2

        shown = []
        with TemporaryDirectory() as d, patch.object(scene_strokes, "flat_color", side_effect=flat), \
                patch.object(phase_dirt, "admit", side_effect=lambda before, after, **_: (after if after is not None else before, [], {})), \
                patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(pt, "line_kept", side_effect=lambda _ink, current: 1.0):
            got = pro_stop.draw(Rec(), "red apple, cel shading", 7, (64, 96), Path(d) / "stage",
                                checks=Checks, prefer_quality=True, pause_key="rejected-back-tag",
                                on_preview=lambda im: shown.append((dict(im.info.get(phases.PHASE_TAG) or {}), im.copy())))
            rejected = [r for r in got["history"] if r["phase"] == "下塗り" and "shape_back" in r]
            self.assertTrue(rejected)
            backs = [(tag, im) for tag, im in shown if tag.get("back")]
            self.assertTrue(backs, [t for t, _ in shown])
            for tag, im in backs:
                self.assertEqual(tag["layer"], "塗り")
                self.assertFalse(corrupted(im))   # 渡したのは捨てた出力ではなく、工程の入り口の絵
            # 捨てた出力でない絵には印を付けない
            self.assertTrue(all(not t.get("back") for t, im in shown if corrupted(im)))


if __name__ == "__main__":
    unittest.main()
