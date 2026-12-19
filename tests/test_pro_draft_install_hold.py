"""Exact v189 real Qt worker: mandatory Pro clean install, with failure after local mutation."""
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from atelier.ai import phase_dirt, phases
from atelier.app.settings import PRECISE
from atelier.app.window.image_convert import qimage_to_pil
from atelier.files import pause_keep
from tests.test_draw import wait_idle, wait_bg
from tests.test_phase_tools import Clean, Rec
from tests.test_proposals import Flow, choose


def read_canvas(w):
    return (w.canvas.document_epoch, [l.name for l in w.canvas.layers],
            [(l.visible,l.opacity) for l in w.canvas.layers],
            qimage_to_pil(w.canvas.flatten()).tobytes())


DRAW = phases.draw   # 差し替える前の本物の phases.draw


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
        """Pro は工程を道具で描く（PRO_TOOL_DRAW、0.1.196）。道具の工程の用意（レイヤーを立てる）か、描いている途中の筆で
        落ちたら、描き手はその工程を描き終えたことにせず、その工程から再開できる形で止まる。途中まで描いた所と
        利用者の手の直しは消さない（道具は筆で描くので、巻き戻す画素の差し替えは無い）"""
        from atelier.ai import progress_watch
        from atelier.app.window.image_convert import qimage_to_pil_rgba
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
        queue=w._tool_queue()
        queue.rate=50.0   # 道具は 1 工程 20 秒ほどで描く（0.1.250）。この試験が見るのは落ちたときの扱いなので、速さだけを上げる
        player=queue.player
        prepare=w._tool_prepare
        faults=[]
        edited=[]

        def broken_prepare(img,kind,tool,*a,**kw):
            got=prepare(img,kind,tool,*a,**kw)
            if failure=="install" and kind==target and not faults:
                faults.append(kind)
                raise OSError("test: after partial clean install")   # レイヤーを立てたあとで落ちる
            return got

        step=player.step
        def broken_step(dt):
            if failure.startswith("replay") and queue.current==target and player.strokes_done>=2 and not faults:
                faults.append(target)
                if failure=="replay-edited":
                    # 道具が描いている間に、利用者が自分のレイヤーへ手で塗る
                    from PySide6.QtGui import QColor
                    from PySide6.QtCore import QRect
                    w.canvas.add_layer()
                    w.canvas.layers[w.canvas.current].name="利用者の手描き"
                    w.canvas.color=QColor("#007733")
                    w.canvas.set_selection(QRect(5,5,14,10))
                    self.assertTrue(w.canvas.fill_selection())
                    mine=w.canvas.layers[w.canvas.current]
                    edited.append((mine,qimage_to_pil_rgba(mine.image).tobytes()))
                raise OSError("test: native replay tick")   # 画面のタイマーの中で落ちる
            return step(dt)
        player.step=broken_step

        def wait_run():
            watch=progress_watch.StallClock(120.0)
            while w.thread is not None and not watch.stalled():
                wait_idle(self.qapp,w,1)
            wait_bg(self.qapp,w)
            self.assertIsNone(w.thread,"回の進みが 120 秒止まった")

        with patch.object(pause_keep,"ROOT",self.d/"paused"), \
                patch.object(w,"_tool_prepare",side_effect=broken_prepare), \
                patch.object(phases,"draw",side_effect=lambda *a,**kw:DRAW(*a,**kw,checks=Clean)), \
                patch.object(phase_dirt,"admit",side_effect=lambda before,after,**kw:(after or before,[],{})):
            self.start("1girl, manga, red scarf")
            wait_run()
            self.assertTrue(faults,"fault did not reach GUI")
            names=[x["name"] for x in queue.log]
            records=pause_keep.listing()
            print("tool log", [(x["name"],x["error"]) for x in queue.log], "paused", [(r["kind"],r["label"]) for r in records], flush=True)
            # 落ちた工程の後の工程は描かない
            order=["構図ラフ","アタリ","線画","清書"]
            self.assertFalse(any(n in names for n in order[order.index(target)+1:]+["塗り"]),names)
            # 止まる前に描き終えた工程（ラフ画・アタリなど）のレイヤーは、描いたまま残る（土台を消さない）
            layers={x.name:x for x in w.canvas.layers}
            for name in order[:order.index(target)]:
                self.assertIn(name,layers,list(layers))
                self.assertGreater(qimage_to_pil_rgba(layers[name].image).getextrema()[3][1],0,name)
            if failure=="replay-edited":
                mine,pix=edited[0]
                self.assertTrue(any(mine is x for x in w.canvas.layers),"利用者のレイヤーが消えた")
                self.assertEqual(qimage_to_pil_rgba(mine.image).tobytes(),pix,"利用者の手の直しが戻された")
            record,=records
            self.assertEqual(record["kind"],"phases")
            saved=pause_keep.state(record["key"])
            self.assertIn(target,record["label"])
            # 0.1.198 から Pro はラフ画とアタリから描くので、線画で止まっても途中保存には描き終えた工程の絵がある
            self.assertIsNotNone(saved["st"]["image"])
            self.assertIsNotNone(saved["st"]["base"]["image"])
            self.assertTrue(w.activity.resume_tool.isVisible())
            if failure=="replay-edited":
                return
            saved_model_calls=len(self.painter.rec)
            before=len(queue.log)
            QTest.mouseClick(w.activity.resume_tool,Qt.LeftButton)
            wait_run()
            post=[x["name"] for x in queue.log[before:]]
            self.assertEqual(post[0],target,post)   # 再開はその工程から描く
            self.assertIn("塗り",post)
            self.assertEqual(len([x for x in self.painter.rec if x["op"]=="paint"]),1)
            self.assertGreaterEqual(len(self.painter.rec),saved_model_calls)
