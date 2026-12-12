"""Pro モードを、アプリが本当に通る経路（描く側の工程の印に draw_on_layer が付く回）で流して、設計の 3 項目を確かめる試験。

- 線画を置くときに、描いたラフ画とアタリを隠さず薄くする（隠すとキャンバスが白紙に戻って見え、線画を白紙から描くように見えた）
- 工程のレイヤーが無いまま描き終わりの絵が届いた回（途中から続けた回など）は、描き終わりの絵をそのまま置く。
  前の絵を白い紙で覆って道具でなぞり直さない（前は白紙に戻り、なぞり直した絵は描き終わりの絵と大きく違った）
- 止めた回で工程のレイヤーが無いときは、止めた所までの絵を隠したレイヤーに残す（前は何も残らなかった）

test_pro_design.py は道具の経路（印に draw_on_layer が無い工程の絵）を見る。本物の描く側は Pro の工程の絵に必ず
draw_on_layer を付けるので、ここでは本物の phases.draw を偽の模型で流す。
"""
import json
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402


def _window(d: Path, painter):
    from atelier.ai.engine import Studio
    from atelier.app.main_window import Window
    from atelier.app.settings import PRECISE
    from atelier.files.library import Library
    from tests.test_draw import FakeWords
    s = Studio(FakeWords(), painter, d / "out")
    s.way = "phases"
    w = Window(s)
    w.tour_first = lambda *a, **k: False
    w.PRO_TOOL_THREADED = False
    w.choose_way(PRECISE)
    w.size_pick.addItem("64×96 test", (64, 96))
    w.size_pick.setCurrentIndex(w.size_pick.count() - 1)
    w.library = Library(d / "lib")
    w.library_panel.refresh()
    return w


def _previous_picture(w):
    """前に描いた絵（赤い四角）をキャンバスに置く"""
    from atelier.app.window.image_convert import qimage_from_pil
    w.canvas.new_canvas(64, 96)
    im = Image.new("RGBA", (64, 96), "white")
    ImageDraw.Draw(im).rectangle([5, 5, 40, 40], fill=(255, 0, 0, 255))
    w.canvas.layers[0].image = qimage_from_pil(im)
    w.canvas.rebuild()


def _flat(w):
    from atelier.app.window.image_convert import qimage_to_pil
    return np.asarray(qimage_to_pil(w.canvas.flatten()).convert("RGB")).astype(int)


def _near(a, rgb):
    return float((np.abs(a - rgb).sum(2) < 30).mean())


class ProRealPathTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """本物の phases.draw を偽の模型で 1 回流し、工程の印と、線画を置いた直後のレイヤーを記録する（重いので 1 度だけ）"""
        from atelier.ai import phases
        from atelier.ai import phase_tools as pt
        from tests.test_editing import app
        from tests.test_phases import Painter, checks
        cls.qapp = app()
        cls.tmp = TemporaryDirectory()
        d = Path(cls.tmp.name)
        cls.home = mock.patch("atelier.files.paths.HOME", d / "home")
        cls.home.start()
        w = cls.w = _window(d, Painter())
        cls.tags, cls.at_line = [], None
        real_show = w.show_phase_work

        def show(img, tag, **k):
            cls.tags.append((tag.get("layer"), tag.get("tool"), bool(tag.get("draw_on_layer"))))
            got = real_show(img, tag, **k)
            if tag.get("layer") == "線画" and cls.at_line is None:
                cls.at_line = {l.name: (l.visible, round(l.opacity, 2)) for l in w.canvas.layers}
            return got
        w.show_phase_work = show
        C, _ = checks(False)
        real = phases.draw

        def draw(*a, **k):
            return dict(real(*a, **k), complete=True, checked=True, left=[], asked=None)
        with mock.patch.object(w, "check_ai", return_value={"image": True, "reason": ""}), \
             mock.patch.object(w, "_keep_original", lambda x: x), \
             mock.patch.object(w, "offer_two_stage_parts", lambda: None), \
             mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
             mock.patch.object(phases, "draw", draw), \
             mock.patch.object(phases.Checks, "request", staticmethod(C.request)), \
             mock.patch.object(phases.Checks, "body", staticmethod(C.body)), \
             mock.patch.object(phases.Checks, "points", staticmethod(C.points)), \
             mock.patch.object(phases.Checks, "pose", staticmethod(C.pose)), \
             mock.patch.object(phases.Checks, "hands", staticmethod(C.hands)):
            w._draw_now("赤いマフラーの子")
            t = time.time()
            while w.thread is not None and time.time() - t < 180:
                cls.qapp.processEvents()
                time.sleep(0.005)
            cls.qapp.processEvents()

    @classmethod
    def tearDownClass(cls):
        cls.w.dirty = False
        cls.w.close()
        cls.home.stop()
        cls.tmp.cleanup()

    def test_run_finishes_and_is_saved(self):
        self.assertIsNone(self.w.thread, "描く処理が終わらない")
        self.assertEqual(len(self.w.library.items), 1)   # 描き終わった絵はライブラリーに入る
        self.assertEqual(self.w.history.count(), 1)

    def test_phase_order_and_tools(self):
        layers = []
        for layer, tool, _direct in self.tags:
            if not layers or layers[-1][0] != layer:
                layers.append((layer, tool))
        self.assertEqual([x[0] for x in layers], ["ラフ画", "アタリ", "線画", "清書", "塗り"])
        self.assertEqual([x[1] for x in layers], ["pencil", "color_pencil", "pen", "gpen", "brush"])
        self.assertTrue(all(direct for _l, _t, direct in self.tags))   # アプリが本当に通る経路を見ている

    def test_line_art_fades_rough_and_atari_instead_of_hiding(self):
        self.assertIsNotNone(self.at_line)
        self.assertEqual(self.at_line["ラフ画"], (True, 0.15))
        self.assertEqual(self.at_line["アタリ"], (True, 0.4))


class ProFinalWithoutLayersTest(unittest.TestCase):
    def setUp(self):
        from tests.test_draw import FakePainter
        from tests.test_editing import app
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.w = _window(self.d, FakePainter())
        self.w.mode.setCurrentIndex(0)
        _previous_picture(self.w)

        class Job:
            phased = True
        self.w._pro_reset()
        self.w.job = self.w._worker = Job()
        self.w.thread = object()
        self.w.job_kind = "draw"

    def tearDown(self):
        self.w.thread = None
        self.w.dirty = False
        self.w.close()
        self.tmp.cleanup()

    def test_final_is_placed_as_is_without_white_paper(self):
        final = Image.new("RGB", (64, 96), "white")
        ImageDraw.Draw(final).ellipse([10, 10, 54, 86], fill=(30, 120, 220))
        path = self.d / "final.png"
        final.save(path)
        want = _near(np.asarray(final).astype(int), (30, 120, 220))
        self.w.place(str(path))
        queue = getattr(self.w, "_pro_tool_queue", None)
        self.assertFalse(queue is not None and queue.active(), "描き終わりの絵を道具でなぞり直している")
        got = _flat(self.w)
        self.assertLess(float((got.min(2) > 250).mean()), 0.99, "置いた直後に白紙になった")
        self.assertAlmostEqual(_near(got, (30, 120, 220)), want, delta=0.01)
        self.w.canvas.undo()   # 前の絵は元に戻すで戻る
        self.assertGreater(_near(_flat(self.w), (255, 0, 0)), 0.1)

    def test_stop_without_layers_keeps_stopped_picture(self):
        keep = self.d / "keep"
        keep.mkdir()
        pic = Image.new("RGB", (64, 96), "white")
        ImageDraw.Draw(pic).line([(5, 5), (60, 90)], fill="black", width=3)
        pic.save(keep / "rough.png")
        (keep / "progress.json").write_text(json.dumps(
            {"image": str(keep / "rough.png"), "names": ["ラフ画"], "images": [str(keep / "rough.png")],
             "total": 1, "need": 6, "no": 1, "phase": "ラフ画", "step": "ラフ画", "left": []}), encoding="utf-8")
        studio = self.w.studio
        studio.last_phase_keep = str(keep)
        self.w.job_studio = studio
        before = len(self.w.canvas.layers)
        self.assertIsNotNone(self.w._put_stopped_phases())
        names = [l.name for l in self.w.canvas.layers]
        self.assertGreater(len(names), before, names)
        self.assertTrue(any(n.startswith("止めた所までの絵") for n in names), names)


if __name__ == "__main__":
    unittest.main()
