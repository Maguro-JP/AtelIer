"""Plus で描いている間にレイヤーを触っても、絵全体が途中で終わらないこと（B-600）。

描く仕事が工程を渡すのと同じ入口（show_draft_preview）に「塗り」を渡し、筆の途中でレイヤーを触る。
前は、選んだだけでも「作品かレイヤーが変更されました」で受け取りが断られ、描く仕事（jobs._preview）が Plus の絵全体を未完了で終えた。
見え方の変わらない操作では筆をそのまま続け、見え方の変わる操作では、変わったあとのキャンバスからその工程を描き直して確定する"""
import os
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")

from PIL import Image, ImageDraw  # noqa: E402

SIZE = (160, 200)


class PlusLayerChangeTest(unittest.TestCase):
    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        self.qapp = app()
        self.w = Window(Studio(FakeWords(), FakePainter(), Path(self.enterContext(TemporaryDirectory()))))
        self.w.tour_first = lambda *a, **k: False
        self.w.canvas.new_canvas(*SIZE)
        self.addCleanup(self._close)

    def _close(self):
        w = self.w
        w.thread = w._worker = None
        player = getattr(w, "_phase_player", None)
        if player is not None:
            player.finish()
        w.dirty = False
        w.close()

    def run_stage(self, change):
        """塗りの工程を渡し、筆の途中で change(canvas) をする。返りは (受け取り, 工程を置き始めた回数, 描く絵)"""
        from atelier.ai import phases
        from atelier.app.window.jobs import DraftAck
        w, c = self.w, self.w.canvas
        picture = Image.new("RGB", SIZE, (236, 214, 190))
        p = ImageDraw.Draw(picture)
        p.rectangle((30, 40, 130, 170), fill=(40, 70, 150))
        p.ellipse((55, 60, 105, 110), fill=(200, 60, 50))
        ink = Image.new("RGB", SIZE, "white")
        ImageDraw.Draw(ink).rectangle((30, 40, 130, 170), outline="black", width=2)
        w._pro_put(ink, "清書")

        class Job:
            phase_document_epoch = c.document_epoch
            seeds = (1,)
        job = Job()
        w._worker = w.job = job
        w.thread = object()
        w.job_kind = "draw"
        picture.info[phases.PHASE_TAG] = {"phase": "塗り", "no": 1, "need": 1, "total": 1, "layer": "塗り", "tool": "brush",
                                          "plus_trace": True}
        starts, shown = [], w._show_guarded_plus_stage

        def show(*a, **k):
            starts.append(1)
            return shown(*a, **k)
        w._show_guarded_plus_stage = show
        drawn = DraftAck(mandatory=False)
        w.show_draft_preview(job, picture, drawn)
        player, changed, fast, end = w._player(), False, None, time.monotonic() + 90
        while not drawn.event.is_set() and time.monotonic() < end:
            self.qapp.processEvents()
            replay = getattr(player, "_replay", None)
            if not changed and player.active() and getattr(c, "ai_brush_layer", None) is not None:
                changed = True
                change(c)
            elif changed and replay is not None and replay is not fast:
                fast = replay
                replay.pace_px_s, replay.travel_px_s = replay.pace_px_s * 50, replay.travel_px_s * 50   # 試験の時間を抑える
            time.sleep(0.002)
        self.assertTrue(changed, "筆の途中で触れなかった")
        self.assertTrue(drawn.event.is_set(), "描く仕事が待ったまま戻らない")
        self.assertTrue(drawn.plus_receipt.get("accepted"), f"塗りが確定せず、Plus が途中で終わる（{drawn.plus_receipt.get('reason')}）")
        return len(starts)

    def layer(self, name):
        return next(item for item in self.w.canvas.layers if item.name == name)

    def test_selecting_renaming_or_locking_keeps_the_same_brush(self):
        def touch(c):
            c.current = 0
            c.layers[0].name = "下地"
            c.layers[0].locked = True
        self.assertEqual(1, self.run_stage(touch), "見え方が変わらないのに、工程を描き直した")
        self.assertEqual("下地", self.w.canvas.layers[0].name)
        self.assertTrue(self.w.canvas.layers[0].locked)

    def test_hiding_a_layer_redraws_the_stage_and_keeps_the_choice(self):
        def hide(c):
            self.layer("清書").visible = False
            c.rebuild()
        self.assertEqual(2, self.run_stage(hide))
        self.assertFalse(self.layer("清書").visible, "利用者が隠したレイヤーが、また見えている")

    def test_painting_on_a_layer_redraws_the_stage_and_keeps_the_mark(self):
        from PySide6.QtGui import QColor, QPainter
        got = {}

        def mark(c):
            image = c.layers[0].image.copy()
            q = QPainter(image)
            q.fillRect(2, 2, 12, 12, QColor(10, 200, 30))
            q.end()
            c.layers[0].image = image
            got["key"] = image.cacheKey()
        self.assertEqual(2, self.run_stage(mark))
        self.assertEqual(got["key"], self.w.canvas.layers[0].image.cacheKey(), "利用者の描き足しが消えた")

    def test_an_effect_placed_while_drawing_redraws_the_stage(self):
        """加工（背景を消す・透過・エフェクト）の結果は、筆を終わらせてから新しいレイヤーに置く（_reveal_end）。
        その工程を、加工の結果を残したまま描き直す（B-708）"""
        from PIL import Image as Picture
        folder = Path(self.enterContext(TemporaryDirectory()))
        got = folder / "加工.png"
        Picture.new("RGBA", SIZE, (0, 0, 0, 0)).save(got)

        def effect(c):
            self.w._reveal_end()
            c.place_result(str(got), "加工の結果")
            self.w._refresh_layers()
        self.assertEqual(2, self.run_stage(effect))
        names = [item.name for item in self.w.canvas.layers]
        self.assertIn("加工の結果", names)
        self.assertFalse([name for name in names if "途中" in name], names)   # 描き直すので、途中の絵のレイヤーは残さない

    def test_stopping_does_not_start_the_stage_again(self):
        """利用者が止めたときは、描き直さずに終える"""
        from atelier.ai.engine import STOP
        self.addCleanup(STOP.clear)

        def stop(_c):
            STOP.set()
            self.w._phase_player.finish()
        with self.assertRaisesRegex(AssertionError, "筆の表示が中断されました"):
            self.run_stage(stop)


if __name__ == "__main__":
    unittest.main()
