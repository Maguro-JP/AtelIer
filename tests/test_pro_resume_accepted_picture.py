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

    def _resume(self,key):
        with patch.object(QThread,"start"):
            self.assertTrue(self.w.resume_paused(key))
        self.w.thread=None   # 裏の糸は始めていない

    def test_live_resume_puts_back_a_missing_stage_layer(self):
        """B-resume-2: 止めている間に工程のレイヤーが 1 枚だけ消えていても、済んだ工程を欠けたまま続けない"""
        w=self.w
        choose(w,PRECISE)
        w.settings.set("result_place","キャンバスに置く")
        w.pin_action.setChecked(False)
        w._pro_reset()
        for n,name in enumerate(("構図ラフ","線画","清書","塗り")):
            picture=Image.new("RGB",(64,80),"white")
            ImageDraw.Draw(picture).line((5,10+10*n,60,10+10*n),fill="black",width=2)
            w._pro_put(picture,name)
        order=[l.name for l in w.canvas.layers]
        line=w._pro_layers["線画"]
        pixels=bytes(line.image.constBits())
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)):
            pause_keep.save("held","phases","試験",{"text":"still life","seeds":[7],"size":[64,80]},{"st":{},"plan":{}})
            w._pro_keep_paused("held")
            w.canvas.current=next(i for i,l in enumerate(w.canvas.layers) if l is line)
            w.canvas.delete_layer()
            self.assertNotIn("線画",[l.name for l in w.canvas.layers])
            self._resume("held")
        self.assertEqual([l.name for l in w.canvas.layers],order)
        self.assertEqual(set(w._pro_live()),set(w._pro_layers))
        self.assertIn("線画",w._pro_layers)
        self.assertEqual(bytes(w._pro_layers["線画"].image.constBits()),pixels)
        w.canvas.undo()   # 戻した 1 手だけを取り消せる
        self.assertNotIn("線画",[l.name for l in w.canvas.layers])

    def _stages(self,size=(64,80)):
        """工程が進むごとに 1 か所ずつ描き足した絵。工程の番号 → その工程を描き終えた絵"""
        from atelier.ai import phases
        out,picture={},Image.new("RGB",size,"white")
        for i,name in enumerate(phases.NAMES):
            if name in ("線画","下塗り","細部","影","明暗","ハイライト","仕上げ"):
                picture=picture.copy()
                ImageDraw.Draw(picture).rectangle((4,4+5*i,50,8+5*i),fill=(20*i%256,200-10*i,90) if name!="線画" else "black")
            out[i]=picture
        return out

    def _saved(self,kind,at):
        from atelier.ai import phases
        out,at=self._stages(),phases.NAMES.index(at)
        now=out[at] if kind!="draw" else out[at-1]
        ink=out[phases.NAMES.index("清書")]
        layers={"線画":ink,"清書":ink}
        entry={i:{"image":out[i-1],"layers":layers} for i in range(1,at+1)}
        # 前の回で先の工程まで進んだ控え。今の工程より先の絵は使わない
        entry.update({i:{"image":Image.new("RGB",(64,80),"red"),"layers":layers} for i in range(at+1,len(out))})
        return now,{"st":{"image":now,"layers":layers},"entry":entry,
                    "final":{i:{"phase":phases.NAMES[i]} for i in range(at+1)},
                    "plan":{"steps":[{"kind":kind,"phase":at,"item":"","status":"todo"}],"pos":0}}

    def _restore(self,saved,size=(64,80)):
        choose(self.w,PRECISE)
        self.w.settings.set("result_place","キャンバスに置く")
        self.w.pin_action.setChecked(False)
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)):
            pause_keep.save("restored","phases","試験",{"text":"still life","seeds":[7],"size":list(size)},saved)
            self._resume("restored")
        return [l.name for l in self.w.canvas.layers]

    def _seen(self):
        return qimage_to_pil(self.w.canvas.flatten()).convert("RGB")

    def test_restored_color_stages_keep_their_own_layers(self):
        """B-resume-3: 開き直したあとの再開で、色の工程を「塗り」1 枚にまとめない"""
        now,saved=self._saved("check","明暗")
        self.assertEqual(self._restore(saved),["紙","線画","清書","塗り","細部","影","明暗"])
        self.assertEqual(self._seen().tobytes(),now.tobytes())
        self.assertEqual(set(self.w._pro_live()),set(self.w._pro_src)|{"紙"})
        # 上の工程を隠すと、下の工程を描き終えた絵が見える（工程ごとに直せる）
        from atelier.ai import phases
        out=self._stages()
        for hide,left in (("明暗","影"),("影","細部"),("細部","下塗り")):
            next(l for l in self.w.canvas.layers if l.name==hide).visible=False
            self.assertEqual(self._seen().tobytes(),out[phases.NAMES.index(left)].tobytes(),left)

    def test_restored_stage_not_yet_drawn_has_no_layer(self):
        now,saved=self._saved("draw","影")
        self.assertEqual(self._restore(saved),["紙","線画","清書","塗り","細部"])
        self.assertEqual(self._seen().tobytes(),now.tobytes())

    def test_restored_line_layers_of_another_size_are_kept(self):
        """B-resume-3: 大きさの違う線の絵を、知らせずに飛ばさない"""
        small=Image.new("RGB",(32,40),"white")
        ImageDraw.Draw(small).line((4,20,28,20),fill="black",width=2)
        now=Image.new("RGB",(64,80),"#afdff0")
        names=self._restore({"st":{"image":now,"layers":{"線画":small,"清書":small}},"plan":{}})
        self.assertEqual(names,["紙","線画","清書","塗り"])
        ink=next(l for l in self.w.canvas.layers if l.name=="清書").image
        self.assertEqual((ink.width(),ink.height()),(64,80))
        self.assertGreater(ink.pixelColor(32,40).alpha(),128)
        self.assertEqual(self._seen().tobytes(),now.tobytes())
