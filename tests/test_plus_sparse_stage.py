"""Plus must examine its existing fine trace before skipping both ink stages."""
import hashlib
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw
from PySide6.QtCore import QThread

from atelier.ai.finishers import embedded
from atelier.ai.plus_pipeline import Inspection, legacy_trace
from atelier.ai.scene_strokes import composition
from atelier.app.settings import PLUS
from atelier.paint.plus_reveal import ColorReplay, InkTraceReplay
from tests.test_proposals import Flow, choose


class PlusSparseStageTest(Flow):
    def configure(self):
        w = self.w
        guide = Image.new("RGB", (512, 512), "white")
        ImageDraw.Draw(guide).line([(249, 256), (256, 248), (263, 256)], fill="#111111", width=3)
        self.assertEqual(hashlib.sha256(guide.tobytes()).hexdigest(),
                         "f05e5367aa02d74a3637056b575810a1f316e1089da199a5821ca3c4f221493c")
        self.assertEqual(composition(guide, detail=True)[0], [])
        _, source_paths = legacy_trace(guide, "gpen")
        self.assertEqual(len(source_paths), 1)
        self.assertGreater(len(source_paths[0]["points"]), 1)
        choose(w, PLUS)
        w.feature_tour = lambda *_: None
        self.painter.paint = lambda *_args, **_kwargs: guide.copy()
        w.size_pick.addItem("512x512", guide.size)
        w.size_pick.setCurrentIndex(w.size_pick.count()-1)
        orig = w.show_phase_work
        observed = []

        def capture(image, tag):
            orig(image, tag)
            player = w._player()
            observed.append((tag["layer"], type(player._replay), player.active(),
                             QThread.currentThread() == self.qapp.thread(), len(w.batch)))

        w.show_phase_work = capture
        return guide, observed

    def test_sparse_picture_uses_both_ink_stages_and_saves_unchanged(self):
        guide, observed = self.configure()
        with patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("fixture",))) as qc:
            self.draw("minimal subject")
        self.assertEqual(observed, [("構図ラフ", InkTraceReplay, True, True, 0),
                                    ("アタリ", InkTraceReplay, True, True, 0),
                                    ("線画", InkTraceReplay, True, True, 0),
                                    ("清書", InkTraceReplay, True, True, 0),
                                    ("塗り", ColorReplay, True, True, 0),
                                    ("影", ColorReplay, True, True, 0),
                                    ("明暗", ColorReplay, True, True, 0),
                                    ("ハイライト", ColorReplay, True, True, 0),
                                    ("仕上げ", ColorReplay, True, True, 0)])
        self.assertEqual(qc.call_count, 1)
        path, = self.w.batch
        data = embedded(path)
        self.assertEqual([x["phase"] for x in data["phases"]],
                         ["生成した下敷き", "下絵なぞり・構図ラフ", "下絵なぞり・アタリ", "下絵なぞり・線画", "下絵なぞり・清書", "下絵なぞり・塗り",
                          "下絵なぞり・影", "下絵なぞり・明暗", "下絵なぞり・ハイライト",
                          "下絵なぞり・仕上げ", "指示と崩れの確認", "仕上がりの確認"])
        with Image.open(path) as out:
            self.assertEqual(out.convert("RGB").tobytes(), guide.tobytes())

    def test_stop_during_first_ink_never_enters_cleanup_or_color(self):
        from atelier.ai.engine import STOP
        self.addCleanup(STOP.clear)
        _, observed = self.configure()
        with patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("fixture",))):
            self.start("minimal subject")
            self.until(lambda: bool(observed))
            self.w.stop()
            self.until(lambda: not any(t.isRunning() for t, *_ in getattr(self.w, "_zombies", ())))
        # 初めに描く段はラフ画（Pro と同じ工程の順）。止めたら線画にも塗りにも進まない
        self.assertEqual(observed, [("構図ラフ", InkTraceReplay, True, True, 0)])
        self.assertFalse(self.w.batch)
        self.assertFalse(self.w._player().active())
        self.assertFalse(list(self.w.studio.out.glob("20*/*.png")))
