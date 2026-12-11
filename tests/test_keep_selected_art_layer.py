import unittest
from atelier.paint.canvas import Layer, blank
from tests import test_pro_layers as helpers
from tests.test_pro_layers import W,H,lines,colored

class KeepSelectedArtLayer(unittest.TestCase):
    setUp = helpers.ProLayersWindowTest.setUp
    _close = helpers.ProLayersWindowTest._close

    def choose_existing(self):
        w = self.w
        w.canvas.new_canvas(W,H)
        w.show_phase_work(lines(3,20), {"phase":"線画","tool":"pen"})
        w._phase_player.finish()
        c = w.canvas
        art = Layer("作業中", blank(W,H))
        note = Layer("メモ", blank(W,H))
        c.layers.extend([art,note])
        c.current = len(c.layers) - 2
        c.rebuild()
        w._refresh_layers()
        self.assertIs(c.layers[c.current],art)
        return w, c, art, note

    def test_new_stage_and_late_update_keep_selected_order(self):
        w,c,art,note=self.choose_existing()
        for stage,img,tool in [("清書",lines(4,10),"gpen"),("下塗り",colored(0),"brush"),("影",colored(1),"brush"),("仕上げ",colored(2),"brush")]:
            with self.subTest(stage=stage):
                old=list(c.layers)
                w.show_phase_work(img,{"phase":stage,"tool":tool})
                w._phase_player.finish()
                self.assertIs(c.layers[c.current],art)
                self.assertEqual([id(l) for l in c.layers if any(l is p for p in old)],[id(p) for p in old])
                self.assertLess(next(i for i,l in enumerate(c.layers) if l is art),next(i for i,l in enumerate(c.layers) if l is note))

    def test_stopped_result_does_not_activate_top_layer(self):
        w,c,art,note=self.choose_existing()
        before=list(c.layers)
        p=self.d/"result.png"
        lines(3,20).save(p)
        self.assertTrue(w._put_pro_final(str(p),replace=False,reveal=False,stopped=True))
        self.assertIs(c.layers[c.current],art)
        self.assertEqual([id(l) for l in c.layers],[id(l) for l in before])

    def test_whole_document_result_can_select_when_previous_lost(self):
        w,c,art,note=self.choose_existing()
        p=self.d/"result.png"
        lines(3,20).save(p)
        self.assertTrue(w._put_pro_final(str(p),replace=True,reveal=False))
        self.assertFalse(any(l is art for l in c.layers))
        self.assertGreaterEqual(c.current,0)
        self.assertLess(c.current,len(c.layers))

    def test_final_preserves_deliberately_reordered_retained_layers(self):
        w,c,art,note=self.choose_existing()
        w.show_phase_work(lines(4,10),{"phase":"清書","tool":"gpen"})
        w._phase_player.finish()
        layers=w._pro_live()
        ink=layers["線画"]
        clear=layers["清書"]
        del c.layers[next(i for i,l in enumerate(c.layers) if l is ink)]
        c.layers.append(ink)
        c.current=len(c.layers)-1
        c.rebuild()
        p=self.d/"result.png"
        lines(4,10).save(p)
        self.assertTrue(w._put_pro_final(str(p),replace=True,reveal=False))
        self.assertIs(c.layers[c.current],ink)
        self.assertLess(next(i for i,l in enumerate(c.layers) if l is clear),next(i for i,l in enumerate(c.layers) if l is ink))
