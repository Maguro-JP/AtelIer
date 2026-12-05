"""Pro モードの最初の工程（サムネイル）より後は高画質で描く（利用者の指示「サムネイル以降は高画質にしろ」、2026-12-05）。

描き重ね（refine）と囲みの直し（redraw）は、diffusers が int(渡した歩数 × 強さ) しか回さない。前は渡した歩数が設定の
歩数のままで、そのうえアタリ 0.5・線画 0.8 の割合で歩数を割っていたので、設定 15 歩の本物の回でアタリは 3 歩、線画は 5 歩、
下塗りは 7 歩しか回っていなかった。ここでは、最初の工程より後の模型の呼び出しはどれも回る歩数が設定の歩数以上であること、
AI モード・赤ペン・加工の歩数は前と同じであること、例外で抜けても Painter の歩数と印が戻ること、
呼び出しの回数が前と同じであることを確かめる"""
import inspect
import math
import sys
import types
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from PIL import Image, ImageChops, ImageDraw

from atelier.ai import engine, phases
from atelier.ai import phase_tools as pt

SET = 15


def run_steps(painter, strength):
    """engine の式で、その呼び出しで実際に回る歩数（diffusers と同じく int(渡した歩数 × 強さ)）"""
    f = getattr(engine, "denoise_steps", None)
    if f is not None:
        n = f(painter.steps, strength, getattr(painter, "full_steps", False))
    else:   # 前の版の式
        n = max(painter.steps, math.ceil(1 / strength)) if strength > 0 else painter.steps
    return int(n * strength)


def phase_now():
    """呼び出し元の draw の主ループの工程の番号（主ループの外なら None）"""
    fr = inspect.currentframe()
    while fr is not None:
        if fr.f_code.co_name == "draw" and "plan" in fr.f_locals and "i" in fr.f_locals:
            return fr.f_locals["i"]
        fr = fr.f_back
    return None


def person(size):
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.ellipse([w * .38, h * .05, w * .62, h * .25], fill=(200, 160, 140), outline=(20, 20, 20))
    d.rectangle([w * .36, h * .26, w * .64, h * .62], fill=(70, 90, 160), outline=(20, 20, 20))
    d.rectangle([w * .38, h * .62, w * .48, h * .95], fill=(60, 60, 60), outline=(20, 20, 20))
    d.rectangle([w * .52, h * .62, w * .62, h * .95], fill=(60, 60, 60), outline=(20, 20, 20))
    return im


class CountingPainter:
    """模型の呼び出しごとに (工程, 呼び出し, 回る歩数, 渡された大きさ) を残す偽の描き手"""
    model = "fake"
    steps = SET
    stop = False

    def __init__(self, abilities=(True, True), boom_at=None):
        self.abilities = abilities
        self.calls = []
        self.redraw_ok = 0
        self.boom_at = boom_at

    def ready(self):
        return True

    def _rec(self, op, run, size):
        self.calls.append((phase_now(), op, run, tuple(size)))
        if self.boom_at is not None and len(self.calls) >= self.boom_at:
            raise RuntimeError("偽の描き手が落ちました")

    def paint(self, prompt, seed, on_step=None, **kw):
        size = kw.get("size") or (64, 96)
        self._rec("paint" if kw.get("base") is None else "paint+base", self.steps, size)
        im = person(size)
        return ImageChops.add(im, im.point(lambda _v: seed % 17))

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        self._rec("refine", run_steps(self, strength), image.size)
        im = image.convert("RGB")
        return ImageChops.add(im, im.point(lambda _v: 2 + seed % 5))

    def redraw(self, prompt, seed, image, mask, strength=0.45, on_step=None, **kw):
        self._rec("redraw", run_steps(self, strength), image.size)
        if phase_now() is not None:
            self.redraw_ok += 1
        im = image.convert("RGB")
        return ImageChops.add(im, im.point(lambda _v: 6 + seed % 7))


HAND_BAD = {"readable": True, "bad": ["手 1: 指が 6 本"], "feet": [], "faces": [],
            "hands": [{"box": [20, 40, 40, 60], "bad": ["指が 6 本"], "seen": True}]}
HAND_OK = {"readable": True, "bad": [], "hands": [], "feet": [], "faces": []}


def checks_for(painter, shrink=False):
    """手の崩れは囲みの直しが 2 回済むまで残る。shrink で仕上げの「縮めて見る」の直しも起こす"""
    class C:
        failures = []

        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

        @staticmethod
        def body(image, prompt, tags=None):
            return {"readable": True, "bad": [], "avoid": []}

        @staticmethod
        def points(image):
            w, h = image.size
            return {"readable": True, "points": {"left_eye": (w * .45, h * .14), "right_eye": (w * .55, h * .14),
                                                 "nose": (w * .5, h * .18), "left_shoulder": (w * .38, h * .27),
                                                 "right_shoulder": (w * .62, h * .27)}}

        @staticmethod
        def pose(image):
            return {"readable": True, "bad": [], "map": image}

        @staticmethod
        def hands(image, prompt):
            return dict(HAND_BAD) if painter.redraw_ok < 2 else dict(HAND_OK)
    return C


def run(painter, shrink=False):
    with TemporaryDirectory() as d, \
            mock.patch.object(pt, "shrink_view", (lambda _im: {"readable": True, "contrast": 0.0}) if shrink else pt.shrink_view):
        return phases.draw(painter, "1girl, standing", 5, (64, 96), Path(d) / "k", say=lambda _m: None, checks=checks_for(painter))


class ProStepsTest(unittest.TestCase):
    def check_after_thumbnail(self, painter):
        late = [c for c in painter.calls if c[0] is not None and c[0] >= 2]
        self.assertTrue(late, painter.calls)
        low = [c for c in late if c[2] < SET]
        self.assertEqual(low, [], f"最初の工程より後で、設定 {SET} 歩より少なく回る呼び出し: {low}")
        # 描く大きさは仕上がりの大きさのまま（小さく描いて広げない）
        self.assertTrue(all(c[3] == (64, 96) for c in painter.calls), painter.calls)
        # 下描き・線画・下塗りの描き重ねと、アタリの囲みの直しが全部入っている（どれかが抜けると上の確かめが空振りする）
        ops = {(c[0], c[1]) for c in late}
        self.assertIn((2, "refine"), ops)
        self.assertIn((2, "redraw"), ops)
        self.assertIn((3, "refine"), ops)
        self.assertIn((4, "refine"), ops)

    def test_every_model_call_after_the_thumbnail_runs_the_set_steps(self):
        painter = CountingPainter()
        run(painter)
        self.check_after_thumbnail(painter)

    def test_finish_mends_run_the_set_steps(self):
        painter = CountingPainter()
        run(painter, shrink=True)
        self.check_after_thumbnail(painter)

    def test_line_following_paint_runs_the_set_steps(self):
        # 描き重ね（refine）を持たない模型は、線に沿って描く描き方（paint に base を渡す）で描く。そちらも歩数を割らない
        class NoRefine(CountingPainter):
            refine = property(lambda self: (_ for _ in ()).throw(AttributeError("refine")))
        painter = NoRefine()
        self.assertFalse(hasattr(painter, "refine"))
        run(painter)
        late = [c for c in painter.calls if c[0] is not None and c[0] >= 2]
        self.assertIn("paint+base", {c[1] for c in late}, painter.calls)
        self.assertEqual([c for c in late if c[2] < SET], [], painter.calls)

    def test_thumbnail_may_stay_light(self):
        # 最初の工程の割合は軽いままでよい（高画質にするのはサムネイルより後）
        self.assertLessEqual(phases.EARLY_STEPS, 1.0)

    def test_model_call_counts_are_unchanged(self):
        # 呼び出しの回数（描く回数・直しの回数）は前の版（0.1.133）と同じ。歩数を増やしても、描く回数や直しの回数は増やさない
        painter = CountingPainter()
        run(painter)
        got = Counter((c[0], c[1]) for c in painter.calls)
        self.assertEqual(dict(got), {(1, "paint"): 1, (2, "refine"): 4, (2, "redraw"): 2, (3, "refine"): 1, (4, "refine"): 1})

    def test_steps_and_flag_come_back_after_a_crash(self):
        for boom in (2, 5, 8):
            painter = CountingPainter(boom_at=boom)
            with self.assertRaises(RuntimeError):
                run(painter)
            self.assertEqual(painter.steps, SET)
            self.assertFalse(getattr(painter, "full_steps", False), boom)
            self.assertNotIn("full_steps", vars(painter), boom)   # 持っていなかった描き手に印を残さない

    def test_real_painter_flag_comes_back_after_a_crash(self):
        painter = engine.Painter(steps=SET)
        calls = []

        def boom(*_a, **_k):
            calls.append(getattr(painter, "full_steps", None))
            raise RuntimeError("落ちました")
        painter.paint = boom
        painter.refine = boom
        painter.redraw = boom
        painter.abilities = (True, True)
        with self.assertRaises(RuntimeError):
            run(painter)
        self.assertTrue(calls)
        self.assertEqual(painter.steps, SET)
        self.assertIs(painter.full_steps, False)


class DenoiseStepsTest(unittest.TestCase):
    """engine.denoise_steps: 印が無ければ前の式のまま（AI モード・赤ペン・加工の歩数を変えない）。
    印があれば int(渡す歩数 × 強さ) が設定の歩数以上になる"""

    def test_default_is_the_old_formula(self):
        for s in (2, 4, 8, 15, 20, 24, 28, 40):
            for k in range(1, 101):
                strength = k / 100
                old = max(s, math.ceil(1 / strength))
                self.assertEqual(engine.denoise_steps(s, strength), old, (s, strength))
                self.assertEqual(engine.denoise_steps(s, strength, False), old, (s, strength))
        self.assertEqual(engine.denoise_steps(15, 0), 15)

    def test_full_runs_at_least_the_set_steps(self):
        for s in (2, 4, 8, 15, 20, 24, 28, 40):
            for k in range(1, 101):
                strength = k / 100
                n = engine.denoise_steps(s, strength, True)
                self.assertGreaterEqual(int(n * strength), s, (s, strength, n))
                if n > max(s, math.ceil(1 / strength)):   # 前の式より増やした分は、1 つ減らすと設定の歩数に届かない数まで（余分に増やさない）
                    self.assertLess(int((n - 1) * strength), s, (s, strength, n))
        self.assertEqual(engine.denoise_steps(21, 0.35, True), 60)   # ceil(21 / 0.35) は小数で 61 になるが、60 で 21 歩回る
        self.assertEqual(engine.denoise_steps(15, 1.0, True), 15)


class FakeTorch(types.ModuleType):
    class Generator:
        def __init__(self, *_a):
            pass

        def manual_seed(self, _s):
            return self


class EngineCallsTest(unittest.TestCase):
    """Painter._refine と Painter._redraw が、印に合わせて num_inference_steps を渡し、途中の報告の数が回る歩数と合うこと"""

    def setUp(self):
        self.got = []
        got = self.got

        class Pipe:
            def __init__(self):
                self.components = {}

            def __call__(self, image=None, width=None, height=None, **kw):
                got.append(kw)
                cb = kw.get("callback_on_step_end")
                n = int(kw["num_inference_steps"] * kw["strength"])
                for i in range(n):
                    cb(self, i, None, {})
                return types.SimpleNamespace(images=[image])

            @classmethod
            def from_pipe(cls, _pipe):
                return cls()
        fake_diffusers = types.ModuleType("diffusers")
        fake_diffusers.AutoPipelineForImage2Image = Pipe
        fake_diffusers.AutoPipelineForInpainting = Pipe
        self.mods = mock.patch.dict(sys.modules, {"torch": FakeTorch("torch"), "diffusers": fake_diffusers})
        self.mods.start()
        self.painter = engine.Painter(steps=SET)
        self.painter.load = lambda *_a: Pipe()
        self.painter.clear_extras = lambda *_a, **_k: None
        self.painter.lighten = lambda *_a, **_k: None
        self.painter.redraw_scale = lambda *_a, **_k: 1.0
        self.painter._use_reference = lambda *_a, **_k: None

    def tearDown(self):
        self.mods.stop()

    def call(self, op, full):
        img = Image.new("RGB", (64, 64), "white")
        seen = []
        self.painter.full_steps = full
        if op == "refine":
            self.painter._refine("1girl", 1, img, 0.45, lambda i, n: seen.append((i, n)), None)
        else:
            mask = Image.new("L", (64, 64), 0)
            ImageDraw.Draw(mask).rectangle([10, 10, 30, 30], fill=255)
            self.painter._redraw("1girl", 1, img, mask, 0.45, lambda i, n: seen.append((i, n)))
        kw = self.got[-1]
        return kw["num_inference_steps"], seen

    def test_refine_and_redraw(self):
        for op in ("refine", "redraw"):
            n, seen = self.call(op, False)
            self.assertEqual(n, SET, op)   # 印が無ければ前と同じ（15 歩を渡して 6 歩回る）
            n, seen = self.call(op, True)
            self.assertEqual(n, math.ceil(SET / 0.45), op)
            self.assertEqual(int(n * 0.45), SET, op)
            self.assertEqual(seen[-1], (SET, SET), op)   # 「描いています（i/n）」の n が回る歩数と合う


if __name__ == "__main__":
    unittest.main()
