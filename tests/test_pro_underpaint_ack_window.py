"""The displayed underpaint must exist before the real Pro Worker proceeds."""
import hashlib
import os
from unittest import main, mock

from PySide6.QtCore import QThread, Qt
from PySide6.QtTest import QTest
from PIL import Image
from atelier.ai import phase_dirt, phases
from atelier.app.settings import PRECISE
from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
from atelier.files import pause_keep
from atelier.paint.brush_reveal import Plan, Player
from tests.test_draw import wait_bg, wait_idle
from tests.test_phase_tools import Clean, Rec
from tests.test_proposals import Flow, choose


class ProUnderpaintAckWindow(Flow):
    painter_class = Rec

    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ, {"ATELIER_CHECK": "off"}))
        super().setUp()

    def tearDown(self):
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def test_empty_low_contrast_plan_cannot_acknowledge_uninstalled_underpaint(self):
        w = self.w
        c = w.canvas
        w.feature_tour = lambda *_: None
        w.settings.set("result_place", "キャンバスに置く")
        w.settings.set("phase_confirm", False)
        w.pin_action.setChecked(False)
        w.size_pick.addItem("underpaint receipt", (64, 96))
        w.size_pick.setCurrentIndex(w.size_pick.count() - 1)
        choose(w, PRECISE)

        actual_draw = phases.draw
        actual_show = w.show_phase_work
        actual_tick = Player._tick
        visited, checks, state = [], [], {}
        underpaint_receipts = []

        def flat():
            return qimage_to_pil(c.flatten()).convert("RGB")

        def during_stage(img, tag, **kw):
            visited.append(tag["phase"])
            if tag["phase"] != "下塗り" or state:
                return actual_show(img, tag, **kw)
            self.assertIsInstance(w.thread, QThread)
            self.assertTrue(w.thread.isRunning())
            state["before"] = flat().tobytes()
            state["ink"] = {l.name: (l, qimage_to_pil_rgba(l.image).tobytes())
                            for l in c.layers if l.name in ("線画", "清書")}
            # Establish a real subthreshold raster transition of one RGB
            # unit without replacing Plan, Player, QThread or the receiver.
            line = state["ink"]["線画"][0]
            visible = line.visible
            try:
                line.visible = False  # normal paint installation hides the earlier Pen
                start = flat()
            finally:
                line.visible = visible
            desired = start.copy()
            base = start.getpixel((3, 3))
            desired.putpixel((3, 3), (base[0] - 1 if base[0] > 0 else 1, *base[1:]))
            self.assertTrue(Plan(start, desired, group_colors=True).empty())
            state["desired"] = desired.tobytes()
            return actual_show(desired, tag, **kw)

        def tick(player):
            ack = getattr(player, "_mandatory_pro_ack", None)
            gating = visited and visited[-1] == "下塗り" and ack is not None
            if gating and (not underpaint_receipts or underpaint_receipts[-1] is not ack):
                underpaint_receipts.append(ack)
            result = actual_tick(player)
            if gating and not player.active():
                checks.append((flat().tobytes(), player.failed))
            return result

        with mock.patch.object(pause_keep, "ROOT", self.d / "paused"), \
                mock.patch.object(Player, "PHASE_RATE", 20.0), \
                mock.patch.object(Player, "_tick", tick), \
                mock.patch.object(w, "show_phase_work", during_stage), \
                mock.patch.object(phases, "draw", side_effect=lambda *a, **kw: actual_draw(*a, **kw, checks=Clean)), \
                mock.patch.object(phase_dirt, "admit", side_effect=lambda before, after, **kw: (after or before, [], {})):
            self.start("1girl, manga, red scarf")
            wait_idle(self.qapp, w, 45)
            wait_bg(self.qapp, w)
            self.assertTrue(checks, visited)
            print("FIRST", visited, checks[0][1],
                  hashlib.sha256(checks[0][0]).hexdigest()[:16],
                  hashlib.sha256(state["desired"]).hexdigest()[:16], flush=True)
            self.assertEqual(visited[-1], "下塗り", (visited, self.said[-18:]))
            self.assertEqual(len(underpaint_receipts), 1)
            self.assertTrue(underpaint_receipts[0].wait(0))
            self.assertIn("最後まで描かれていません", underpaint_receipts[0].error or "")
            self.assertFalse(w.batch)
            self.assertEqual(flat().tobytes(), state["before"])
            self.assertTrue(any("最後まで描かれていません" in str(s) for s in self.said), self.said[-20:])
            self.assertFalse(any(l.name == "塗り" for l in c.layers))
            for layer, data in state["ink"].values():
                self.assertTrue(any(l is layer for l in c.layers))
                self.assertEqual(qimage_to_pil_rgba(layer.image).tobytes(), data)

            pending, = pause_keep.listing()
            saved = pause_keep.state(pending["key"])
            plan = saved["plan"]
            step = plan["steps"][plan["pos"]]
            self.assertEqual((step["phase"], step["kind"], step["status"]), (5, "draw", "todo"))
            self.assertTrue(w.activity.resume_tool.isVisible())
            first = len(visited)
            QTest.mouseClick(w.activity.resume_tool, Qt.LeftButton)
            wait_idle(self.qapp, w, 45)
            wait_bg(self.qapp, w)
            self.assertEqual(visited[first], "下塗り")
            self.assertNotIn("線画", visited[first:])
            self.assertNotIn("清書", visited[first:])
            print("RESUME", visited[first:], [l.name for l in c.layers], flush=True)
            self.assertGreaterEqual(len(underpaint_receipts), 2)
            self.assertTrue(underpaint_receipts[1].wait(0))
            self.assertFalse(getattr(underpaint_receipts[1], "error", None))
            self.assertIsNotNone(underpaint_receipts[1].expected_local_paint)
            self.assertTrue(any(l.name.startswith("塗り") for l in c.layers))
            self.assertEqual(sum(x["op"] == "paint" for x in self.painter.rec), 1)


if __name__ == "__main__":
    main(verbosity=2)
