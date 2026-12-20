"""Pro の影・明暗・ハイライト（light_steps.from_reference）が、人物以外のなめらかな色の変化を段にしないことを見る試験（B-415）。

なめらかな色は肌だけではない。空・布・金属・髪・背景のグラデーションの手本に、塗りの工程と同じ平らな色の面（面の境に清書の線）を
敷き、影・明暗・ハイライトを本物の関数で順に掛けて、手本に無い段（隣との明るさの差が 4 より大きく、手本では 2 以下）を数える。
前は次の 2 つで、どの題材にも段が残った（200×240 の段の画素は、直す前 空 3552・布 3571・背景 6914・金属 2336・髪 6285、
直したあと 空 0・布 0・背景 0・金属 1・髪 0）。
- 影とハイライトの境（差 12）ちょうどの画素が、前の工程で周りを寄せたあとのならした差で境の内へ入り、どの工程にも取られずに
  塗りの平らな色のまま残った（背景の同心の輪、球の輪に暗い筋）。差を 15% 残すとき、塗りの面の境の段も一緒に残った
- 線の芯を明るくしなかったので、線を強調しない画風でも、面の境の清書の線がひび割れのような細い線で残った（布の襞）
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

W, H = 200, 240
LUM = np.array([0.299, 0.587, 0.114], np.float32)
STEP_MOST = 0.004   # 段の画素が絵の画素のこの割合（192 画素）より多ければ落とす（直したあと 0〜1 画素、直す前 2336〜6914 画素）


def _subjects():
    """題材ごとの (なめらかな手本, 物の色)。人物は入れない"""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    rng = np.random.default_rng(7)
    out = {}
    sky = yy / H                                                         # 空: 上から下へ
    out["空"] = (sky, (70, 130, 220), (200, 225, 250))
    fold = 0.5 + 0.5 * np.sin((xx + 0.35 * yy) / 11.0)                  # 布: 斜めの襞
    out["布"] = (fold, (110, 20, 30), (225, 70, 80))
    rr = np.hypot(xx - W * 0.4, yy - H * 0.35) / (0.8 * W)              # 背景: 同心の輪のぼかし
    out["背景"] = (np.clip(1 - rr, 0, 1), (60, 80, 60), (190, 210, 170))
    metal = np.clip(0.5 + 0.5 * np.cos(xx / W * 7.0), 0, 1) ** 1.5       # 金属: 縦の反射の帯
    out["金属"] = (metal, (70, 75, 85), (230, 232, 240))
    hair = 0.5 + 0.4 * np.sin(yy / 15.0 + 0.4 * np.sin(xx / 9.0))        # 髪: 流れる房
    out["髪"] = (hair, (60, 35, 20), (170, 120, 70))
    for k, (t, c0, c1) in out.items():
        t = np.clip(t + rng.normal(0, 0.004, t.shape), 0, 1)
        c0, c1 = np.array(c0, np.float32), np.array(c1, np.float32)
        out[k] = c0 + (c1 - c0) * t[..., None]
    return out


def _flat(ref, levels=4):
    """塗りの工程の代わり: 明るさで levels 段の平らな面に分け、面の色は面の平均、面の境に 1 画素の清書の線を引いた絵"""
    lum = ref @ LUM
    lo, hi = float(lum.min()), float(lum.max())
    band = np.minimum(((lum - lo) / max(hi - lo, 1e-6) * levels).astype(int), levels - 1)
    out = np.zeros_like(ref)
    for b in range(levels):
        m = band == b
        if m.any():
            out[m] = ref[m].mean(axis=0)
    seam = np.zeros(band.shape, bool)
    seam[:, 1:] |= band[:, 1:] != band[:, :-1]
    seam[1:, :] |= band[1:, :] != band[:-1, :]
    out[seam] = 40.0
    return out


def _steps(res, ref):
    r, t = res @ LUM, ref @ LUM
    n = 0
    for ax in (0, 1):
        jr, jt = np.abs(np.diff(r, axis=ax)), np.abs(np.diff(t, axis=ax))
        n += int(((jr > 4) & (jt <= 2)).sum())
    return n


class SmoothAllSubjectsTest(unittest.TestCase):
    def test_no_steps_after_light_phases(self):
        from atelier.ai import light_steps
        for name, ref in _subjects().items():
            with self.subTest(題材=name):
                ref_im = Image.fromarray(np.round(ref).astype(np.uint8))
                cur = Image.fromarray(np.round(_flat(ref)).astype(np.uint8))
                for kind in ("影", "明暗", "ハイライト"):
                    cur, _ = light_steps.from_reference(cur, ref_im, kind, keep_lines=False)
                res = np.asarray(cur, np.float32)
                steps = _steps(res, ref)
                left = int((np.abs(res @ LUM - ref @ LUM) > 24).sum())
                self.assertLessEqual(steps, STEP_MOST * W * H, f"{name}: 手本に無い段 {steps} 画素")
                self.assertLessEqual(left, 0.001 * W * H, f"{name}: 手本と 24 より違う画素 {left}")

    def test_keep_lines_keeps_ink(self):
        """線を強調する画風（keep_lines が真）では、清書の線の芯を明るくしない（前の決まりのまま）"""
        from atelier.ai import light_steps
        ref = _subjects()["布"]
        flat = _flat(ref)
        ink = (flat @ LUM) < light_steps.LINE_DARK
        cur = Image.fromarray(np.round(flat).astype(np.uint8))
        ref_im = Image.fromarray(np.round(ref).astype(np.uint8))
        for kind in ("影", "明暗", "ハイライト"):
            cur, _ = light_steps.from_reference(cur, ref_im, kind)
        res = np.asarray(cur, np.float32) @ LUM
        self.assertTrue(ink.any())
        self.assertLessEqual(float(np.percentile(res[ink], 90)), light_steps.LINE_DARK)

    def test_no_steps_on_wide_steep_metal_gradient(self):
        """幅の広い絵の金属の反射の帯（手本の明るさが 832 画素で 70〜230 をなだらかに行き来する）に、塗りの工程の固有色の面
        （light_steps.base_split の flat）を敷いて影・明暗・ハイライトを掛けても、手本に無い段が 0 画素。
        前は、手本との差が 36 を超える広い面をならす元から外したので、その面の中は手本そのもの、縁は差の 15%（5〜6）が残り、
        縁に沿う縦の筋になった（この手本で 320 画素。832×1216 の金属で 2,225 画素。B-442）。外す所を細い所だけにすると、
        残す差に入った塗りの面の境の段（76）の 15% が筋になった（832×1216 で 5,596 画素）ので、残す差にも上限を置いた"""
        from atelier.ai import light_steps
        w, h = 832, 160
        xx = np.mgrid[0:h, 0:w][1].astype(np.float32)
        t = (np.clip(0.5 + 0.5 * np.cos(xx / w * 7.0), 0, 1) ** 1.5)[..., None]
        c0 = np.array((70, 75, 85), np.float32)
        ref = c0 + (np.array((230, 232, 240), np.float32) - c0) * t
        ref_im = Image.fromarray(np.round(ref).astype(np.uint8))
        cur = light_steps.base_split(ref_im)["flat"].convert("RGB")
        for kind in ("影", "明暗", "ハイライト"):
            cur, _ = light_steps.from_reference(cur, ref_im, kind, keep_lines=False)
        res = np.asarray(cur, np.float32)
        steps = _steps(res, np.asarray(ref_im, np.float32))
        self.assertEqual(0, steps, f"幅の広い金属のグラデーションに手本に無い段 {steps} 画素")
        # 手本と画素まで同じにはしない（土台を写した絵にしない。tests/test_design_lock の規則 4）
        self.assertFalse((np.asarray(cur) == np.asarray(ref_im)).all())

    def test_no_steps_just_inside_outline(self):
        """外の線のすぐ内側（2〜7 画素）に塗りの面の縁の明るい帯があっても、影・明暗・ハイライトのあとに手本に無い段が 30 以下。
        手本の線を入れたままなめらかさを見ると、線から 4〜5 画素の内側までの残す差をならさず、帯の差を 15% のまま残した
        （この手本で 132 画素。256×320 の動物の耳の線の内側の筋。B-423）"""
        from scipy import ndimage
        from atelier.ai import light_steps
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.hypot((xx - 100) / 80, (yy - 120) / 100)
        inside, ring = r < 1, (r >= 1) & (r < 1.04)
        t = np.clip((xx - 20) / 160, 0, 1)[..., None]
        fill = np.array((240, 200, 150), np.float32) * (1 - t) + np.array((180, 120, 80), np.float32) * t
        ref = np.where(inside[..., None], fill, 255.0)
        ref[ring] = (40, 36, 40)
        dist = ndimage.distance_transform_edt(inside)
        cur = np.where(inside[..., None], fill.mean(axis=(0, 1)), 255.0)
        cur[inside & (dist <= 3)] = (250, 225, 190)
        cur[ring] = (40, 36, 40)
        im = Image.fromarray(np.round(cur).astype(np.uint8))
        ref_im = Image.fromarray(np.round(ref).astype(np.uint8))
        for kind in ("影", "明暗", "ハイライト"):
            im, _ = light_steps.from_reference(im, ref_im, kind, keep_lines=False)
        res, lt = np.asarray(im, np.float32) @ LUM, ref @ LUM
        band = inside & (dist > 1) & (dist <= 7)
        n = 0
        for ax in (0, 1):
            jr, jt = np.abs(np.diff(res, axis=ax)), np.abs(np.diff(lt, axis=ax))
            sl = (slice(None, -1), slice(None)) if ax == 0 else (slice(None), slice(None, -1))
            n += int(((jr > 4) & (jt <= 2) & band[sl]).sum())
        self.assertLessEqual(n, 30, f"外の線のすぐ内側の段 {n} 画素")


if __name__ == "__main__":
    unittest.main()
