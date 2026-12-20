"""A failed native Pro workflow keeps a PNG and a checkpoint, not a forced menu."""
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from atelier.ai import phase_dirt, phase_tools as pt, phases
from atelier.app.settings import PRECISE
from atelier.files import pause_keep
from tests.test_draw import wait_idle, wait_bg
from tests.test_phase_tools import Clean, Rec
from tests.test_proposals import Flow, choose


class ProHoldAndResume(Flow):
    painter_class = Rec

    def tearDown(self):
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def test_rejected_work_saves_and_resumes_without_choosing_repairs(self):
        w = self.w
        w.feature_tour = lambda *_: None
        w.settings.set("result_place", "キャンバスに置く")
        w.settings.set("phase_confirm", False)
        w.size_pick.addItem("test", (64, 96))
        w.size_pick.setCurrentIndex(w.size_pick.count() - 1)
        w.pin_action.setChecked(False)
        choose(w, PRECISE)
        # Pro の工程は道具が 1 工程 20 秒ほどで描き、描き手は描き終わるまで待つ（0.1.245、0.1.250）。この試験が見るのは
        # 止めた所の保存と再開なので、道具の速さだけを上げ、回の全体の秒では切らずに進みが 120 秒止まったときだけ落とす
        w._tool_queue().rate = 50.0

        def wait_job():
            from atelier.ai import progress_watch
            watch = progress_watch.StallClock(120.0)
            while w.thread is not None and not watch.stalled():
                wait_idle(self.qapp, w, 1)
            wait_bg(self.qapp, w)
            self.assertIsNone(w.thread, "回の進みが 120 秒止まった")

        marker = (169, 19, 131)
        draw = phases.draw

        def restore(_source, after):
            result = after.copy()
            result.putpixel((0, 0), marker)
            return result, 1

        def lines(im):
            bad = im.getpixel((0, 0)) == marker
            return {"readable": True, "gap": .90 if bad else .03, "max_gap": .90 if bad else .01}

        with patch.object(pause_keep, "ROOT", self.d / "paused"), \
                patch.object(pt, "restore_missing_lines", side_effect=restore), \
                patch.object(pt, "lines", side_effect=lines), \
                patch.object(phases, "draw", side_effect=lambda *a, **kw: draw(*a, **kw, checks=Clean)), \
                patch.object(phase_dirt, "admit", side_effect=lambda before, after, **kw: (after or before, [], {})):
            self.start("1girl, manga, red scarf")
            wait_job()
            self.assertTrue(w.studio.last_asked["terminal_review"])
            self.assertFalse(w.studio.last_passed)
            self.assertIsNone(getattr(w, "_phase_ways", None))
            self.assertTrue(w.activity.resume_tool.isVisible())
            key = w.studio.last_asked["key"]
            state = pause_keep.state(key)
            self.assertIsNotNone(state)
            expected = state["st"]["image"].convert("RGB").tobytes()
            self.assertEqual(state["st"]["image"].convert("RGB").getpixel((0, 0)), marker)
            from atelier.files import storage
            from atelier.app.window.image_convert import qimage_to_pil
            draft, = [p for p in storage.walk(w.studio.out) if storage.is_unfinished(p)]   # 完成の絵と同じ保存先に印付きで 1 枚
            # Pro はレイヤーを道具で描くので、保存先の絵はキャンバスの合成（0.1.353）。模型の絵の控えとは画素が違ってよいが、
            # 最終検品が戻した線（印）は窓のレイヤーにも出ていなければならない（B-389。前は控えにだけ入った）
            shown = qimage_to_pil(w.canvas.flatten()).convert("RGB")
            self.assertEqual(shown.getpixel((0, 0)), marker)
            with Image.open(draft) as im:
                saved = im.convert("RGB").tobytes()
            self.assertEqual(saved, shown.tobytes())
            self.assertEqual([str(it["path"]) for it in w.library.unfinished()], [str(draft)])
            model_count = len(self.painter.rec)

            QTest.mouseClick(w.activity.resume_tool, Qt.LeftButton)
            wait_job()
            self.assertIsNone(getattr(w, "_phase_ways", None))
            self.assertFalse(w.studio.last_passed)
            self.assertEqual(w.studio.last_asked["key"], key)
            after = pause_keep.state(key)
            self.assertEqual(after["plan"]["pos"], state["plan"]["pos"])
            self.assertEqual(after["st"]["image"].convert("RGB").tobytes(), expected)
            self.assertEqual(len(self.painter.rec), model_count)
            with Image.open(draft) as im:
                self.assertEqual(im.convert("RGB").tobytes(), saved)
