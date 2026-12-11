"""An asynchronous Select finish must not replace a different canvas."""
from threading import Event

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from tests.test_proposals import Flow, SeedPainter


class HeldFinish(SeedPainter):
    def __init__(self):
        super().__init__()
        self.started = Event()
        self.release = Event()

    def refine(self, *args, **kwargs):
        self.started.set()
        if not self.release.wait(10):
            raise RuntimeError("test did not release the selected proposal")
        return super().refine(*args, **kwargs)


class TestSelectAdoptionDocument(Flow):
    painter_class = HeldFinish

    def test_open_another_image_during_finish_does_not_replace_it(self):
        from atelier.app.window.image_convert import qimage_to_pil

        self.painter.output_scale = 0.5
        self.draw()
        box = self.box()
        self.assertGreaterEqual(box.ready(), 2)
        box.list.setCurrentRow(1)
        QTest.mouseClick(box.adopt, Qt.LeftButton)
        try:
            self.until(self.painter.started.is_set)
            other = self.d / "unrelated.png"
            expected = Image.new("RGB", (97, 83), (223, 190, 170))
            expected.save(other)
            self.w.open_path(str(other))
            self.assertEqual(self.color(), (223, 190, 170))
            layers = tuple(self.w.canvas.layers)
            undo = len(self.w.canvas.undo_stack)
        finally:
            self.painter.release.set()
        self.settle()
        self.assertEqual(self.w.canvas.size_px(), expected.size)
        got = qimage_to_pil(self.w.canvas.flatten()).convert("RGB")
        self.assertEqual(got.tobytes(), expected.tobytes())
        self.assertTrue(all(a is b for a, b in zip(self.w.canvas.layers, layers, strict=True)))
        self.assertIsNone(self.w._select_canvas_base())
        self.assertEqual(len(self.w.canvas.undo_stack), undo)
        self.assertEqual(self.w.source_path, str(other))
        finished = [str(self.w.history.item(i).data(Qt.UserRole)) for i in range(self.w.history.count())]
        finished = [path for path in finished if path.endswith("-finish.png")]
        self.assertEqual(len(finished), 1)
        with Image.open(finished[0]) as image:
            self.assertEqual(image.size, self.full)
            self.assertEqual(image.getpixel((20, 20)), (60, 40, 40))
