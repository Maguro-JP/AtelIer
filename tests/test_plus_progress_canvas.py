"""Keep visible Plus brushwork free of progress overlays."""
from PIL import Image, ImageDraw
from PySide6.QtTest import QTest
from tests.test_proposals import Flow


class PlusProgressCanvasTest(Flow):
    def test_progress_moves_off_canvas_during_plus_playback_only(self):
        w = self.w
        popup = w.progress_popup
        w.activity.begin('portrait', '新規')
        self.assertTrue(popup.isVisible())
        w.canvas.new_canvas(160, 224)
        guide = Image.new("RGB", (160, 224), "white")
        ImageDraw.Draw(guide).line((18, 20, 100, 175), fill="black", width=4)
        strokes = [{"tool": "pen", "width": 4, "color": [0, 0, 0], "points": [(18, 20, .5), (100, 175, .5)]}]
        w.show_phase_work(guide, {"phase": "下絵なぞり・線画", "layer": "線画",
                                 "tool": "pen", "strokes": strokes, "plus_trace": True,
                                 "plus_follow_ink": True})
        self.assertTrue(w._player().active())
        self.assertFalse(popup.isVisible())
        self.assertIn('下絵なぞり・線画', w.statusBar().currentMessage())
        self.assertTrue(w.emergency_stop.isEnabled())
        w.activity.status('清書（2/3）', 2, 3)
        QTest.qWait(240)
        self.assertFalse(popup.isVisible())
        self.assertIn('2/3', w.statusBar().currentMessage())
        w.activity.end('描きました', None, record=False)
        self.assertTrue(popup.isVisible())
        self.assertNotIn('2/3', w.statusBar().currentMessage())
        w.activity.begin('portrait', '新規')
        self.assertTrue(popup.isVisible())
