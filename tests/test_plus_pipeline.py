import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from PIL import Image,ImageDraw

PROMPT = ("gouache painting, one glossy teal ceramic mug and one matte red apple, "
          "a pale wooden kitchen table, off-white background, soft afternoon window light from the right")
from atelier.ai.plus_pipeline import Defect,HandObservation,Inspection,run,run_processing,polish,raised_arm_evidence


def _both_ink(im,_stop):
    """線画と清書の両方を出す試験の trace（Plus は線画・清書が欠けたら下塗りへ進まない。#401）"""
    yield im,[{"tool":"pen","points":[(10,30,.5),(40,43,.6)]}],"線画","pen"
    yield im,[{"tool":"pen","points":[(12,30,.5),(44,43,.6)]}],"清書","gpen"

class Painter:
    def __init__(self):
        self.paint_count=0
        self.redraw_count=0
        self.base=Image.new("RGB",(120,160),(243,234,220))
        ImageDraw.Draw(self.base).rectangle((27,30,94,135),fill=(176,109,88))
    def paint(self,*a,**kw):
        self.paint_count+=1
        return self.base.copy()
    def redraw(self,*a,**kw):
        self.redraw_count+=1
        return Image.new("RGB",self.base.size,(112,75,60))

class PlusPipelineTest(TestCase):
    def test_plus_cleanup_removes_detached_weak_mark_without_darkening(self):
        from atelier.ai.plus_pipeline import trace_progress
        ink=Image.new("RGB",(240,320),"white")
        d=ImageDraw.Draw(ink)
        for y in (30,60,90,120,150,180):
            d.line((30,y,180,y),fill=(40,40,40),width=2)
        d.line((40,210,52,210),fill=(195,195,195),width=1)  # detached texture
        d.line((40,183,52,183),fill=(195,195,195),width=1)  # weak detail beside strong stroke
        d.line((40,285,150,285),fill=(200,200,200),width=1)  # sustained structure
        with patch("atelier.ai.phase_tools.lines_from",return_value=ink), patch(
            "atelier.ai.scene_strokes.composition",return_value=([[(30,30),(180,30)]],None,None),
        ):
            passes={layer:(image,ops) for image,ops,layer,_ in trace_progress(ink)}
        line,initial=passes["線画"]
        clean,final=passes["清書"]
        # 線画は清書の元になる輪郭の線だけで、離れた弱い切れ端は線画にも描かない（糸くず）
        self.assertEqual(line.getpixel((45,210)),(255,255,255))
        self.assertEqual(clean.getpixel((45,210)),(255,255,255))
        self.assertEqual(clean.getpixel((45,183)),ink.getpixel((45,183)))
        self.assertEqual(clean.getpixel((100,285)),ink.getpixel((100,285)))
        self.assertEqual(clean.getpixel((100,150)),ink.getpixel((100,150)))
        self.assertFalse(any(any(round(p[1]) == 210 for p in op["points"]) for op in initial))
        self.assertFalse(any(any(p[1] == 210 for p in op["points"]) for op in final))

    def test_still_life_model_cues_keep_user_subjects_and_original_review(self):
        from atelier.ai.plus_pipeline import still_life_model_prompt
        p=Painter()
        submitted=[]
        checked=[]
        original_paint=p.paint
        p.paint=lambda prompt,*a,**kw: (submitted.append(prompt),original_paint(*a,**kw))[1]
        def inspect(image,prompt):
            checked.append(prompt)
            return Inspection(unknown=("種類と数は未確認",))
        with TemporaryDirectory() as folder, patch.dict(os.environ,{"ATELIER_EXPERIMENT_PLUS_STILL_MODEL_CUES":"1"}):
            r=run(p,PROMPT,19,p.base.size,Path(folder),be_inspected=inspect)
        expected=still_life_model_prompt(PROMPT)
        self.assertEqual(submitted,[expected])
        self.assertEqual(checked,[PROMPT])
        self.assertTrue(expected.startswith("a single glossy teal ceramic mug beside a single matte red apple"))
        self.assertIn("bare pale wood tabletop",expected)
        self.assertIn("soft afternoon window light from the right",expected)
        self.assertNotIn("kitchen",expected)
        self.assertEqual(r["phases"][0]["numbers"]["model_prompt"],expected)
        self.assertEqual((p.paint_count,p.redraw_count),(1,0))
        self.assertFalse(r["complete"])

    def test_unverified_still_life_cues_do_not_replace_default_generation(self):
        p=Painter()
        p.paint=Mock(wraps=p.paint)
        with TemporaryDirectory() as folder, patch.dict(os.environ,{"ATELIER_EXPERIMENT_PLUS_STILL_MODEL_CUES":"0"}):
            r=run(p,PROMPT,19,p.base.size,Path(folder),be_inspected=lambda *_:Inspection(unknown=("未確認",)))
        self.assertEqual(p.paint.call_args.args[0],PROMPT)
        self.assertNotIn("model_prompt",r["phases"][0]["numbers"])

    def test_still_life_cues_preserve_supported_variants_and_do_not_weaken_other_briefs(self):
        from atelier.ai.plus_pipeline import still_life_model_prompt
        req=("gouache painting, still life of one glossy cobalt blue ceramic teapot and 1 green pear on a wooden table, "
             "off-white background, no people")
        sent=still_life_model_prompt(req)
        self.assertIn("a single glossy cobalt blue ceramic teapot beside a single green pear",sent)
        self.assertIn("bare wood tabletop",sent)
        self.assertIn("no people",sent)
        self.assertNotIn("pale",sent)
        for unknown in (req+", fruit bowl",req.replace("gouache painting","watercolor"),"portrait with a wooden table",
                        req.replace("green pear","yellow pear"),req.replace("one glossy","two glossy"),
                        req.replace("on a wooden table","under a kitchen window")):
            self.assertEqual(still_life_model_prompt(unknown),unknown)

    def test_repairs_local_defect_and_protects_other_pixels(self):
        p=Painter()
        def check(image,_):
            if image.getpixel((60,66))==(176,109,88):
                return Inspection((Defect("hand","hand regions",(47,50,79,89)),))
            return Inspection(hands=(HandObservation((47,50,79,89),True),))
        with TemporaryDirectory() as folder:
            r=run_processing(p,"ink drawing",1,(120,160),Path(folder),be_inspected=check)
        self.assertEqual((p.paint_count,p.redraw_count),(1,1))
        self.assertFalse(r["complete"])
        self.assertTrue(any(s["phase"]=="局所修正を採用" for s in r["phases"]))
        self.assertEqual(r["image"].crop((0,0,46,160)).tobytes(),p.base.crop((0,0,46,160)).tobytes())
        self.assertEqual(r["image"].getpixel((60,66)),(112,75,60))

    def test_studio_plus_does_not_start_processing_or_change_generated_pixels(self):
        import json
        from atelier.ai.engine import Studio
        from atelier.ai.finishers import KEY
        from tests.test_draw import FakeWords

        for assessment in (Inspection(), Inspection((Defect("hand", "visible defect", (47,50,79,89)),))):
            with self.subTest(assessment=assessment), TemporaryDirectory() as folder:
                painter=Painter()
                painter.model="fake"
                studio=Studio(FakeWords(),painter,Path(folder))
                studio.way="plus"
                def read_only_view(image, *_args, **_kw):
                    # The inspection is handed a private copy of the candidate.
                    image.putpixel((3,3), (255,0,0))
                    return assessment
                with patch("atelier.ai.plus_pipeline.inspect",side_effect=read_only_view) as inspect, \
                     patch("atelier.ai.plus_pipeline.garment_repair",return_value=(painter.base,None)) as recolor, \
                     patch("atelier.ai.plus_pipeline.polish",return_value=(painter.base,None)) as finish:
                    _,path=studio.draw_anyway("raised right palm",17,size=painter.base.size)
                with Image.open(path) as saved:
                    self.assertEqual(saved.tobytes(),painter.base.tobytes())
                    meta=json.loads(saved.info[KEY])
                    self.assertEqual(meta["plus_review"]["defects"],[d.note for d in assessment.defects])
                    self.assertFalse(any(x["fixed"] for x in meta["phases"]))
                self.assertEqual((painter.paint_count,painter.redraw_count),(1,0))
                inspect.assert_called_once()
                recolor.assert_not_called()
                finish.assert_not_called()

    def test_engine_saves_original_when_initial_checker_throws(self):
        from atelier.ai.engine import Studio
        from atelier.ai.finishers import KEY
        from tests.test_draw import FakeWords
        p=Painter()
        p.model="fake"
        with TemporaryDirectory() as folder:
            studio=Studio(FakeWords(),p,Path(folder))
            studio.way="plus"
            with patch("atelier.ai.plus_pipeline.inspect",side_effect=OSError("checker offline")):
                _,path=studio.draw_anyway("navy coat",17,size=p.base.size)
            with Image.open(path) as saved:
                self.assertEqual(saved.tobytes(),p.base.tobytes())
                self.assertIn('"passed": false',saved.info[KEY])
            self.assertTrue(any("元の画像" in note for note in studio.last_left))
            self.assertEqual((p.paint_count,p.redraw_count),(1,0))

    def test_checker_failure_or_invalid_result_rejects_candidate_without_stopping(self):
        for failure in (OSError("checker offline"), None):
            with self.subTest(failure=failure), TemporaryDirectory() as folder:
                p=Painter()
                checker=Mock(side_effect=[Inspection((Defect("hand","hand regions",(47,50,79,89)),)),failure])
                result=run_processing(p,"ink drawing",1,p.base.size,Path(folder),be_inspected=checker,trace=lambda *_:())
                self.assertEqual((p.paint_count,p.redraw_count),(1,1))
                self.assertEqual(result["image"].tobytes(),p.base.tobytes())
                self.assertEqual(result["left"],["hand regions"])
                self.assertIn("局所修正を見送り",[row["phase"] for row in result["phases"]])
                self.assertFalse(any(row["phase"].startswith("修正後なぞり") for row in result["phases"]))

    def test_inspection_stop_is_not_treated_as_a_missing_checker(self):
        from atelier.ai.engine import Stopped
        p=Painter()
        with TemporaryDirectory() as folder, self.assertRaises(Stopped):
            run(p,"ink drawing",1,p.base.size,Path(folder),be_inspected=Mock(side_effect=Stopped),trace=_both_ink)

    def test_repair_rejected_if_checker_loses_visibility(self):
        p=Painter()
        def check(image,_):
            if image.getpixel((60,66))==(176,109,88):
                return Inspection((Defect("hand","hand regions",(47,50,79,89)),))
            return Inspection(unknown=("unreadable body",))
        with TemporaryDirectory() as folder:
            r=run_processing(p,"illustration",1,p.base.size,Path(folder),be_inspected=check)
        self.assertEqual(p.redraw_count,1)
        self.assertEqual(r["image"].tobytes(),p.base.tobytes())
        self.assertTrue(any(s["phase"]=="局所修正を見送り" for s in r["phases"]))

    def test_repair_cannot_hide_the_hand_while_another_hand_stays_readable(self):
        box=(47,50,79,89)
        second=HandObservation((88,100,109,137),True)
        for hands in ((second,), (second,HandObservation(box,False)),
                      (HandObservation(box,True),), (second,HandObservation(box,True,("余分な指",))),
                      (second,HandObservation(box,True),HandObservation((49,53,82,93),True))):
            with self.subTest(hands=hands), TemporaryDirectory() as folder:
                p=Painter()
                def check(image,_):
                    if image.getpixel((60,66))==(176,109,88):
                        return Inspection((Defect("hand","指の形",box),),hands=(second,))
                    return Inspection(hands=hands)
                r=run_processing(p,"portrait",1,p.base.size,Path(folder),be_inspected=check)
                self.assertEqual(p.redraw_count,1)
                self.assertEqual(r["image"].tobytes(),p.base.tobytes())
                self.assertTrue(any(s["phase"]=="局所修正を見送り" for s in r["phases"]))
                self.assertFalse(any(s["phase"].startswith("修正後なぞり") for s in r["phases"]))

    def test_missing_object_is_not_disguised_with_polish(self):
        p=Painter()
        with TemporaryDirectory() as folder:
            r=run(p,"gouache painting",1,p.base.size,Path(folder),
                  be_inspected=lambda im, prompt:Inspection((Defect("missing","no pear"),)))
        self.assertEqual(p.redraw_count,0)
        self.assertEqual(r["image"].tobytes(),p.base.tobytes())
        self.assertIn("no pear",r["left"])

    def test_unconfirmed_pose_skips_polish(self):
        p=Painter()
        with TemporaryDirectory() as folder:
            r=run(p,"illustration, raised right palm",1,p.base.size,Path(folder),
                  be_inspected=lambda *_:Inspection(unknown=("pose unreadable",)))
        self.assertEqual(r["image"].tobytes(),p.base.tobytes())
        self.assertIn("pose unreadable",r["left"])

    def test_polish_is_opt_out_and_preserves_outer_pixels(self):
        p=Painter()
        after,mask=polish(p.base,"colored illustration")
        self.assertIsNotNone(mask)
        self.assertNotEqual(after.getpixel((61,66)),p.base.getpixel((61,66)))
        self.assertEqual(after.getpixel((30,34)),p.base.getpixel((30,34)))
        same,mask=polish(p.base,"flat colors")
        self.assertIs(same,p.base)
        self.assertIsNone(mask)

    def test_unread_arm_is_unknown_not_pass(self):
        self.assertIsNone(raised_arm_evidence({},"right",100))
        self.assertEqual(raised_arm_evidence({"right_wrist":(5,35),"right_elbow":(6,60),
                         "left_wrist":(10,30),"left_elbow":(10,50)},"right",100),"反対側の手も上がっています")

    def test_engine_plus_traces_without_processing_or_legacy_retrace(self):
        from atelier.ai.engine import Studio
        from atelier.ai.finishers import KEY
        from tests.test_draw import FakeWords
        from unittest.mock import patch
        p=Painter()
        p.model="fake"
        with TemporaryDirectory() as folder:
            s=Studio(FakeWords(),p,Path(folder))
            s.way="plus"
            with patch("atelier.ai.plus_pipeline.inspect",return_value=Inspection(unknown=("unverified",))), \
                 patch.object(s,"_draw_phases",side_effect=AssertionError("legacy trace should not run")):
                _, output=s.draw_anyway("raised right palm",7,size=p.base.size)
            with Image.open(output) as im:
                self.assertEqual(im.tobytes(),p.base.tobytes())
                self.assertIn('"drawing_route": "plus"',im.info[KEY])
            self.assertEqual(p.paint_count,1)
            self.assertIn("unverified",s.last_left)

    def test_studio_plus_compiles_generation_only_and_keeps_saved_original(self):
        from unittest.mock import patch
        from atelier.ai.engine import Studio
        from atelier.ai.finishers import KEY
        from tests.test_draw import FakeWords
        from atelier.ai.plus_pipeline import still_life_model_prompt
        p=Painter()
        p.model="fake"
        original=p.paint
        p.paint=Mock(wraps=original)
        with TemporaryDirectory() as folder:
            s=Studio(FakeWords(),p,Path(folder))
            s.way="plus"
            with patch("atelier.ai.plus_pipeline.inspect",return_value=Inspection(unknown=("unverified",))) as qa, \
                 patch.dict(os.environ,{"ATELIER_EXPERIMENT_PLUS_STILL_MODEL_CUES":"1"}):
                _,out=s.draw_anyway(PROMPT,19,size=p.base.size)
            self.assertEqual(p.paint.call_args.args[0],still_life_model_prompt(PROMPT))
            self.assertEqual(qa.call_args.args[1],PROMPT)
            self.assertEqual(qa.call_args.kwargs["tags"],PROMPT)
            with Image.open(out) as im:
                import json
                data=json.loads(im.info[KEY])
                self.assertEqual(data["text"],PROMPT)
                self.assertEqual(data["drawing_route"],"plus")
                self.assertFalse(data["passed"])
            self.assertEqual(p.paint_count,1)

    def test_trace_preview_replays_pen_on_blank_paper_and_does_not_change_color_output(self):
        from atelier.ai.plus_pipeline import trace_progress
        from atelier.paint.stroke_render import render
        p=Painter()
        frames=list(trace_progress(p.base))
        self.assertGreaterEqual(len(frames),2)
        self.assertEqual([layer for _,_,layer,_ in frames],["線画","清書"])
        for img,ops,layer,tool in frames:
            self.assertTrue(all(s["tool"]==tool for s in ops))
            if not any(s.get("what")=="既存の線画をなぞる" for s in ops):
                self.assertEqual(img.tobytes(),render(ops,img.size).tobytes())
            self.assertNotEqual(img.tobytes(),p.base.tobytes())
        with TemporaryDirectory() as folder:
            r=run(p,"ink drawing",1,p.base.size,Path(folder),be_inspected=lambda *_:Inspection(unknown=("unverified",)))
            self.assertTrue((Path(folder)/"plus-trace-strokes.json").is_file())
        self.assertEqual(r["image"].tobytes(),p.base.tobytes())
        self.assertEqual(next(row for row in r["phases"] if row["phase"]=="下絵なぞり・塗り")["numbers"]["source"],"generated_guide")

    def test_facial_trace_depends_on_visible_edges_and_culls_only_interior(self):
        from atelier.ai.plus_pipeline import face_trace,clean_face_overdraw
        image=Image.new("RGB",(180,230),(218,177,149))
        pts={"left_eye":(65,95),"right_eye":(105,95),"nose":(82,121)}
        self.assertFalse(face_trace(image,pts))
        marks=ImageDraw.Draw(image)
        for x in (65,105):
            marks.ellipse((x-9,90,x+9,100),fill=(55,38,34))
        marks.ellipse((69,131,98,141),fill=(140,65,60))
        self.assertGreaterEqual(len(face_trace(image,pts)),3)
        paths=[[(30,90),(140,90)],[(19,199),(120,199)]]
        self.assertEqual(clean_face_overdraw(paths,{}),paths)
        out=clean_face_overdraw(paths,pts)
        points=[p for row in out for p in row]
        self.assertIn((30,90),points)
        self.assertNotIn((85,90),points)
        self.assertIn((19,199),points)

    def test_numeric_trace_coordinates_do_not_interrupt_fill_and_final_preview(self):
        import json
        import numpy as np
        p=Painter()
        def trace(im,_stop):
            yield im,[{"tool":"pen","points":[(2,3,.8)]}],"線画","pen"
            yield im,[{"tool":"pen","points":[(np.int64(2),np.int64(3),np.float64(.8))]}],"清書","gpen"
        with TemporaryDirectory() as folder:
            out=run(p,"portrait",1,p.base.size,Path(folder),trace=trace,
                    be_inspected=lambda *_:Inspection(unknown=("unverified",)))
            data=json.loads((Path(folder)/"plus-trace-strokes.json").read_text())
        self.assertEqual(data["清書"][0]["points"][0],[2,3,.8])
        names=[row["phase"] for row in out["phases"]]
        self.assertEqual(names.count("下絵なぞり・塗り"),1)
        self.assertLess(names.index("下絵なぞり・塗り"),names.index("指示と崩れの確認"))
        self.assertEqual(names[-1],"仕上がりの確認")

    def test_missing_clean_line_stops_before_the_underpaint(self):
        """#401: 清書が描かれなかったら、欠けた工程の名前と理由を知らせて止め、下塗りから後の段へ進まない。描いた線画は作業途中として渡す"""
        from atelier.ai.plus_pipeline import PlusReplayIncomplete
        p=Painter()
        said,staged=[],[]
        def trace(im,_stop):
            yield im,[{"tool":"pen","points":[(10,30,.5),(40,43,.6)]}],"線画","pen"
            yield im,[],"清書","gpen"
        with TemporaryDirectory() as folder, self.assertRaises(PlusReplayIncomplete) as got:
            run(p,"portrait",1,p.base.size,Path(folder),trace=trace,say=said.append,
                on_stage=lambda _im,row:staged.append(row["phase"]),
                be_inspected=lambda *_:Inspection(unknown=("unverified",)))
        self.assertIn("清書",str(got.exception))
        self.assertIsNotNone(got.exception.partial)
        self.assertIn("下絵なぞり・線画",staged)
        self.assertFalse([name for name in staged if name.endswith(("塗り","影","明暗","ハイライト","仕上げ"))],staged)
        self.assertNotIn("仕上がりの確認",staged)
        self.assertTrue(any("清書" in line and "下塗りへ進まず" in line for line in said),said)

    def test_blue_mass_check_rejects_specks_and_reports_multiple_clear_objects_only(self):
        from atelier.ai.plus_pipeline import blue_object_evidence
        im=Image.new("RGB",(256,384),(232,229,219))
        d=ImageDraw.Draw(im)
        d.ellipse((23,110,115,215),fill=(36,62,119))
        d.ellipse((67,37,71,42),fill=(36,62,119))
        self.assertEqual(len(blue_object_evidence(im)),1)
        d.ellipse((155,120,224,200),fill=(36,63,123))
        self.assertEqual(len(blue_object_evidence(im)),2)

    def test_head_tilt_needs_a_visible_wrist_and_two_eyes(self):
        from atelier.ai.plus_pipeline import head_tilt_evidence,relative_head_tilt
        info={"left_eye":(60,51),"right_eye":(85,42),"right_wrist":(24,53)}
        self.assertEqual(relative_head_tilt("head tilted toward the raised hand"),1)
        self.assertTrue(head_tilt_evidence(info,"right",1))
        self.assertEqual(head_tilt_evidence(info,"right",-1),"顔を傾けた方向が指示と逆です")
        self.assertIsNone(head_tilt_evidence(info,"left",1))

    def test_existing_ink_reveal_keeps_the_target_and_has_intermediate_paths(self):
        from atelier.paint.plus_reveal import InkTraceReplay
        from atelier.app.window.image_convert import qimage_to_pil
        base=Image.new("RGB",(120,160),"white")
        target=base.copy()
        ImageDraw.Draw(target).line([(10,30),(99,70),(105,110)],fill=(20,20,20),width=3)
        replay=InkTraceReplay(base,target,[{"points":[(10,30,.5),(40,43,.6),(99,70,.7),(105,110,.2)]}],target.size,frames=15)
        rendered=[]
        for _ in range(15):
            try:
                rendered.append(qimage_to_pil(replay.frame()[0]).convert("RGB").tobytes())
            except StopIteration:
                break   # 描き終えたら終わる（#460）
        self.assertEqual(rendered[-1],target.tobytes())
        self.assertGreater(len(set(rendered)),2)
        self.assertNotEqual(rendered[3],target.tobytes())

    def test_review_and_correction_run_during_first_replay_then_replay_changed_ink(self):
        from threading import Event
        p=Painter()
        checking=Event()
        replaying=Event()
        changed=[]
        unedited=p.base.getpixel((60,66))
        def check(im,_prompt):
            if im.getpixel((60,66))==unedited:
                checking.set()
                self.assertTrue(replaying.wait(3))
                return Inspection((Defect("hand","hand regions",(47,50,79,89)),))
            return Inspection(hands=(HandObservation((47,50,79,89),True),))
        def trace(im,_stop):
            changed.append(im.getpixel((60,66))!=unedited)
            if not changed[-1]:
                self.assertTrue(checking.wait(3))
                replaying.set()
            yield im,[{"tool":"pen","what":"test","points":[(10,30,.5),(40,43,.6)]}],"線画","pen"
        with TemporaryDirectory() as folder:
            r=run_processing(p,"ink drawing",1,p.base.size,Path(folder),trace=trace,be_inspected=check)
        self.assertEqual(changed,[False], "the repair must not retrace the entire picture")
        names=[row["phase"] for row in r["phases"]]
        self.assertEqual(names.count("下絵なぞり・塗り"),1)
        self.assertLess(names.index("下絵なぞり・塗り"),names.index("局所修正を採用"))
        self.assertLess(names.index("局所修正を採用"),names.index("修正後なぞり・補修"))
        repaired=next(row for row in r["phases"] if row["phase"]=="修正後なぞり・補修")
        x0,y0,x1,y1=repaired["numbers"]["repair_bounds"]
        self.assertTrue(47<=x0<x1<=79 and 50<=y0<y1<=89)
        self.assertTrue(next(row for row in r["phases"] if row["phase"]=="局所修正を採用")["numbers"]["background"])

    def test_repair_of_requested_coat_color_cannot_paint_a_scarf_or_face(self):
        import numpy as np
        from atelier.ai.plus_pipeline import garment_repair
        pic=Image.new("RGB",(220,290),(231,227,214))
        d=ImageDraw.Draw(pic)
        d.rectangle((42,121,180,275),fill=(166,129,106))
        d.ellipse((76,48,140,118),fill=(223,161,133))
        d.rectangle((83,114,138,146),fill=(186,47,36))
        skin=np.zeros((290,220),dtype=np.uint8)
        skin[122:275,43:181]=4
        skin[114:147,83:139]=17
        out,e=garment_repair(pic,"person in a navy coat and a red scarf",parts=skin)
        self.assertIsNotNone(e)
        self.assertLess(e["navy_before"],.15)
        self.assertGreater(e["navy_after"],.83)
        self.assertEqual(out.getpixel((104,133)),pic.getpixel((104,133)))
        self.assertEqual(out.getpixel((104,82)),pic.getpixel((104,82)))
        self.assertIs(garment_repair(pic,"no navy coat",parts=skin)[0],pic)
