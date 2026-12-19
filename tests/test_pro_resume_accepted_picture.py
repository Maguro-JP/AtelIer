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

    def test_window_resume_keeps_active_character_negative_and_lora(self):
        """#114: 窓の「再開」から描き直す回も、開いている人物の禁止ワードと LoRA を絵の模型に渡す（0.1.120 で外れていた）"""
        choose(self.w,PRECISE)
        self.w.ai_panel.negative.setText("blurry")
        studio=self.w.studio
        studio.character={"negative":"extra arms","lora":"character.safetensors"}
        studio.painter.lora=""
        seen={}

        def resumed(*_a,**_k):
            seen["avoid"],seen["lora"]=studio.painter.avoid,studio.painter.lora
            raise TimeoutError("test pause")
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)):
            pause_keep.save("character","phases","試験",{"text":"still life","seeds":[7],"size":[64,80]},
                            {"st":{"image":None,"layers":{}},"plan":{}})
            with patch.object(QThread,"start"),patch.object(self.w,"_pro_paused_live",return_value=True),\
                    patch.object(self.w,"_pro_resume"):
                self.assertTrue(self.w.resume_paused("character"))
            job,self.w.thread=self.w.job,None   # 裏の糸は始めず、この糸で 1 枚分を通す
            with patch.object(studio,"_draw_phases",side_effect=resumed),self.assertRaises(TimeoutError):
                job._draw_one(7)
        self.assertEqual(seen,{"avoid":"blurry, extra arms","lora":"character.safetensors"})
        self.assertEqual((studio.painter.avoid,studio.painter.lora),("blurry",""))   # 描く間だけ使う
