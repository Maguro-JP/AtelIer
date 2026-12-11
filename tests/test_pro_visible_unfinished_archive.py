"""Private recovery remains private; actual unfinished image is accessible as a PNG."""
from unittest import mock
from PIL import Image
from tests.test_pro_pending_library import ProPendingLibraryTest as Harness


class ProVisibleArchive(Harness):
    def test_rejected_image_archives_visible_draft_without_registering(self):
        before=len(self.w.library.items)
        preview=self.result(False)
        copies=list((self.w.studio.out/"未完成").glob("*.png"))
        self.assertEqual(len(copies),1)
        self.assertEqual(copies[0].read_bytes(),preview.read_bytes())
        with Image.open(copies[0]) as f:
            self.assertEqual(f.format,"PNG")
            self.assertLess(f.convert("L").getextrema()[0],80)
        self.assertNotIn(str(copies[0]),self.w.images)
        self.assertNotIn(str(preview),self.w.images)
        self.assertEqual(len(self.w.library.items),before)
        self.assertTrue(any("未完成PNGを保存しました" in s and str(copies[0]) in s for s in self.said),self.said)

    def test_failure_to_export_leaves_the_private_recovery(self):
        with mock.patch.object(self.w.studio,"_save_unfinished_pro_png",side_effect=OSError("read-only destination"),create=True):
            preview=self.result(False)
        self.assertTrue(preview.is_file())
        self.assertEqual(len(list((self.w.studio.out/"未完成").glob("*.png"))),0)
        self.assertTrue(any("未完成PNGを描いた絵のフォルダーに保存できませんでした" in s for s in self.said),self.said)

    def test_approved_image_is_not_saved_twice(self):
        path=self.result(True)
        self.assertTrue(path.is_file())
        self.assertFalse(list((self.w.studio.out/"未完成").glob("*.png")))

    def test_saved_draft_can_be_reopened_after_window_is_closed(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.app.window.image_convert import qimage_to_pil
        from tests.test_draw import FakeWords, wait_bg
        path=self.result(False)
        expected=Image.open(path).convert("RGB").tobytes()
        archived=next((self.w.studio.out/"未完成").glob("*.png"))
        self.w.closing_checked=True
        self.w.close()
        self.qapp.processEvents()
        other=Window(Studio(FakeWords(),self.painter,self.d))
        other.closing_checked=True
        try:
            other.show()
            other.open_path(str(archived))
            wait_bg(self.qapp, other)
            actual=qimage_to_pil(other.canvas.flatten()).convert("RGB")
            self.assertEqual(actual.tobytes(),expected)
            self.assertNotIn(str(archived),other.images)
        finally:
            other.close()
