from unittest.mock import patch
from PIL import Image
from atelier.ai.plus_pipeline import Inspection
from atelier.app.window.image_convert import qimage_to_pil
from atelier.paint.plus_reveal import InkTraceReplay
from atelier.paint import timelapse
from tests import test_plus_replay_failure as replay_tests
from tests.test_proposals import Flow

class GuardedPlusSafety(Flow):
    configure = replay_tests.PlusReplayFailure.configure

    def test_saved_timelapse_contains_presented_stages_without_reconstruction(self):
        guide,calls,stages=self.configure()
        self.w.recorder.enabled=True
        self.w._player().timer.setInterval(0)
        with patch("atelier.ai.plus_pipeline.inspect",return_value=Inspection(unknown=("fixture",))),patch("atelier.paint.timelapse.reconstruct",wraps=timelapse.reconstruct) as synthetic:
            self.draw("minimal subject")
        self.assertEqual(stages,["構図ラフ","アタリ","描き込みラフ","線画","清書","塗り","影","明暗","ハイライト","仕上げ"])
        self.assertEqual(len(self.w.batch),1)
        rec=self.w.recorder

        assert rec.frames[-1].tobytes()==guide.tobytes()
        assert rec.export(self.d/"normal.gif")>=3
        with Image.open(self.d/"normal.gif") as gif:
            assert gif.n_frames>=3
        self.assertEqual(synthetic.call_count,0)

    def _check_failure(self,delayed):
        # 1 枚の見せ方の失敗を見る。一括描画の残りの枚は、利用者が止めない限り描き続ける（#444）
        guide,calls,stages=self.configure()
        self.w.recorder.enabled=True
        self.w._player().timer.setInterval(0)
        canvas=self.w.canvas
        prior=([layer.name for layer in canvas.layers],len(canvas.undo_stack),qimage_to_pil(canvas.flatten()).tobytes(),canvas.current)
        baseline=[]
        record=[]
        run=self.w.show_phase_work
        def capture(im,tag):
            if not baseline:
                baseline.append(([layer.name for layer in canvas.layers],len(canvas.undo_stack),[layer.image.cacheKey() for layer in canvas.layers],canvas.current))
            return run(im,tag)
        self.w.show_phase_work=capture
        # 窓は 1 コマに筆の道のりの分だけ区切り（step）を進め、絵（picture）は 1 コマに 1 回作る（brush_reveal.Player._paced_step）。
        # 落とすのは区切りを進める所、見せた絵を控えるのは絵を作る所
        def fail(_replay):
            raise OSError("verified no first brush")
        original_step,original_picture=InkTraceReplay.step,InkTraceReplay.picture
        def partial(replay):
            if len(record)==3: raise OSError("verified partial-only brush")
            return original_step(replay)
        def picture(replay):
            im=original_picture(replay)
            record.append(qimage_to_pil(im).tobytes())
            return im
        with patch.object(InkTraceReplay,"step",partial if delayed else fail),patch.object(InkTraceReplay,"picture",picture),patch("atelier.ai.plus_pipeline.inspect",return_value=Inspection(unknown=("fixture",))),patch("atelier.paint.timelapse.reconstruct",wraps=timelapse.reconstruct) as synthetic:
            self.draw("minimal subject")
        b_names,b_undo,_,_=baseline[0]
        names=[layer.name for layer in canvas.layers]

        assert stages==["構図ラフ"] and len(calls)==1 and not self.w.batch
        assert not synthetic.called
        assert any('未完了' in line for line in self.said)
        assert not any('できました' in line or '完成しました' in line for line in self.said)
        assert all(f.tobytes()!=guide.tobytes() for f in self.w.recorder.frames)
        if delayed:
            assert names==b_names+["途中（Plus・構図ラフ）"]   # 筆でなぞる初めの段はラフ画
            assert len(canvas.undo_stack)==b_undo+1
            shown=qimage_to_pil(canvas.flatten()).tobytes()
            assert shown==record[-1]
            canvas.undo(); assert [layer.name for layer in canvas.layers]==b_names
            canvas.redo(); assert qimage_to_pil(canvas.flatten()).tobytes()==shown
        else:
            assert (names,len(canvas.undo_stack),qimage_to_pil(canvas.flatten()).tobytes(),canvas.current)==prior

    def test_failure_before_first_frame_does_not_leave_blank_layer_or_undo(self):
        self._check_failure(False)

    def test_partial_layer_has_honest_pixels_and_undo_redo(self):
        self._check_failure(True)

    def test_active_brush_keeps_canvas_visible_before_real_finish(self):
        _, _, stages = self.configure()
        player = self.w._player()
        player.timer.setInterval(0)
        observations, finishes = [], []
        popup = self.w.progress_popup
        keep = popup.keep_canvas_visible
        done = self.w._finish
        def watch_keep(label):
            result = keep(label)
            if label.startswith("下絵なぞり・"):
                observations.append((label, stages[-1], player.active(), self.w.activity.started is not None))
                self.assertFalse(popup.isVisible())
                from atelier.ai.plus_pipeline import stage_label   # 状態の帯は見せる名前（「下絵なぞり・」を外す）
                self.assertIn(stage_label(label), self.w.statusBar().currentMessage())
                self.assertNotIn("なぞ", self.w.statusBar().currentMessage())
            return result
        def watch_done():
            finishes.append((len(observations), player.active()))
            return done()
        self.w._finish = watch_done
        with patch.object(popup, "keep_canvas_visible", side_effect=watch_keep), \
             patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("fixture",))):
            self.draw("minimal subject")
        self.assertEqual(observations,[("下絵なぞり・" + stage, stage, True, True)
                                       for stage in ("構図ラフ", "アタリ", "描き込みラフ", "線画", "清書", "塗り", "影", "明暗", "ハイライト", "仕上げ")])
        self.assertEqual(finishes, [(10,False)])   # 描いた 10 段（#453 で描き込みラフが入った）を見せ終えてから 1 回だけ終える
