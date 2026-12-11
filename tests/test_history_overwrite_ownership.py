from pathlib import Path
from unittest.mock import patch
from PIL import Image
from tests.test_proposals import Flow
from atelier.files import work_keep
class HistoryOwnership(Flow):
    def test_history_open_two_routes_can_overwrite_unrelated_prior_png(self):
        self.w.feature_tour=lambda *_:None
        for restore in (False,True):
            with self.subTest(work_sidecars=restore):
                folder=self.d/str(restore)
                folder.mkdir()
                old,wanted=folder/"old.png",folder/"history.png"
                Image.new("RGB",(98,110),(9,180,100)).save(old)
                Image.new("RGB",(84,98),(75,44,127)).save(wanted)
                if restore:
                    self.w.open_path(str(wanted))
                    work_keep.write(work_keep.capture(self.w.canvas),str(wanted))
                self.w.open_path(str(old))
                data=old.read_bytes()
                self.w.show_history_image(str(wanted))
                self.assertEqual(self.color(),(75,44,127))
                with patch("atelier.ui.confirm.ask",return_value="yes"):
                    self.w.merge_and_overwrite()
                with Image.open(old) as verified:
                    self.assertEqual(old.read_bytes(),data, f"wrong destination overwritten with RGB {verified.convert('RGB').getpixel((20,20))}")
                self.assertIsNone(self.w.source_path)
                self.w.canvas.undo()
                self.assertEqual(self.w.source_path,str(old))
                self.assertEqual(self.color(),(9,180,100))
