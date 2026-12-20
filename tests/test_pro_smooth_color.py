"""Pro の色の工程が、なめらかな色の変化を段にしないこと・白い面の下の線を塗り残さないことを見る試験（B-401）。

利用者の報告「境界がひび割れのように見える」「塗りが悪くなっている」「肌などのなめらかな色の変化が出来ていない」。
- 仕上げ（ReplayJob の exact）は 1 本のストロークに 1 色を置き、選んだ色と画素の差を FINISH（8）の内に収めていた。肌のグラデーションは
  FINISH の倍ほどの高さの段の付いた斑になり、面の境が線のように見えた（下の肌の手本で、なめらかな所の段 951 画素、明るさの階調 7 / 手本 32）
- 明暗（黒の膜の濃さ）も同じ刻みで濃さを選び、肌のグラデーションに段を付けた（下の肌の手本で 939 画素）
- 塗り（不透明な面）は、色の上に白を置かない決まりのまま、白い面の下の清書の線を塗らずに残し、線が透けた（剣士 570×700 で 50 画素）
どちらも本物の運び（human_paint.plan を ReplayJob._plan から呼ぶ）で塗り、置いた画素を重ねた見え方を数える。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

W, H = 240, 300
LUM = np.array([0.299, 0.587, 0.114], np.float32)


def _paint(before, target, **flags):
    """ReplayJob の運びを窓なしで最後まで流し、置いた画素を before に重ねた見え方（float の (h, w, 3)）とレイヤーを返す"""
    from atelier.paint.replay_job import ReplayJob
    b = Image.fromarray(np.round(before).astype(np.uint8))
    t = Image.fromarray(np.round(target).astype(np.uint8))
    job = ReplayJob(b, t, np.zeros(before.shape[:2] + (4,), np.uint8), below=b, **flags)
    job._layer = job.existing.copy()
    job._placed = np.zeros(before.shape[:2], bool)
    job._plan()
    if job._error:
        raise job._error
    lay = job._layer.reshape(-1, 4)
    for e in job._events:
        if e[0] == "move" and len(e[2]):
            lay[e[2]] = job._rgba(e[4])
    a = job._layer.astype(np.float32)
    return before * (1 - a[..., 3:4] / 255) + a[..., :3] * a[..., 3:4] / 255, job._layer


def _skin():
    """肌の顔の形の、左上が明るく右下が暗いグラデーション（手本）と、1 色の下塗り（今の見え方）"""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.hypot((xx - 120) / 95, (yy - 140) / 120)
    face = r <= 1
    light = np.array([252, 228, 212], np.float32)
    dark = np.array([226, 178, 158], np.float32)
    t = np.clip((xx - 40) / 180 * 0.6 + r * 0.4, 0, 1)[..., None]
    target = np.where(face[..., None], light * (1 - t) + dark * t, 255.0)
    flat = np.where(face[..., None], (light + dark) / 2, 255.0)
    inner = face.copy()
    for ax in (0, 1):
        for sh in (1, -1):
            inner &= np.roll(face, sh, axis=ax)
    return flat, target, inner


def _jumps(lum):
    return np.maximum(np.abs(np.diff(lum, axis=1, prepend=lum[:, :1])), np.abs(np.diff(lum, axis=0, prepend=lum[:1])))


class SmoothColor(unittest.TestCase):
    def test_finish_keeps_skin_gradient_without_steps(self):
        """仕上げで肌のグラデーションを塗ると、手本に無い段（隣との明るさの差が 4 を超え、手本では 2 以下）が 0 画素で、
        明るさの階調の数が手本の 5 割以上ある。1 画素の差は FINISH の内"""
        from atelier.paint.human_paint import FINISH
        flat, target, inner = _skin()
        res, _ = _paint(flat, target, exact=True, allow_white=True)
        lr, lt = res @ LUM, target @ LUM
        steps = int((inner & (_jumps(lr) > 4) & (_jumps(lt) <= 2)).sum())
        levels, want = len(np.unique(np.round(lr[inner]))), len(np.unique(np.round(lt[inner])))
        print(f"\n肌の段 {steps} 画素、階調 {levels} / 手本 {want}", file=sys.stderr)
        self.assertEqual(0, steps, "肌のなめらかな色の変化に、手本に無い段がある")
        self.assertGreaterEqual(levels, 0.5 * want, "肌の明るさの階調が手本より少ない（段の付いた斑）")
        self.assertEqual(0, int((np.abs(res - target).max(axis=2) > FINISH)[inner].sum()))

    def test_light_layer_keeps_skin_gradient_without_steps(self):
        """明暗（黒の膜の濃さで暗くする、ReplayJob の light）で 1 色の肌にグラデーションを付けると、手本に無い段が 10 画素以下で、
        明るさの階調が手本の 5 割以上ある。膜の濃さを FINISH の刻みで選ぶと、段が 939 画素、階調が 7 / 手本 32 になった"""
        flat, target, inner = _skin()
        lt, lf = target @ LUM, flat @ LUM
        goal = np.clip(np.where(inner[..., None], flat * (lt / np.maximum(lf, 1))[..., None], flat), 0, 255)
        res, _ = _paint(flat, goal, light=True)
        lr, lg = res @ LUM, goal @ LUM
        steps = int((inner & (_jumps(lr) > 4) & (_jumps(lg) <= 2)).sum())
        levels, want = len(np.unique(np.round(lr[inner]))), len(np.unique(np.round(lg[inner])))
        print(f"\n明暗の肌の段 {steps} 画素、階調 {levels} / 手本 {want}", file=sys.stderr)
        self.assertLessEqual(steps, 10, "明暗の膜が肌のなめらかな色の変化に段を付けた")
        self.assertGreaterEqual(levels, 0.5 * want, "明暗の膜の明るさの階調が手本より少ない（段の付いた斑）")

    def test_fill_covers_lines_under_white_face(self):
        """塗り（不透明な面）は、白にまとめた面の下にある清書の線も面の色で覆う（線を透かさない）"""
        target = np.full((H, W, 3), 255.0, np.float32)
        target[40:260, 40:200] = (150, 150, 160)      # 灰の鎧
        target[90:210, 70:170] = (253, 253, 253)      # その中の白い面（固有色の絵が白にまとめた所）
        before = np.full((H, W, 3), 255.0, np.float32)
        line = np.zeros((H, W), bool)
        line[148:151, 50:190] = True                   # 鎧と白い面を横切る清書の線
        before[line] = (30, 30, 34)
        res, layer = _paint(before, target, opaque=True)
        inside = line.copy()
        inside[:, :72] = False
        inside[:, 168:] = False                        # 白い面の中の線
        left = int(((res.min(axis=2) < 200) & inside).sum())
        print(f"\n白い面の下で透けた線 {left} 画素", file=sys.stderr)
        self.assertEqual(0, left, "白い面の下の清書の線を塗り残した（線が透ける）")
        # 人物の外（紙）には何も置かない
        self.assertEqual(0, int(layer[:30, :, 3].sum()))

    def test_finish_keeps_grainy_cloth_without_steps_after_rounding(self):
        """仕上げ（exact）で、粒のある下の見え方（平らな面と膜）の上に、粒のある布の襞の手本を塗ると、描いたあとの見え方に
        手本に無い段が 0 画素。段の見張りが物差しと同じ 4 ちょうどで見ると、見込みでは 4 の内の差が、置く値と下の見え方の丸めで
        描いたあとに 4 を超え、この手本で 16 画素の点が残った（256×320 の窓の布で 161 画素。B-422）"""
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        rng = np.random.default_rng(3)
        t = (0.5 + 0.5 * np.sin((xx + 0.35 * yy) / 11.0))[..., None]
        c0, c1 = np.array((110, 20, 30), np.float32), np.array((225, 70, 80), np.float32)
        target = np.round(np.clip(c0 + (c1 - c0) * t + rng.normal(0, 1.2, (H, W, 1)), 0, 255))
        band = np.minimum((t[..., 0] * 4).astype(int), 3)
        flat = np.zeros_like(target)
        for b in range(4):
            flat[band == b] = target[band == b].mean(axis=0)
        below = np.round(np.clip(flat * (1 - 0.25 * t) + rng.normal(0, 1.5, (H, W, 1)), 0, 255))
        res, _ = _paint(below, target, exact=True, allow_white=True)
        lr, lt = res @ LUM, target @ LUM
        inner = np.zeros((H, W), bool)
        inner[2:-2, 2:-2] = True
        steps = int((inner & (_jumps(lr) > 4) & (_jumps(lt) <= 2)).sum())
        print(f"\n粒のある布の仕上げの段 {steps} 画素", file=sys.stderr)
        self.assertEqual(0, steps, "仕上げが、丸めで 4 を超える段を粒のある布に残した")


if __name__ == "__main__":
    unittest.main()


class FinishKeepsPaintedOutline(unittest.TestCase):
    """仕上げは、模型の絵が描いた外の線を描き終わりの見え方に残す（外の線が途切れない）。
    清書の線は塗り（不透明）の下にあるので、仕上げの手本で線の芯を面の色に埋めると、清書の線と重なる所だけ絵の線が消え、
    描き終わりで外の線が途切れて見えた（剣士 570×700 で、仕上げの絵と 60 より違う画素 159）"""
    from tests import test_pro_draw_with_tools as _T
    setUp = _T.ProWindowDrawsWithToolsTest.setUp
    _close = _T.ProWindowDrawsWithToolsTest._close

    def _run(self, img, kind, tool):
        from atelier.paint.tool_player import ToolPlayer
        index, job = self.w._tool_prepare(img, kind, tool)
        p = ToolPlayer(self.w.canvas, threaded=False)
        p.rate = 50.0
        p.start(job, index)
        while p.active():
            p.step(0.05)
        self.assertIsNone(p.error)

    def test_finish_restores_outline_hidden_under_fill(self):
        from PIL import ImageDraw
        from atelier.app.window.image_convert import qimage_from_pil, qimage_to_pil
        w = self.w
        w._pro_keep_lines = w._pro_keep_ink = False
        size = w.canvas.size_px()
        box = [30, 30, size[0] - 30, size[1] - 30]
        line = Image.new("RGBA", size, (0, 0, 0, 0))
        ImageDraw.Draw(line).ellipse(box, outline=(0, 0, 0, 255), width=3)
        w._tool_prepare(line.convert("RGB"), "清書", "gpen")
        w._run_layers()["清書"].image = qimage_from_pil(line)
        w.canvas.rebuild()
        flat = Image.new("RGB", size, "white")
        ImageDraw.Draw(flat).ellipse(box, fill=(240, 200, 170))
        self._run(flat, "塗り", "brush")
        painted = flat.copy()   # 模型の描き終わりの絵: 同じ所に外の線がある
        ImageDraw.Draw(painted).ellipse(box, outline=(30, 25, 28), width=3)
        self._run(painted, "仕上げ", "brush")
        shown = np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB")).astype(int)
        want = np.asarray(painted).astype(int)
        dark = want.max(axis=2) < 60
        lost = int((dark & (shown.max(axis=2) > want.max(axis=2) + 60)).sum())
        print(f"\n仕上げのあとに途切れた外の線 {lost} / {int(dark.sum())} 画素", file=sys.stderr)
        self.assertEqual(0, lost, "仕上げのあとに、絵の外の線が途切れた")
