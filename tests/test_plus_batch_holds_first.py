"""Qt: a ten-image Plus request must leave its first selected PNG on canvas."""
import hashlib
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw
from PySide6.QtTest import QTest

from atelier.ai.plus_pipeline import Inspection
from atelier.app.settings import PLUS
from tests.test_proposals import Flow, choose


class PlusBatch(Flow):
    def test_one_batch_saves_ten_distinct_outputs_and_displays_the_selected_first(self):
        w = self.w
        choose(w, PLUS)
        w.feature_tour = lambda *a: None
        w.ai_panel.set_count(10)
        w.size_pick.addItem("batch", (84, 108))
        w.size_pick.setCurrentIndex(w.size_pick.count() - 1)
        w._ok_batch = lambda: True
        outputs = {}
        def paint(_words, seed, **_):
            im = Image.new("RGB", (84, 108), "white")
            g = ImageDraw.Draw(im)
            offset = 40 if (seed-100) & 1 else 0
            g.rectangle((5+offset, 12, 36+offset, 95), fill=(44+(seed-100)*8, 75, 192), outline="black", width=2)
            g.line((10+offset, 85, 30+offset, 22), fill="white", width=3)
            outputs[seed] = im
            return im.copy()
        self.painter.paint = paint
        with patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("fixture",))):
            self.start("still life")
            for step in range(90000):
                QTest.qWait(1)
                player = getattr(w, "_phase_player", None)
                if player and player.active():
                    for _ in range(14):
                        if player.active():
                            player._tick()
                if w.thread is None:
                    break
            self.assertIsNone(w.thread, ("batch did not settle", len(outputs), getattr(w, "batch", None), self.said[-8:]))
        self.assertEqual(len(w.batch), 10, self.said[-10:])
        self.assertEqual(len({str(p) for p in w.batch}), 10)
        self.assertEqual(len({hashlib.sha256(Path(p).read_bytes()).digest() for p in w.batch}), 10)
        self.assertEqual(len(outputs), 10)
        self.assertTrue(any("10 枚保存しました" in s for s in self.said), self.said[-6:])
        active = w.history.currentItem()
        from PySide6.QtCore import Qt
        self.assertEqual(active.data(Qt.UserRole), w.batch[0], "the first saved image is selected")
        from atelier.app.window.image_convert import qimage_to_pil
        frame = qimage_to_pil(w.canvas.flatten()).convert("RGB")
        with Image.open(w.batch[0]) as image:
            expected = image.convert("RGB")
        print("selected/canvas:", w.batch[0], "center-left", frame.getpixel((10,45)), "center-right", frame.getpixel((70,45)), "expected", expected.getpixel((10,45)), expected.getpixel((70,45)))
        self.assertEqual(frame.tobytes(), expected.tobytes(), "the selected first image differs from visible canvas")
        self.assertEqual(str(w.work_key), w.batch[0])
        # Pro/Plus layer display names may carry a review annotation.
        # This test still requires all three separately editable layers
        # and the exact first PNG pixels; a plain PNG cannot pass.
        names = [layer.name for layer in w.canvas.layers]
        kinds = {name.removesuffix("（検品を通っていない）") for name in names}
        self.assertTrue({"線画", "清書", "塗り"} <= kinds, names)
        all_paths = {w.history.item(i).data(Qt.UserRole): w.history.item(i) for i in range(w.history.count())}
        for path in (w.batch[-1], w.batch[0]):
            w.history.itemClicked.emit(all_paths[path])
            live = qimage_to_pil(w.canvas.flatten()).convert("RGB")
            with Image.open(path) as saved:
                self.assertEqual(live.tobytes(), saved.convert("RGB").tobytes())

