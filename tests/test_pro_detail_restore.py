"""Pro の仕上げが、前の工程で手本から崩れた目・指・縁を手本に寄せて戻すことを、模型の描いた実寸の絵で確かめる試験。

前の仕上げは 0 画素しか変えず（detail_strokes 0）、塗りで消えた瞳・まつ毛・輪郭がそのまま最後の絵に残った（帳簿 B-197）。
崩れた絵は、Pro の塗り（scene_strokes.flat_color）をにじませて作り、工程を通す試験ではハイライトの絵の縁を階段にする
（_stepped）。前は塗りそのものを使ったが、塗りの縁が手本のとおりになって（B-540）、仕上げが戻す崩れが無くなった。手本は縮めない。

数えるもの（手本と、どれかの色で 30 を超えて違う画素の割合）:
- 絵全体、縁の近く（手本の明るさの勾配の強い所）、顔と指の囲み。仕上げのあとで、どれも塗りの 4 分の 1 より少なくなる
- 縁から離れた広い面の画素は変えない（影・明暗の工程が塗った陰を消さない）
- 戻した絵は、手本と比べた汚れの門（phase_dirt.admit の ref）を通る
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
# 手本の絵と、測る囲み（x0, y0, x1, y1。絵を実寸で見て決めた）。顔は目・眉・口元、指は手の先が入る
SAMPLES = {"swordswoman-front.png": {"face": (190, 180, 370, 310)},
           "yukionna.png": {"face": (200, 60, 290, 140), "fingers": (25, 300, 90, 360), "fingers2": (375, 295, 445, 345)}}


def _gap(a, b):
    return np.abs(np.asarray(a, np.int16) - np.asarray(b, np.int16)).max(axis=2)


def _edges(image):
    from scipy import ndimage as nd
    lum = np.asarray(image.convert("L"), np.float32)
    return np.hypot(nd.sobel(lum, 0), nd.sobel(lum, 1)) / 8.0 > 10


def _stepped(image):
    """縁が 2 画素の階段に崩れた絵（B-540 の直しの前の塗りの崩れ方）"""
    w, h = image.size
    near = Image.Resampling.NEAREST
    return image.resize(((w + 1) // 2, (h + 1) // 2), near).resize((w, h), near)


class ProDetailRestoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from atelier.ai import reference_restore, scene_strokes
        cls.rows = {}
        for name, boxes in SAMPLES.items():
            with Image.open(FIXTURES / name) as im:
                ref = im.convert("RGB")
            painted, _ = scene_strokes.flat_color(ref, ref.size, stop=lambda: None, figure=True)
            painted = painted.filter(ImageFilter.GaussianBlur(1.0))   # 瞳・まつ毛・輪郭の細かさが消えた塗りの役
            fixed, changed = reference_restore.toward_reference(ref, painted)
            cls.rows[name] = (ref, painted, fixed, changed, boxes)

    def test_finish_reduces_the_difference_from_the_reference(self):
        from scipy import ndimage as nd
        for name, (ref, painted, fixed, changed, boxes) in self.rows.items():
            with self.subTest(name):
                self.assertGreater(changed, 0)
                before, after = _gap(ref, painted) > 30, _gap(ref, fixed) > 30
                near = nd.binary_dilation(_edges(ref), iterations=2)
                got = {"all": (before.mean(), after.mean()), "edges": (before[near].mean(), after[near].mean())}
                for where, (x0, y0, x1, y1) in boxes.items():
                    box = np.s_[y0:y1, x0:x1]
                    got[where] = (before[box].mean(), after[box].mean())
                for where, (b, a) in got.items():
                    self.assertGreater(b, 0, (where, got))   # 塗りが崩していない所を測っても、直したことにならない
                    self.assertLess(a, b * 0.25, (where, got))

    def test_eyes_and_lines_get_their_sharpness_back(self):
        """顔の囲みの細かさ（明るさのラプラシアンの分散）が、塗りで下がった分を手本の近くまで戻す"""
        from scipy import ndimage as nd

        def sharp(image, box):
            x0, y0, x1, y1 = box
            return float(nd.laplace(np.asarray(image.convert("L"), np.float32)[y0:y1, x0:x1]).var())
        for name, (ref, painted, fixed, _changed, boxes) in self.rows.items():
            with self.subTest(name):
                face = boxes["face"]
                r, p, f = sharp(ref, face), sharp(painted, face), sharp(fixed, face)
                self.assertLess(abs(f - r), abs(p - r) * 0.5, (r, p, f))

    def test_wide_flat_areas_keep_the_painted_shading(self):
        from scipy import ndimage as nd
        for name, (ref, painted, fixed, _changed, _boxes) in self.rows.items():
            with self.subTest(name):
                far = ~nd.binary_dilation(_edges(ref) | _edges(painted), iterations=12)
                self.assertGreater(far.sum(), 1000)
                self.assertEqual(int((_gap(painted, fixed)[far] > 0).sum()), 0)

    def test_restored_picture_passes_the_dirt_gate_against_the_reference(self):
        from atelier.ai import phase_dirt
        for name, (ref, painted, fixed, _changed, _boxes) in self.rows.items():
            with self.subTest(name):
                out, why, _numbers = phase_dirt.admit(painted, fixed, ref=ref)
                self.assertIs(out, fixed, why)

    def test_nothing_to_restore_returns_the_same_picture(self):
        from atelier.ai import reference_restore
        ref = self.rows["swordswoman-front.png"][0]
        out, changed = reference_restore.toward_reference(ref, ref.copy())
        self.assertEqual(changed, 0)

    def test_mended_pixels_are_not_put_back_to_the_reference(self):
        """直し（検品の直し・赤ペン）で変えた画素は、手本に戻さない。手本にある崩れを直した所を戻すと、
        直しと手本合わせが同じ所を交互に書き換えて Pro が終わらなかった（tests/test_pro_hand_repair が 4 秒から終わらなくなった）"""
        from atelier.ai import reference_restore
        ref, painted, fixed, _changed, boxes = self.rows["yukionna.png"]
        x0, y0, x1, y1 = boxes["face"]
        keep = np.zeros((ref.height, ref.width), bool)
        keep[y0:y1, x0:x1] = True
        out, _n = reference_restore.toward_reference(ref, painted, keep=keep)
        self.assertEqual(int((_gap(painted, out)[keep] > 0).sum()), 0)
        self.assertGreater(int((_gap(painted, fixed)[keep] > 0).sum()), 0)   # 守らなければ、その所も変わる絵である

    def test_pro_run_finish_brings_the_picture_back_toward_the_reference(self):
        """本物の Pro の流れ（phases.draw の精度優先。模型は手本をそのまま返す偽物、検品は崩れ無し）を実寸で流し、
        仕上げの絵が、ハイライトまでの絵より手本に近いことを見る。前は仕上げが 0 画素で、差が残った（手本へ寄せる戻しは、#453 で細部が
        下塗りの後へ移ったので、前のディテールから仕上げの工程へ移した）"""
        import tempfile
        from atelier.ai import light_steps, phases
        from tests.test_phase_tools import Clean
        sys.path.insert(0, str(ROOT / "tools"))
        import phase_accuracy as pa

        ref = self.rows["swordswoman-front.png"][0]
        last = {}

        def preview(img):
            tag = img.info.get(phases.PHASE_TAG) or {}
            last[tag.get("phase")] = img.convert("RGB").copy()
        # 塗りの縁が手本のとおりになり（B-540）、戻す崩れが無い。ハイライトの絵の縁を階段にして、仕上げに戻させる
        shine = light_steps.from_reference

        def stepped(image, reference, kind, *args, **kwargs):
            out, hit = shine(image, reference, kind, *args, **kwargs)
            return (_stepped(out), hit + 1) if kind == "ハイライト" else (out, hit)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(light_steps, "from_reference", stepped):
            got = phases.draw(pa.FakePainter(ref), "1girl, swordswoman, red scarf, armor", pa.SEED, ref.size, Path(folder),
                              checks=Clean, prefer_quality=True, original_request="1girl", on_preview=preview)
        # got["phases"] は工程ごとの最後の回の記録。検品できなかった所（透け・目の色）が残ると、崩れとして扱って仕上げの工程を足し、
        # 仕上げに 2 回入る。2 回目は同じ絵に手本合わせを重ねない（phases.d_finish の finish_done）ので、戻した画素は 1 回目の記録にある
        rows = [r for r in got["history"] if r.get("phase") == "仕上げ" and "mend" not in r]
        self.assertTrue(rows)
        self.assertGreater(max(r["numbers"].get("restored_px", 0) for r in rows), 0, [r["numbers"] for r in rows])
        before = float((_gap(ref, last["ハイライト"]) > 30).mean())
        after = float((_gap(ref, last["仕上げ"]) > 30).mean())
        self.assertGreater(before, 0)
        self.assertLessEqual(after, before, (before, after))
        # 0.1.464 から、ハイライトまでの絵が手本とほぼ同じになった（570×700 の剣士で、30 を超える差が 2 画素、5e-6）。その差を
        # 4 分の 1 にする比べは 0 画素を求めることになり、仕上げが手本へ寄せたかを見られない。比べは、ハイライトに差が 1e-4
        # （約 40 画素。私の推測）より多く残るときだけにし、それ以下のときは仕上げでもそれ以下のままかを見る
        if before > 1e-4:
            self.assertLess(after, before * 0.25, (before, after))
        else:
            self.assertLess(after, 1e-4, (before, after))

if __name__ == "__main__":
    unittest.main()
