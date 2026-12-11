"""Restart old construction checkpoints without replacing their accepted work."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PIL import Image, ImageDraw
from atelier.ai import phases
from atelier.ai.engine import Stopped
from atelier.ai.phase_plan import step
from atelier.bench.phase_bench import NoChecks
from atelier.files import pause_keep

class NoPaint:
    def paint(self,*args,**kwargs):
        raise AssertionError("resume would request new model paint")

class OldConstructionResume(unittest.TestCase):
    def setup_snapshot(self, home, where, *, reference=True, prior_line=False):
        shape=Image.new("RGB",(64,96),"white")
        ImageDraw.Draw(shape).ellipse((10,20,41,60),outline="black")
        steps=[step("draw", i) for i in (1,2,3,4,5)]
        for row in steps[:where]:
            row["status"]="done"
        state={"plan":{"steps":steps,"pos":where},"st":{"image":shape.copy(),"base":{"image":shape.copy()} if reference else {},
               "layers":{"ラフ":shape.copy(),"アタリ":shape.copy(),"線画":shape.copy()} if where>2 else {"ラフ":shape.copy()},
               "points":{},"prompt":"1girl, red scarf","seed":7,"ink_first":False},
               "final":{},"entry":{},"history":[],"visits":[0]*len(phases.NAMES),"backs":0,"total":where,"fixes":0,
               "tries":{},"passed_over":[],"phase_left":{}}
        if prior_line:
            state["st"]["layers"]["線画"]=shape.copy()
        pause_keep.save("old","phases","previous",{},state)
        return (home/"paused"/"old.pickle").read_bytes()
    def first(self, where, *, reference=True, prior_line=False):
        with TemporaryDirectory() as d:
            home=Path(d)
            with patch.object(pause_keep,"ROOT",home/"paused"):
                before=self.setup_snapshot(home,where,reference=reference,prior_line=prior_line)
                seen=[]
                def say(msg):
                    if msg.startswith("工程 "):
                        seen.append(msg)
                        raise Stopped()
                try:
                    phases.draw(NoPaint(),"1girl, red scarf",7,(64,96),home/"draft",say=say,checks=NoChecks,
                                thinker_model=None,prefer_quality=True,ink_first=True,resume=True,pause_key="old")
                except Stopped:
                    pass
                self.assertEqual((home/"paused"/"old.pickle").read_bytes(),before)
                return seen
    def test_early_legacy_rough_skips_to_line(self):
        self.assertIn("線画／描く", self.first(0)[0])
    def test_early_legacy_atari_skips_to_line(self):
        self.assertIn("線画／描く", self.first(1)[0])
    def test_legacy_cleanup_does_not_redraw_accepted_line(self):
        self.assertIn("清書／描く", self.first(3)[0])
    def test_legacy_sketch_without_reference_is_not_blank_regenerated(self):
        with self.assertRaisesRegex(pause_keep.Paused,"元絵"):
            self.first(0,reference=False)
    def test_old_atari_can_draw_native_line_without_modifying_saved_art(self):
        from tests.test_editing import app
        from atelier.paint import stroke_render
        keep_app=app()
        self.assertIsNotNone(keep_app)
        with TemporaryDirectory() as d:
            home=Path(d)
            with patch.object(pause_keep,"ROOT",home/"paused"), patch.object(stroke_render,"_render_pil",side_effect=AssertionError("native Qt required")):
                before=self.setup_snapshot(home,1)
                seen=[]
                def preview(picture):
                    tag=picture.info[phases.PHASE_TAG]
                    seen.append((tag["phase"],tag.get("strokes") or (),picture))
                    raise Stopped()
                with self.assertRaises(Stopped):
                    phases.draw(NoPaint(),"1girl, red scarf",7,(64,96),home/"draft",on_preview=preview,checks=NoChecks,
                                thinker_model=None,prefer_quality=True,ink_first=True,only_draw=True,resume=True,pause_key="old")
                self.assertEqual([x[0] for x in seen],["線画"])
                self.assertTrue(seen[0][1])
                self.assertLess(seen[0][2].convert("L").getextrema()[0],255)
                self.assertEqual((home/"paused"/"old.pickle").read_bytes(),before)
    def test_fresh_first_draw_is_still_lineart(self):
        with TemporaryDirectory() as d:
            seen=[]
            def say(msg):
                if msg.startswith("工程 "):
                    seen.append(msg)
                    raise Stopped()
            with self.assertRaises(Stopped):
                phases.draw(NoPaint(),"1girl, red scarf",7,(64,96),Path(d),say=say,checks=NoChecks,
                            thinker_model=None,prefer_quality=True,ink_first=True,only_draw=True)
            self.assertIn("線画／描く",seen[0])
    def test_rewound_checkpoint_with_prior_line_is_not_overwritten(self):
        with self.assertRaisesRegex(pause_keep.Paused,"上書きせず"):
            self.first(0,prior_line=True)
