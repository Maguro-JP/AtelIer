"""A queued phase confirmation belongs to the worker's original artwork."""
import threading
from unittest import mock

from PIL import Image, ImageDraw
from PySide6.QtCore import QRect, QThread, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox
from atelier.ai import engine
from atelier.app.settings import PRECISE
from atelier.app.window.image_convert import qimage_to_pil
from tests.test_proposals import Flow, choose


class ProQueuedPhaseAskOwner(Flow):
    def exercise_queued_question(self, *, switch=False, stop=False):
        w = self.w
        self.addCleanup(engine.STOP.clear)
        choose(w, PRECISE)
        w.mode.setCurrentIndex(0)
        w.settings.set("result_place", "キャンバスに置く")
        w.settings.set("phase_confirm", True)
        w.pin_action.setChecked(False)
        w.feature_tour = lambda *a: False
        w._two_parts_asked = True
        w.before_heavy = lambda _: None
        size = (96, 112)
        w.size_pick.addItem("proof", size)
        w.size_pick.setCurrentIndex(w.size_pick.count()-1)
        with mock.patch.object(QThread, "start", lambda self: None):
            w._draw_now("a portrait in pencil")
        original = Image.new("RGB", size, "white")
        ImageDraw.Draw(original).line((14, 20, 65, 83), fill="black", width=3)
        q = getattr(w.job, "phase_confirm", w.job_studio.phase_confirm)
        queued = threading.Event()
        q.ask.connect(lambda _: queued.set(), Qt.DirectConnection)
        responses = []
        worker = threading.Thread(target=lambda: responses.append(q(0, "線画", original, {})), daemon=True)
        worker.start()
        self.assertTrue(queued.wait(2))
        path = self.d / "other.png"
        if switch:
            Image.new("RGB", size, "#2875c5").save(path)
            w.open_path(str(path))
            w.canvas.set_selection(QRect(12, 16, 14, 18))
            w.canvas.color = QColor("#99e250")
            self.assertTrue(w.canvas.fill_selection())
        if stop:
            w.stop_button.click()
        before = ([x.name for x in w.canvas.layers], len(w.canvas.undo_stack),
                  qimage_to_pil(w.canvas.flatten()).tobytes(), w.source_path)
        dialogs = []
        def answer(dialog):
            dialogs.append((dialog.objectName(), bool(getattr(w.canvas, "overlay", None)
                                                       and w.canvas.overlay.isVisible())))
            next(b for b in dialog.buttons() if b.text() == "この工程を描き直す").click()
        with mock.patch.object(QMessageBox, "exec", answer):
            QTest.qWait(40)
        worker.join(1)
        self.assertFalse(worker.is_alive(), "a discarded question must still acknowledge its waiter")
        after = ([x.name for x in w.canvas.layers], len(w.canvas.undo_stack),
                 qimage_to_pil(w.canvas.flatten()).tobytes(), w.source_path)
        visible = bool(getattr(w.canvas, "overlay", None) and w.canvas.overlay.isVisible())
        print({"switched": switch, "stopped": stop, "dialogs": dialogs, "responses": responses,
               "overlay": visible, "underlying_art_preserved": before == after}, flush=True)
        self.assertEqual(after, before)
        return dialogs, responses, visible

    def test_old_question_cannot_overlay_new_artwork_or_request_redraw(self):
        self.assertEqual(self.exercise_queued_question(switch=True), ([], ["go"], False))

    def test_old_question_after_stop_does_not_reopen_dialog(self):
        self.assertEqual(self.exercise_queued_question(stop=True), ([], ["go"], False))

    def test_same_job_and_artwork_get_dialog_and_redraw_response(self):
        # 確かめの窓は出て描き直しの返事も届く。工程の絵はキャンバスに重ねない（覗く窓は外した）
        self.assertEqual(self.exercise_queued_question(), ([("phase_confirm", False)], ["redo"], False))

    def test_studio_callback_is_bound_per_active_worker(self):
        """Stopping a worker does not let it pick up the next worker's dialog."""
        studio = self.w.studio
        old_entered, new_entered, old_read = [threading.Event() for _ in range(3)]
        result = {}
        def old_worker():
            with studio.phase_confirmation_for_job(lambda *_: "old"):
                old_entered.set()
                if new_entered.wait(2):
                    result["old"] = studio._phase_confirm(False)(0, "線画", None, {})
                old_read.set()
        def new_worker():
            if old_entered.wait(2):
                with studio.phase_confirmation_for_job(lambda *_: "new"):
                    new_entered.set()
                    if old_read.wait(2):
                        result["new"] = studio._phase_confirm(False)(0, "線画", None, {})
        old = threading.Thread(target=old_worker)
        new = threading.Thread(target=new_worker)
        old.start()
        new.start()
        old.join(3)
        new.join(3)
        self.assertEqual(result, {"old": "old", "new": "new"})
        self.assertIsNone(studio._phase_confirm(False))
