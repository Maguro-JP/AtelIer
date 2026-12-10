"""Verify separated Pro stages and the gates between them with deterministic fixtures."""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
import numpy as np
from PIL import Image, ImageDraw
from atelier.ai import phases, phase_tools as pt, clean_review
from atelier.ai.pro_art import stages, review
from atelier.ai.pro_art.effects import atmosphere
from tests.test_editing import app
from tests.test_phase_tools import Clean


def portrait():
    picture = Image.new("RGB", (224, 288), "#dfe5e9")
    labels = Image.new("L", picture.size)
    p, m = ImageDraw.Draw(picture), ImageDraw.Draw(labels)
    def ellipse(box, rgb, k):
        p.ellipse(box, fill=rgb, outline="black", width=2)
        m.ellipse(box, fill=k)
    def polygon(points, rgb, k):
        p.polygon(points, fill=rgb, outline="black")
        m.polygon(points, fill=k)
    polygon([(68,158),(153,157),(214,287),(22,287)],"#b48e78",4)
    ellipse((48,21,185,178),"#30344f",2)
    ellipse((70,65,159,165),"#e1b898",11)
    p.arc((68,34,159,101),180,300,fill="#7179a1",width=8)
    p.arc((83,95,107,117),170,355,fill="#322630",width=3)
    p.arc((124,92,150,113),173,355,fill="#322630",width=3)
    p.arc((103,122,130,143),12,160,fill="#99464c",width=3)
    polygon([(58,157),(139,155),(182,170),(173,204),(71,197)],"#a13650",17)
    p.polygon([(72,176),(173,172),(166,190),(80,189)],fill="#762c41")
    p.polygon([(155,203),(180,209),(200,286),(165,286)],fill="#8b6859")
    return picture,np.asarray(labels)


class Seen(Clean):
    failures=[]


class Painter:
    def __init__(self,image):
        self.image=image
        self.calls=0

    def paint(self,*args,**kwargs):
        self.calls+=1
        return self.image.copy()


class ProArtTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt=app()

    def test_only_observed_collinear_gaps_join(self):
        from atelier.ai.pro_art.inking import join_supported
        left=[(4.,10.),(16.,10.)]
        collinear=[(22.,10.),(38.,10.)]
        separate=[(22.,13.),(38.,13.)]
        evidence=np.zeros((40,44),bool)
        self.assertEqual(len(join_supported([left,collinear,separate],evidence)),3)
        evidence[10,16:23]=True
        joined=join_supported([left,collinear,separate],evidence)
        self.assertEqual(len(joined),2)
        self.assertIn(separate,joined)
        self.assertIn(left+collinear,joined)

    def test_two_confirmed_gaps_become_one_pen_stroke(self):
        from atelier.ai.pro_art.inking import join_supported
        a = [(4., 10.), (16., 10.)]
        b = [(34., 10.), (22., 10.)]  # Stored in reverse.
        c = [(40., 10.), (54., 10.)]
        other = [(40., 14.), (54., 14.)]
        evidence = np.zeros((24, 60), bool)
        evidence[10, 16:23] = True
        self.assertEqual(len(join_supported([a, b, c, other], evidence)), 3)
        evidence[10, 34:41] = True
        self.assertEqual(join_supported([a, b, c, other], evidence),
                         [a + b[::-1] + c, other])

    def test_garment_join_is_not_discarded_as_a_luminance_shadow(self):
        from atelier.ai.pro_art.inking import split_structural
        rgb=np.full((88,110,3),225,dtype=np.uint8)
        rgb[:,30:58]=40
        for x in range(58,110):
            rgb[:,x]=int(40+min(195,(x-58)*5))
        labels=np.full(rgb.shape[:2],4,dtype=np.uint8)
        paths=[[(x,12),(x,71)] for x in (30,78)]
        chosen=split_structural(Image.fromarray(rgb),labels,paths)
        self.assertEqual(len(chosen),1)
        self.assertAlmostEqual(chosen[0][0][0],30)

    def test_monochrome_portrait_uses_structural_ink_without_color(self):
        from atelier.ai.pro_art import inking
        reference,labels=portrait()
        prompt="portrait, woman, line art only"
        with TemporaryDirectory() as folder, patch.object(pt,"parts",return_value=labels), patch.object(
                inking,"select",wraps=inking.select) as selected:
            p=Painter(reference)
            result=phases.draw(p,prompt,11,reference.size,Path(folder),original_request=prompt,
                               only_draw=True,prefer_quality=True,ink_first=True,checks=Seen,thinker_model=None)
            self.assertTrue(selected.called)
            self.assertEqual(p.calls,1)
            self.assertEqual([r["phase"] for r in result["phases"] if r.get("image")],["線画","線の仕上げ"])
            self.assertFalse((Path(folder)/"layer-06-下塗り.png").is_file())

    def test_pro_layers_are_independent(self):
        reference,labels=portrait()
        clean=Image.new("L",reference.size,255)
        ImageDraw.Draw(clean).line((44,141,173,141),fill=0,width=3)
        canvas=stages.paint_flats(reference,clean,labels)
        self.assertIsNotNone(canvas)
        before=np.asarray(canvas["image"]).copy()
        self.assertTrue(stages._matching(canvas,clean))
        changed=clean.copy();changed.putpixel((0,0),0)
        self.assertFalse(stages._matching(canvas,changed))
        self.assertTrue(np.array_equal(before,np.asarray(canvas["image"])))
        safety=labels>0
        out,overlay=atmosphere(canvas["image"],safety)
        self.assertFalse(overlay.getbbox())
        self.assertEqual(out.tobytes(),canvas["image"].tobytes())
        out,overlay=atmosphere(canvas["image"],safety,enabled=True)
        self.assertTrue(overlay.getbbox())
        self.assertTrue(np.array_equal(before[safety],np.asarray(out)[safety]))
        self.assertFalse(np.asarray(overlay)[safety,3].any())

    def test_review_never_skips_failed_clean_to_color(self):
        seen={"hands":[{"box":[0,0,20,25],"seen":True,"measure":{"count":5},"bad":[]}]}
        self.assertTrue(clean_review.hands(seen,{"hands":[]}))
        self.assertFalse(clean_review.hands(seen,seen))
        e={stage:{"status":"pass"} for stage in review.ORDER}
        e["清書"]={"status":"unread"};e["下塗り"]={"status":"fail"}
        self.assertEqual(review.final_route(e)["return_to"],"清書")
        self.assertFalse(review.final_route(e)["complete"])
        e["清書"]={"status":"pass"};e["下塗り"]={"status":"pass"}
        e["エフェクト"]={"status":"skip","optional":True}
        self.assertTrue(review.final_route(e)["complete"])
        self.assertEqual(review.retry_from(["線画","清書","下塗り","影"],{"1":{"線":["欠け"]},"3":{"影":["逆方向"]}},"影"),"清書")
        self.assertEqual(review.retry_from(["線画","清書","下塗り","影"],{"1":{"線":[]},"2":{"色":["塗り残し"]}},"影"),"下塗り")

    def test_live_pro_stage_schedule(self):
        reference,labels=portrait()
        req="portrait, woman in a red scarf and coat, illustration, background glow"
        with TemporaryDirectory() as folder, patch.object(pt,"parts",lambda _:labels), patch.object(
                pt,"light",return_value={"readable":True,"dx":-20,"dy":-25,"side":"左"}):
            output=Path(folder)
            painter=Painter(reference)
            got=phases.draw(painter,req,3,reference.size,output, original_request=req,
                            prefer_quality=True,ink_first=True,only_draw=True,checks=Seen,
                            thinker_model=None)
            self.assertEqual(painter.calls,1)
            self.assertFalse(any(x["phase"] in (1,2) for x in got["plan"]))
            stage_names=[x["phase"] for x in got["phases"]]
            self.assertEqual([k for k in stage_names if k in ("清書","下塗り","影","面の光","ハイライト")],
                             ["清書","下塗り","影","面の光","ハイライト"])
            self.assertTrue((output/"layer-06-下塗り.png").is_file())
            self.assertTrue((output/"mask-08-落ちる影.png").is_file())
            self.assertTrue((output/"mask-09-面の光.png").is_file())
            self.assertTrue((output/"mask-10-ハイライト.png").is_file())
            self.assertTrue((output/"layer-10-エフェクト.png").is_file())

    def test_clean_check_does_not_repaint_or_remove_tone(self):
        from atelier.ai.pro_art.stages import cleanup_preview
        ink = Image.new("RGB", (70, 50), "white")
        ImageDraw.Draw(ink).line([(7, 6), (52, 6)], fill="black", width=2)
        ImageDraw.Draw(ink).point((63, 39), fill="black")
        tone = Image.new("RGBA", ink.size, (38, 38, 38, 0))
        ImageDraw.Draw(tone).rectangle((18, 17, 41, 25), fill=(38, 38, 38, 140))
        old = ink.tobytes()
        shown = cleanup_preview(ink, tone)
        self.assertEqual(ink.tobytes(), old)
        repaired = ink.copy()
        ImageDraw.Draw(repaired).point((63, 39), fill="white")
        updated = cleanup_preview(repaired, tone)
        differs = np.any(np.asarray(shown) != np.asarray(updated), axis=2)
        self.assertEqual(np.argwhere(differs).tolist(), [[39, 63]])
        self.assertEqual(updated.getpixel((20, 18)), shown.getpixel((20, 18)))
        self.assertEqual(updated.getpixel((23, 6)), (0, 0, 0))

    def test_cleanup_keeps_pen_centers_and_never_revives_an_erased_line(self):
        from atelier.ai.pro_art.inking import accepted_paths
        before=Image.new("RGB",(90,75),"white")
        d=ImageDraw.Draw(before)
        d.line([(10,20),(75,20)],fill="black",width=3)
        d.line([(10,35),(75,35)],fill="black",width=3)
        d.line([(10,48),(75,48)],fill="black",width=2) # raster hatching, not a structural path
        after=before.copy()
        d=ImageDraw.Draw(after)
        d.rectangle((35,16,52,23),fill="white")
        d.line([(20,56),(60,56)],fill="black",width=3)
        paths,n=accepted_paths(before,after,[[(10,20),(75,20)],[(10,35),(75,35)]],1)
        self.assertEqual(n,2)
        self.assertEqual(paths[2],[(10,35),(75,35)])
        self.assertTrue(all(not (38 < x < 50) for path in paths[:2] for x,_ in path))
        self.assertTrue(any(all(54 <= y <= 57 for _,y in path) for path in paths[3:]))
        self.assertFalse(any(any(45 < y < 51 for _,y in path) for path in paths))

    def test_hair_perimeter_preserves_open_crop(self):
        from atelier.ai.pro_art.inking import observed_silhouette
        ref,labels=portrait()
        area,paths=observed_silhouette(ref,labels)
        self.assertTrue(paths)
        # The shoulder continues out of frame; a hair-contour repair
        # must not draw a line to "close" the crop mask there.
        self.assertTrue(area[-1].any())
        self.assertTrue(all(0 < y < 199 for path in paths for _,y in path))

    def test_hard_shadow_does_not_become_a_solid_line(self):
        from atelier.ai.pro_art.inking import split_structural
        a=np.full((80,100,3),202,dtype=np.uint8)
        a[:,10:40]=(187,164,138);a[:,40:70]=(147,128,106)
        a[:,70:90]=(75,145,172);a[:,53:56]=(25,23,24)
        part=np.zeros((80,100),dtype=np.uint8);part[:,10:90]=4
        paths=split_structural(Image.fromarray(a),part,[[(x,10),(x,69)] for x in (10,40,54,70,90)])
        self.assertEqual({round(path[0][0]) for path in paths},{10,54,70,90})

    def test_uncertain_wrist_does_not_invent_a_hand_at_crop_edge(self):
        crop={"hands":[{"box":[0,70,30,100],"seen":True,"measure":{},
                         "missed":True,"arm_share":0,"bad":["手の形が読めない"]}]}
        self.assertFalse(clean_review.hands(crop, {}, size=(100,100)))
        self.assertTrue(clean_review.hands(crop, {}, size=(100,100), require_visible=True))
        self.assertTrue(clean_review.hands(crop, {}, size=(100,200)))

    def test_pausing_before_shadows_keeps_the_same_filled_geometry(self):
        from atelier.files import pause_keep
        from atelier.ai.pro_art import shade
        reference,labels=portrait()
        engine=shade.native_shadow
        request="portrait, woman, plain color illustration"
        with TemporaryDirectory() as folder, patch.object(pause_keep,"ROOT",Path(folder)/"pause"), patch.object(
                pt,"parts",lambda _:labels), patch.object(
                pt,"light",return_value={"readable":True,"dx":-20,"dy":-25,"side":"左"}):
            maker=Painter(reference)
            args=(maker,request,7,reference.size,Path(folder)/"first")
            kwargs=dict(prefer_quality=True,ink_first=True,only_draw=True,checks=Seen,thinker_model=None)
            baseline=phases.draw(*args,**kwargs)
            self.assertEqual(maker.calls,1)
            retry=Painter(reference)
            args=(retry,request,7,reference.size,Path(folder)/"retry")
            kwargs["pause_key"]="ink-to-color"
            with patch.object(shade,"native_shadow",side_effect=TimeoutError("fixed interrupt")):
                with self.assertRaises(pause_keep.Paused):
                    phases.draw(*args,**kwargs)
            saved=pause_keep.state("ink-to-color")
            self.assertEqual(saved["st"]["pro_art"]["flat"].mode,"RGBA")
            with patch.object(shade,"native_shadow",side_effect=engine) as resumed_shadow:
                again=phases.draw(*args,**kwargs,resume=True)
            self.assertEqual(retry.calls,1)
            self.assertEqual(baseline["image"].tobytes(),again["image"].tobytes())
            self.assertTrue(resumed_shadow.called)
