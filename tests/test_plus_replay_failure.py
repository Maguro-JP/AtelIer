"""Application is not allowed to call an undrawn Plus stage completed."""
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw
from atelier.ai.engine import STOP
from atelier.ai.plus_pipeline import Inspection
from atelier.app.settings import PLUS
from atelier.app.window.image_convert import qimage_to_pil
from atelier.paint.plus_reveal import InkTraceReplay
from tests.test_proposals import Flow, choose


class PlusReplayFailure(Flow):
    def configure(self, count=1):
        self.addCleanup(STOP.clear)
        w = self.w
        choose(w, PLUS)
        w.feature_tour = lambda *_: None
        w.ai_panel.set_count(count)
        w._ok_batch = lambda: True
        guide = Image.new("RGB",(160,224),"ivory")
        ImageDraw.Draw(guide).rectangle((36,37,135,180),fill="#234b7e",outline="#191414",width=6)
        calls = []
        def paint(_words, seed, **_kwargs):
            calls.append(seed)
            return guide.copy()
        self.painter.paint = paint
        w.size_pick.addItem("160x224",guide.size)
        w.size_pick.setCurrentIndex(w.size_pick.count()-1)
        by_stage = []
        original = w.show_phase_work
        def stage(img, tag):
            by_stage.append(tag["layer"])
            return original(img, tag)
        w.show_phase_work = stage
        return guide, calls, by_stage

    def check_error(self, delay, truncated=False):
        # 1 枚の見せ方の失敗を見る。一括描画の残りの枚は、利用者が止めない限り描き続ける（#444。tests/test_batch_stop_fixes.py）
        guide, calls, stages = self.configure()
        frames = []
        terminal = []
        unfaded = []
        show = self.w.show_phase_work
        def keep_unfaded(img, tag):
            if tag.get("layer") == "線画":
                unfaded.append(qimage_to_pil(self.w.canvas.flatten()).convert("RGB"))
            return show(img, tag)
        self.w.show_phase_work = keep_unfaded
        ended = []
        # 窓は 1 コマに筆の道のりの分だけ区切り（step）を進め、絵（picture）は 1 コマに 1 回作る（brush_reveal.Player._paced_step）。
        # 落とすのは見せたコマの数が delay に届いたあとの初めの区切り、見せた絵を控えるのは絵を作る所。
        # 「ちょうど delay 枚」で待つと、delay 枚目が筆を上げる所で終わった回は、次のコマが区切りを進めずに絵だけを作り
        # （Player._pace_lifted）、枚数が delay を跳び越えて、仕込んだ失敗が一度も起きずに最後まで描いた（遅い機械でだけ落ちた）
        original_step, original_picture = InkTraceReplay.step, InkTraceReplay.picture
        def step(replay):
            if stages and stages[-1] == "線画":
                if len(frames) >= delay or ended:
                    if not frames:
                        # 筆が 1 コマも出ないうちに落ちた回は、下のレイヤーを仮に薄くする前の見え方に戻る（#463）
                        frames.append(unfaded[-1])
                    if truncated:
                        ended.append(True)   # 打ち切った再生は、そのあとも区切りを出さない
                        raise StopIteration
                    raise OSError("fixture ink frame failed")
            return original_step(replay)
        def picture(replay):
            image = original_picture(replay)
            if stages and stages[-1] == "線画":
                frames.append(qimage_to_pil(image).convert("RGB"))
            return image
        self.w.canvas.replay_finished.connect(
            lambda: terminal.append(qimage_to_pil(self.w.canvas.flatten()).convert("RGB")))
        with patch.object(InkTraceReplay,"step",step), patch.object(InkTraceReplay,"picture",picture), \
             patch("atelier.ai.plus_pipeline.inspect",return_value=Inspection(unknown=("fixture",))):
            self.draw("minimal subject")
        self.assertEqual(stages,["構図ラフ","アタリ","描き込みラフ","線画"])
        self.assertEqual(len(calls),1)
        self.assertEqual(self.w.batch, [])
        self.assertFalse(list(self.w.studio.out.glob("20*/*.png")))
        expected = "筆で描いた画素から工程の完了を確認できません" if truncated else "fixture ink frame failed"
        self.assertTrue(any(expected in s for s in self.said),self.said)
        self.assertTrue(terminal)
        # ラフ画・アタリの段も筆を終えるので、見るのは落とした線画の段の終わり（最後の 1 回）
        self.assertEqual(terminal[-1].tobytes(),frames[-1].tobytes())
        partial=list(self.w.studio.out.glob(".stages/*/plus-visible-partial.png"))
        # 線画の前にラフ画とアタリを描き終えているので、線画の初めのコマで落ちても、見えている途中（下描き）は残す
        self.assertEqual(len(partial),1)
        if partial:
            current = qimage_to_pil(self.w.canvas.flatten()).convert("RGB")
            self.assertEqual(current.tobytes(), frames[-1].tobytes())
            with Image.open(partial[0]) as actual:
                self.assertEqual(actual.convert("RGB").tobytes(),frames[-1].tobytes())

    def test_first_frame_error_has_no_target_snap(self):
        self.check_error(0)

    def test_mid_stroke_error_keeps_exact_already_presented_partial(self):
        self.check_error(2)

    def test_color_error_never_exposes_full_target_or_saves_final(self):
        from atelier.paint.plus_reveal import ColorReplay
        guide,calls,stages = self.configure()
        visible=[]
        original_step,original_picture=ColorReplay.step,ColorReplay.picture
        def step(replay):
            # 2 枚見せたあとの初めの区切りで落とす（「ちょうど 2 枚」で待たない。理由は check_error の注釈）
            if stages and stages[-1]=="塗り" and len(visible)>=2:
                raise OSError("fixture color frame failed")
            return original_step(replay)
        def picture(replay):
            image=original_picture(replay)
            visible.append(qimage_to_pil(image).convert("RGB"))
            return image
        with patch.object(ColorReplay,"step",step), patch.object(ColorReplay,"picture",picture), \
             patch("atelier.ai.plus_pipeline.inspect",return_value=Inspection(unknown=("fixture",))):
            self.draw("minimal subject")
        self.assertEqual(stages,["構図ラフ","アタリ","描き込みラフ","線画","清書","塗り"])
        self.assertEqual(len(calls),1)
        self.assertFalse(self.w.batch)
        self.assertFalse(list(self.w.studio.out.glob("20*/*.png")))
        self.assertEqual(qimage_to_pil(self.w.canvas.flatten()).convert("RGB").tobytes(),visible[-1].tobytes())
        self.assertNotEqual(visible[-1].tobytes(),guide.tobytes())

    def test_natural_exhaustion_with_unreached_pixels_is_not_an_ack(self):
        self.check_error(2, truncated=True)

    def test_normal_completion_has_three_stages_and_exact_saved_output(self):
        guide, calls, stages = self.configure()
        with patch("atelier.ai.plus_pipeline.inspect",return_value=Inspection(unknown=("fixture",))):
            self.draw("minimal subject")
        self.assertEqual(stages,["構図ラフ","アタリ","描き込みラフ","線画","清書","塗り","影","明暗","ハイライト","仕上げ"])
        self.assertEqual(len(calls),1)
        path,=self.w.batch
        with Image.open(path) as saved:
            self.assertEqual(saved.convert("RGB").tobytes(),guide.tobytes())

    def test_two_normal_seeds_both_keep_stage_order_and_both_outputs(self):
        guide, calls, stages = self.configure(count=2)
        with patch("atelier.ai.plus_pipeline.inspect",return_value=Inspection(unknown=("fixture",))):
            self.draw("minimal subject")
        self.assertEqual(stages,["構図ラフ","アタリ","描き込みラフ","線画","清書","塗り","影","明暗","ハイライト","仕上げ"]*2)
        self.assertEqual(len(calls),2)
        self.assertEqual(len(set(self.w.batch)),2)
        for path in self.w.batch:
            with Image.open(path) as saved:
                self.assertEqual(saved.convert("RGB").tobytes(),guide.tobytes())

    def test_switch_to_other_document_during_replay_never_commits_to_it(self):
        _, calls, stages = self.configure()
        from PIL import Image
        with patch("atelier.ai.plus_pipeline.inspect",return_value=Inspection(unknown=("fixture",))):
            self.start("minimal subject")
            self.until(lambda: bool(stages))
            self.w.canvas.new_canvas(83,87)
            other=qimage_to_pil(self.w.canvas.flatten()).convert("RGB")
            self.settle()
        self.assertEqual(stages,["構図ラフ"])   # 初めの段（ラフ画）の受け取りで止まる
        self.assertEqual(len(calls),1)
        self.assertFalse(self.w.batch)
        self.assertEqual(self.w.canvas.size_px(),(83,87))
        self.assertEqual(qimage_to_pil(self.w.canvas.flatten()).convert("RGB").tobytes(),other.tobytes())
        self.assertFalse(list(self.w.studio.out.glob(".stages/*/plus-visible-partial.png")))

    def test_normal_stop_does_not_save_or_enter_later_phases(self):
        _, calls, stages = self.configure()
        with patch("atelier.ai.plus_pipeline.inspect",return_value=Inspection(unknown=("fixture",))):
            self.start("minimal subject")
            self.until(lambda: bool(stages))
            self.w.stop()
            self.until(lambda: not any(t.isRunning() for t, *_ in getattr(self.w,"_zombies",())))
        self.assertEqual(stages,["構図ラフ"])
        self.assertEqual(len(calls),1)
        self.assertFalse(self.w.batch)
        self.assertFalse(list(self.w.studio.out.glob("20*/*.png")))
