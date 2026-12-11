"""Exact v189 real Qt worker: mandatory Pro clean install, with failure after local mutation."""
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from atelier.ai import phase_dirt, phases
from atelier.app.settings import PRECISE
from atelier.app.window.image_convert import qimage_to_pil
from atelier.files import pause_keep
from atelier.paint.brush_reveal import Player
from tests.test_draw import wait_idle, wait_bg
from tests.test_phase_tools import Clean, Rec
from tests.test_proposals import Flow, choose


def read_canvas(w):
    return (w.canvas.document_epoch, [l.name for l in w.canvas.layers],
            [(l.visible,l.opacity) for l in w.canvas.layers],
            qimage_to_pil(w.canvas.flatten()).tobytes())


class ProDraftInstallHold(Flow):
    painter_class=Rec
    def tearDown(self):
        self.w.closing_checked=True
        self.w.close()
        self.tmp.cleanup()

    def test_queued_clean_install_rolls_back_and_holds(self):
        self.exercise_clean_failure("install")

    def test_queued_clean_replay_exception_rolls_back_and_holds(self):
        self.exercise_clean_failure("replay")

    def test_queued_replay_failure_does_not_undo_new_canvas_edit(self):
        self.exercise_clean_failure("replay-edited")

    def test_first_line_install_preserves_old_document_and_foundation(self):
        self.exercise_clean_failure("install", target="線画")

    def test_queued_mandatory_ack_rejects_replacement_document(self):
        from threading import Thread
        from PIL import Image
        from atelier.ai.engine import Stopped
        from atelier.app.window.jobs import Job
        w = self.w
        job = Job(w.studio, "tiny", 3)
        w.thread, w._worker = object(), job
        job.connect_preview(w)
        epoch = job.phase_document_epoch
        w.canvas.new_canvas(65, 97)
        self.assertNotEqual(epoch, w.canvas.document_epoch)
        other=read_canvas(w)
        received=[]
        img=Image.new("RGB",(64,96),"black")
        img.info[phases.PHASE_TAG]={"phase":"線画","layer":"線画","draw_on_layer":True}
        def work():
            try:
                job._preview(img)
            except Stopped:
                received.append("stale")
            else:
                received.append("accepted")
        worker=Thread(target=work,daemon=True)
        try:
            with patch.object(w,"show_phase_work") as install:
                worker.start()
                for _ in range(100):
                    if received:break
                    QTest.qWait(10)
                worker.join(.5)
                self.assertEqual(received,["stale"])
                install.assert_not_called()
                self.assertEqual(read_canvas(w),other)
        finally:
            w.thread=None

    def exercise_clean_failure(self, failure, target="清書"):
        w=self.w
        w.feature_tour=lambda *_:None
        w.settings.set("result_place","キャンバスに置く")
        w.settings.set("phase_confirm",False)
        w.size_pick.addItem("test",(64,96))
        w.size_pick.setCurrentIndex(w.size_pick.count()-1)
        w.pin_action.setChecked(False)
        choose(w,PRECISE)
        if target=="線画":
            from PIL import Image
            current=self.d/"previous.png"
            Image.new("RGB",(64,96),"#7f48bc").save(current)
            w.open_path(str(current))
        previous=read_canvas(w)
        original=w._pro_put
        draw=phases.draw
        visited=[]
        before=[]
        def install(img,kind,**kw):
            visited.append(kind)
            if kind==target and not before:
                before.append(read_canvas(w))
                if failure=="install":
                    original(img,kind,**kw)
                    raise OSError("test: after partial clean install")
            return original(img,kind,**kw)
        show=Player.show
        replay_failed=[]
        edited=[]
        def motion(player,*a,**kw):
            rep=kw.get("replay")
            if failure.startswith("replay") and visited[-1:]==["清書"] and rep is not None and not replay_failed:
                def broken_frame():
                    replay_failed.append(True)
                    if failure == "replay-edited":
                        from PySide6.QtGui import QColor
                        from PySide6.QtCore import QRect
                        w.canvas.color=QColor("#007733")
                        w.canvas.set_selection(QRect(5,5,14,10))
                        self.assertTrue(w.canvas.fill_selection())
                        edited.append(read_canvas(w))
                    raise OSError("test: native replay tick")
                rep.frame=broken_frame
            return show(player,*a,**kw)
        with patch.object(pause_keep,"ROOT",self.d/"paused"), \
                patch.object(Player,"PHASE_RATE",12.0), \
                patch.object(Player,"show",motion), \
                patch.object(w,"_pro_put",side_effect=install), \
                patch.object(phases,"draw",side_effect=lambda *a,**kw:draw(*a,**kw,checks=Clean)), \
                patch.object(phase_dirt,"admit",side_effect=lambda before,after,**kw:(after or before,[],{})):
            self.start("1girl, manga, red scarf")
            wait_idle(self.qapp,w,30)
            wait_bg(self.qapp,w)
            self.assertTrue(before,"fault did not reach GUI")
            if failure.startswith("replay"):
                self.assertTrue(replay_failed,"fault did not reach Qt timer")
            records=pause_keep.listing()
            expected = edited[0] if failure=="replay-edited" else previous if target=="線画" else before[0]
            print("visited", visited, "paused", [(r["kind"],r["label"]) for r in records],
                  "expected artwork preserved", read_canvas(w)[1:]==expected[1:], flush=True)
            self.assertEqual(visited,["線画","清書"] if target=="清書" else ["線画"])
            if failure=="replay-edited":
                self.assertEqual(read_canvas(w),edited[0])
                self.assertNotEqual(read_canvas(w),before[0])
            elif target=="線画":
                self.assertEqual(read_canvas(w)[1:],previous[1:])
            else:
                self.assertEqual(read_canvas(w),before[0])
            record,=records
            self.assertEqual(record["kind"],"phases")
            saved=pause_keep.state(record["key"])
            self.assertIn(target,record["label"])
            if target=="線画":
                self.assertIsNone(saved["st"]["image"])
                self.assertIsNotNone(saved["st"]["base"]["image"])
            else:
                self.assertIsNotNone(saved["st"]["image"])
            self.assertTrue(w.activity.resume_tool.isVisible())
            if failure=="replay-edited":
                return
            saved_model_calls=len(self.painter.rec)
            QTest.mouseClick(w.activity.resume_tool,Qt.LeftButton)
            wait_idle(self.qapp,w,30)
            wait_bg(self.qapp,w)
            self.assertGreaterEqual(visited.count(target),2)
            self.assertEqual(len([x for x in self.painter.rec if x["op"]=="paint"]),1)
            self.assertGreaterEqual(len(self.painter.rec),saved_model_calls)
