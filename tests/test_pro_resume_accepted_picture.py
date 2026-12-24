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

    def _paused_turn(self,kinds,act):
        """工程のレイヤーを kinds まで置いて止め、act（止めている間の利用者の操作）のあとに再開する。返すのは知らせの文"""
        w=self.w
        choose(w,PRECISE)
        w.settings.set("result_place","キャンバスに置く")
        w.pin_action.setChecked(False)
        w._pro_reset()
        told=[]
        for n,name in enumerate(kinds):
            picture=Image.new("RGB",(64,80),"white")
            if name in ("塗り","影"):
                ImageDraw.Draw(picture).rectangle((5,20,55,70),fill=(230,180,160))
            if name=="影":
                ImageDraw.Draw(picture).rectangle((5,45,55,70),fill=(150,110,100))
            ImageDraw.Draw(picture).line((5,4+3*n,60,4+3*n),fill="black",width=2)
            w._pro_put(picture,name)
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)):
            pause_keep.save("held","phases","試験",{"text":"still life","seeds":[7],"size":[64,80]},{"st":{},"plan":{}})
            w._pro_keep_paused("held")
            act()
            with patch.object(w,"notify",side_effect=lambda text,*_a,**_k: told.append(text)):
                self._resume("held")
        return told

    def _pick(self,name):
        self.w.canvas.current=next(i for i,l in enumerate(self.w.canvas.layers) if l.name==name)

    def _names(self):
        return [l.name for l in self.w.canvas.layers]

    def test_live_resume_tells_a_deleted_stage_layer_and_leaves_it_out(self):
        """B-554: 止めている間に消した工程のレイヤーは勝手に戻さず、欠けていることを知らせる"""
        w=self.w
        before=[]
        def delete():
            before.extend(self._names())
            self._pick("線画")
            w.canvas.delete_layer()
        told=self._paused_turn(("構図ラフ","線画","清書","塗り"),delete)
        self.assertEqual(self._names(),[n for n in before if n!="線画"])
        self.assertTrue(any("線画" in t for t in told),told)
        self.assertNotIn("線画",w._pro_live())
        # 描き終わりの置き換えのあとも、消した 1 手が履歴に残り、元に戻すで消す前の並びに戻せる
        with TemporaryDirectory() as d:
            path=Path(d)/"final.png"
            Image.new("RGB",(64,80),"#afdff0").save(path)
            self.assertTrue(w._put_pro_final(str(path),replace=True,reveal=False))
            w._reveal_end()
        for _ in range(2):
            w.canvas.undo()
        self.assertEqual(self._names(),before)

    def test_live_resume_does_not_double_a_merged_stage_layer(self):
        """B-558: 止めている間に下のレイヤーに結合した工程のレイヤーを戻すと、同じ絵が 2 重に重なる"""
        seen=[]
        def merge():
            self._pick("影")
            self.assertTrue(self.w.canvas.merge_down())
            seen.extend((self._names(),self._seen().tobytes()))
        told=self._paused_turn(("線画","清書","塗り","影"),merge)
        self.assertEqual([self._names(),self._seen().tobytes()],seen)
        self.assertTrue(any("影" in t for t in told),told)

    def test_live_resume_with_all_layers_says_nothing(self):
        self.assertEqual(self._paused_turn(("線画","清書","塗り"),lambda: None),[])

    def _tool_turn(self,kinds,act):
        """道具で描く本物の経路で工程のレイヤーを kinds まで置いて止め、act のあとに再開する。この経路は工程ごとに元に戻すを 1 手積む。
        返すのは、止めたときの並び（名前・表示・画素）、レイヤーの実物、知らせの文"""
        from types import SimpleNamespace
        from atelier.ai import phases
        from atelier.paint import pro_layers as pro
        from tests.test_pro_draw_with_tools import drain
        w=self.w
        choose(w,PRECISE)
        w.settings.set("result_place","キャンバスに置く")
        w.pin_action.setChecked(False)
        w.PRO_TOOL_THREADED=False
        w.mode.setCurrentIndex(0)
        w._pro_reset()
        w.job=w._worker=SimpleNamespace(phased=True)
        w.thread,w.job_kind=object(),"draw"
        tools={"構図ラフ":"pencil","アタリ":"color_pencil","線画":"pen","清書":"gpen"}
        for n,name in enumerate(kinds):
            picture=Image.new("RGB",(64,80),"white")
            ImageDraw.Draw(picture).line((5,10+12*n,58,10+12*n),fill="black",width=2)
            if name in pro.COLOR_KINDS:
                ImageDraw.Draw(picture).rectangle((8,30,50,70),fill=(230,180,160))
            picture.info[phases.PHASE_TAG]={"phase":name,"no":n+1,"need":len(kinds),"total":n+1,"layer":name,"tool":tools.get(name,"brush")}
            w.show_preview(picture)
            drain(w)
        w.thread=None
        told=[]
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)):
            now=self._stages()[4]
            pause_keep.save("held","phases","試験",{"text":"still life","seeds":[7],"size":[64,80]},{"st":{"image":now,"layers":{"線画":now,"清書":now}},"plan":{}})
            w._pro_keep_paused("held")
            layers=list(w.canvas.layers)
            before=self._look()
            act()
            with patch.object(w,"notify",side_effect=lambda text,*_a,**_k: told.append(text)):
                self._resume("held")
        return before,layers,told

    def _look(self):
        return [(l.name,l.visible,bytes(l.image.constBits())) for l in self.w.canvas.layers]

    def test_stage_layers_taken_away_by_undo_come_back_on_resume(self):
        """B-690: 止めている間に元に戻すを押すと、後の工程のレイヤーだけが消えて前の工程は残る。続きは消えた工程を描き直さないので、
        やり直すと同じ手で止めたときの並びへ戻してから続ける"""
        for times in (1,2):
            with self.subTest(times=times):
                def undo():
                    for _ in range(times):
                        self.w.canvas.undo()
                    self.assertTrue(self.w._pro_paused_live("held"),"前の工程のレイヤーが残っている場面になっていない")
                    self.assertNotIn("清書",self.w._pro_live())
                before,layers,told=self._tool_turn(("構図ラフ","アタリ","線画","清書"),undo)
                self.assertEqual([(n,v) for n,v,_ in self._look()],[(n,v) for n,v,_ in before])
                self.assertEqual(self._look(),before,"戻したレイヤーの画素が、止めたときと違う")
                self.assertIs(self.w._pro_live().get("清書"),layers[-1])
                self.assertFalse(any("無いまま" in t for t in told),told)

    def test_layers_undone_then_drawn_over_are_rebuilt_from_the_record(self):
        """B-690: 元に戻したあとに何か描くと、やり直すは残らない。途中保存の絵から工程のレイヤーを組み直し、描いた物は元に戻す 1 回で戻る"""
        seen=[]
        def undo_and_draw():
            c=self.w.canvas
            c.undo()
            c.snapshot()
            c.layers[c.current].image.fill(0xff3040c0)
            c.rebuild()
            seen.append(self._look())
        _,_,told=self._tool_turn(("構図ラフ","アタリ","線画","清書"),undo_and_draw)
        self.assertIn("清書",self._names())
        self.assertFalse(any("無いまま" in t for t in told),told)
        self.w.canvas.undo()
        self.assertEqual(self._look(),seen[0])

    def test_a_mend_layer_added_after_the_pause_is_followed(self):
        """止めたあとに筆が順番待ちの残りを引いて足した直しのレイヤーも、再開した回が続きとして知っている"""
        added=[]
        def brush_goes_on():
            live=self.w._run_layers()
            added.append(self.w._tool_mend_layer("線画",live))
            self.w._set_layer_image(added[0],Image.new("RGBA",(64,80),(90,90,90,255)))
        self.assertEqual(self._paused_turn(("構図ラフ","線画"),brush_goes_on),[])
        self.assertIs(self.w._pro_live().get("線画（直し）"),added[0])

    def test_the_next_record_is_offered_after_a_resumed_drawing_ends(self):
        """B-691: 続きを描き終えたとき、ほかの続き（まだ描いていない枚）が残っていれば「再開」をもう一度出す"""
        from atelier.app.settings import AI_MODE
        from tests.test_draw import wait_bg, wait_idle
        w=self.w
        choose(w,AI_MODE)
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)):
            for key,seed in (("rest",8),("first",7)):
                pause_keep.save(key,"draw",f"種 {seed} の続き",{"text":"still life","seeds":[seed],"size":[64,96]})
            for left,shown in ((["rest"],True),([],False)):
                self.assertTrue(w.resume_paused("first" if left else "rest"))
                wait_idle(self.qapp,w)
                self.assertIsNone(w.thread)
                wait_bg(self.qapp,w)
                self.assertEqual([r["key"] for r in pause_keep.listing()],left)
                self.assertEqual(not w.activity.resume_tool.isHidden(),shown)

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
        """B-555: 開き直したあとの再開で、色の工程を「塗り」1 枚にまとめない"""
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

    def test_restored_sketch_is_not_put_as_paint_and_keeps_the_selection(self):
        """B-611: アタリの区切りで止めた回を開き直して再開すると、次の工程の下描きの絵を「塗り」のレイヤーに置いた。その下に線画を
        差し込むと選択が線画へずれ、見張り（pro_guard）が止めて、再開してもすぐ一時停止した"""
        from atelier.paint import pro_guard
        size=(64,80)
        rough,guide,base=(Image.new("RGB",size,"white") for _ in range(3))
        ImageDraw.Draw(rough).line((5,10,60,70),fill="#777777",width=2)
        ImageDraw.Draw(guide).line((5,40,60,40),fill="#4488cc",width=2)
        ImageDraw.Draw(base).line((8,12,58,66),fill="#777777",width=2)
        saved={"st":{"image":base,"layers":{"ラフ":rough,"アタリ":guide}},"entry":{},"final":{},
               "plan":{"steps":[{"kind":"draw","phase":3,"item":"","status":"todo"}],"pos":0}}
        self.assertEqual(self._restore(saved),["紙","構図ラフ","アタリ"])
        ink=Image.new("RGB",size,"white")
        ImageDraw.Draw(ink).line((10,5,10,75),fill="black",width=2)
        with pro_guard.drawing(self.w.canvas):
            self.w._tool_prepare(ink,"線画","pen",rounds=0)
        self.assertEqual(self._names(),["紙","構図ラフ","アタリ","線画"])

    def test_stage_layer_put_under_the_selected_one_keeps_the_selection(self):
        """B-611: 選んだレイヤーの下に工程のレイヤーを差し込んでも、選択は同じレイヤーのまま"""
        from atelier.paint import pro_guard
        _now,saved=self._saved("check","明暗")
        saved["st"]["layers"]={"線画":saved["st"]["layers"]["線画"]}
        self._restore(saved)
        chosen=self.w.canvas.layers[self.w.canvas.current]
        with pro_guard.drawing(self.w.canvas):
            self.w._tool_prepare(self._stages()[0].copy(),"清書","pen",rounds=0)
            self.w._tool_mend_layer("塗り",self.w._pro_live())
        self.assertIn("清書",self._names())
        self.assertIs(self.w.canvas.layers[self.w.canvas.current],chosen)

    def test_restored_stage_not_yet_drawn_has_no_layer(self):
        now,saved=self._saved("draw","影")
        self.assertEqual(self._restore(saved),["紙","線画","清書","塗り","細部"])
        self.assertEqual(self._seen().tobytes(),now.tobytes())

    def test_restored_line_layers_of_another_size_are_kept(self):
        """B-555: 大きさの違う線の絵を、知らせずに飛ばさない"""
        small=Image.new("RGB",(32,40),"white")
        ImageDraw.Draw(small).line((4,20,28,20),fill="black",width=2)
        now=Image.new("RGB",(64,80),"#afdff0")
        names=self._restore({"st":{"image":now,"layers":{"線画":small,"清書":small}},"plan":{}})
        self.assertEqual(names,["紙","線画","清書","塗り"])
        ink=next(l for l in self.w.canvas.layers if l.name=="清書").image
        self.assertEqual((ink.width(),ink.height()),(64,80))
        self.assertGreater(ink.pixelColor(32,40).alpha(),128)
        self.assertEqual(self._seen().tobytes(),now.tobytes())
