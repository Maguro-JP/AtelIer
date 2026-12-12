"""Pro worker routing of a failed final result versus an approved work."""
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw
from PySide6.QtCore import Qt

from atelier.app.settings import PRECISE
from tests.test_proposals import Flow,choose


class ProPendingLibraryTest(Flow):
    def result(self, passed):
        self.w.feature_tour=lambda *_:None
        choose(self.w,PRECISE)
        self.assertEqual(self.w.studio.way,"phases")
        ink=Image.new("RGB",(64,80),"white")
        ImageDraw.Draw(ink).line((12,20,47,53),fill="black",width=4)
        self.w.size_pick.addItem("64×80 test",ink.size)
        self.w.size_pick.setCurrentIndex(self.w.size_pick.count()-1)
        status=[]; say=self.w.say
        self.w.say=lambda msg,*a,**k: (status.append(msg),say(msg,*a,**k))[1]
        with patch("atelier.ai.phases.draw",return_value={
             "image":ink,"phases":[{"phase":"目的"}],"checked":True,
             "complete":passed,"left":[] if passed else ["ゴミがある"],"history":[]} ) as route:
            self.draw("still life")
        self.assertTrue(route.called, status)
        self.assertTrue(self.w.batch,status)
        return Path(self.w.batch[0])

    def test_failed_worker_picture_is_neither_library_nor_image_history(self):
        before=len(self.w.library.items)
        path=self.result(False)
        self.assertEqual(path.name,"review-preview.png")
        self.assertTrue(path.is_file())
        # 作業の控え（review-preview）は一覧に入れない。保存先に書いた未完成の絵だけが、印付きで 1 行増える
        self.assertNotIn(str(path),[row["path"] for row in self.w.library.items])
        self.assertEqual(len(self.w.library.items),before+1)
        self.assertEqual(len(self.w.library.unfinished()),1)
        self.assertFalse(any(self.w.history.item(i).data(Qt.UserRole)==str(path)
                             for i in range(self.w.history.count())))

    def test_approved_worker_picture_remains_a_library_work(self):
        before=len(self.w.library.items)
        path=self.result(True)
        self.assertNotIn(".stages",path.parts)
        self.assertEqual(len(self.w.library.items),before+1)

    def test_queued_review_preview_stays_private_after_studio_starts_next_image(self):
        choose(self.w, PRECISE)
        self.w.job_kind = "draw"
        self.w.batch, self.w.batch_items = [], []
        preview = self.d / ".stages" / "earlier-phases" / "review-preview.png"
        preview.parent.mkdir(parents=True)
        Image.new("RGB", (64, 80), "white").save(preview)
        self.w.studio._reset_draw_record()
        before = len(self.w.library.items)
        with patch.object(self.w, "place"), patch.object(self.w, "run_io"):
            self.w.on_one("still life", str(preview))
        self.assertIn(str(preview), self.w.batch)
        self.assertNotIn(str(preview), self.w.images)
        self.assertEqual(len(self.w.library.items), before)
        self.assertFalse(any(self.w.history.item(i).data(Qt.UserRole) == str(preview)
                             for i in range(self.w.history.count())))
