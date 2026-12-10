from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PIL import Image,ImageDraw
from PySide6.QtCore import QThread
from atelier.app.settings import PRECISE
from atelier.app.window.image_convert import qimage_to_pil
from atelier.files import pause_keep
from tests.test_proposals import Flow,choose

class ProResumeAcceptedPictureTest(Flow):
    def test_terminal_work_restores_accepted_pixels_before_start(self):
        choose(self.w,PRECISE)
        self.w.settings.set("result_place","キャンバスに置く")
        self.w.pin_action.setChecked(False)
        ref=Image.new("RGB",(64,80),"#67583b")
        ImageDraw.Draw(ref).ellipse((10,20,40,52),fill="#afdff0")
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)):
            pause_keep.save("restored","phases","試験",
                {"text":"still life","seeds":[7],"size":list(ref.size)},
                {"st":{"image":ref,"layers":{}},"plan":{},"asked":{"retry_from":"清書"}})
            with patch.object(QThread,"start"),patch.object(self.w,"blank_for_new_drawing", side_effect=AssertionError("cleared accepted work")):
                self.assertTrue(self.w.resume_paused("restored"))
            try:
                rendered=qimage_to_pil(self.w.canvas.flatten()).convert("RGB")
                self.assertEqual(rendered.tobytes(),ref.tobytes())
            finally:
                # The worker deliberately never crossed the thread boundary.
                self.w.thread=None
