"""Exercise the visible Plus selector, worker, saved result and draw replay."""
import json
from unittest.mock import patch

from PIL import Image, ImageDraw
from PySide6.QtTest import QTest

from atelier.ai.finishers import KEY
from atelier.ai.plus_pipeline import Defect, Inspection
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

    def _draw_review(self, review):
        guide = Image.new("RGB", (160, 224), "ivory")
        ImageDraw.Draw(guide).rounded_rectangle((32, 48, 125, 173), 18, fill="#346c72")
        self.painter.paint = lambda *a, **kw: guide.copy()
        self.w.feature_tour = lambda *a: None
        self.w.size_pick.addItem("160x224 test", guide.size)
        self.w.size_pick.setCurrentIndex(self.w.size_pick.count()-1)
        choose(self.w, PLUS)
        with patch("atelier.ai.plus_pipeline.inspect", return_value=review):
            self.draw("still life")
        self.assertEqual(len(self.w.batch), 1)
        with Image.open(self.w.batch[0]) as im:
            meta = json.loads(im.info[KEY])
            self.assertFalse(meta["passed"])
            self.assertFalse(meta["interim"])
            return meta

    def test_saved_plus_unavailable_review_is_not_a_defect_or_incomplete(self):
        note = "指示と生成結果を照合する検品が使えません"
        meta = self._draw_review(Inspection(unknown=(note,)))
        self.assertEqual(meta["plus_review"], {"defects": [], "unknown": [note]})
        self.assertTrue(any("保存しました（品質は未確認）" in msg for msg in self.said), self.said)
        self.assertFalse(any("未完成です" in msg or "残った崩れ: " + note in msg for msg in self.said), self.said)

    def test_saved_plus_reports_actual_defect_separately_from_unknown(self):
        found, unread = "指示の赤いリンゴがありません", "色の判定は未確認"
        meta = self._draw_review(Inspection(defects=(Defect("missing", found),), unknown=(unread,)))
        self.assertEqual(meta["plus_review"], {"defects": [found], "unknown": [unread]})
        status = next(msg for msg in self.said if "保存しました（崩れあり）" in msg)
        self.assertIn("残った崩れ: " + found, status)
        self.assertIn("確認できなかったこと: " + unread, status)

    def test_unchanged_corrected_ink_still_replays(self):
        """A local edit outside the ink cannot turn the second pass into a still."""
        from atelier.paint.plus_reveal import InkTraceReplay

        ink = Image.new("RGB", (240, 320), "white")
        ImageDraw.Draw(ink).line([(24, 46), (96, 148), (197, 250)], fill="black", width=5)
        ops = [{"tool": "pen", "points": [(24, 46, .5), (96, 148, .55), (197, 250, .4)]}]
        self.w.canvas.new_canvas(240, 320)
        tag = {"phase": "下絵なぞり・線画", "layer": "線画", "tool": "pen",
               "plus_trace": True, "strokes": ops}
        player = self.w._player()
        self.w.show_phase_work(ink, tag)
        player.finish()
        before = qimage_to_pil(self.w.canvas.flatten()).convert("RGB").tobytes()
        with patch.object(player, "show") as show:
            self.w.show_phase_work(ink, dict(tag, phase="修正後なぞり・線画"))
        replay = show.call_args.kwargs["replay"]
        self.assertIsInstance(replay, InkTraceReplay)
        player.finish()
        first = qimage_to_pil(replay.frame()[0]).convert("RGB").tobytes()
        self.assertNotEqual(first, before)
        for _ in range(replay.frames - 1):
            last = qimage_to_pil(replay.frame()[0]).convert("RGB").tobytes()
        self.assertEqual(last, before)
        self.assertEqual(qimage_to_pil(self.w.canvas.flatten()).convert("RGB").tobytes(), before)
