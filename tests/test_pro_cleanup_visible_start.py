"""Accepted lineart must not dim before the G pen has made any cleanup marks."""
import time
import unittest
from PIL import Image
from atelier.ai import stroke_shapes
from atelier.paint.stroke_render import render
from tests import test_pro_layers as helpers
from tests.test_pro_layers import W, H, lines

class CleanupStartsOverAcceptedInk(unittest.TestCase):
    setUp = helpers.ProLayersWindowTest.setUp
    _close = helpers.ProLayersWindowTest._close
    flat = helpers.ProLayersWindowTest.flat
    layer = helpers.ProLayersWindowTest.layer

    def case(self):
        w=self.w
        w.canvas.new_canvas(W,H)
        w.show_phase_work(lines(4,20),{"phase":"線画","tool":"pen"})
        w._phase_player.finish()
        accepted=self.layer("線画")
        ink=accepted.image.copy()
        original=self.flat().tobytes()
        ops=[stroke_shapes.stroke("gpen",(10,10,10),4,[(22,92),(30,88),(45,95),(58,94)],"cleanup",W,H)]
        w.show_phase_work(render(ops,(W,H)),{"phase":"清書","tool":"gpen","draw_on_layer":True,"strokes":ops})
        self.assertIs(self.layer("線画"),accepted)
        self.assertEqual(accepted.image,ink)
        self.assertEqual(accepted.opacity,1.0)
        self.assertEqual(self.flat().tobytes(),original)
        self.assertEqual(self.layer("清書").image.pixelColor(22,92).alpha(),0)
        return w,accepted,ink
    def test_stop_retains_original_opacity(self):
        w,accepted,ink=self.case()
        w._phase_player._tick()
        w._phase_player.finish()
        self.assertEqual(accepted.image,ink)
        self.assertEqual(accepted.opacity,1.0)
    def test_natural_completion_uses_separate_cleanup_layer(self):
        w,accepted,ink=self.case()
        player=w._phase_player
        deadline=time.monotonic()+4
        while player.active() and time.monotonic()<deadline:player._tick()
        self.assertFalse(player.active())
        self.assertEqual(accepted.image,ink)
        self.assertEqual(accepted.opacity,1.0)
        self.assertGreater(self.layer("清書").image.pixelColor(22,92).alpha(),0)
    def test_underpaint_entry_retains_lineart_under_partial_cleanup(self):
        w=self.w
        w.canvas.new_canvas(W,H)
        w.show_phase_work(lines(4,20),{"phase":"線画","tool":"pen"})
        w._phase_player.finish()
        accepted=self.layer("線画")
        clean=Image.new("RGB",(W,H),"white")
        from PIL import ImageDraw
        ImageDraw.Draw(clean).line((22,92,58,94),fill=(10,10,10),width=4)
        w.show_phase_work(clean,{"phase":"清書","tool":"gpen"})
        w._phase_player.finish()
        ink=accepted.image.copy()
        original=self.flat().tobytes()
        w.show_phase_work(clean,{"phase":"下塗り","tool":"brush","draw_on_layer":True})
        self.assertTrue(accepted.visible)
        self.assertEqual(accepted.image,ink)
        self.assertEqual(self.flat().tobytes(),original)
        w._phase_player.finish()
        self.assertEqual(self.flat().tobytes(),original)
