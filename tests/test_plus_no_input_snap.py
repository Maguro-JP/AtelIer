"""Use real Window input while the second Plus picture is showing its brush."""
from unittest.mock import patch
from PIL import Image, ImageDraw
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from atelier.ai.plus_pipeline import Inspection
from atelier.app.settings import PLUS
from atelier.app.window.image_convert import qimage_to_pil
from tests.test_proposals import Flow, choose


class PlusNoInputSnap(Flow):
    def test_input_does_not_settle_second_plus_color(self):
        w = self.w
        choose(w, PLUS)
        w.feature_tour=lambda *a:None
        size=(136,152)
        w.size_pick.addItem("canvas replay",size)
        w.size_pick.setCurrentIndex(w.size_pick.count()-1)
        count=[]
        def paint(*a,**kw):
            im=Image.new("RGB",size,"white")
            ImageDraw.Draw(im).ellipse((24,31,112,124),fill=(84,122,165) if count else (165,110,80),outline="black",width=3)
            count.append(im)
            return im
        self.painter.paint=paint
        seen=[]
        show=w.show_phase_work
        def phase(img,tag):
            out=show(img,tag)
            pl=w._player()
            if len(count)==2 and tag["layer"]=="塗り":
                self.assertTrue(pl.active())
                pl._tick()
                def actual():
                    layer = getattr(w.canvas, "overlay", None)   # 覗く窓は外した。無ければキャンバスの絵を見る
                    return qimage_to_pil(layer.pixmap().toImage() if layer is not None and layer.isVisible() else w.canvas.flatten()).convert("RGB").tobytes()
                before=actual()
                self.assertNotEqual(before,count[-1].tobytes())
                QTest.keyClick(w.canvas.viewport(),Qt.Key_Return)
                after=actual()
                seen.append((pl.active(),before==after,after==count[-1].tobytes()))
            # 筆が終わるまで流す。コマの数では切らない: 塗りは裏の糸が先に塗り（ColorReplay._ahead）、間を空けずに _tick を
            # 呼ぶと裏の糸が GIL を取れず、筆を上げて待つだけのコマが増える（136×152 の塗りで 2 万コマほど）
            import time
            end=time.monotonic()+300
            while pl.active() and time.monotonic()<end:
                pl._tick()
            self.assertFalse(pl.active())
            return out
        w.show_phase_work=phase
        with patch("atelier.ai.plus_pipeline.inspect",return_value=Inspection(unknown=("test",))):
            self.draw("first still life")
            self.draw("second still life")
        self.assertEqual(len(count),2)
        print("after Enter: playing / same frame / final exposed",seen,flush=True)
        self.assertEqual(seen,[(True,True,False)])
        self.assertEqual(qimage_to_pil(w.canvas.flatten()).convert("RGB").tobytes(),count[1].tobytes())
