"""A real click must report a preflight I/O exception instead of doing nothing."""
from pathlib import Path
from unittest.mock import patch
import sys
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from atelier.app.settings import PRECISE
from atelier.app.window.ai_drawing import AiDrawingMixin
from tests.test_proposals import Flow, choose


class DrawPreflightError(Flow):
    def test_start_error_is_visible_and_next_draw_can_work(self):
        w=self.w
        choose(w,PRECISE)
        w.feature_tour=lambda *a:None
        size=(80,108)
        w.size_pick.addItem("preflight test",size)
        w.size_pick.setCurrentIndex(w.size_pick.count()-1)
        fallback=w.check_ai
        w.check_ai=AiDrawingMixin.check_ai.__get__(w)
        got=[]
        caught=[]
        tell=w.progress_popup.tell
        def observed(title, detail, *a, **kw):
            got.append((title,detail));return tell(title,detail,*a,**kw)
        w.progress_popup.tell=observed
        w.entry.setText("a portrait with a hat")
        with patch.object(self.painter,"ready",side_effect=PermissionError("test-model-unreadable"),create=True), \
                patch("importlib.util.find_spec",return_value=object()), \
                patch.object(sys,"excepthook",side_effect=lambda *x:caught.append(x[1])):
            QTest.mouseClick(w.button,Qt.LeftButton)
            self.qapp.processEvents()
        self.assertTrue(w.button.isEnabled())
        self.assertIsNone(w.thread)
        self.assertEqual(w.entry.text().strip(),"a portrait with a hat")
        self.assertTrue(any("test-model-unreadable" in detail for _,detail in got), (got,self.said,caught))
        self.assertFalse(caught)
        w.check_ai=fallback
        art=Image.new("RGB",size,"#315c68")
        with patch("atelier.ai.phases.draw",return_value={"image":art,"phases":[{"phase":"目的"}],
                 "checked":True,"complete":True,"left":[],"history":[]}):
            self.draw("a portrait with a hat")
        self.assertEqual(len(w.batch),1,self.said)
        self.assertTrue(Path(w.batch[0]).is_file())
