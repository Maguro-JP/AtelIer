import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image,ImageDraw
from PySide6.QtCore import QThread
from PySide6.QtGui import QColor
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

    def _stage(self,name,n,need):
        """道具で描く本物の経路で、工程の絵を 1 枚届けて描き終える"""
        from atelier.ai import phases
        from atelier.paint import pro_layers as pro
        from tests.test_pro_draw_with_tools import drain
        tools={"構図ラフ":"pencil","アタリ":"color_pencil","線画":"pen","清書":"gpen"}
        picture=Image.new("RGB",(64,80),"white")
        ImageDraw.Draw(picture).line((5,10+12*n,58,10+12*n),fill="black",width=2)
        if name in pro.COLOR_KINDS:
            ImageDraw.Draw(picture).rectangle((8,30,50,70),fill=(230,180,160))
        if name=="影":
            ImageDraw.Draw(picture).rectangle((8,52,50,70),fill=(150,110,100))
        picture.info[phases.PHASE_TAG]={"phase":name,"no":n+1,"need":need,"total":n+1,"layer":name,"tool":tools.get(name,"brush")}
        self.w.show_preview(picture)
        drain(self.w)

    def _tool_turn(self,kinds,act,between=None,place="キャンバスに置く",pin=False):
        """道具で描く本物の経路で工程のレイヤーを kinds まで置いて止め、act のあとに再開する。この経路は工程ごとに元に戻すを 1 手積む。
        between は、工程の名前ごとの、その工程が届く前に利用者がする操作。
        返すのは、止めたときの並び（名前・表示・画素）、レイヤーの実物、知らせの文"""
        w=self.w
        choose(w,PRECISE)
        w.settings.set("result_place",place)
        w.pin_action.setChecked(pin)
        self.addCleanup(w.pin_action.setChecked,False)
        self.addCleanup(w.settings.set,"result_place","キャンバスに置く")
        w.PRO_TOOL_THREADED=False
        w.mode.setCurrentIndex(0)
        w._pro_reset()
        w.job=w._worker=SimpleNamespace(phased=True)
        w.thread,w.job_kind=object(),"draw"
        for n,name in enumerate(kinds):
            (between or {}).get(name,lambda: None)()
            self._stage(name,n,len(kinds)+1)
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

    def _draw_own(self):
        """利用者がレイヤー「自分」を足して塗る"""
        c=self.w.canvas
        c.add_layer()
        c.layers[c.current].name="自分"
        c.snapshot()
        c.layers[c.current].image.fill(0xff3040c0)
        c.rebuild()

    def test_undone_stage_is_added_back_and_the_users_layer_stays(self):
        """B-690: 元に戻したあとに描くと、やり直すは残らない。消えた工程のレイヤーだけを元の位置に足し、利用者のレイヤーは見えたまま残す。
        結果を置かない設定（表示する絵を固定・別ファイル）でも同じで、次の工程は白い紙を重ねない"""
        kinds=("構図ラフ","アタリ","線画","清書","塗り","影")
        for times,place,pin in ((1,"キャンバスに置く",False),(2,"キャンバスに置く",False),(1,"キャンバスに置く",True),(1,"別ファイル",False)):
            with self.subTest(times=times,place=place,pin=pin):
                from types import SimpleNamespace
                w=self.w
                w.canvas.new_canvas(64,80)   # 前の組の工程のレイヤーを残さない
                seen=[]
                def act():
                    for _ in range(times):
                        w.canvas.undo()
                    self.assertNotIn("影",self._names())
                    self._pick("塗り" if times==1 else "清書")
                    self._draw_own()
                    seen.append(self._look())
                before,_,told=self._tool_turn(kinds,act,place=place,pin=pin)
                own=next(x for x in seen[0] if x[0]=="自分")
                look=self._look()
                self.assertEqual([x for x in look if x[0]!="自分"],before,"止めたときの工程のレイヤーと違う")
                self.assertIn(own,look)
                self.assertEqual(look[-1],own,"足した工程が利用者のレイヤーを隠した")
                self.assertTrue(any("足して続けます" in t for t in told),told)
                self.assertEqual(w.canvas.layers[w.canvas.current].name,"自分","選んでいるレイヤーが変わった")
                self.assertIn("影",w._pro_live())
                w.canvas.undo()
                self.assertEqual(self._look(),seen[0],"元に戻す 1 回で、足す前に戻らない")
                w.canvas.redo()
                w.job=w._worker=SimpleNamespace(phased=True)
                w.thread=object()
                self._stage("ハイライト",len(kinds),len(kinds)+1)
                w.thread=None
                self.assertEqual(self._names().count("紙"),[n for n,*_ in before].count("紙"),self._names())
                self.assertTrue({"自分","影","ハイライト"}<=set(self._names()),self._names())
                self.assertIn(own,self._look())

    def test_added_back_stage_hides_the_guides_it_had_hidden(self):
        """B-690: 清書などの工程が隠した下描き・線画は、元に戻すでまた見える。消えた工程を足すときに、止めたときと同じく隠す。
        隠さないと、描いた絵に下描きの線が重なったまま続く。元に戻したあとに利用者が描き足した下描きは、見えたまま残す"""
        shown=[]
        def act(touch):
            c=self.w.canvas
            before=[l.uid for l in c.layers if not l.visible]
            while not any(l.uid in before and l.visible for l in c.layers):
                self.assertTrue(c.undo_stack,"隠した下描きが、元に戻すで見える場面になっていない")
                c.undo()
            again=[l for l in c.layers if l.uid in before and l.visible]
            shown[:]=[l.name for l in again]
            if touch:
                c.current=c.layers.index(again[0])
                c.snapshot()
                again[0].image.setPixelColor(3,3,QColor("#3040c0"))
            self._draw_own()
        for touch in (False,True):
            with self.subTest(touch=touch):
                self.w.canvas.new_canvas(64,80)
                before,_,told=self._tool_turn(("構図ラフ","アタリ","線画","清書","塗り","影"),lambda: act(touch))
                self.assertTrue(any("足して続けます" in t for t in told),told)
                want={n:v for n,v,_ in before}
                if touch:
                    want[shown[0]]=True
                self.assertEqual({n:v for n,v,_ in self._look() if n!="自分"},want)

    TOOLS={"構図ラフ":"pencil","アタリ":"color_pencil","線画":"pen","清書":"gpen"}

    def _put_stage(self,name,mark):
        """工程のレイヤーを本物の口（_tool_prepare）で立て、筆の代わりに mark の位置へ印を描く。返すのはそのレイヤー（直しなら直しのレイヤー）"""
        from atelier.paint import pro_guard
        w=self.w
        picture=Image.new("RGB",(64,80),"white")
        ImageDraw.Draw(picture).rectangle((4,4,58,74),fill=(90+mark*7%150,120,130)) if name not in self.TOOLS else \
            ImageDraw.Draw(picture).line((5,5+mark*5%70,58,5+mark*5%70),fill="black",width=2)
        before={l.uid for l in w.canvas.layers}
        with pro_guard.drawing(w.canvas):
            index,_job=w._tool_prepare(picture,name,self.TOOLS.get(name,"brush"),rounds=0)
        layer=w.canvas.layers[index]
        self.assertTrue(layer.uid not in before or name in self.TOOLS)
        image=layer.image.copy()
        for x in range(6):
            image.setPixelColor(4+x,4+mark%70,QColor("#203040"))
        layer.image=image
        w.canvas.rebuild()
        return layer

    def _begin_stages(self,kinds):
        w=self.w
        choose(w,PRECISE)
        w.settings.set("result_place","キャンバスに置く")
        w.pin_action.setChecked(False)
        w._reveal_end()
        w.canvas.new_canvas(64,80)
        w.canvas.undo_stack.clear()
        w.canvas.undo_names.clear()
        w._pro_paused,w._pro_paused_look={},{}
        w._pro_reset()
        for n,name in enumerate(kinds):
            self._put_stage(name,n)

    def _pause_and_resume(self,act):
        """今の並びで止め、act（止めている間の操作）のあとに再開する。返すのは再開する直前の並び"""
        w=self.w
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)):
            pause_keep.save("held","phases","試験",{"text":"still life","seeds":[7],"size":[64,80]},
                            {"st":{"image":Image.new("RGB",(64,80),"white"),"layers":{}},"plan":{}})
            w._pro_keep_paused("held")
            act()
            before=self._look()
            self.assertTrue(w._pro_paused_live("held"))
            self._resume("held")
            w.activity.end("止めました")
        return before

    def _delete(self,name):
        self._pick(name)
        self.w.canvas.delete_layer()

    def _stage_names(self):
        from atelier.paint import pro_layers as pro
        return [n for n in self._names() if pro.rank(n) is not None or n==pro.PAPER]

    def test_the_older_stage_the_user_went_back_to_is_not_doubled(self):
        """B-690: 消した工程を描き直してから止め、元に戻すで前の物に戻した回は、利用者が選んだ前の物を残し、新しい物を足さない"""
        c=self.w.canvas
        def touch(how):
            if how=="描く":
                c.snapshot()
                c.layers[c.current].image.setPixelColor(30,30,QColor("#d02020"))
            elif how=="足す":
                self._draw_own()
            elif how=="複製":
                c.duplicate_layer()
            elif how=="消す":
                self._draw_own()
                c.delete_layer()
            else:
                self._panel_toggle(0)
        kinds=("構図ラフ","アタリ","線画","清書","塗り","影")
        for name in ("アタリ","線画","清書","塗り","影"):
            for how in ("描く","足す","複製","消す","表示"):
                with self.subTest(name=name,how=how):
                    self._begin_stages(kinds[:kinds.index(name)+1])
                    old=self.w._pro_live()[name]
                    self._delete(name)
                    self._put_stage(name,40)
                    def act():
                        c.undo()
                        c.undo()
                        self.assertTrue(any(l is old for l in c.layers))
                        touch(how)
                    before=self._pause_and_resume(act)
                    self.assertEqual(self._stage_names().count(name),1,self._names())
                    self.assertIs(self.w._pro_live().get(name),old)
                    self.assertEqual(self._look(),before)

    def _panel_toggle(self,i):
        """レイヤーの欄の目の印を押したのと同じ操作"""
        c=self.w.canvas
        c.set_visible(i,not c.layers[i].visible,record=True)

    def test_a_redo_does_not_bring_a_second_stage_back(self):
        """B-690: やり直すで戻せる回でも、キャンバスにある前の清書は残し、欠けた塗りだけを足す"""
        self._begin_stages(("構図ラフ","線画","清書"))
        old=self.w._pro_live()["清書"]
        self._delete("清書")
        self._put_stage("清書",40)
        self._put_stage("塗り",50)
        def act():
            for _ in range(3):
                self.w.canvas.undo()
            self.assertTrue(any(l is old for l in self.w.canvas.layers))
        self._pause_and_resume(act)
        self.assertEqual(self._stage_names(),["構図ラフ","線画","清書","塗り"])
        self.assertIs(self.w._pro_live().get("清書"),old)

    def test_only_the_stage_at_the_pause_comes_back_when_two_are_gone(self):
        """B-690: 止めたあとに消し、順番待ちの筆が描き直した工程も、止めたときの 1 枚だけを足す"""
        for more in (0,1):
            with self.subTest(more=more):
                self._begin_stages(("構図ラフ","線画","清書","塗り"))
                paused=self.w._pro_live()["塗り"]
                def act():
                    self._delete("塗り")
                    self._put_stage("塗り",40)
                    for _ in range(3+more):
                        self.w.canvas.undo()
                    self._draw_own()
                self._pause_and_resume(act)
                self.assertEqual(self._stage_names(),["構図ラフ","線画","清書","塗り"])
                self.assertIs(self.w._pro_live()["塗り"],paused)

    def test_a_mend_comes_back_only_with_its_own_stage(self):
        """B-690: 直しのレイヤーは、直した相手の工程のレイヤーがあるときだけ足す"""
        for swap in (False,True):
            with self.subTest(swap=swap):
                self._begin_stages(("構図ラフ","線画","清書","塗り"))
                old=self.w._pro_live()["塗り"]
                if swap:
                    self._delete("塗り")
                    self._put_stage("塗り",40)
                self.assertEqual(self._put_stage("塗り",50).name,"塗り（直し）")
                def act():
                    for _ in range(3 if swap else 1):
                        self.w.canvas.undo()
                    self.assertTrue(any(l is old for l in self.w.canvas.layers))
                    self._draw_own()
                self._pause_and_resume(act)
                self.assertEqual([n for n in self._stage_names() if n.startswith("塗り")],["塗り"] if swap else ["塗り","塗り（直し）"])

    def test_a_guide_the_user_showed_is_not_hidden_again(self):
        """B-690: 元に戻したあとに利用者が見せた下描きは、消えた工程を足しても見えたままにする。見せた手も元に戻していれば、止めたときの表示にする"""
        for back in (False,True):
            with self.subTest(back=back):
                self._begin_stages(("構図ラフ","アタリ","線画","清書","塗り"))
                c=self.w.canvas
                guide=next(l for l in c.layers if l.name=="構図ラフ")
                self.assertFalse(guide.visible)
                def act():
                    c.undo()
                    self._panel_toggle(c.layers.index(guide))
                    self.assertTrue(guide.visible)
                    if back:
                        c.undo()
                    self._draw_own()
                self._pause_and_resume(act)
                self.assertIn("塗り",self._names())
                self.assertEqual(guide.visible,not back)

    def test_a_stage_redrawn_after_undoing_the_rename_is_not_doubled(self):
        """B-690: 隠した工程を描き直すと前の物は「（前）」になる。元に戻して名前も戻ったあとにもう一度描き直しても、同じ名前を 2 枚にしない"""
        self._begin_stages(("構図ラフ","アタリ","線画","清書"))
        self._put_stage("アタリ",30)
        self.assertIn("アタリ（前）",self._names())
        self.w.canvas.undo()
        self.assertEqual(self._names().count("アタリ"),1)
        self._put_stage("アタリ",40)
        self.assertEqual([n for n in self._names() if n.startswith("アタリ")],["アタリ（前）","アタリ"])

    def _tracking_faults(self):
        """追跡と画面の食い違い: 追跡の名前と違う名前の工程のレイヤー、追跡に無い工程のレイヤー"""
        from atelier.paint import pro_layers as pro
        live=self.w._pro_live()
        return [f"{k}={l.name}" for k,l in live.items() if k!=pro.PAPER and l.name!=k]+ \
               [f"追跡に無い {l.name}" for l in self.w.canvas.layers if pro.rank(l.name) is not None and live.get(l.name) is not l]

    def test_a_later_stage_is_put_back_above_the_stage_the_user_got_back(self):
        """B-690: 消したまま先へ進んだ工程が、元に戻すで戻った回は、足し戻す後の工程をその上に置く。利用者のレイヤーの並びは変えない"""
        c=self.w.canvas
        kinds=("構図ラフ","アタリ","線画","清書","塗り","影")
        for n in range(1,5):
            for more in range(1,6-n):
                for paint in (False,True):
                    with self.subTest(kill=kinds[n],more=more,paint=paint):
                        self._begin_stages(kinds[:n+1])
                        self._draw_own()
                        old=self.w._pro_live()[kinds[n]]
                        self._delete(kinds[n])
                        for name in kinds[n+1:n+1+more]:
                            self._put_stage(name,40)
                        def act():
                            while not any(l is old for l in c.layers):
                                c.undo()
                            if paint:
                                self._pick("自分")
                                c.snapshot()
                                c.layers[c.current].image.setPixelColor(30,30,QColor("#d02020"))
                        before=[x[0] for x in self._pause_and_resume(act)]
                        self.assertEqual([x for x in self._stage_names() if "（直し" not in x],list(kinds[:n+1+more]))
                        self.assertEqual([x for x in self._names() if x in before],before)
                        self.assertEqual(self._tracking_faults(),[])

    def test_tracking_follows_the_names_after_a_redrawn_hidden_stage(self):
        """B-690: 隠した工程を描き直して前の物が「（前）」になった回を、元に戻してから再開しても、追跡は画面の名前と合い、次の筆が 2 枚目を立てない"""
        c=self.w.canvas
        for name in ("線画","清書","塗り"):
            for undo in (0,1,2,3):
                for paint in (False,True):
                    with self.subTest(name=name,undo=undo,paint=paint):
                        self._begin_stages(("構図ラフ","アタリ","線画","清書","塗り"))
                        self._panel_toggle(self._names().index(name))
                        self._put_stage(name,40)
                        self.assertIn(f"{name}（前）",self._names())
                        self._put_stage("影",50)
                        def act():
                            for _ in range(undo):
                                c.undo()
                            if paint:
                                self._draw_own()
                        self._pause_and_resume(act)
                        self.assertEqual(self._tracking_faults(),[])
                        self._put_stage(name,60)
                        names=self._stage_names()
                        self.assertEqual(len(names),len(set(names)),names)
                        self.assertEqual(self._tracking_faults(),[])

    def _deliver(self,name,mark):
        """工程の絵を本物の口（show_preview）で届けて描き終える。mark ごとに線の位置と塗りの色が違う。返すのは届けた絵"""
        from atelier.ai import phases
        from atelier.paint import pro_layers as pro
        from tests.test_pro_draw_with_tools import drain
        w=self.w
        picture=Image.new("RGB",(64,80),"white")
        if name in pro.COLOR_KINDS:
            ImageDraw.Draw(picture).rectangle((8,30,50,70),fill=(230,180-mark*30,160))
        y=(12+16*list(self.TOOLS).index(name) if name in self.TOOLS else 18)+mark*2
        ImageDraw.Draw(picture).line((5,y,58,y),fill="black",width=2)
        plain=picture.copy()
        n=pro.KINDS.index(name)
        picture.info[phases.PHASE_TAG]={"phase":name,"no":n+1,"need":14,"total":n+1,"layer":name,"tool":self.TOOLS.get(name,"brush")}
        w.job=w._worker=SimpleNamespace(phased=True)
        w.thread,w.job_kind=object(),"draw"
        try:
            w.show_preview(picture)
            drain(w)
        finally:
            w.thread=None
        return plain

    def _begin_delivered(self,kinds):
        self._begin_stages(())
        self.w.PRO_TOOL_THREADED=False
        self.w.mode.setCurrentIndex(0)
        for name in kinds:
            self._deliver(name,0)

    def test_a_mend_reaches_the_older_stage_after_the_rename_is_undone(self):
        """B-690: 隠した工程を描き直し、元に戻すで前の物に戻してから届いた直しの絵を、前の物に当てる（再開した回も、止めていない回も）"""
        import numpy as np
        from atelier.app.window.image_convert import qimage_to_pil
        c,w=self.w.canvas,self.w
        kinds=("構図ラフ","アタリ","線画","清書","塗り")
        for name in ("線画","清書","塗り"):
            for how in ("再開","描いて再開","普段"):
                with self.subTest(name=name,how=how):
                    self._begin_delivered(kinds[:kinds.index(name)+1])
                    self._panel_toggle(self._names().index(name))
                    self._deliver(name,1)
                    self.assertIn(f"{name}（前）",self._names())
                    def act():
                        c.undo()
                        c.undo()
                        if how=="描いて再開":
                            self._draw_own()
                            c.layers[c.current].visible=False
                    if how=="普段":
                        act()
                    else:
                        self._pause_and_resume(act)
                        w.thread=None
                    self.assertIn(name,self._names())
                    want=self._deliver(name,2)
                    self.assertIn(f"{name}（直し）",self._names())
                    if name=="塗り":
                        now=np.asarray(qimage_to_pil(c.flatten()).convert("RGB"),int)
                        off=int((np.abs(now-np.asarray(want,int)).max(axis=2)>24)[34:68,12:46].sum())
                        self.assertLess(off,60,"直しの絵の色になっていない")

    def test_a_kept_stage_renamed_by_the_user_stays_in_the_run(self):
        """B-690: 利用者が「塗り（前）」を「塗り」と改名しても、今の塗りを追跡から外さず、利用者の付けた名前も戻さない"""
        c,w=self.w.canvas,self.w
        for resume in (False,True):
            with self.subTest(resume=resume):
                self._begin_stages(("構図ラフ","線画","清書","塗り"))
                old=w._pro_live()["塗り"]
                self._panel_toggle(self._names().index("塗り"))
                new=self._put_stage("塗り",20)
                c.rename_layer(next(i for i,l in enumerate(c.layers) if l is old),"塗り")
                if resume:
                    self._pause_and_resume(lambda: None)
                self.assertIs(w._pro_live().get("塗り"),new)
                self.assertEqual(self._put_stage("塗り",40).name,"塗り（直し）")
                self._put_stage("影",50)
                self.assertEqual(old.name,"塗り")
                self.assertTrue(all(any(l is x for x in w._pro_live().values()) for l in (old,new)))
                w._tool_replace()
                self.assertTrue(all(any(l is x for x in c.layers) for l in (old,new)))
                self.assertEqual(self._names(),["紙","構図ラフ","線画","清書","塗り","塗り","塗り（直し）","影"])

    def test_rebuilt_stages_stay_tracked_after_an_undo_and_a_redo(self):
        """B-690: 途中保存から組み直した直後に、元に戻す・やり直すを押しても、組み直した工程のレイヤーを続きの物として追う"""
        c,w=self.w.canvas,self.w
        self._begin_stages(("構図ラフ","線画","清書","塗り"))
        lines={}
        for n,name in enumerate(("線画","清書")):
            lines[name]=Image.new("RGB",(64,80),"white")
            ImageDraw.Draw(lines[name]).line((5,20+n*20,58,20+n*20),fill="black",width=2)
        w._pro_restore_snapshot({"image":Image.new("RGB",(64,80),(90,120,130)),"layers":lines})
        names=self._names()
        self.assertEqual(self._tracking_faults(),[])
        c.undo()
        c.redo()
        self.assertEqual(self._names(),names)
        self.assertEqual(self._tracking_faults(),[])
        self._put_stage("影",30)
        self.assertEqual(self._names()[:len(names)],names)
        self.assertEqual(self._names().count("紙"),1)
        self.assertEqual(self._tracking_faults(),[])

    def test_random_edits_while_paused_keep_one_layer_per_stage(self):
        """B-690: 止める前後の操作を乱数（種は固定）で並べても、再開したとき、同じ工程名の重複・工程の欠け・利用者の物の消失・例外が無い。
        後の工程は前の工程の上にあり、追跡は画面のレイヤーと合う"""
        import random
        from atelier.paint import pro_layers as pro
        c=self.w.canvas
        kinds=("構図ラフ","アタリ","線画","清書","塗り","影")
        faults,added=[],0
        for seed in range(150):
            rng,log,own=random.Random(seed),[],[]
            def stage(name):
                self._put_stage(name,rng.randrange(70))
            def edit():
                op=rng.choice(("undo","undo","undo","redo","delete","toggle","add","copy","paint","stage"))
                log.append(op)
                mine=[i for i,l in enumerate(c.layers) if l.name in kinds]
                if op=="undo" and len(c.undo_stack)>2:   # 紙が立つ前までは戻さない（Pro のレイヤーが無くなると、途中保存から組み直す別の道になる）
                    c.undo()
                elif op=="redo":
                    c.redo()
                elif op=="delete" and mine and sum(c.layers[i].uid in (paused.values() or [c.layers[i].uid]) for i in mine)>1:
                    # 止めたときの工程を 1 枚は残す（全部消すと、途中保存から組み直す別の道になる）
                    c.current=rng.choice(mine)
                    c.delete_layer()
                elif op=="toggle":
                    self._panel_toggle(rng.randrange(len(c.layers)))
                elif op=="add":
                    self._draw_own()
                    c.layers[c.current].name=f"自分{len(own)}"
                    own.append(c.layers[c.current].uid)
                elif op=="copy":
                    c.current=rng.randrange(len(c.layers))
                    c.duplicate_layer()
                    own.append(c.layers[c.current].uid)
                elif op=="paint" and any(l.uid in own for l in c.layers):
                    c.current=rng.choice([i for i,l in enumerate(c.layers) if l.uid in own])
                    c.snapshot()
                    c.layers[c.current].image.setPixelColor(rng.randrange(64),rng.randrange(80),QColor("#d02020"))
                elif op=="stage":
                    stage(rng.choice([k for k in kinds if k in self._names()] or ["塗り"]))
            paused={}
            def act():
                paused.update({k:l.uid for k,l in self.w._pro_live().items() if k in kinds})
                log.append("止める")
                for _ in range(rng.randrange(1,9)):
                    edit()
                seen.update({l.uid:(l.visible,bytes(l.image.constBits())) for l in c.layers if l.uid in own})
                deleted.update(l.uid for e in c.undo_stack if e[0]=="all" for l in e[1])
            seen,deleted={},set()
            try:
                self._begin_stages(kinds[:rng.randrange(3,7)])
                for _ in range(rng.randrange(0,4)):
                    edit()
                before=self._pause_and_resume(act)
                added+=len(c.layers)>len(before)
            except Exception as e:   # noqa: BLE001  何番目の種の、どの並びで落ちたかを残す
                faults.append((seed,"例外",repr(e),log))
                continue
            names=self._stage_names()
            twice=sorted({n for n in names if names.count(n)>1})
            here={l.uid:(l.visible,bytes(l.image.constBits())) for l in c.layers}
            # 欠けてよいのは、利用者が消した工程（消す前の並びが、元に戻すに残っている）だけ
            lack=[k for k,uid in paused.items() if k not in names and uid not in deleted]
            ranks=[pro.rank(n) for n in names if pro.rank(n) is not None]
            off=self._tracking_faults()+([] if ranks==sorted(ranks) else [f"工程の順 {names}"])   # 利用者は並びを動かしていない
            if twice or lack or off or any(here.get(uid)!=look for uid,look in seen.items()):
                faults.append((seed,"重複",twice,"欠け",lack,"追跡と順",off,"利用者の物",[u for u,x in seen.items() if here.get(u)!=x],log))
        self.assertEqual(faults,[])
        self.assertGreater(added,20,"消えた工程を足す場面をほとんど通っていない")

    def test_a_stage_deleted_after_the_undo_stays_deleted(self):
        """B-690: 元に戻したあとに利用者が別の工程のレイヤーを消した回は、元に戻すで消えた工程だけを足す"""
        def act():
            self.w.canvas.undo()
            self._pick("線画")
            self.w.canvas.delete_layer()
        before,_,told=self._tool_turn(("構図ラフ","アタリ","線画","清書","塗り","影"),act)
        self.assertEqual(self._look(),[x for x in before if x[0]!="線画"])
        self.assertTrue(any("「線画」のレイヤーは無いまま" in t for t in told),told)

    def test_undo_while_drawing_does_not_replace_the_canvas_on_resume(self):
        """B-690: 描いている間に利用者が元に戻した工程は、止めている間に消えた物と数えない。キャンバスは止めたときのまま続ける"""
        before,layers,_=self._tool_turn(("構図ラフ","アタリ","線画","清書","塗り","影"),lambda: None,
                                        between={"線画":self._draw_own,"清書":self.w.canvas.undo})
        self.assertIn("自分",[n for n,*_ in before])
        self.assertNotIn("線画",[n for n,*_ in before])
        self.assertEqual(self._look(),before)
        self.assertTrue(all(x is y for x,y in zip(self.w.canvas.layers,layers)))

    def test_undone_back_to_an_older_stage_picture_uses_the_paused_picture(self):
        """B-690: 直しで描き足した工程を何回も戻すと、消える前に直す前の画素へ戻る。足すときは止めたときの画素にする"""
        c=self.w.canvas
        def mend():
            c.snapshot_all()
            layer=next(x for x in c.layers if x.name=="影")
            layer.image.fill(0x80402010)
        def act():
            while "影" in self._names():
                c.undo()
            self._draw_own()
        kinds=("構図ラフ","アタリ","線画","清書","塗り","影","ハイライト")
        before,_,_=self._tool_turn(kinds,act,between={"ハイライト":mend})
        self.assertEqual([x for x in self._look() if x[0]!="自分"],before)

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

    def test_the_next_record_is_offered_when_the_resumed_drawing_fails_or_is_unfinished(self):
        """B-691: 続きが失敗した・未完成で終わったときも、残っている記録の「再開」を出し直す"""
        from atelier.app.settings import AI_MODE
        from tests.test_draw import wait_bg, wait_idle
        w=self.w
        choose(w,AI_MODE)
        for how,left in (("fail",["first","rest"]),("undone",["rest"])):
            with self.subTest(how=how), TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)):
                for key,seed in (("rest",8),("first",7)):
                    pause_keep.save(key,"draw",f"種 {seed} の続き",{"text":"still life","seeds":[seed],"size":[64,96]})
                hold=patch.object(w.studio,"draw_anyway",side_effect=RuntimeError("描けない")) if how=="fail" else \
                    patch.object(w,"_phases_undone",return_value=True)
                with hold:
                    self.assertTrue(w.resume_paused("first"))
                    wait_idle(self.qapp,w)
                    wait_bg(self.qapp,w)
                self.assertEqual(sorted(r["key"] for r in pause_keep.listing()),left)
                self.assertFalse(w.activity.resume_tool.isHidden())

    def _press_resume(self):
        """進み具合の欄の「再開」を、利用者と同じに押して、描き終わるまで待つ"""
        from tests.test_draw import wait_bg, wait_idle
        self.assertFalse(self.w.activity.resume_tool.isHidden(),"「再開」が出ていない")
        self.w.activity.resume_tool.click()
        wait_idle(self.qapp,self.w)
        wait_bg(self.qapp,self.w)
        self.assertIsNone(self.w.thread)

    def test_a_held_image_does_not_block_the_images_not_drawn_yet(self):
        """B-691: 続きが「最終検品で崩れが残ったため保留」で終わったら、保留の記録は残したまま、次の「再開」はまだ描いていない枚へ進む。
        前はいつも保留の枚を指し、残りの枚に届かなかった"""
        from atelier.ai import phases
        from tests.test_draw import wait_bg, wait_idle
        w=self.w
        drawn=[]
        def fake(_painter,prompt,seed,size,_keep,**kw):
            drawn.append(seed)
            key,image=kw["pause_key"],Image.new("RGB",(64,96),(seed%200,90,60))
            state={"st":{"image":image,"layers":{}},"plan":{}}
            if seed==102 and not kw["resume"]:
                pause_keep.save(key,"phases","102 の途中",kw["pause_job"],state)
                raise pause_keep.Paused("メモリが足りません",key)
            asked=None
            if seed==102:
                asked={"phase":"仕上げ","terminal_review":True,"key":key,"left":["指"]}
                pause_keep.save(key,"phases","102 の保留",kw["pause_job"],{**state,"asked":asked})
            return {"image":image,"phases":[{"phase":"仕上げ"}],"left":["指"] if asked else [],"checked":True,
                    "complete":asked is None,"asked":asked,"prompt":prompt}
        choose(w,PRECISE)
        w.settings.set("result_place","キャンバスに置く")
        w.pin_action.setChecked(False)
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)), patch.object(phases,"draw",fake):
            w.canvas.new_canvas(64,96)
            w.mode.setCurrentIndex(1)   # ラフから
            w.ai_panel.set_count(4)
            w.ai_panel.seed.setValue(101)
            w._ok_batch=lambda *_a,**_k: True   # 何枚も描くかの確認の窓に「はい」と答える
            w.entry.setText("still life")
            w.send()
            wait_idle(self.qapp,w)
            wait_bg(self.qapp,w)
            self.assertEqual(drawn,[101,102])
            self._press_resume()
            self.assertEqual(drawn,[101,102,102])
            self.assertTrue(w.offer_paused(quiet=True))   # 窓を開き直したときと同じ出し方でも、残りの枚を先に出す
            self.assertIn("まだ描いていない 2 枚",w.activity.resume_tool.toolTip())
            self._press_resume()
            self.assertEqual(drawn,[101,102,102,103,104])
            self.assertEqual([r["label"] for r in pause_keep.listing()],["102 の保留"])   # 保留の枚は消さない
            self._press_resume()
            self.assertEqual(drawn[-1],102)

    def _held_draw(self,held,drawn,slow=()):
        """工程の描画の代わり。held の種は最終検品で保留になり（記録が残る）、ほかは描き終える。slow の種は止めるまで描き終えない"""
        import time
        def fake(_painter,prompt,seed,_size,_keep,**kw):
            drawn.append(seed)
            while seed in slow:
                time.sleep(0.01)   # 窓が「止める」でこの糸に Stopped を投げ込む
            key,image,asked=kw["pause_key"],Image.new("RGB",(64,96),(seed%200,90,60)),None
            if seed in held:
                asked={"phase":"仕上げ","terminal_review":True,"key":key,"left":["指"]}
                pause_keep.save(key,"phases",f"{seed} の保留",kw["pause_job"],{"st":{"image":image,"layers":{}},"plan":{},"asked":asked})
            elif not kw.get("keep_record"):
                pause_keep.clear(key)   # 本物（phases.draw）と同じく、描き終えたら自分の記録を消す
            return {"image":image,"phases":[{"phase":"仕上げ"}],"left":["指"] if asked else [],"checked":True,
                    "complete":asked is None,"asked":asked,"prompt":prompt}
        return fake

    def _ask_images(self,first,count):
        """種 first から count 枚を Pro で頼む（描き終わりは待たない）"""
        w=self.w
        choose(w,PRECISE)
        w.settings.set("result_place","キャンバスに置く")
        w.canvas.new_canvas(64,96)
        w.mode.setCurrentIndex(1)   # ラフから
        w.ai_panel.set_count(count)
        w.ai_panel.seed.setValue(first)
        w._ok_batch=lambda *_a,**_k: True   # 何枚も描くかの確認の窓に「はい」と答える
        w.entry.setText("still life")
        w.send()

    def _wait_drawing(self,drawn,seed):
        import time
        end=time.time()+60
        while seed not in drawn and time.time()<end:
            self.qapp.processEvents()
            time.sleep(0.005)
        self.assertIn(seed,drawn)

    def _wait_stopped(self):
        """止めた回の裏の糸が終わり、片付けが済むまで待つ"""
        import time
        end=time.time()+60
        while self.w._zombies and time.time()<end:
            self.qapp.processEvents()
            time.sleep(0.005)
        self.assertEqual(self.w._zombies,[])

    def test_the_only_layer_left_survives_a_second_hold(self):
        """B-740: 保留の絵のレイヤーだけを残して再開し、また保留になっても、残したレイヤーの絵と絵の大きさを失わない"""
        from atelier.ai import phases
        from tests.test_draw import wait_bg, wait_idle
        w,drawn,name=self.w,[],"検品を通っていない絵"
        self.addCleanup(w.pin_action.setChecked,False)
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)), patch.object(phases,"draw",self._held_draw({101},drawn)):
            w.pin_action.setChecked(True)
            self._ask_images(101,1)
            wait_idle(self.qapp,w)
            wait_bg(self.qapp,w)
            c=w.canvas
            keep=next(l for l in c.layers if l.name==name)
            keep.visible=True
            while len(c.layers)>1:
                c.current=next(i for i,l in enumerate(c.layers) if l is not keep)
                c.delete_layer()
            before=(c.size_px(),bytes(keep.image.constBits()))
            self.assertEqual(before[0],(64,96))
            w.recorder.enabled=True
            for turn in (2,3):   # 何回保留になっても、保留の絵のレイヤーは溜まらない
                self._press_resume()
                self.assertEqual(drawn,[101]*turn)
                self.assertTrue(any(l is keep for l in c.layers),self._names())
                self.assertEqual((c.size_px(),bytes(keep.image.constBits()),keep.visible),(*before,True))
                self.assertEqual({(l.image.width(),l.image.height()) for l in c.layers},{(64,96)})
                self.assertEqual(self._names(),[name,name])

    def test_the_shown_held_picture_is_not_swapped_for_a_hidden_one(self):
        """B-740: 見せた保留の絵のほかに空のレイヤーや白紙だけがあるときも、また保留になって、見えている絵を消さない"""
        from atelier.ai import phases
        from tests.test_draw import wait_bg, wait_idle
        w,name=self.w,"検品を通っていない絵"
        self.addCleanup(w.pin_action.setChecked,False)
        for left in (["背景","レイヤー 1"],["レイヤー 1"]):
            drawn=[]
            with self.subTest(left=left), TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)), \
                    patch.object(phases,"draw",self._held_draw({101},drawn)):
                w.pin_action.setChecked(True)
                self._ask_images(101,1)
                wait_idle(self.qapp,w)
                wait_bg(self.qapp,w)
                c=w.canvas
                keep=next(l for l in c.layers if l.name==name)
                for l in [l for l in c.layers if l is not keep and l.name not in left]:
                    c.current=next(i for i,x in enumerate(c.layers) if x is l)
                    c.delete_layer()
                keep.visible=True
                c.current=next(i for i,x in enumerate(c.layers) if x is keep)
                while c.layers[-1] is not keep:   # 一番下に入るので、白い背景より上に出さないと見えない
                    c.move_layer(1)
                c.rebuild()
                self.assertEqual(self._seen().getpixel((20,20)),(101,90,60))
                self.assertEqual(sorted(self._names()),sorted([name,*left]))
                seen=self._seen().tobytes()
                for _ in range(2):
                    self._press_resume()
                    self.assertTrue(any(l is keep for l in c.layers),self._names())
                    self.assertEqual(self._seen().tobytes(),seen)
                    self.assertEqual(self._names().count(name),2)   # 溜まらない

    def test_resume_is_offered_again_when_the_resumed_drawing_is_stopped(self):
        """B-741: 再開した回を「止める」で止めても、残した記録の「再開」を出し直す。自分からは描き始めない"""
        from atelier.ai import phases
        w,drawn,slow=self.w,[],{7,8}
        choose(w,PRECISE)
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)), patch.object(phases,"draw",self._held_draw((),drawn,slow)):
            for key,seed in (("rest",8),("first",7)):
                pause_keep.save(key,"draw",f"種 {seed} の続き",{"text":"still life","seeds":[seed],"size":[64,96]})
            w.offer_paused(quiet=True)
            w.activity.resume_tool.click()
            self._wait_drawing(drawn,7)
            w.stop()
            self.assertFalse(w.activity.resume_tool.isHidden())
            self._wait_stopped()
            self.assertEqual({r["key"] for r in pause_keep.listing()},{"first","rest"})
            self.assertFalse(w.activity.resume_tool.isHidden())
            self.assertEqual((w.activity.resume_pick.count(),w.activity.resume_pick.isHidden()),(2,False))   # どちらの枚も選べる
            self.assertIsNone(w.thread)
            self.assertEqual(drawn,[7])
            slow.clear()
            self._press_resume()
            self._press_resume()
            self.assertEqual(drawn,[7,7,8])
            self.assertEqual(pause_keep.listing(),[])

    def test_stopping_does_not_open_the_panel_the_user_closed(self):
        """B-741: 利用者が閉じた「進み具合」の欄は、「止める」を押しても、止めた回の片付けのあとも開かない"""
        from PySide6.QtWidgets import QDockWidget
        from atelier.ai import phases
        w,drawn=self.w,[]
        dock=w.findChild(QDockWidget,"progress")
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)), patch.object(phases,"draw",self._held_draw((),drawn,slow={101})):
            pause_keep.save("mine","image","未完成にした絵",{"path":str(Path(d)/"a.png")})
            self._ask_images(101,1)
            self._wait_drawing(drawn,101)
            dock.hide()
            w.stop()
            self.assertTrue(dock.isHidden())
            self._wait_stopped()
            self.assertTrue(dock.isHidden())
            self.assertFalse(w.activity.resume_tool.isHidden())   # 欄を開けば「再開」がある

    def test_stopping_after_a_hold_offers_the_images_not_drawn_yet_first(self):
        """B-741: 続きの 3 枚で 1 枚目が保留、2 枚目の途中で止めたら、まだ描いていない枚を先に出す。
        保留の枚は残りの記録から外れ、続けて押しても描き直されず、保留の記録も増えない"""
        from atelier.ai import phases
        w,drawn,slow=self.w,[],{102}
        choose(w,PRECISE)
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)), patch.object(phases,"draw",self._held_draw({101},drawn,slow)):
            pause_keep.save("old","draw","前の別の続き",{"text":"still life","seeds":[8],"size":[64,96]})
            os.utime(Path(d)/"old.json",(1000,1000))
            pause_keep.save("rest","draw","残りの 3 枚",{"text":"still life","seeds":[101,102,103],"size":[64,96]})
            w.offer_paused(quiet=True)
            w.activity.resume_tool.click()
            self._wait_drawing(drawn,102)
            w.stop()
            self._wait_stopped()
            self.assertEqual(pause_keep.info("rest")["job"]["seeds"],[102,103])
            self.assertEqual([r["label"][-4:] for r in pause_keep.listing()][1:],["1 の保留"[-4:],"別の続き"])   # 今の回の物が、前の別の続きより先
            self.assertIn("まだ描いていない 2 枚",w.activity.resume_tool.toolTip())
            slow.clear()
            self._press_resume()
            self.assertEqual(drawn,[101,102,102,103])
            self.assertEqual(sorted(r["label"] for r in pause_keep.listing()),["101 の保留","前の別の続き"])

    def test_a_picture_finished_just_before_the_stop_keeps_its_record(self):
        """B-741: 再開した 1 枚が描き終わり、画面に届く前に止めたら、記録を残してもう一度再開できる"""
        import time
        from atelier.ai import phases
        w=self.w
        choose(w,PRECISE)
        w.settings.set("result_place","キャンバスに置く")
        state={"st":{"image":Image.new("RGB",(64,96),"white"),"layers":{}},"plan":{}}
        for kind in ("draw","phases"):
            drawn=[]
            with self.subTest(kind=kind), TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)), \
                    patch.object(phases,"draw",self._held_draw((),drawn)):
                pause_keep.save("one",kind,"1 枚の続き",{"text":"still life","seeds":[7],"size":[64,96]},state if kind=="phases" else None)
                w.offer_paused(quiet=True)
                w.activity.resume_tool.click()
                job,end=w.job,time.time()+60
                while not job.completions and time.time()<end:   # 画面の事件は回さない（絵の知らせは届いていない）
                    time.sleep(0.01)
                self.assertTrue(job.completions)
                time.sleep(0.2)   # 裏の糸が、描き終わりの片付けまで進む
                w.stop()
                self._wait_stopped()
                self.assertEqual([r["key"] for r in pause_keep.listing()],["one"])
                self._press_resume()
                self.assertEqual(drawn,[7,7])
                self.assertEqual(pause_keep.listing(),[])   # 届いたら記録は消える
                self.assertTrue(w.activity.resume_tool.isHidden())

    def test_resume_is_offered_when_a_run_with_a_held_image_is_stopped(self):
        """B-741: 初めの回で、保留の枚が出たあとの枚を描いている間に止めたときも、保留の枚の「再開」を出す。前からある別の続きより先に出す"""
        from atelier.ai import phases
        w,drawn=self.w,[]
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)), patch.object(phases,"draw",self._held_draw({101},drawn,slow={102})):
            pause_keep.save("old","draw","前の別の続き",{"text":"still life","seeds":[8],"size":[64,96]})
            os.utime(Path(d)/"old.json",(1000,1000))
            self._ask_images(101,2)
            self._wait_drawing(drawn,102)
            w.stop()
            self._wait_stopped()
            self.assertFalse(w.activity.resume_tool.isHidden())
            self.assertIn("続きから: 101 の保留",w.activity.resume_tool.toolTip())

    def test_resume_is_offered_when_a_run_with_a_held_image_fails(self):
        """B-742: 保留の枚が出たあとの枚で回が落ちて終わったときも、保留の枚の「再開」を出す"""
        from atelier.ai import phases
        from atelier.ai.engine import Stopped
        from tests.test_draw import wait_bg, wait_idle
        w,drawn=self.w,[]
        hold=self._held_draw({101},drawn)
        def fake(painter,prompt,seed,*a,**kw):
            if seed==102:
                raise Stopped("描画先が変わりました")
            return hold(painter,prompt,seed,*a,**kw)
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)), patch.object(phases,"draw",fake):
            self._ask_images(101,2)
            wait_idle(self.qapp,w)
            wait_bg(self.qapp,w)
            self.assertEqual(drawn,[101])
            self.assertFalse(w.activity.resume_tool.isHidden())
            self.assertIn("101 の保留",w.activity.resume_tool.toolTip())

    def test_the_offer_goes_away_when_the_stopped_run_drops_its_record(self):
        """B-741: 止めた一括生成の記録は、裏の片付けで消える。消えた記録の「再開」を残さず、ほかの記録の「再開」を出す"""
        import time
        w=self.w
        begun=[]
        choose(w,PRECISE)
        def slow(*_a,**_k):
            begun.append(1)
            while True:
                time.sleep(0.01)
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)), patch.object(w.studio,"draw",slow):
            pause_keep.save("rest","draw","残りの枚",{"text":"still life","seeds":[8],"size":[64,96]})
            os.utime(Path(d)/"rest.json",(1,1))
            pause_keep.save("batch","batch","一括生成の続き",
                            {"jobs":[{"line":1,"text":"still life","count":1,"seed":7,"negative":""}],"start":0,"done":[],"failed":[]})
            w.offer_paused(quiet=True)
            w.activity.resume_tool.click()
            self._wait_drawing(begun,1)
            w.stop()
            self._wait_stopped()
            self.assertEqual([r["key"] for r in pause_keep.listing()],["rest"])
            self.assertFalse(w.activity.resume_tool.isHidden())
            self.assertIn("続きから: 残りの枚",w.activity.resume_tool.toolTip())
            self.assertTrue(w.activity.resume_pick.isHidden())

    def test_resume_is_offered_when_only_an_earlier_image_is_held(self):
        """B-742: 初めの回で途中の枚だけが保留になり、最後の枚が描けて終わったときも「再開」を出す"""
        from atelier.ai import phases
        from tests.test_draw import wait_bg, wait_idle
        w=self.w
        for held in ({102},{101,103},set()):
            drawn=[]
            with self.subTest(held=held), TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)), \
                    patch.object(phases,"draw",self._held_draw(held,drawn)):
                w.offer_paused(quiet=True)   # 前の組の「再開」を片付ける
                self._ask_images(101,4)
                wait_idle(self.qapp,w)
                wait_bg(self.qapp,w)
                self.assertEqual(drawn,[101,102,103,104])
                self.assertEqual({r["label"] for r in pause_keep.listing()},{f"{seed} の保留" for seed in held})
                self.assertEqual(not w.activity.resume_tool.isHidden(),bool(held))

    def test_a_record_that_cannot_start_does_not_block_the_others(self):
        """B-691: 使った模型が手元に無い・途中保存が読めない記録は、残したまま次の「再開」をほかの記録へ進める"""
        w=self.w
        choose(w,PRECISE)
        job={"text":"still life","seeds":[7],"size":[64,96],"model":"animagine-xl-4.0"}
        good={"st":{"image":Image.new("RGB",(64,96),"white"),"layers":{}},"plan":{}}
        for n,(why,state) in enumerate((("模型が無い",good),("読めない",{"broken":1}))):
            stuck=f"stuck{n}"
            with self.subTest(why=why), TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)), \
                    patch("atelier.models.first_setup.has_image",return_value=False):
                pause_keep.save("rest","draw","残りの枚",{"text":"still life","seeds":[8],"size":[64,96]})
                os.utime(Path(d)/"rest.json",(1,1))
                pause_keep.save(stuck,"phases","始められない枚",job,state)
                w.offer_paused(quiet=True)
                self.assertIn("始められない枚",w.activity.resume_tool.toolTip())
                self._press_resume()
                self.assertEqual({r["key"] for r in pause_keep.listing()},{stuck,"rest"})
                self.assertFalse(w.activity.resume_tool.isHidden())
                self.assertIn("残りの枚",w.activity.resume_tool.toolTip())

    def test_the_user_picks_which_record_to_resume(self):
        """B-691: 続きが 2 件以上あれば、「再開」の横の矢印から選べる。1 件なら矢印を出さない"""
        w=self.w
        picked=[]
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)), \
                patch.object(w,"resume_paused",side_effect=lambda k: picked.append(k) or True):
            for key in ("a","b","c"):
                pause_keep.save(key,"draw",f"R&B {key}",{"text":"still life","seeds":[8],"size":[64,96]})
            w.offer_paused(quiet=True)
            tool=w.activity.resume_tool
            pick=w.activity.resume_pick
            rows=[pick.itemText(i) for i in range(pick.count())]
            self.assertEqual(sorted(x[:5] for x in rows),["R&B a","R&B b","R&B c"])
            pick.setCurrentIndex(next(i for i,x in enumerate(rows) if x.startswith("R&B b")))
            self.assertEqual(picked,[])   # 選んだだけでは始まらない
            w.offer_paused(quiet=True)
            self.assertTrue(pick.currentText().startswith("R&B b"))   # 出し直しても選んだ物のまま
            w.offer_paused()
            self.assertEqual(pick.currentIndex(),0)   # 知らせを出したときは、知らせた絵が始まる
            pick.setCurrentIndex(next(i for i in range(pick.count()) if pick.itemText(i).startswith("R&B b")))
            tool.click()
            self.assertEqual(picked,["b"])
            self.assertTrue(tool.isHidden())
            pause_keep.clear("a")
            pause_keep.clear("b")
            w.offer_paused(quiet=True)
            self.assertTrue(pick.isHidden())
            self.assertTrue(w.activity.resume_name.text().startswith("R&B c"))
            tool.click()
            self.assertEqual(picked,["b","c"])

    def test_the_list_of_paused_pictures_is_wide_and_away_from_the_stop_button(self):
        """B-756: 止めた絵を選ぶ一覧は、左の自分の行に中身の読める幅で出す。前は緊急停止のすぐ左の細い矢印だけだった"""
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QApplication
        w=self.w
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)):
            for key in ("a","b"):
                pause_keep.save(key,"draw",f"雪の騎士 {key}",{"text":"still life","seeds":[8],"size":[64,96]})
            w.offer_paused(quiet=True)
            w.activity.stop_tool.show()
            view=w.activity.progress_view
            view.window().show()
            for _ in range(5):
                QApplication.processEvents()
            box=lambda x: (x.mapTo(view,QPoint(0,0)),x.size())
            (pick,size),(stop,_),(tool,_)=box(w.activity.resume_pick),box(w.activity.stop_tool),box(w.activity.resume_tool)
            self.assertGreaterEqual(size.width(),160)
            self.assertLess(pick.x(),view.width()//3)
            self.assertGreater(pick.y(),stop.y()+w.activity.stop_tool.height()-1)
            self.assertLessEqual(tool.x()-(pick.x()+size.width()),12)   # 選んだ絵と「再開」が離れない
            pause_keep.clear("a")
            w.offer_paused(quiet=True)
            for _ in range(5):
                QApplication.processEvents()
            (name,size),(tool,_)=box(w.activity.resume_name),box(w.activity.resume_tool)
            self.assertFalse(w.activity.resume_name.isHidden())
            self.assertLessEqual(tool.x()-(name.x()+size.width()),12)
        from atelier.panels.activity_panel import ActivityPanel
        panel=ActivityPanel()
        view=panel.progress_view
        self.addCleanup(view.close)
        panel.stop_tool.setText("■ 緊急停止")
        panel.stop_tool.show()
        panel.offer_resume("続きから",None,[("雪の騎士 a　12/26",None,"a"),("雪の騎士 b　12/26",None,"b")])
        view.show()
        view.resize(165,view.height())
        QApplication.processEvents()
        head,row=(view.layout().itemAt(i).minimumSize().width() for i in (0,1))
        self.assertLessEqual(row,head)   # 狭い欄でも、この行のせいで緊急停止が欄の外へ出ない
        view.resize(700,view.height())
        panel.offer_resume("続きから",None,[("とても長い名前の絵 "*12,None,"a")])
        QApplication.processEvents()
        view.resize(200,view.height())   # 長い名前を広い欄で出してから狭めても、「再開」が欄の中に残る
        QApplication.processEvents()
        tool=panel.resume_tool
        self.assertEqual(view.width(),200)
        self.assertLessEqual(tool.mapTo(view,QPoint(0,0)).x()+tool.width(),200)

    def test_the_picked_picture_starts_even_when_names_are_the_same(self):
        """B-756: 名前と時刻が同じ絵があっても、出し直したあとに選んだ絵が始まり、「再開」の説明にもその絵の名前が出る"""
        from atelier.panels.activity_panel import ActivityPanel
        panel,began=ActivityPanel(),[]
        self.addCleanup(panel.progress_view.close)
        rows=[(name,lambda k=k: began.append(k),k) for name,k in (("絵A",1),("同じ絵",2),("同じ絵",3))]
        offer=lambda r: panel.offer_resume("続きから: "+r[0][0],r[0][1],r)
        offer(rows)
        panel.resume_pick.setCurrentIndex(2)
        self.assertIn("続きから: 同じ絵",panel.resume_tool.toolTip())
        offer(rows)
        offer([rows[1],rows[2],rows[0]])
        panel.resume_tool.click()
        self.assertEqual(began,[3])
        offer(rows[:2])   # 選んだ絵が無くなれば先頭に戻り、説明も先頭の絵になる
        self.assertIn("続きから: 絵A",panel.resume_tool.toolTip())
        panel.resume_tool.click()
        self.assertEqual(began,[3,1])

    def test_resume_draws_from_the_kept_rough(self):
        """B-693: ラフ・参考画像を元にした回の続きは、残した元の絵と強さで描く。元の絵の控えが読めなければ、別の絵を描かずに知らせる"""
        from atelier.app.settings import AI_MODE
        w=self.w
        choose(w,AI_MODE)
        rough=Image.new("RGB",(64,96),"red")
        job={"text":"still life","seeds":[7],"size":[64,96],"given":["base"],"strength":0.5,"ref_scale":0.3}
        with TemporaryDirectory() as d, patch.object(pause_keep,"ROOT",Path(d)):
            pause_keep.save("rough","draw","ラフの続き",job,{"base":rough})
            self._resume("rough")
            self.assertEqual(w.job.base.tobytes(),rough.tobytes())
            self.assertEqual((w.job.strength,w.job.ref_scale,w.job.reference),(0.5,0.3,None))
            w._end("")
            (Path(d)/"rough.pickle").unlink()
            with patch.object(QThread,"start",side_effect=AssertionError("元の絵なしで描き始めた")):
                self.assertFalse(w.resume_paused("rough"))
            self.assertIsNotNone(pause_keep.info("rough"))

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
