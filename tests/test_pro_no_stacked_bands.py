"""Pro の塗りのなだらかな面に、手本に無い帯や段が重なって見えないことを見る試験（B-770〜B-772）。

壁・肌・布のように色が少しずつ変わる面に、角ばった帯や等高線のような段が付き、紙を積み重ねたような絵に見えた。
- 下塗りの塗り分け（scene_strokes.flat_color）が、なだらかな面を絵の粒に沿って分け、面ごとに 1 色を置いた
- 下塗りの直しの「描き直す」（underpaint_mend._place）が、崩れの周りをひし形に広げ、手本の画素を同じ強さで貼った
- 窓の筆（human_paint.plan）が、なだらかな面の色を FINISH（8）の刻みで選び、16 の高さの段を付けた
測りは atelier/bench/undercoat_bench.band_length（元の絵に無い、続いた色の段の長さ）。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from atelier.bench.undercoat_bench import band_length, shape_defects  # noqa: E402

W, H = 320, 400


def _room():
    """斜めの光が当たった壁（なだらかな面）の前に、縁のはっきりした服と、影の境目のある床。模型の絵と同じ細かさの粒を付ける"""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    t = np.clip(np.hypot(xx - 90, yy - 210) / 330, 0, 1)[..., None]
    a = np.array([222, 160, 112], np.float32) * (1 - t) + np.array([140, 96, 92], np.float32) * t
    a[330:] = (120, 78, 62)
    a[(yy >= 330) & (xx > 200 + (yy - 330))] = (84, 52, 44)
    a[(np.abs(xx - 220) < 45) & (yy > 90) & (yy < 330)] = (40, 44, 84)
    from scipy import ndimage
    noise = np.random.default_rng(5).normal(0, 1, (H, W, 1))
    return Image.fromarray(np.clip(a + ndimage.gaussian_filter(noise, (1.2, 1.2, 0)) * 5, 0, 255).astype(np.uint8))


def _edge(shown):
    """服の左の縁で、隣の画素との明るさの差の一番大きい所の平均（縁が鈍ると下がる）"""
    lum = np.asarray(shown.convert("L"), float)[120:300, 168:184]
    return float(np.abs(np.diff(lum, axis=1)).max(axis=1).mean())


class NoStackedBands(unittest.TestCase):
    def test_undercoat_has_no_bands_on_a_smooth_wall(self):
        from atelier.ai import scene_strokes
        # 夕方の光が当たった壁の前に立つ人物（なだらかな面と、はっきりした縁の両方がある）
        room = Image.open(ROOT / "library/feedback/phases/2026-11-14/schoolgirl/schoolgirl-one-s7.jpg").convert("RGB")
        room.thumbnail((960, 960))
        under = scene_strokes.flat_color(room, room.size, stop=lambda: None, figure=True)[0].convert("RGB")
        self.assertLess(band_length(room, under, 1.5), 100)
        self.assertLessEqual(shape_defects(room, under)["edge_off_px"], 0.05, "ならして元の絵の縁が動いた")

    def test_mending_a_spot_leaves_no_diamond(self):
        from atelier.ai import underpaint_mend
        room = _room()
        # 手本より少し暗い下塗りに、小さな崩れを 3 つ置く（下塗りの色は手本と同じにはならない）
        under = np.clip(np.asarray(room, np.int16) - 9, 0, 255)
        for x, y in ((50, 80), (110, 250), (290, 180)):
            under[y - 4:y + 5, x - 4:x + 5] = (30, 200, 40)
        under = Image.fromarray(under.astype(np.uint8))
        clean = np.asarray(room, np.int16) - 9
        fixed = underpaint_mend.mend(under, room, "描き直す")
        self.assertLess(np.abs(np.asarray(fixed, np.int16) - clean).max(), 40, "崩れが残った")
        self.assertLess(band_length(room, fixed), 60)

    def test_window_brush_paints_a_smooth_wall_without_steps(self):
        from atelier.paint.replay_job import ReplayJob
        room = _room()
        white = Image.new("RGB", room.size, "white")
        job = ReplayJob(white, room, np.zeros((H, W, 4), np.uint8), below=white, opaque=True)
        job.AHEAD_MAX = 10 ** 9
        job._plan()
        if job._error:
            raise job._error
        shown = np.full((H * W, 3), 255, np.uint8)
        for e in job._events:
            if e[0] == "move" and len(e[2]):
                shown[e[2]] = e[4][:3]
        shown = Image.fromarray(shown.reshape(H, W, 3))
        self.assertLess(band_length(room, shown, 1.5), 100)
        self.assertGreater(_edge(shown), 0.9 * _edge(room))
        # 隣の段へはみ出した色は、その段の筆が上から塗り終える（はみ出したまま残さない）
        self.assertLess(np.abs(np.asarray(shown, np.int16) - np.asarray(room, np.int16)).max(), 24)


if __name__ == "__main__":
    unittest.main()
