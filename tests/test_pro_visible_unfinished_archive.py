"""作業の控えは控えのまま。未完成の絵は完成の絵と同じ保存先に印付きの PNG で残り、同じ一覧に並ぶ。"""
from unittest import mock
from PIL import Image
from atelier.files import storage
from tests.test_pro_pending_library import ProPendingLibraryTest as Harness


def drafts(out):
    return [p for p in storage.walk(out) if storage.is_unfinished(p)]


class ProVisibleArchive(Harness):
    def test_rejected_image_saves_marked_draft_in_the_same_place(self):
        before=len(self.w.library.items)
        preview=self.result(False)
        copies=drafts(self.w.studio.out)
        self.assertEqual(len(copies),1)
        self.assertFalse((self.w.studio.out/"未完成").exists())   # 別の置き場を作らない
        self.assertEqual(copies[0].parent,storage.day_folder(self.w.studio.out))
        with Image.open(copies[0]) as f, Image.open(preview) as g:
            self.assertEqual(f.format,"PNG")
            self.assertEqual(f.convert("RGB").tobytes(),g.convert("RGB").tobytes())
            self.assertLess(f.convert("L").getextrema()[0],80)
        self.assertNotIn(str(copies[0]),self.w.images)
        self.assertNotIn(str(preview),self.w.images)
        self.assertEqual(len(self.w.library.items),before+1)
        self.assertEqual([r["path"] for r in self.w.library.unfinished()],[str(copies[0])])
        self.assertTrue(any("未完成PNGを保存しました" in s and str(copies[0]) in s for s in self.said),self.said)

    def test_failure_to_export_leaves_the_private_recovery(self):
        with mock.patch.object(self.w.studio,"_save_unfinished_pro_png",side_effect=OSError("read-only destination"),create=True):
            preview=self.result(False)
        self.assertTrue(preview.is_file())
        self.assertEqual(drafts(self.w.studio.out),[])
        self.assertTrue(any("未完成PNGを描いた絵のフォルダーに保存できませんでした" in s for s in self.said),self.said)

    def test_approved_image_is_not_saved_twice(self):
        path=self.result(True)
        self.assertTrue(path.is_file())
        self.assertEqual(drafts(self.w.studio.out),[])

    def test_saved_draft_can_be_reopened_after_window_is_closed(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.app.window.image_convert import qimage_to_pil
        from tests.test_draw import FakeWords, wait_bg
        path=self.result(False)
        expected=Image.open(path).convert("RGB").tobytes()
        archived=drafts(self.w.studio.out)[0]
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
