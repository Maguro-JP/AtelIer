"""窓の細部のレイヤーと明暗のレイヤー（明暗の膜）が、手本ではなめらかな所に段を足さないことを見る試験（B-450、B-451）。

段は、隣（縦・横）との明るさの差が 4 を超え、手本の同じ所の差が 2 以下の所（B-442 の測り方）。
- B-450: 窓の細部のレイヤーは、細部の筆（scene_strokes.detail_strokes）を筆から直に描く（stroke_render.Replay）。1 本に 1 色の筆の
  縁が手本のなめらかな所にかかり、そこに段を足した（832×1216 の模型の絵の細部の工程の絵で、なめらかな所に 166〜607 画素）
- B-451: 明暗の膜（ReplayJob の light）は、膜の値（黒か白と濃さ）をならして色を選び、下の塗りの面の境で黒と白の膜が混ざった灰色の
  膜を置いた。境の脇は明るくするはずの所を暗くし、手本ではなめらかな所に段が残った（832×1216 の布で 54,373 画素）
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

LUM = np.array([0.299, 0.587, 0.114], np.float32)


def _steps(res, ref):
    """手本に無い段の画素（bool。段の両側に印）と、段の数"""
    r, t = res @ LUM, ref @ LUM
    m = np.zeros(r.shape, bool)
    n = 0
    for ax in (0, 1):
        s = (np.abs(np.diff(r, axis=ax)) > 4) & (np.abs(np.diff(t, axis=ax)) <= 2)
        n += int(s.sum())
        if ax == 0:
            m[:-1] |= s
            m[1:] |= s
        else:
            m[:, :-1] |= s
            m[:, 1:] |= s
    return m, n


def _cloth(w, h):
    """布の斜めの波のなめらかな赤のグラデーションに、色味の違う短い筋（本物の細部）を足した手本"""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = 0.5 + 0.5 * np.sin((xx + 0.35 * yy) / 13.0)
    c0, c1 = np.array([110, 20, 30], np.float32), np.array([225, 70, 80], np.float32)
    img = c0 + (c1 - c0) * t[..., None]
    rng = np.random.default_rng(7)
    for _ in range(10):
        cx, cy, ang = rng.uniform(0.2, 0.8) * w, rng.uniform(0.2, 0.8) * h, rng.uniform(0, np.pi)
        for s in np.linspace(-8, 8, 40):
            x, y = int(cx + s * np.cos(ang)), int(cy + s * np.sin(ang))
            img[max(0, y - 1):y + 1, max(0, x - 1):x + 1] += np.array([-25, 10, 25], np.float32)
    return np.clip(np.round(img), 0, 255)


def _paint_layer(view, target, **flags):
    """ReplayJob の運びを窓なしで最後まで流し、置いた画素を view に重ねた見え方"""
    from atelier.paint.replay_job import ReplayJob
    b = Image.fromarray(np.round(view).astype(np.uint8))
    job = ReplayJob(b, Image.fromarray(np.round(target).astype(np.uint8)), np.zeros(view.shape[:2] + (4,), np.uint8),
                    below=b, **flags)
    job._layer = job.existing.copy()
    job._plan()
    if job._error:
        raise job._error
    lay = job._layer.reshape(-1, 4)
    for e in job._events:
        if e[0] == "move" and len(e[2]):
            lay[e[2]] = job._rgba(e[4])
    a = job._layer.astype(np.float32)
    return view * (1 - a[..., 3:4] / 255) + a[..., :3] * a[..., 3:4] / 255


class LightFilmTest(unittest.TestCase):
    def test_light_film_leaves_no_steps_at_below_band_edges(self):
        """下塗り（base_split の flat。布の波が数本の帯の面になる）の上に、明暗の膜で布のなめらかな波を描く。
        重ねた見え方に、手本に無い段が残らない（直す前は 256×256 で 1,395、直した後は 3。下塗りの段は 640）"""
        from atelier.ai import light_steps
        ref = _cloth(256, 256)
        below = np.asarray(light_steps.base_split(Image.fromarray(ref.astype(np.uint8)))["flat"].convert("RGB"), np.float32)
        _, before = _steps(below, ref)
        self.assertGreater(before, 300, "試験の下塗りに帯の境の段がある")
        view = _paint_layer(below, ref, light=True)
        _, got = _steps(view, ref)
        self.assertLessEqual(got, 32, f"明暗の膜のあとに手本に無い段 {got}（下塗り {before}）")


def _backdrop(w, h):
    """背景の丸いなめらかなグラデーションに、色味の違う短い筋（本物の細部）を足した手本"""
    from scipy import ndimage
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = np.clip(1 - np.hypot(xx - w * 0.4, yy - h * 0.35) / (0.8 * w), 0, 1)
    img = np.array([60, 80, 60], np.float32) + np.array([130, 130, 110], np.float32) * t[..., None]
    feat = np.zeros((h, w), np.float32)
    rng = np.random.default_rng(7)
    k = max(1, w // 256)
    for _ in range(14):
        cx, cy, ang = rng.uniform(0.15, 0.85) * w, rng.uniform(0.15, 0.85) * h, rng.uniform(0, np.pi)
        n = rng.uniform(5, 9) * w / 256
        for s in np.linspace(-n, n, int(40 * w / 256)):
            x, y = int(cx + s * np.cos(ang)), int(cy + s * np.sin(ang))
            feat[max(0, y - k):y + k, max(0, x - k):x + k] = 1
    feat = ndimage.gaussian_filter(feat, 0.7)
    return np.clip(np.round(img + feat[..., None] * np.array([-25, 10, 25], np.float32)), 0, 255)


class DetailClipTest(unittest.TestCase):
    def test_detail_strokes_add_no_steps_on_smooth_reference(self):
        """細部の筆は、手本のなめらかな所に段を足さず、本物の細部（筋）の所には色を置く（直す前は 416×608 で段 194 画素）。
        窓の細部のレイヤー（Replay の最後のコマ）は、工程の絵（render）と同じ画素になる"""
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from atelier.ai import light_steps, scene_strokes
        from atelier.paint import stroke_render
        from atelier.paint.human_paint import _smooth_area
        from atelier.app.window.image_convert import qimage_from_pil, qimage_to_pil_rgba
        ref = _backdrop(416, 608)
        ref_im = Image.fromarray(ref.astype(np.uint8))
        paint_im = light_steps.base_split(ref_im)["flat"].convert("RGB")
        paint = np.asarray(paint_im, np.float32)
        strokes = scene_strokes.detail_strokes(ref_im, paint_im)
        self.assertTrue(strokes, "細部の筆が選ばれる")
        det = np.asarray(stroke_render.render(strokes, paint_im.size, paper=paint_im), np.float32)
        base_m, _ = _steps(paint, ref)
        got_m, _ = _steps(det, ref)
        added = int((got_m & ~base_m & _smooth_area(ref)).sum())
        self.assertEqual(added, 0, f"細部の筆が手本のなめらかな所に足した段 {added} 画素")
        moved = int((np.abs(det - paint).max(axis=2) > 2).sum())
        self.assertGreater(moved, 20, "筋の所には細部の色を置く")
        # 窓の細部のレイヤー: 透明な紙に筆から直に描く再生の、最後のコマを下塗りに重ねる
        replay = stroke_render.Replay(strokes, paint_im.size, qimage_from_pil(paint_im), 1.0, transparent=True)
        allowed = np.zeros(ref.shape[:2], bool)
        for line in strokes:
            allowed |= line["clip"]
        frame, outside = None, 0
        while True:
            try:
                frame, _tip = replay.frame()
            except StopIteration:
                break
            # 描いている途中のコマも、筆が色を置かない所（clip の外）に色を見せない
            outside = max(outside, int(((np.asarray(qimage_to_pil_rgba(frame))[..., 3] > 0) & ~allowed).sum()))
        self.assertEqual(outside, 0, "描いている途中のコマが clip の外に色を見せた")
        shown = paint_im.convert("RGBA")
        shown.alpha_composite(qimage_to_pil_rgba(frame))
        diff = np.abs(np.asarray(shown.convert("RGB"), np.int16) - det.astype(np.int16)).max()
        self.assertLessEqual(int(diff), 1, "窓の細部のレイヤーと工程の絵が同じ画素")


if __name__ == "__main__":
    unittest.main()
