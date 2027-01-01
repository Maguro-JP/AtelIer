"""Pro の影・明暗・ハイライトが、手本（模型が描いた絵）の明るさの形から描かれ、工程を進めるほど手本に近づくことの試験。

前は影（phase_tools.shade_second）・明暗（light_steps.tone）・ハイライト（light_steps.highlight）が、人物の左右と斜めの勾配で
明るさを変えるだけで、服の襞や髪の内側の陰を見ていなかった。塗るたびに手本と違う画素が増えた（B-208）。
ここでは本物の塗りの工程（scene_strokes.flat_color）で塗った実寸の絵に、light_steps.from_reference で影・明暗・ハイライトを
順に描き、各工程のあとで手本との違いが増えないこと、3 つを終えると大きく減ること、門（phase_dirt.admit_toward）を通ることを見る。
"""
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from atelier.ai import light_steps, phase_dirt, scene_strokes

ROOT = Path(__file__).resolve().parents[1]
PICTURES = (
    ROOT / "tests" / "fixtures" / "swordswoman-front.png",
    ROOT / "tests" / "fixtures" / "yukionna.png",
    ROOT / "library" / "feedback" / "baseline" / "2026-10-18" / "catgirl" / "catgirl-stand-s3.jpg",   # 模型が描いた大きさ 832×1216
)
STEPS = ("影", "明暗", "ハイライト")
AWAY_SEEN, AWAY_MOST, AWAY_SHARE = 3, 8, 0.002   # 影・明暗で手本から離れてよい、見て分からない差と、差の上限と、AWAY_SEEN を超える画素の割合


def apart(picture, reference):
    """手本との違い: (どれかの色で差が 30 を超える画素の割合, 画素の差の平均)"""
    a = np.asarray(picture.convert("RGB"), np.int16)
    r = np.asarray(reference.convert("RGB"), np.int16)
    d = np.abs(a - r)
    return float((d.max(axis=2) > 30).mean()), float(d.mean())


class ProShadeFromReference(unittest.TestCase):
    def test_each_step_moves_toward_reference(self):
        for path in PICTURES:
            with self.subTest(path.name):
                ref = Image.open(path).convert("RGB")
                fill, _ = scene_strokes.flat_color(ref, ref.size, stop=lambda: None, parts=None, figure=True)
                cur = fill
                start = apart(cur, ref)
                # 線・毛束・折り目は、影の前に細部が描く
                cur, hit = light_steps.from_reference(cur, ref, "細部")
                self.assertGreater(hit, 0)
                before = apart(cur, ref)
                self.assertLess(before[1], start[1])
                for kind in STEPS:
                    out, hit = light_steps.from_reference(cur, ref, kind)
                    self.assertGreater(hit, 0, kind)
                    kept, why, _ = phase_dirt.admit_toward(cur, out, ref)
                    self.assertIs(kept, out, (kind, why))
                    after = apart(out, ref)
                    # どの工程も手本との違いを増やさない（画素の差の平均も、大きく違う画素の割合も）
                    # 影の膜は照りの下にも通る。照りはハイライトが描くので、照りの分（AWAY_SHARE まで）は途中で増えてよい
                    self.assertLessEqual(after[0], before[0] + (0 if kind == "ハイライト" else AWAY_SHARE), (kind, before, after))
                    self.assertLess(after[1], before[1], (kind, before, after))
                    # 画素ごとにも、見て分かるほど手本から離れた所は無い。影と明暗は明るさだけのなめらかな膜を重ねて手本になるので
                    # （B-376）、1 枚ずつでは 3 色のどれかが 1〜3 離れる画素がある。ハイライトまで重ねると、離れた画素は無い
                    a = np.abs(np.asarray(out, np.int16) - np.asarray(ref, np.int16))
                    b = np.abs(np.asarray(cur.convert("RGB"), np.int16) - np.asarray(ref, np.int16))
                    away = (a - b).max(axis=2)
                    self.assertLessEqual(away.max(), 0 if kind == "ハイライト" else AWAY_MOST, kind)
                    self.assertLessEqual((away > AWAY_SEEN).mean(), AWAY_SHARE, kind)
                    cur, before = out, after
                # 3 つを終えると、手本との差の平均は塗りの半分より小さい
                self.assertLess(before[1], start[1] * 0.5, (start, before))

    def test_lines_and_removed_area_kept(self):
        """清書の線（今の絵の暗い画素）は明暗とハイライトで明るくせず、アタリで消した物の囲みには手本を写さない"""
        ref = Image.new("RGB", (240, 240), (230, 200, 180))
        cur = Image.new("RGB", (240, 240), (150, 120, 100))
        a = np.asarray(cur).copy()
        a[100:102, 20:220] = (20, 20, 20)   # 線
        cur = Image.fromarray(a)
        hold = np.zeros((240, 240), bool)
        hold[150:200, 150:200] = True
        for kind in ("明暗", "ハイライト"):
            out, hit = light_steps.from_reference(cur, ref, kind, hold)
            o = np.asarray(out)
            self.assertTrue((o[100:102, 20:220] == (20, 20, 20)).all(), kind)
            self.assertTrue((o[hold] == a[hold]).all(), kind)
        out, _ = light_steps.from_reference(cur, ref, "ハイライト", hold)
        self.assertGreater(int(np.asarray(out)[50, 50].sum()), int(a[50, 50].sum()))
        # 影は手本が明るい所を暗くも明るくもしない
        same, hit = light_steps.from_reference(cur, ref, "影")
        self.assertEqual(hit, 0)
        self.assertEqual(np.asarray(same).tobytes(), a.tobytes())

    def test_pro_phases_use_reference(self):
        """Pro の影・明暗・ハイライトの工程は、手本があれば手本から描く（形を見ない描き足しに落ちない）"""
        src = (ROOT / "atelier" / "ai" / "phases.py").read_text(encoding="utf-8")
        for fn, kind in (("def d_shadow(", '"影"'), ("def d_tone(", '"明暗"'), ("def d_shine(", '"ハイライト"')):
            body = src[src.index(fn):]
            body = body[:body.index("\n    def ", 1)]
            head = body[:body.index("shade_from_reference(")]
            self.assertIn("shade_reference() is not None", head, fn)
            self.assertIn(f"shade_from_reference(img, {kind}", body, fn)


if __name__ == "__main__":
    unittest.main()
