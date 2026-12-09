"""Exercise the visible Plus selector, worker, saved result and draw replay."""
import json
from unittest.mock import patch

from PIL import Image, ImageDraw
from PySide6.QtTest import QTest

from atelier.ai.finishers import KEY
from atelier.ai.plus_pipeline import Inspection
from atelier.app.settings import PLUS
from atelier.app.window.image_convert import qimage_to_pil
from tests.test_proposals import Flow, choose


class PlusWindowTest(Flow):
    def test_plus_selector_saves_generated_guide_and_exposes_trace(self):
        guide=Image.new("RGB",(240,320),"ivory")
        d=ImageDraw.Draw(guide)
        d.rounded_rectangle((30,70,145,222),radius=16,fill=(38,125,127),outline=(22,59,63),width=4)
        d.ellipse((158,170,218,235),fill=(181,63,45),outline=(97,39,43),width=4)
        calls=[]
        def paint(prompt,seed,**kw):
            calls.append(seed)
            return guide.copy()
        self.painter.paint=paint
        self.w.feature_tour=lambda *a:None
        self.w.size_pick.addItem("240×320 test",guide.size)
        self.w.size_pick.setCurrentIndex(self.w.size_pick.count()-1)
        choose(self.w,PLUS)
        self.assertEqual(self.w.studio.way,"plus")
        self.assertFalse(self.w.proposal_spin.isVisible())
        phases=[]
        draw=self.w.show_phase_work
        def record(image,tag):
            phases.append((tag["layer"],tag.get("plus_trace")))
            return draw(image,tag)
        self.w.show_phase_work=record
        with patch("atelier.ai.plus_pipeline.inspect",return_value=Inspection(unknown=("検品のテスト代替",))):
            self.draw("still life")
        self.assertEqual(len(calls),1)
        self.assertEqual([p[0] for p in phases],["ラフ画","アタリ","線画","清書","塗り"])
        self.assertTrue(all(p[1] for p in phases))
        self.assertEqual(self.w.settings.get("draw_way"),PLUS)
        self.assertTrue(self.w.batch)
        self.w._player().finish()
        QTest.qWait(10)
        with Image.open(self.w.batch[0]) as im:
            meta=json.loads(im.info[KEY])
            self.assertEqual(meta["drawing_route"],"plus")
            self.assertFalse(meta["passed"])
            self.assertEqual(im.convert("RGB").tobytes(),guide.tobytes())
            self.assertEqual(qimage_to_pil(self.w.canvas.flatten()).convert("RGB").tobytes(),guide.tobytes())
