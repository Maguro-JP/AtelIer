"""AI モードの描く流れ（atelier/ai/engine.py）と、それを裏で回す仕事（atelier/app/window/jobs.py）の見直しで直した所の試験。

- 止めたあとすぐ次を頼むと、前の回の止める旗が消えて前の回が最後まで描き続け、次の回が待たされた
- 止めた・落ちた回の禁止ワードと効きの強さが描き手に残り、次の頼みに頼んでいない言葉が渡った
- 直しの途中で止めても「直しで落ちました」として続けていた
- 2 段で描くとき、1 つの模型の部品（直し・ラフ・描き重ね）が模型をメモリに残していた
- 直しの回ごとに同じ絵を同じ検品で 2 度測っていた
絵の模型は偽物に替え、流れだけを確かめる。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from atelier.ai import engine  # noqa: E402
from atelier.ai.engine import Stopped, Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402


def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class NegWords(FakeWords):
    """「帽子なし」のように打ち消した物がある頼み"""

    def to_prompt(self, text, tags=True):
        self.negative = ["hat"]
        self.untranslated = []
        return "1girl"


class BrokenPainter(FakePainter):
    guidance = 5.0
    avoid = ""

    def paint(self, prompt, seed, on_step=None, **kw):
        self.seen_avoid = self.avoid
        raise RuntimeError("描く途中で落ちた")


def readable(left_word="x"):
    """頼んだ物の検品と崩れの検品を、いつも 1 件の崩れを返す偽物にする"""
    calls = []

    def req_check(img, prompt):
        calls.append(img)
        return {"readable": True, "missing": [left_word], "people": [], "body": []}
    patches = [
        mock.patch("atelier.qc.request_check.check", side_effect=req_check),
        mock.patch("atelier.qc.request_check.summary", return_value=""),
        mock.patch("atelier.qc.request_check.counted_extras", return_value=[]),
        mock.patch("atelier.qc.sanity.check", return_value={"readable": True, "bad": [], "avoid": []}),
        mock.patch("atelier.qc.sanity.summary", return_value=""),
    ]
    return calls, patches


class StopFlagTest(unittest.TestCase):
    def setUp(self):
        app()
        engine.STOP.clear()

    def tearDown(self):
        engine.STOP.clear()

    def test_new_job_keeps_stop_for_previous_run_still_cleaning_up(self):
        from atelier.app.window import jobs
        with TemporaryDirectory() as d:
            studio = Studio(FakeWords(), FakePainter(), Path(d))
            engine.WORK.acquire()   # 止めた前の回が、まだ後片付け中
            try:
                engine.STOP.set()   # 利用者が「止める」を押した
                job = jobs.Job(studio, "次の頼み", 1)
                self.assertTrue(engine.STOP.is_set(), "次の頼みを作っただけで、後片付け中の前の回の止める旗が消えた")
            finally:
                engine.WORK.release()
            ran = []
            jobs.guarded(job, lambda: ran.append(engine.STOP.is_set()))
            self.assertEqual(ran, [False], "前の回が終わったあと、次の回が旗を戻して描き始めていない")

    def test_stop_pressed_while_waiting_stops_the_waiting_job(self):
        from atelier.app.window import jobs
        with TemporaryDirectory() as d:
            studio = Studio(FakeWords(), FakePainter(), Path(d))
            engine.WORK.acquire()
            try:
                engine.STOP.set()
                job = jobs.Job(studio, "次の頼み", 1)
                engine.STOP.set()   # 待っている間に、もう一度「止める」
            finally:
                engine.WORK.release()
            failed, ran = [], []
            job.failed.connect(failed.append)
            jobs.guarded(job, lambda: ran.append(1))
            self.assertEqual(ran, [], "待っている間に止めたのに描き始めた")
            self.assertEqual(failed, ["止めました"])

    def test_idle_job_clears_flag_at_once(self):
        from atelier.app.window import jobs
        with TemporaryDirectory() as d:
            engine.STOP.set()
            jobs.Job(Studio(FakeWords(), FakePainter(), Path(d)), "頼み", 1)
            self.assertFalse(engine.STOP.is_set())


class DrawStateTest(unittest.TestCase):
    def setUp(self):
        engine.STOP.clear()

    def test_avoid_and_guidance_return_after_failed_draw(self):
        with TemporaryDirectory() as d:
            p = BrokenPainter()
            studio = Studio(NegWords(), p, Path(d))
            with mock.patch("atelier.words.learning.adjust", side_effect=lambda pr, m: (pr, False, False)), \
                    mock.patch("atelier.words.learning.guidance", return_value=9.0):
                with self.assertRaises(RuntimeError):
                    studio.draw("帽子なしの子", 3)
            self.assertEqual(p.seen_avoid, "hat")   # 描く間は打ち消しを描かない物に入れている
            self.assertEqual(p.avoid, "", "落ちた回の禁止ワードが描き手に残った（次の頼みに頼んでいない言葉が渡る）")
            self.assertEqual(p.guidance, 5.0, "落ちた回の効きの強さが描き手に残った")

    def test_stop_inside_fix_is_not_swallowed(self):
        with TemporaryDirectory() as d:
            studio = Studio(FakeWords(), FakePainter(), Path(d))
            _calls, patches = readable()
            for x in patches:
                x.start()
            self.addCleanup(lambda: [x.stop() for x in patches])
            with mock.patch.object(Studio, "_fix_hands", side_effect=Stopped("止めました")), \
                    mock.patch.object(Studio, "_fix_found", side_effect=AssertionError("止めたのに次の直しへ進んだ")):
                with self.assertRaises(Stopped):
                    studio.draw("a girl", 1)

    def test_stop_inside_check_is_not_swallowed(self):
        """検品の途中で止めたら、描く流れ全体が止まる（「直しで落ちました」として続けない）"""
        with TemporaryDirectory() as d:
            studio = Studio(FakeWords(), FakePainter(), Path(d))
            studio.way = "one"
            with mock.patch("atelier.qc.request_check.check", side_effect=Stopped("止めました")), \
                    mock.patch("atelier.ai.director.slack", return_value={"bad": []}):
                with self.assertRaises(Stopped):
                    studio.draw("a girl", 1)

    def test_same_image_is_not_checked_twice(self):
        from PIL import Image
        with TemporaryDirectory() as d:
            studio = Studio(FakeWords(), FakePainter(), Path(d))
            calls, patches = readable()
            for x in patches:
                x.start()
            self.addCleanup(lambda: [x.stop() for x in patches])

            def fix_hands(self, image, prompt, seed, say):
                self.hand_rounds = [{"round": 0, "bad": []}]
                return Image.new("RGB", image.size, (seed % 250, 0, 0))   # 直した新しい絵
            # 細かい頼みを 1 つの模型で描く流れ（速い流れは 1 回で終えるので、直しの回が続く流れで見る）
            studio.way = "one"
            with mock.patch.object(Studio, "_fix_hands", fix_hands), \
                    mock.patch.object(Studio, "_fix_found", lambda self, image, *a: image), \
                    mock.patch("atelier.models.favorites.precise", return_value=True), \
                    mock.patch("atelier.ai.director.slack", return_value={"bad": []}):
                studio.draw("a girl", 1)
            ids = [id(c) for c in calls]
            self.assertGreater(len(set(ids)), 2, "直しの回が回っていない")
            twice = [i for i in set(ids) if ids.count(i) > 1]
            self.assertEqual(twice, [], f"同じ絵を同じ検品で 2 度測った（{len(calls)} 回測って、絵は {len(set(ids))} 枚）")

    def test_hand_flaw_left_by_fix_survives_into_next_round(self):
        from PIL import Image
        with TemporaryDirectory() as d:
            studio = Studio(FakeWords(), FakePainter(), Path(d))
            studio.way = "one"
            calls = {"n": 0}

            def req_check(img, prompt):
                calls["n"] += 1
                if calls["n"] == 1:   # 1 回目だけ頼んだ物の崩れがあり、直しの工程に入る
                    return {"readable": True, "missing": ["red scarf"], "extra": [], "people": [], "body": [], "read": {}}
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": [], "read": {}}

            def fix_hands(self, image, prompt, seed, say):
                self.hand_rounds = [{"round": 0, "bad": ["手 1: 指が 4 本"]}]   # 直しても手の崩れが 1 件残った
                return Image.new("RGB", image.size, (10, 20, 30))              # 直した新しい絵
            with mock.patch("atelier.qc.request_check.check", side_effect=req_check), \
                    mock.patch("atelier.qc.request_check.summary", return_value=""), \
                    mock.patch("atelier.qc.sanity.check", return_value={"readable": True, "bad": [], "avoid": []}), \
                    mock.patch("atelier.qc.sanity.summary", return_value=""), \
                    mock.patch.object(Studio, "_fix_hands", fix_hands), \
                    mock.patch.object(Studio, "_fix_found", lambda self, image, *a: image), \
                    mock.patch("atelier.models.favorites.precise", return_value=True), \
                    mock.patch("atelier.ai.director.slack", return_value={"bad": []}):
                _prompt, path = studio.draw("a girl", 1)
            from atelier.ai import finishers
            side = finishers.sidecar(path)
            self.assertGreaterEqual(len(side["redraws"]), 2, "直しの回が続いていない")
            self.assertIn("手 1: 指が 4 本", side["redraws"][1]["bad"],
                          "手の直しの残り崩れが、次の回で使い回したときに消えた")
            self.assertFalse(side["passed"], "手の崩れが残ったのに合格で保存された")

    def test_rejected_fix_does_not_measure_same_image_again(self):
        with TemporaryDirectory() as d:
            studio = Studio(FakeWords(), FakePainter(), Path(d))
            calls, patches = readable()
            for x in patches:
                x.start()
            self.addCleanup(lambda: [x.stop() for x in patches])

            def fix_hands(self, image, prompt, seed, say):   # 直しが形を壊したので戻した（絵は同じ物のまま）
                self.hand_rounds = [{"round": 0, "bad": []}]
                return image
            studio.way = "one"
            with mock.patch.object(Studio, "_fix_hands", fix_hands), \
                    mock.patch.object(Studio, "_fix_found", lambda self, image, *a: image), \
                    mock.patch("atelier.models.favorites.precise", return_value=True), \
                    mock.patch("atelier.ai.director.slack", return_value={"bad": []}):
                _prompt, path = studio.draw("a girl", 1)
            from atelier.ai import finishers
            rounds = len(finishers.sidecar(path)["redraws"])
            self.assertGreater(rounds, 1)
            # 直したあとの検品は回ごとに 1 回（直したら確かめる）。前は回の頭でも同じ絵を測り直し、回の数の 2 倍測っていた
            self.assertLessEqual(len(calls), rounds + 1, f"{rounds} 回の直しで同じ絵を {len(calls)} 回測った")

    def test_rejected_hand_fix_does_not_measure_same_image_again(self):
        from PIL import Image
        with TemporaryDirectory() as d:
            p = engine.Painter("cagliostrolab/animagine-xl-4.0")
            studio = Studio(FakeWords(), p, Path(d))
            bad = {"readable": True, "bad": ["手 1: 指が多い"], "hands": [{"box": [10, 10, 40, 40], "seen": True, "bad": ["指が多い"]}]}
            tried = []
            with mock.patch.dict(os.environ, {"ATELIER_CHECK": "on"}), \
                    mock.patch("atelier.qc.hand_check.check", return_value=bad) as hc, \
                    mock.patch.object(engine, "flaws", return_value=["塗りつぶした"]), \
                    mock.patch("atelier.ai.phase_tools.on_subject_regions", side_effect=lambda im, r: r), \
                    mock.patch.object(p, "redraw", side_effect=lambda pr, seed, im, mask, strength: tried.append(seed) or im.copy()):
                studio._fix_hands(Image.new("RGB", (64, 64)), "1girl", 7, lambda m: None)
            self.assertGreater(len(tried), 1, "直しを繰り返していない")
            self.assertEqual(hc.call_count, 1, f"直しを戻して同じままの絵を {hc.call_count} 回測った")

    def test_hand_check_memo_and_inspect_reuse(self):
        from PIL import Image
        with TemporaryDirectory() as d:
            studio = Studio(FakeWords(), FakePainter(), Path(d))
            img = Image.new("RGB", (8, 8))
            res = {"readable": True, "bad": [], "hands": []}
            with mock.patch("atelier.qc.hand_check.check", return_value=res) as hc:
                self.assertIs(studio._hand_check(img, "p"), res)
                path = Path(d) / "a.png"
                img.save(path)
                with mock.patch("atelier.ai.finishers.write_record"):
                    studio._inspect(path, lambda m: None, image=img)
                self.assertEqual(hc.call_count, 1, "描く流れで測った絵を、描き終えたあとにもう一度測った")
                self.assertIs(studio.last_check, res)
                self.assertEqual(studio._hand_memo, [], "渡した絵を覚えたままメモリに残した")


class PainterStateTest(unittest.TestCase):
    def test_failed_placement_does_not_keep_half_loaded_model(self):
        p = engine.Painter("fake")
        with mock.patch.object(engine.Painter, "memory_guard", return_value=None), \
                mock.patch.object(engine.Painter, "_read", return_value=object()), \
                mock.patch.object(engine, "use_vpred", return_value=True), \
                mock.patch.object(engine.Painter, "_place", side_effect=RuntimeError("GPU へ載せられない")):
            with self.assertRaises(RuntimeError):
                p.load()
        self.assertIsNone(p._pipe, "置き方の途中で落ちた模型を持ったままにした（次の頼みがそれを使い回す）")

    def test_disk_offload_is_only_for_that_request(self):
        class Fake:
            offload = ""
            low_memory = False

            def unload(self):
                pass
        f = Fake()

        def run():
            if f.offload != "disk":
                raise MemoryError("out of memory")
            return "絵"
        self.assertEqual(engine.memory_retry(f, run), "絵")
        self.assertEqual(f.offload, "", "一度足りなくなったあと、次に読むときもずっとディスクから読む遅い形のままになった")


class TwoStageTest(unittest.TestCase):
    def test_two_stage_unloads_every_part_of_single_model(self):
        from PIL import Image

        class Loaded(FakePainter):
            unloaded = 0
            stop = False

            def unload(self):
                self.unloaded += 1

        class M:
            def __init__(self, n):
                self.name = self.repo = n
        with TemporaryDirectory() as d:
            p = Loaded()
            studio = Studio(FakeWords(), p, Path(d))
            pic = Path(d) / "x.png"
            Image.new("RGB", (8, 8)).save(pic)
            with mock.patch("atelier.ai.two_stage.run_stages", return_value=pic), \
                    mock.patch("atelier.ai.two_stage.read_result", return_value={"passed": True, "bad": [], "missing": []}):
                studio._draw_two("a girl", 1, (M("c"), M("r")), "", None, lambda m: None, {})
            self.assertEqual(p.unloaded, 1, "2 段で描く前に、1 つの模型の部品を全部降ろしていない")


if __name__ == "__main__":
    unittest.main()
