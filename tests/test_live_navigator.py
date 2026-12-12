import hashlib
import json
import os
import unittest
from pathlib import Path
from PIL import Image, ImageDraw
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtTest import QTest
from atelier.ai.phases import BASE_TAG, PHASE_TAG
from atelier.app.window.image_convert import qimage_to_pil
from atelier.paint.stroke_render import render
from tests.test_proposals import Flow

W,H=128,160
def sha(q):
    return hashlib.sha256(qimage_to_pil(q.toImage()).convert("RGBA").tobytes()).hexdigest()
class Visible(Flow):
    def arrange(self):
        w=self.w
        w.canvas.new_canvas(W,H)
        w.panels["view"][0].show()
        w.panels["view"][0].raise_()
        w.view_tabs.setCurrentWidget(w.navigator)
        self.qapp.processEvents()
        self.assertTrue(w.navigator.isVisible(),w.panels["view"][0].windowTitle())
        w.navigator.redraw()
        self.qapp.processEvents()
        w.thread=object()
        player=w._player()
        player.timer.setInterval(10000)
        self.addCleanup(self.clean)
        return w,player
    def clean(self):
        self.w.thread=None
        self.w._player().finish()
    def tearDown(self):
        self.clean()
        super().tearDown()
    def scaled(self,pm):
        n=self.w.navigator
        return pm.scaled(max(1,n.width()-8),max(1,n.height()-8),Qt.KeepAspectRatio,Qt.SmoothTransformation)
    def row(self):
        w=self.w;c=w.canvas
        settled=self.scaled(QPixmap.fromImage(c.flatten()))
        visible=self.scaled(c.overlay.pixmap()) if getattr(c,"overlay",None) and c.overlay.isVisible() else settled
        nav=w.navigator.pixmap()
        if "PROBE_DIR" in os.environ:
            index=getattr(self,"capture_count",0)
            self.capture_count=index+1
            for name,pm in (("nav",nav),("visible",visible),("settled",settled)):
                pm.save(str(Path(os.environ["PROBE_DIR"],f"{self._testMethodName}-{index}-{name}.png")))
        return dict(nav=sha(nav),visible=sha(visible),settled=sha(settled),overlay_visible=bool(getattr(c,"overlay",None) and c.overlay.isVisible()))
    def save(self, rows):
        if "PROBE_DIR" in os.environ:
            Path(os.environ["PROBE_DIR"],self._testMethodName+".json").write_text(json.dumps(rows,indent=2))
    def test_plus_replay_puts_no_overlay_and_dock_shows_the_canvas(self):
        """Plus の筆の途中でも、途中の絵はキャンバスに重ねない（覗く窓は外した）。ナビゲーターはキャンバスの絵と同じ"""
        w,p=self.arrange()
        guide=Image.new("RGB",(W,H),"white")
        draw=ImageDraw.Draw(guide)
        draw.rectangle((14,18,106,109),fill=(235,45,102))
        draw.ellipse((28,27,112,153),fill=(34,95,218))
        guide.info[PHASE_TAG]={"phase":"下絵なぞり・塗り","layer":"塗り","tool":"brush","plus_trace":True}
        w.show_preview(guide)
        self.assertTrue(p.active())
        QTest.qWait(470) # old 400ms visible-dock debounce has elapsed; the real replay remains incomplete.
        waiting=self.row()
        for _ in range(13): p._tick()
        QTest.qWait(150)
        partial=self.row()
        p.finish()
        QTest.qWait(100)
        completed=self.row()
        self.save([waiting,partial,completed])
        for row in (waiting,partial,completed):
            self.assertFalse(row["overlay_visible"])
            self.assertEqual(row["visible"],row["settled"])
        self.assertEqual(completed["nav"],completed["settled"])
    def test_pro_direct_ink_updates_dock_without_waiting_for_replay_end(self):
        """Pro の線画は道具（細いペン）でレイヤーに 1 本ずつ描く（PRO_TOOL_DRAW、brush_reveal の筆は Plus の物）。
        描いている途中でも、ナビゲーターは描き終わりを待たずにキャンバスの絵に追いつき、手本の絵の画素（赤い印）は出さない"""
        w,p=self.arrange()
        w.PRO_TOOL_THREADED=False   # 試験がコマを進める
        before=self.row()
        stroke={"tool":"pen","color":(10,25,130),"width":6.0,"points":[(8,30,1.0),(114,30,1.0),(114,140,1.0),(8,140,1.0)]}
        stage=render([stroke],(W,H))
        ImageDraw.Draw(stage).rectangle((22,50,96,109),fill="red")
        stage.info[PHASE_TAG]={"phase":"線画","layer":"線画","tool":"pen","strokes":[stroke],"draw_on_layer":True}
        w.show_preview(stage)
        queue=w._tool_queue()
        self.assertTrue(queue.active())
        queue.step(0.05)   # 工程の用意（レイヤーを立てる）のコマ
        QTest.qWait(455)
        started=self.row()
        for _ in range(3):
            queue.step(0.05)
        self.assertTrue(queue.active(),"試験の前提: まだ描き終わっていない")
        QTest.qWait(125)
        partial=self.row()
        pos=w.canvas.flatten().pixelColor(48,76).getRgb()[:3]
        self.save([before,started,partial,{"injected_red_sentinel":pos}])
        self.assertNotEqual(partial["settled"],started["settled"])
        self.assertFalse(partial["overlay_visible"])
        self.assertNotEqual(pos,(255,0,0))
        self.assertEqual(partial["nav"],partial["visible"])
    def test_pro_reference_tag_is_not_used_for_canvas_or_dock(self):
        w,p=self.arrange()
        before=self.row()
        guide=Image.new("RGB",(W,H),"red")
        guide.info[BASE_TAG]=True
        w.show_preview(guide)
        QTest.qWait(490)
        after=self.row()
        self.save([before,after])
        self.assertEqual(after,before)
        self.assertFalse(p.active())
if __name__=="__main__":unittest.main()
