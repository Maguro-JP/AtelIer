"""Pro の画質の順: 原画の直しは仕上げの前まで標準の画質で描き、仕上げの始めに 1 度だけ高画質にする。

前はどの直しも 1.5 倍に広げて描き、本物の模型で 1 歩が 7.3 秒から 47 秒になって、直しが描画の時間の 8 割を占めた（B-873）。
"""
import os
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases, source_polish  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import CLEAN_HAND, Clean, Rec  # noqa: E402

SIZE = (256, 384)
SKIN = (240, 200, 180)
FACE = {"nose": (128, 90), "left_eye": (148, 75), "right_eye": (108, 75), "left_ear": (165, 80), "right_ear": (91, 80)}
HAND, FACE_BOX, BODY = (190, 60, 230, 100), (90, 40, 166, 140), (128, 300)


def marked(image, at):
    """そこに、広げて描き込んだ印があるか（色みは元の絵に戻るので、明るさの差で見る）"""
    x, y = at
    here, beside = (sum(image.getpixel(p)) for p in ((x, y), (x + 16, y)))
    return abs(here - beside) > 60


def run(spoil=None, before_polish=None, stop_at=None):
    """Pro を流す。返すのは（広げる倍率の上限と強さの一覧, 元の絵の一覧, 工程の知らせ, 記録）"""
    calls, bases, said, new, repaired = [], [], [], threading.Event(), threading.Event()

    class Painter(Rec):
        def paint(self, prompt, seed, on_step=None, **kw):
            super().paint(prompt, seed, on_step=on_step, **kw)
            img = Image.new("RGB", SIZE, (238, 236, 230))
            draw = ImageDraw.Draw(img)
            draw.ellipse((70, 30, 186, 150), fill=SKIN, outline=(60, 40, 40), width=3)
            draw.ellipse(HAND, fill=SKIN, outline=(60, 40, 40), width=3)
            draw.rectangle((80, 150, 176, 380), fill=(90, 120, 190), outline=(40, 40, 60), width=3)
            return img

        def redraw(self, prompt, seed, image, mask, strength=0.45, on_step=None, clean=False, max_scale=None, sharp=False):
            calls.append((max_scale, strength, threading.current_thread().name, sharp))
            if strength != phases.POLISH:
                repaired.set()
                return image.copy()
            if before_polish is not None:
                before_polish(on_step, said)
            out = image.convert("RGB")
            draw = ImageDraw.Draw(out)
            for x, y in ((128, 90), (210, 80), BODY):   # 顔、手、胴
                draw.rectangle((x - 9, y - 9, x + 9, y + 9), fill=(120, 130, 240) if y != 300 else (190, 210, 250))
            new.set()
            return Image.composite(out, image, mask)

    class Checks(Clean):
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": ["red scarf"] if spoil == "request" and new.is_set() else [], "extra": [], "read": []}

        @staticmethod
        def points(image):
            return {"readable": True, "points": dict(FACE)}

        @staticmethod
        def hands(image, prompt):
            worse = (["左手: 指が 6 本ある"] if spoil == "hand" and marked(image, (210, 80))
                     or spoil == "source" and not repaired.is_set() or spoil == "stubborn" else [])
            return {**CLEAN_HAND, "readable": True, "bad": worse, "hands": [{"box": HAND, "seen": True, "bad": worse}],
                    "faces": [{"box": FACE_BOX, "seen": True, "bad": []}]}

    painter = Painter()

    def say(message):
        said.append(message)
        if stop_at is not None and stop_at in message:
            painter.stop = True

    with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
        out = pro_stop.draw(painter, "1girl, solo, red scarf", 7, SIZE, Path(d) / "s", checks=Checks, prefer_quality=True,
                            say=say, on_base=bases.append)
    return calls, bases, said, out


def polish_of(out):
    return next(row["numbers"]["polish"] for row in out["phases"] if row["phase"] == "仕上げ")


class SourcePolishTest(unittest.TestCase):
    def test_repairs_stay_at_the_standard_size_and_one_pass_is_enlarged_beside_the_later_stages(self):
        def hold(_on_step, said):   # ハイライトまで進むのを待つ。工程が高画質の計算を待っていたら、ここで時間切れになる
            for _ in range(2400):
                if any("ハイライト" in m for m in said):
                    return
                threading.Event().wait(0.05)
            raise AssertionError("高画質の計算が済むまで、前の工程が止まっていた")

        calls, bases, said, out = run("source", before_polish=hold)   # 元の絵の手が崩れていて、直しが 1 回要る
        enlarged = [c for c in calls if c[0] is None]
        self.assertEqual([(c[1], c[3]) for c in enlarged], [(phases.POLISH, True)], calls)   # 線を保つ拡大で、弱く 1 回だけ
        self.assertEqual(enlarged[0][2], "source-polish")
        repairs = [c for c in calls if c not in enlarged]
        self.assertTrue(repairs and all(c[0] == 1.0 and not c[3] for c in repairs), calls)
        for at in ((128, 90), (210, 80), BODY):
            self.assertTrue(marked(bases[-1], at), (at, polish_of(out)))
        self.assertTrue(polish_of(out)["taken"])

    def test_a_hand_the_standard_size_cannot_mend_gets_one_enlarged_try(self):
        """標準の画質の強さを使い切っても崩れた手だけを、最後に 1 回だけ広げて描き直す。直った手には掛けない"""
        strength, wide = phases.WIDE_FIX
        calls = run("stubborn")[0]
        self.assertEqual([(1.0, v) for v in phases.FIXES] + [(wide, strength)], [c[:2] for c in calls][:len(phases.FIXES) + 1])
        self.assertEqual(1, len([c for c in calls if c[0] == wide]), calls)
        self.assertEqual([], [c for c in run("source")[0] if c[0] == wide])

    def test_the_timed_painter_of_the_bench_gets_the_standard_size_too(self):
        """本物の模型の台が包んだ描き手にも、標準の画質の指定が届く（届かないと、アプリと違う時間を測る）"""
        from atelier.bench.continued import Timed

        class Painter:
            def redraw(self, image, on_step=None, max_scale=None):
                return max_scale
        wrapped = phases._Replayed(Timed(Painter()))
        wrapped.draft_scale()
        self.assertEqual(wrapped.redraw("絵"), 1.0)

    def test_the_model_draws_over_the_sharp_enlargement_and_falls_back_without_it(self):
        from atelier.ai.engine import hires_inpaint
        img, mask, seen = Image.new("RGB", (64, 96), (200, 0, 0)), Image.new("L", (64, 96), 255), []

        def run(base, _mask):
            seen.append((base.size, base.getpixel((40, 40))))
            return base
        hires_inpaint(img, mask, run, 1.5, lambda im, size: Image.new("RGB", size, (0, 200, 0)))
        hires_inpaint(img, mask, run, 1.5, lambda im, size: None)   # 拡大の部品を取れない
        self.assertEqual([((96, 144), (0, 200, 0)), ((96, 144), (200, 0, 0))], seen)

    def test_a_hand_the_enlarged_pass_broke_keeps_its_repaired_shape(self):
        calls, bases, _said, out = run("hand")
        self.assertEqual(len([c for c in calls if c[0] is None]), phases.POLISH_TRIES, "広げて描くのは決めた回数だけ")
        self.assertFalse(marked(bases[-1], (210, 80)), "崩れた手を採った")
        self.assertTrue(marked(bases[-1], (128, 90)), polish_of(out))
        self.assertEqual(bases[-1].getpixel((210, 80)), SKIN, "残すと決めた手を変えた")

    def test_nothing_is_taken_when_the_asked_things_are_lost(self):
        _calls, bases, _said, out = run("request")
        self.assertFalse(any(marked(b, (128, 90)) for b in bases))
        self.assertFalse(polish_of(out)["taken"])

    def test_stopping_ends_the_side_pass_too(self):
        def slow(on_step, _said):
            while True:   # 止めると、次の 1 歩で終わる
                threading.Event().wait(0.02)
                on_step(1, 100)

        run(before_polish=slow, stop_at="「下塗り")
        self.assertFalse([t for t in threading.enumerate() if t.name == "source-polish"])

    def test_the_outline_of_a_kept_part_is_not_cut(self):
        """元の絵のまま残す手の輪郭線は、描き込んだ絵の輪郭が 2 画素ずれていても、半分だけ消えない"""
        def hand(shift, inner):
            im = Image.new("RGB", (160, 160), (200, 160, 130))
            box = [50 - shift, 50 - shift, 110 + shift, 110 + shift]
            ImageDraw.Draw(im).ellipse(box, fill=SKIN, outline=(60, 30, 30), width=3)
            if inner:
                ImageDraw.Draw(im).line([65, 80, 95, 80], fill=(60, 30, 30), width=3)
            return im
        old, new = hand(0, True), hand(2, False)
        labels = np.zeros((160, 160), np.int32)
        labels[(np.hypot(*(np.mgrid[:160, :160] - 80)) < 29)] = 1   # 部位分けの境は輪郭線の真ん中
        take, coarser = source_polish.finer_area(old, new, labels)
        self.assertEqual([1], coarser)
        got = np.asarray(source_polish.compose(old, new, take), int)
        rim = np.hypot(*(np.mgrid[:160, :160] - 80)) < 33
        self.assertLessEqual(np.abs(got - np.asarray(old, int))[rim].max(), 8)

    def test_a_part_that_lost_fineness_keeps_the_source(self):
        rng = np.random.default_rng(1)
        a = Image.fromarray(rng.integers(0, 255, (64, 64, 3), dtype=np.uint8))
        soft = a.resize((16, 16)).resize((64, 64))
        labels = np.zeros((64, 64), int)
        labels[:, 32:] = 1
        half = Image.fromarray(np.where(labels[..., None] == 1, np.asarray(soft), np.asarray(a)))
        take, coarser = source_polish.finer_area(a, half, labels)
        self.assertEqual(coarser, [1])
        self.assertTrue(np.array_equal(np.asarray(source_polish.compose(a, soft, take))[:, 40:], np.asarray(a)[:, 40:]))


if __name__ == "__main__":
    unittest.main()
