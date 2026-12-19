"""作業ファイルの読込が、後から開いた画像・新規キャンバスより遅く終わっても、後の操作を置き換えない（#505）"""
import threading
from PIL import Image
from atelier.files import project_file as project
from tests.test_proposals import Flow


class LateProjectLoad(Flow):
    def ready(self):
        self.w.feature_tour = lambda *_: None
        a_png = self.d / "a.png"
        Image.new("RGB", (151, 125), (37, 58, 97)).save(a_png)
        self.w.open_path(str(a_png))
        path = self.d / "a.atelier"
        self.w.project_path = str(path)
        self.assertTrue(self.w.save_project(wait=True))
        b = self.d / "b.png"
        Image.new("RGB", (103, 107), (52, 194, 21)).save(b)
        return path, b

    def open_slow(self, path):
        gate = threading.Event()
        read = project.read

        def slow(p):
            gate.wait(10)
            return read(p)
        project.read = slow
        self.addCleanup(setattr, project, "read", read)
        self.w.open_path(str(path))
        return gate

    def test_png_opened_during_project_load_stays(self):
        path, b = self.ready()
        gate = self.open_slow(path)
        self.w.open_path(str(b))
        gate.set()
        self.settle()
        self.assertEqual(self.color(), (52, 194, 21))
        self.assertEqual(self.w.source_path, str(b))
        self.assertIsNone(self.w.project_path)

    def test_new_canvas_during_project_load_stays(self):
        path, _b = self.ready()
        gate = self.open_slow(path)
        self.w.new_blank(64, 80)
        gate.set()
        self.settle()
        self.assertEqual(self.color(), (255, 255, 255))
        self.assertIsNone(self.w.project_path)
        self.assertIsNone(self.w.source_path)
        self.assertEqual(self.w.canvas.layers[0].image.width(), 64)

    def test_project_load_alone_still_applies(self):
        path, b = self.ready()
        self.w.open_path(str(b))
        self.w.open_path(str(path))
        self.settle()
        self.assertEqual(self.color(), (37, 58, 97))
        self.assertEqual(self.w.project_path, str(path))
