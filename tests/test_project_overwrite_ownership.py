from pathlib import Path
from unittest.mock import patch
from PIL import Image
from tests.test_proposals import Flow
class FileOwnership(Flow):
    def ready_files(self):
        self.w.feature_tour=lambda *_:None
        other=self.d/"other.png"
        Image.new("RGB",(151,125),(37,58,97)).save(other)
        self.w.open_path(str(other))
        path=self.d/"example.atelier"
        self.w.project_path=str(path)
        self.assertTrue(self.w.save_project(wait=True))
        direct=self.d/"separate.png"
        Image.new("RGB",(103,107),(52,194,21)).save(direct)
        self.w.open_path(str(direct))
        return path,direct
    def test_project_open_after_png_clears_previous_overwrite_destination(self):
        path,direct=self.ready_files()
        before=direct.read_bytes()
        self.w.open_path(str(path))
        self.settle()
        self.assertEqual(self.w.project_path,str(path))
        self.assertEqual(self.color(),(37,58,97))
        got=self.w.source_path
        with patch("atelier.ui.confirm.ask",return_value="yes"):
            self.w.merge_and_overwrite()
        if direct.read_bytes()!=before:
            with Image.open(direct) as im:
                self.fail(f"Unrelated earlier PNG changed: source={Path(got).name}, RGB={im.convert('RGB').getpixel((20,20))}")
        self.assertIsNone(got)
        before_undo=len(self.w.canvas.undo_stack)
        self.w.canvas.undo()
        self.assertLess(len(self.w.canvas.undo_stack),before_undo)
        self.assertEqual(self.w.source_path,str(direct))
        self.assertIsNone(self.w.project_path)
        self.assertEqual(self.color(),(52,194,21))
