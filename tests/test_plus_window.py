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

    def test_plus_pen_preview_never_displays_old_rough_or_colored_guides(self):
        from atelier.paint.plus_reveal import InkTraceReplay

        w = self.w
        size = (160, 224)
        w.canvas.new_canvas(*size)
        player = w._player()
        guides = ("ラフ画", "アタリ")
        guide_y = (25, 48)
        snapshots = {}

        def point_rgb(im, y):
            return im.getpixel((80, y))[:3]

        stages = [
            ("ラフ画", "pencil", 25, (5, 5, 5), False),
            ("アタリ", "color_pencil", 48, (15, 50, 240), False),
            ("線画", "pen", 92, (4, 4, 4), False),
            ("清書", "gpen", 125, (0, 0, 0), False),
            ("線画", "pen", 98, (4, 4, 4), True),
            ("清書", "gpen", 130, (0, 0, 0), True),
        ]
        for name, tool, y, color, retrace in stages:
            with self.subTest(name=name, retrace=retrace):
                frame = Image.new("RGB", size, "white")
                ImageDraw.Draw(frame).line((18, y, 142, y), fill=color, width=7)
                prefix = "修正後なぞり・" if retrace else "下絵なぞり・"
                ops = [{"what": "既存の線画をなぞる", "tool": tool, "color": color, "width": 7,
                        "points": [(18, y, 1.0), (80, y, 1.0), (142, y, 1.0)]}]
                w.show_phase_work(frame, {"phase": prefix + name, "layer": name, "tool": tool,
                                          "plus_trace": True, "plus_follow_ink": name not in guides,
                                          "strokes": ops})
                self.assertEqual(player.tool, tool)
                if name in guides:
                    player.finish()
                    live = w._pro_live()[name]
                    snapshots[name] = live.image.copy()
                    self.assertNotEqual(point_rgb(qimage_to_pil(w.canvas.flatten()), y), (255, 255, 255))
                    continue
                self.assertIsInstance(player._replay, InkTraceReplay)
                for where in ("start", "mid"):
                    self.assertTrue(player.active(), where)
                    layer = w.canvas.overlay
                    self.assertTrue(layer.isVisible(), where)
                    shown = qimage_to_pil(layer.pixmap().toImage())
                    for sy in guide_y:
                        self.assertEqual(point_rgb(shown, sy), (255, 255, 255), (where, sy))
                    if where == "start":
                        for _ in range(8):
                            player._tick()
                player.finish()
                for g in guides:
                    live = w._pro_live()[g]
                    self.assertFalse(live.visible)
                    self.assertEqual(live.image, snapshots[g], "下層は消さずに保存する")
                flat = qimage_to_pil(w.canvas.flatten())
                self.assertEqual([point_rgb(flat, sy) for sy in guide_y], [(255, 255, 255)] * 2)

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
