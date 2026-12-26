"""Pro の細部の工程が、描き込める所を本当に描き込むことを確かめる（B-810）。

前は、元の絵と下塗りの差から細部を探した。下塗りは元の絵の色を写すので差が無く、本物の模型の回でも 1 本も描かずに次へ進んだ。
見る物は 3 つ。描き込みが影から後の工程でも最後の絵に残る、描き込みの囲み（髪・布・物）の外と顔は 1 画素も変わらない、
形の変わった物は丸ごと元の絵のままにする"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

import phase_accuracy as pa  # noqa: E402
from atelier.ai import detail_draw, phases  # noqa: E402
from tests.test_phase_tools import Clean  # noqa: E402


def picture():
    with Image.open(ROOT / "tests" / "fixtures" / "swordswoman-front.png") as im:
        return im.convert("RGB")


def richer(image):
    """形はそのままで、細かい起伏が増えた絵（模型の良い描き込みの役）"""
    a = np.asarray(image, np.float32)
    soft = np.asarray(image.filter(ImageFilter.GaussianBlur(2)), np.float32)
    return Image.fromarray(np.clip(a + 0.12 * (a - soft), 0, 255).astype(np.uint8))


class DetailPainter(pa.FakePainter):
    """囲みの中の描き直しを頼まれたときだけ、描き込んだ絵を返す"""

    def __init__(self, ref, draw=richer):
        super().__init__(ref)
        self.draw, self.asked = draw, []

    def redraw(self, prompt, seed, image, mask, strength=0.45, **_kw):
        self.asked.append((prompt, strength))
        return Image.composite(self.draw(image), image, mask)


def run(painter, ref):
    last = {}

    def preview(img):
        last[(img.info.get(phases.PHASE_TAG) or {}).get("phase")] = img.convert("RGB").copy()
    with tempfile.TemporaryDirectory() as folder:
        got = phases.draw(painter, "1girl, swordswoman, red scarf, armor", pa.SEED, ref.size, Path(folder), checks=Clean,
                          prefer_quality=True, original_request="1girl", on_preview=preview)
    rows = [r for r in got["history"] if r.get("phase") == "細部" and "mend" not in r]
    return got, rows, last


class ProDetailLandsTest(unittest.TestCase):
    def test_the_detail_stage_draws_and_later_stages_keep_it(self):
        ref = picture()
        painter = DetailPainter(ref)
        got, rows, last = run(painter, ref)
        self.assertEqual(len(painter.asked), 1, "細部の描き込みは、元の絵 1 枚に 1 回だけ頼む")
        self.assertGreater(rows[0]["numbers"]["detail_px"], 5000)
        self.assertEqual(rows[0]["words"], [], "細部の工程では模型を呼ばない（描き込みはアタリで裏に用意する）")
        fine = {k: float(detail_draw.relief(np.asarray(im.convert("RGB"), np.float32)).mean())
                for k, im in (("元の絵", ref), ("下塗り", last["下塗り"]), ("細部", last["細部"]), ("描き終わり", got["image"]))}
        self.assertGreater(fine["細部"], fine["下塗り"] * 1.03, fine)
        self.assertGreater(fine["描き終わり"], fine["元の絵"] * 1.03, fine)   # 影から後の工程が、描き込みを元の絵へ戻さない

    def test_a_place_mended_later_keeps_the_mend(self):
        """アタリのあとに元の絵を直した所には、直す前に用意した描き込みを重ねない"""
        ref = picture()
        after = richer(ref)
        now = ref.copy()
        ImageDraw.Draw(now).rectangle((200, 300, 260, 360), fill=(20, 90, 200))
        same = np.asarray(detail_draw.unmoved(ref, now)) > 0
        self.assertFalse(same[295:366, 195:266].any())
        out = detail_draw.carry(ref, after, now, detail_draw.unmoved(ref, now))
        a, b, c = (np.asarray(im, np.int16) for im in (now, after, out))
        self.assertEqual(int(np.abs(c - a)[295:366, 195:266].max()), 0)
        self.assertLessEqual(int(np.abs(c - b)[same].max()), 1)

    def test_a_place_whose_form_changed_is_left_whole(self):
        """離れた 2 つの物のうち、形の変わった物は丸ごと元の絵のまま、形の保たれた物は丸ごと描き込む（途中で混ぜない）"""
        ref = Image.new("RGB", (900, 700), (240, 236, 230))
        draw = ImageDraw.Draw(ref)
        for x0 in (80, 540):   # 折り目のある布を 2 枚
            draw.rectangle((x0, 150, x0 + 280, 550), fill=(150, 60, 70), outline=(30, 10, 20), width=5)
            for x in range(x0 + 40, x0 + 280, 40):
                draw.line([(x, 160), (x, 540)], fill=(40, 15, 25), width=4)
        drawn = richer(ref)
        other = ImageDraw.Draw(drawn)
        other.rectangle((540, 150, 820, 550), fill=(150, 60, 70), outline=(30, 10, 20), width=5)
        for y in range(190, 550, 40):   # 右の布だけ、折り目が横向きの別の物になった
            other.line([(550, y), (810, y)], fill=(40, 15, 25), width=4)
        mask = detail_draw.area(ref)
        kept = detail_draw.pieces(ref, detail_draw.join(ref, drawn, mask), mask)
        self.assertEqual(len(kept), 1)
        on = np.asarray(kept[0]) > 0
        self.assertTrue(on[200:500, 120:320].all(), "形の保たれた布を、丸ごと採っていない")
        self.assertFalse(on[:, 480:].any(), "形の変わった布を採った")

    def test_nothing_outside_the_frame_and_no_smooth_places(self):
        ref = picture()
        mask = detail_draw.area(ref, hold=[(190, 180, 370, 310)])
        on = np.asarray(mask) > 0
        self.assertFalse(on[180:310, 190:370].any(), "顔を描き込みの囲みに入れた")
        self.assertFalse(on[:20, :20].any(), "何も無い紙を囲みに入れた")
        out = detail_draw.join(ref, richer(ref), mask)
        self.assertEqual(int(np.abs(np.asarray(out, np.int16) - np.asarray(ref, np.int16))[~on].max()), 0)


if __name__ == "__main__":
    unittest.main()
