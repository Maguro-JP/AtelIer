from pathlib import Path
from unittest import mock, TestCase
from PIL import Image
from PySide6.QtWidgets import QFileDialog
from tests.test_pro_pending_library import ProPendingLibraryTest


class ProReviewExportTest(TestCase):
    def test_actual_completed_notification_exports_private_draft_not_canvas(self):
        h = ProPendingLibraryTest()
        h.setUp()
        self.addCleanup(h.doCleanups)
        w = h.w
        with mock.patch.object(w, 'notify') as notification:
            src = h.result(False)
        notice = next((c for c in notification.call_args_list if "未完成" in c.args[0]), None)
        self.assertIsNotNone(notice)
        dst = h.d / 'explicit-unfinished.png'
        # Current canvas might display another artwork at this point.
        w.canvas.new_canvas(82, 96)
        old_canvas = w.canvas.flatten().copy()
        with mock.patch.object(QFileDialog,'getSaveFileName',return_value=(str(dst),'PNG (*.png)')):
            notice.kwargs['on_click']()
        self.assertTrue(dst.is_file())
        self.assertEqual(Image.open(src).convert('RGB').tobytes(),Image.open(dst).convert('RGB').tobytes())
        self.assertTrue(w.canvas.flatten() == old_canvas)
        self.assertFalse(any(row['path'] in (str(src),str(dst)) for row in w.library.items))

    def test_notice_export_cancels_and_refuses_overwriting_recovery_png(self):
        h = ProPendingLibraryTest()
        h.setUp()
        self.addCleanup(h.doCleanups)
        w = h.w
        with mock.patch.object(w, 'notify') as notification:
            src = h.result(False)
        callback = next(c.kwargs['on_click'] for c in notification.call_args_list
                        if "未完成" in c.args[0] and 'on_click' in c.kwargs)
        old_file = src.read_bytes()
        self.assertIsNone(getattr(w, '_phase_ways', None))
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as chooser,                 mock.patch.object(w, "notify") as notice:
            callback()
            chooser.assert_called_once()
            notice.assert_not_called()
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(str(src), "PNG (*.png)")),                 mock.patch.object(w, "notify") as notice:
            callback()
            self.assertIn("別の場所", notice.call_args.args[0])
        self.assertEqual(src.read_bytes(), old_file)
        self.assertIsNone(getattr(w, '_phase_ways', None))
