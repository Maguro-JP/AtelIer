"""Select モードで、描いた案を並べて採用する 1 枚を選ぶ流れを、窓から通す（偽の模型）。
案は小さく速く描く → 描けた物から選ぶ窓に足す → 途中でも採用できる → 採用した案だけを頼まれた大きさに仕上げる →
赤ペンで指示 → 直しの案を選ぶ、やり直す、どれも採用しない、AI モードは今までどおり"""
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from atelier.app.settings import AI_MODE, PRECISE, SELECT  # noqa: E402
from atelier.panels.proposal_dialog import ADOPT, NONE, REDO, ProposalDialog, label  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, wait_bg, wait_idle  # noqa: E402
from tests.test_editing import app  # noqa: E402


class SeedPainter(FakePainter):
    """種ごとに違う色の絵を、渡された大きさで描く（どの案が置かれたかを色で、どの大きさで描いたかを絵の大きさで見分ける）。
    hold に入れた種は、試験が門（gate）を開けるまで描き終えない（描いている途中を作る）"""
    steps = 24

    def __init__(self):
        super().__init__()
        self.sizes, self.step_log, self.refines = [], [], []
        self.hold, self.gate = set(), threading.Event()
        self.refine_error = None
        self.output_scale = 1
        self.sources = []

    def paint(self, prompt, seed, on_step=None, **kw):
        from PIL import Image
        self.calls.append((prompt, seed))
        base = kw.get("base")
        self.sources.append(base.convert("RGB").getpixel((20, 20)) if base is not None else None)
        self.sizes.append(tuple(kw.get("size") or (64, 96)))
        self.step_log.append(self.steps)
        while seed in self.hold and not self.gate.wait(0.01):
            pass   # 止めるときは、窓がこの糸に Stopped を投げ込む
        size = tuple(round(side * self.output_scale) for side in self.sizes[-1])
        return Image.new("RGB", size, (seed % 5 * 40 + 20, 40, 40))

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        """描き重ね。左上の隅にだけ印を描き足す（仕上げを通った絵かを見分ける）"""
        from PIL import Image
        self.refines.append((prompt, seed, image.size, strength))
        if self.refine_error:
            raise RuntimeError(self.refine_error)
        if on_step:
            on_step(1, 1)
        out = image.copy()
        out.paste(Image.new("RGB", (8, 8), (1, 2, 3)), (0, 0))
        return out

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        """囲みの中を種ごとの色に替える。縁はなだらかにする（縁が段になった直しは、外とつながらないので絵に入らない）"""
        import numpy as np
        from PIL import Image, ImageFilter
        from scipy import ndimage
        self.calls.append(("redraw", prompt, seed))
        out = image.copy()
        deep = ndimage.distance_transform_edt(np.pad(np.asarray(mask.convert("L")) > 127, 1))[1:-1, 1:-1]
        far = max(min(deep.max() * .6, 40), 1)     # 囲みの縁では元の色のままにする
        soft = Image.fromarray((np.clip((deep - far) / 8, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2))
        out.paste(Image.new("RGB", image.size, (40, seed % 5 * 40 + 20, 40)), (0, 0), soft)
        return out


class NoRefinePainter(SeedPainter):
    """描き重ねの無い描き手"""
    refine = None


def choose(w, way):
    """描き方を値で選ぶ（欄の並びの番号に頼らない）"""
    w.way_pick.setCurrentIndex(w.way_pick.findData(way))


class Flow(unittest.TestCase):
    """窓を作り、描く・選ぶ窓を押す・落ち着くまで待つ、の手順を持つ土台（試験は持たない）"""
    painter_class = SeedPainter

    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.painter = self.painter_class()
        self.w = Window(Studio(FakeWords(), self.painter, self.d))
        self.w.settings.set("output_dir", str(self.d / "out"))
        self.w.check_ai = lambda: {"torch": True, "image": True, "words": True, "reason": ""}
        choose(self.w, SELECT)
        self.w.ai_panel.seed.setValue(100)
        self.w.ai_panel.seed_lock.setChecked(True)
        self.w.resize(1200, 800)
        self.w.show()
        self.full = tuple(self.w.size_pick.currentData())
        self.asked = []
        self.said = []
        say = self.w.say
        self.w.say = lambda text, *a, **k: (self.said.append(text), say(text, *a, **k))[1]

    def tearDown(self):
        self.painter.gate.set()
        choose(self.w, AI_MODE)
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def start(self, text="1girl, red scarf"):
        """描くボタンを押すだけ（描き終わりを待たない）"""
        self.w.mode.setCurrentIndex(0)
        self.w.entry.setPlainText(text) if hasattr(self.w.entry, "setPlainText") else self.w.entry.setText(text)
        QTest.mouseClick(self.w.button, Qt.LeftButton)

    def draw(self, text="1girl, red scarf"):
        self.start(text)
        self.settle()

    def settle(self):
        for _ in range(6):   # やり直しは終わりの処理のあとに始まるので、落ち着くまで何回か待つ
            wait_idle(self.qapp, self.w, 60)
            wait_bg(self.qapp, self.w)
            QTest.qWait(30)

    def until(self, cond, limit=30.0):
        end = time.time() + limit
        while not cond() and time.time() < end:
            QTest.qWait(10)
        self.assertTrue(cond())

    def box(self):
        return getattr(self.w, "_pick_box", None)

    def pick(self, how, i=None, wait=True):
        """選ぶ窓のボタンを押す。wait なら、全部描き終わるのを待ってから押す"""
        if wait:
            self.settle()
        b = self.box()
        self.assertIsNotNone(b, "選ぶ窓が出ていない")
        self.asked.append((b.ready(), b.fix))
        if how == ADOPT:
            b.list.setCurrentRow(i)
            QTest.mouseClick(b.adopt, Qt.LeftButton)
        else:
            QTest.mouseClick(b.redo if how == REDO else b.none, Qt.LeftButton)
        self.settle()

    def color(self):
        from atelier.app.main_window import qimage_to_pil
        im = qimage_to_pil(self.w.canvas.flatten()).convert("RGB")
        return im.getpixel((im.width // 2, im.height // 2))

    def corner(self):
        from atelier.app.main_window import qimage_to_pil
        return qimage_to_pil(self.w.canvas.flatten()).convert("RGB").getpixel((2, 2))

    def paints(self):
        return [c[1] for c in self.painter.calls if c[0] != "redraw"]

    def mark(self, note="笑顔に"):
        self.w.tool_actions["redpen"].trigger()
        c = self.w.canvas
        vp = c.viewport()
        start = c.mapFromScene(c.sceneRect().center()) + QPoint(-30, -30)
        QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, start)
        for i in range(1, 16):
            QTest.mouseMove(vp, start + QPoint(4 * i, 4 * i))
        QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, start + QPoint(60, 60))
        QTest.qWait(20)
        self.w.note_edit.setText(note)
        QTest.keyClick(self.w.note_edit, Qt.Key_Return)


class ProposalsTest(Flow):
    def test_selected_image_becomes_the_base_each_round(self):
        from PIL import Image

        self.w.proposal_spin.setValue(3)
        self.draw()
        for index in (1, 2):
            box = self.box()
            with Image.open(self.w._pick_paths[index]) as image:
                expected = image.convert("RGB").getpixel((20, 20))
            box.list.setCurrentRow(index)
            QTest.mouseClick(box.continue_round, Qt.LeftButton)
            self.settle()
            self.assertIsNotNone(self.box())
            self.assertIsNot(self.box(), box)
            self.assertEqual(self.w.job.base.convert("RGB").getpixel((20, 20)), expected)

        self.pick(ADOPT, 0)
        self.assertIsNone(self.box())

    def test_chat_after_adopt_uses_the_adopted_canvas_not_blank(self):
        from atelier.app.main_window import qimage_to_pil

        self.w.proposal_spin.setValue(3)
        self.draw()
        self.pick(ADOPT, 1)
        source = qimage_to_pil(self.w.canvas.flatten()).convert("RGB")
        self.draw("make the scarf blue")
        self.assertIsNotNone(self.box())
        self.assertIsNotNone(self.w.job.base, "採用直後に指示すると白紙から描き始めた")
        self.assertEqual(self.w.job.base.convert("RGB").tobytes(), source.tobytes())
        self.assertEqual(self.color(), (60, 40, 40))
        self.assertEqual(self.painter.sources[-3:], [source.getpixel((20, 20))] * 3)

        self.pick(REDO)
        self.assertEqual(self.w.job.base.convert("RGB").tobytes(), source.tobytes())
        self.assertEqual(self.painter.sources[-3:], [source.getpixel((20, 20))] * 3)

    def test_new_canvas_after_adopt_does_not_reuse_stale_select_base(self):
        self.draw()
        self.pick(ADOPT, 1)
        self.w.new_blank(*self.full)
        self.draw("a different picture")
        self.assertIsNone(self.w.job.base)
        self.assertTrue(all(base is None for base in self.painter.sources[-3:]))

    def test_ai_mode_is_as_before(self):
        """AI モードは提案数があっても今までどおり 1 回で、頼まれた大きさ・設定の工程の数で描き、選ぶ窓を出さない"""
        self.w.proposal_spin.setValue(3)
        choose(self.w, AI_MODE)
        self.draw()
        self.assertIsNone(self.box())
        self.assertEqual(self.paints(), [100])
        self.assertEqual(self.painter.sizes, [self.full])
        self.assertEqual(self.painter.step_log, [24])
        self.assertEqual(self.painter.refines, [])
        self.assertEqual(self.w.canvas.size_px(), self.full)
        self.assertEqual(self.color(), (20, 40, 40))

    def test_initial_proposals_are_drawn_at_standard_quality(self):
        self.w.proposal_spin.setValue(3)
        self.draw()
        self.assertEqual(self.painter.sizes, [self.full] * 3)
        self.assertEqual(self.painter.step_log, [24, 24, 24])
        self.assertEqual(self.painter.steps, 24)
        self.assertFalse(getattr(self.painter, "exact_size", False))
        self.assertLess(self.box().list.iconSize().width(), self.full[0])
        self.pick(NONE)

    def test_each_proposal_is_shown_as_soon_as_it_is_drawn(self):
        """選ぶ窓は描き始めにすぐ出て、案が 1 枚描けるたびに足される。まだ描いていない案の所は空の枠"""
        self.w.proposal_spin.setValue(3)
        self.painter.hold = {101, 102}
        self.start()
        self.until(lambda: self.box() is not None and self.box().ready() == 1 and 101 in self.paints())   # 2 枚目を描き始めるまで待つ（遅い機械で [100] だけになった）
        b = self.box()
        self.assertTrue(b.isVisible())
        self.assertFalse(b.isModal())
        self.assertIsNotNone(self.w.thread)                       # まだ描いている途中
        self.assertEqual(self.paints(), [100, 101])               # 2 枚目を描いている所で、1 枚目がもう出ている
        self.assertEqual([b.list.item(i).text() for i in range(3)], ["A 案", "描いています（2/3）", "このあと描きます（3/3）"])
        self.assertFalse(b.list.item(0).icon().isNull())
        self.assertFalse(b.list.item(1).flags() & Qt.ItemIsSelectable)   # 空の枠は選べない
        self.assertTrue(b.adopt.isEnabled())                      # 出ている案は、待たずに採用できる
        self.assertIsNotNone(b.view.image)                        # 初めの案は、押さなくても大きく出る
        self.painter.hold = {102}
        self.until(lambda: b.ready() == 2)
        self.assertIsNotNone(self.w.thread)
        self.assertEqual([b.list.item(i).text() for i in range(3)], ["A 案", "B 案", "描いています（3/3）"])
        self.painter.gate.set()
        self.settle()
        self.assertEqual([b.list.item(i).text() for i in range(b.list.count())], ["A 案", "B 案", "C 案"])
        self.assertIs(self.box(), b)                              # 描き終わっても、選ぶまで窓は出たまま
        self.pick(NONE)
        self.assertIsNone(self.box())

    def test_selecting_a_proposal_previews_it_on_canvas_without_changing_the_work(self):
        """#494: 選ぶ窓で案を押すと、採用する前でもキャンバスにその案が見える。絵・レイヤー・元に戻すの記録は変えない。
        どれも採用しなければ、見せていた案も消える"""
        from PIL import Image
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QImage, QPainter
        from atelier.app.main_window import qimage_to_pil

        def shown():
            c = self.w.canvas
            w, h = c.size_px()
            img = QImage(w, h, QImage.Format_RGB32)
            img.fill(0)
            q = QPainter(img)
            c.scene().render(q, QRectF(0, 0, w, h), QRectF(0, 0, w, h))
            q.end()
            return qimage_to_pil(img).convert("RGB").getpixel((w // 2, h // 2))

        self.w.proposal_spin.setValue(2)
        before_layers = len(self.w.canvas.layers)
        self.draw()
        b = self.box()
        flat0, undo0, layers0 = self.color(), len(self.w.canvas.undo_stack), len(self.w.canvas.layers)
        for row in (1, 0):
            with Image.open(self.w._pick_paths[row]) as image:
                want = image.convert("RGB").getpixel((image.width // 2, image.height // 2))
            b.list.setCurrentRow(row)
            QTest.qWait(20)
            self.assertEqual(shown(), want, f"{label(row)}を選んでもキャンバスに出ていない")
            self.assertEqual(self.color(), flat0, "採用する前に絵を変えた")
            self.assertEqual(len(self.w.canvas.undo_stack), undo0)
            self.assertEqual(len(self.w.canvas.layers), layers0)
        self.pick(NONE)
        self.assertNotEqual(shown(), want, "どれも採用しなかったのに案が残って見える")
        self.assertEqual(len(self.w.canvas.layers), before_layers)

    def test_adopting_midway_stops_the_rest(self):
        """描いている途中で採用すると、残りの案を描かずに、標準画質の採用した案をそのまま置く"""
        self.w.proposal_spin.setValue(4)
        self.painter.hold = {101}
        self.start()
        # 2 枚目を描き始めてから採用する（1 枚目が出来た直後は 2 枚目がまだ始まっていないことがあり、遅い機械で [100] だけになった）
        self.until(lambda: self.box() is not None and self.box().ready() == 1 and 101 in self.paints())
        self.pick(ADOPT, 0, wait=False)
        self.assertEqual(self.paints(), [100, 101])               # 3 枚目・4 枚目は描いていない（2 枚目は描いている途中で止めた）
        self.assertIsNone(self.box())
        self.assertEqual(self.painter.refines, [])
        self.assertEqual(self.w.canvas.size_px(), self.full)
        self.assertEqual(self.color(), (20, 40, 40))
        self.assertIsNone(self.w.thread)
        self.assertTrue(self.w.button.isEnabled())

    def test_stop_button_keeps_drawn_proposals(self):
        """案を描いている途中に「止める」を押すと、描けた案だけが選ぶ窓に残り、採用できる"""
        self.w.proposal_spin.setValue(3)
        self.painter.hold = {101}
        self.start()
        self.until(lambda: self.box() is not None and self.box().ready() == 1)
        self.w.stop()
        self.settle()
        b = self.box()
        self.assertIsNotNone(b)
        self.assertEqual(b.list.count(), 1)
        self.pick(ADOPT, 0)
        self.assertEqual(self.w.canvas.size_px(), self.full)
        self.assertEqual(self.color(), (20, 40, 40))

    def test_only_adopted_proposal_is_finished_to_asked_size(self):
        """採用した B 案（種 101）だけを、案を描いたときと同じ言葉・同じ種で頼まれた大きさに仕上げ、キャンバスを置き換える。
        描いた絵として残るのは仕上げた 1 枚で、小さい案は履歴に残る。元に戻すで前の絵に戻せる"""
        self.painter.output_scale = 0.5
        self.w.proposal_spin.setValue(3)
        before, size0 = self.color(), self.w.canvas.size_px()
        works0 = len(self.w.library.works())
        self.draw()
        self.assertEqual(self.color(), before)                    # 選ぶまでキャンバスに置かない
        self.assertEqual(self.painter.refines, [])
        self.pick(ADOPT, 1)
        self.assertEqual(self.asked, [(3, False)])
        self.assertEqual(self.paints(), [100, 101, 102])          # 描く枚数は使わない。仕上げで描き直してもいない
        prompt = next(c[0] for c in self.painter.calls if c[1] == 101)
        from atelier.ai.engine import PROPOSAL_FINISH
        self.assertEqual(self.painter.refines, [(prompt, 101, self.full, PROPOSAL_FINISH)])
        self.assertEqual(self.w.canvas.size_px(), self.full)
        self.assertEqual(self.color(), (60, 40, 40))
        self.assertEqual(self.corner(), (1, 2, 3))                # 描き重ねを通った絵が置かれている
        from PIL import Image
        self.assertEqual(len(self.w.images), 1)
        with Image.open(self.w.images[0]) as im:
            self.assertEqual(im.size, self.full)
        self.assertEqual(self.w._placed, self.w.images[0])
        shown = [self.w.history.item(r).data(Qt.UserRole) for r in range(self.w.history.count())]
        self.assertEqual(len(shown), 4)                           # 小さい案 3 枚と、仕上げた 1 枚
        self.assertEqual(self.w.history.currentItem().data(Qt.UserRole), self.w.images[0])
        self.assertEqual(len(self.w.library.works()) - works0, 1)   # ライブラリーに入るのは仕上げた 1 枚だけ
        self.assertEqual(self.painter.steps, 24)
        self.w.canvas.undo()   # 1 回目は、案を描き始めたときの白紙（新規は白紙から描く）
        QTest.qWait(20)
        self.assertEqual(self.w.canvas.size_px(), tuple(self.w.size_pick.currentData()))
        self.w.canvas.undo()   # 2 回目で前の絵
        QTest.qWait(20)
        self.assertEqual(self.w.canvas.size_px(), size0)
        self.assertEqual(self.color(), before)

    def test_finish_failure_still_places_the_proposal(self):
        """仕上げの描き重ねが落ちても、採用した案を頼まれた大きさに引き伸ばして置き、理由を知らせる"""
        self.painter.output_scale = 0.5
        self.w.proposal_spin.setValue(2)
        self.painter.refine_error = "仕上げの部品を読めません"
        self.draw()
        self.pick(ADOPT, 1)
        self.assertEqual(len(self.painter.refines), 1)
        self.assertEqual(self.w.canvas.size_px(), self.full)
        self.assertEqual(self.color(), (60, 40, 40))
        self.assertNotEqual(self.corner(), (1, 2, 3))
        self.assertTrue(any("引き伸ばして置きました" in t and "仕上げの部品を読めません" in t for t in self.said), self.said)
        self.assertFalse(any("描けませんでした" in t for t in self.said), self.said)
        self.assertIsNone(self.w.thread)

    def test_redo_draws_again_then_none_keeps_canvas(self):
        """やり直すと同じ頼みでもう一度 3 案を描く。どれも採用しなければキャンバスは元のまま"""
        self.w.proposal_spin.setValue(3)
        before, size0, undo0 = self.color(), self.w.canvas.size_px(), len(self.w.canvas.undo_stack)
        self.draw()
        self.pick(REDO)
        self.pick(NONE)
        self.assertEqual(self.asked, [(3, False), (3, False)])
        self.assertEqual(len(self.paints()), 6)
        self.assertEqual(self.painter.refines, [])
        self.assertEqual(self.color(), before)
        self.assertEqual(self.w.canvas.size_px(), size0)   # 描くときに作った白紙のままにせず、前の絵に戻す
        self.assertEqual(len(self.w.canvas.undo_stack), undo0)   # やり直しで白紙の 1 手を積み増していない
        self.assertIsNone(self.box())

    def test_redo_midway_stops_and_draws_again(self):
        """描いている途中で「やり直す」を押すと、残りを描かずに、同じ頼みで新しく案を描き始める"""
        self.w.proposal_spin.setValue(3)
        self.painter.hold = {101}
        self.start()
        # 2 枚目を描き始めてから押す。1 枚目が窓に出た直後は 2 枚目の paint がまだ呼ばれていないことがあり、
        # そこで押すと窓は正しく残りを描かずに止めるので、並びが [100, 100, 101, 102] になって落ちた（B-465）
        self.until(lambda: self.box() is not None and self.box().ready() == 1 and 101 in self.paints())
        first = self.box()
        self.asked.append((first.ready(), first.fix))
        QTest.mouseClick(first.redo, Qt.LeftButton)
        # 2 枚目を描いている途中のまま押す。前は押す前に止めを外していて、機械が混むと押すまでに 2 枚目が描き終わり、
        # 3 枚目（102）を描き始めてから押していた（並びが [100, 101, 102, 100, 101, 102] になって落ちた）。
        # 押したら止めた回の糸は窓が止めるので、ここで外すのは、やり直した回の 2 枚目を止めないため
        self.painter.hold = set()
        self.until(lambda: self.box() is not None and self.box() is not first)
        self.pick(NONE)
        self.assertEqual(self.paints(), [100, 101, 100, 101, 102])
        self.assertEqual(self.asked, [(1, False), (3, False)])

    def _start_pending_corrections(self):
        self.w.proposal_spin.setValue(2)
        self.draw()
        self.pick(ADOPT, 0)
        self.mark()
        QTest.mouseClick(self.w.button, Qt.LeftButton)
        self.until(lambda: self.box() is not None and self.box().fix)

    def test_open_image_discards_previous_redpen_proposals(self):
        from PIL import Image

        self._start_pending_corrections()
        self.settle()
        self.assertGreater(self.box().ready(), 0)
        other = self.d / "unrelated.png"
        Image.new("RGB", self.w.canvas.size_px(), (223, 190, 170)).save(other)
        self.w.open_path(str(other))
        if self.box() is not None:
            self.pick(ADOPT, 0)
        self.assertEqual(self.color(), (223, 190, 170))
        self.assertEqual(len(self.w.canvas.layers), 2)
        self.assertIsNone(self.box())

    def _other_document_discards_redpen_proposals(self, open_other):
        """#113: 直しの案を選ぶ窓を開いたまま別の絵を出したら、古い案は新しい絵に採用できない"""
        from PIL import Image

        self._start_pending_corrections()
        self.settle()
        box = self.box()
        self.assertGreater(box.ready(), 0)
        other = self.d / "unrelated.png"
        Image.new("RGB", self.w.canvas.size_px(), (223, 190, 170)).save(other)
        open_other(str(other))
        self.settle()
        if self.box() is box:
            self.pick(ADOPT, 0)
        self.assertIsNone(self.box())
        self.assertEqual(self.color(), (223, 190, 170))
        self.assertEqual(len(self.w.canvas.layers), 2)

    def test_history_image_discards_previous_redpen_proposals(self):
        self._other_document_discards_redpen_proposals(self.w.show_history_image)

    def test_library_work_discards_previous_redpen_proposals(self):
        self._other_document_discards_redpen_proposals(self.w.open_library_work)

    def test_new_canvas_cancels_inflight_redpen_proposals(self):
        self._start_pending_corrections()
        self.assertIsNotNone(self.w.thread)
        self.w.new_blank(*self.w.canvas.size_px())
        self.settle()
        self.assertIsNone(self.box())
        self.assertEqual(self.color(), (255, 255, 255))
        self.assertEqual(len(self.w.canvas.layers), 2)

    def test_queued_redpen_retry_stays_with_its_source_document(self):
        self._start_pending_corrections()
        self.settle()
        self.assertIsNotNone(self.box())
        self.w._on_pick(REDO, None)
        self.w.new_blank(*self.w.canvas.size_px())
        self.settle()
        self.assertIsNone(self.box())
        self.assertEqual(self.color(), (255, 255, 255))

    def test_whole_document_undo_discards_repair_candidates(self):
        self._start_pending_corrections()
        self.settle()
        self.assertIsNotNone(self.box())
        self.w.tool_actions["pen"].trigger()
        self.w.canvas.undo()
        self.settle()
        self.assertIsNone(self.box())

    def test_redpen_fix_offers_proposals(self):
        """採用した絵に赤ペンで指示すると、直しも 3 案を並べる（直せた物から足す。大きさは変えない）。
        採用した 1 つだけがレイヤーになり、印は消え、ほかの案は残らない"""
        self.w.proposal_spin.setValue(3)
        self.draw()
        self.pick(ADOPT, 0)
        layers = len(self.w.canvas.layers)
        self.mark()
        QTest.mouseClick(self.w.button, Qt.LeftButton)
        self.until(lambda: self.box() is not None and self.box().fix)
        self.assertEqual(self.box().list.count(), 3)              # 描き始めに、3 つの枠で出る
        self.settle()
        self.assertEqual(self.box().images[0].size(), self.w.canvas.flatten().size())   # 直しの案は絵と同じ大きさ
        self.pick(NONE)
        self.assertEqual(self.asked[-1], (3, True))
        self.assertEqual(len(self.w.canvas.layers), layers)          # 採用しないときはレイヤーを足さない
        self.assertEqual(len(self.w.canvas.redpen.marks), 1)         # 印は残す
        QTest.mouseClick(self.w.button, Qt.LeftButton)
        self.pick(ADOPT, 2)
        self.assertEqual(len(self.w.canvas.layers), layers + 1)
        self.assertEqual(len(self.w.canvas.redpen.marks), 0)
        redraws = [c[2] for c in self.painter.calls if c[0] == "redraw"]
        # 案 1 つは 1 枚から。縁がつながらない案と崩れの残る案だけ描き足す（種は 100 と 1000 ずつ離れる）。前は 1 案に 15 枚描いて捨てた
        self.assertTrue(6 <= len(redraws) <= 24, redraws)
        self.assertLessEqual(abs(self.color()[1] - (redraws[-1] % 5 * 40 + 20)), 3, self.color())   # 3 つ目の案（C 案）の色
        self.assertEqual(len({s % 100 for s in redraws}), 3, redraws)     # 案ごとに種が違う
        self.assertEqual(self.w._fix_cands, [])
        self.assertEqual(self.painter.refines, [])                  # 標準画質の案と直しを追加で描き重ねない
        self.assertEqual(self.w.canvas.size_px(), self.full)
        left = [p.name for p in (self.d / "out").rglob("*.png")] if (self.d / "out").exists() else []
        self.assertEqual([n for n in left if "fix" in n and "finish" not in n], [], left)

    def test_replacing_canvas_discards_pending_redpen_candidates(self):
        from PIL import Image

        self.w.proposal_spin.setValue(2)
        self.draw()
        self.pick(ADOPT, 0)
        self.mark()
        QTest.mouseClick(self.w.button, Qt.LeftButton)
        self.until(lambda: self.box() is not None and self.box().fix)
        self.settle()
        box = self.box()
        self.assertEqual(box.ready(), 2)
        paths = tuple(self.w._fix_cands)
        replacement = self.d / "different.png"
        Image.new("RGB", self.full, (16, 89, 157)).save(replacement)
        self.w.open_path(str(replacement))
        if self.box() is box:
            QTest.mouseClick(box.adopt, Qt.LeftButton)
        self.assertEqual(self.color(), (16, 89, 157))
        self.assertIsNone(self.box())
        self.assertFalse(any(Path(path).exists() for path in paths))

    def test_proposal_box_only_in_select_mode(self):
        """提案数の欄は Select モードのときだけ出し、幅が潰れない。studio の描き方は AI モードと同じ"""
        from atelier.app.settings import studio_way
        self.assertTrue(self.w.proposal_spin.isVisible())
        self.assertFalse(self.w.ai_panel.count_spin.isVisible())   # Select モードでは使わない枚数の欄を出さない
        self.assertFalse(self.w.count_label.isVisible())
        self.assertGreaterEqual(self.w.proposal_spin.width(), 40)
        self.assertEqual(self.w.proposal_spin.minimum(), 2)
        self.assertEqual(self.w.settings.get("draw_way"), SELECT)
        self.assertEqual(studio_way(SELECT, "おまかせ"), "auto")
        for way in (AI_MODE, PRECISE):
            choose(self.w, way)
            self.assertFalse(self.w.proposal_spin.isVisible())
            self.assertFalse(self.w.proposal_label.isVisible())
            self.assertEqual(self.w._proposals(), 1)
            self.assertTrue(self.w.ai_panel.count_spin.isVisible())
            self.assertTrue(self.w.count_label.isVisible())

    def test_old_precise_name_is_read_as_pro_mode(self):
        """前の版の呼び名（精度優先）で保存された描き方は、Pro モードとして読む。欄の見出しは「Pro モード」"""
        self.assertTrue(PRECISE.startswith("Pro モード"))
        self.assertEqual(self.w.way_pick.itemText(self.w.way_pick.findData(PRECISE)), "Pro モード")
        self.w.settings.set("draw_way", "精度優先（工程に分けて描く）")
        self.assertEqual(self.w.settings.get("draw_way"), PRECISE)

    def test_proposals_are_drawn_without_inspection(self):
        """案は描くだけで、1 枚ずつの検品と直しをしない（選ばれない案まで検品して直すと、案の数だけ待たされた）。
        AI モードの 1 枚は今までどおり検品する"""
        from atelier.qc import request_check, sanity
        calls = []
        real_req, real_san = request_check.check, sanity.check

        def req(img, prompt, *a, **k):
            calls.append("頼んだ物")
            return real_req(img, prompt, *a, **k)

        def san(img, prompt, *a, **k):
            calls.append("崩れ")
            return real_san(img, prompt, *a, **k)
        request_check.check, sanity.check = req, san
        try:
            self.w.proposal_spin.setValue(3)
            self.draw()
            self.pick(ADOPT, 0)
            self.assertEqual(self.paints(), [100, 101, 102])
            self.assertEqual(calls, [])                      # 案の回も、採用した案の仕上げも検品を呼ばない
            self.assertFalse(self.w.studio.proposal)         # 回が終わったら元に戻る
            choose(self.w, AI_MODE)
            self.draw()
            self.assertIn("頼んだ物", calls)                 # AI モードは今までどおり検品する
        finally:
            request_check.check, sanity.check = real_req, real_san

    def test_dialog_choices(self):
        from PySide6.QtGui import QImage
        ims = [QImage(64, 96, QImage.Format_RGB32) for _ in range(3)]
        seen, got = [], []
        d = ProposalDialog(3, parent=self.w, on_preview=seen.append)
        d.chosen.connect(lambda how, i: got.append((how, i)))
        d.show()
        self.assertFalse(d.adopt.isEnabled())                    # まだ 1 枚も無い間は採用できない
        self.assertTrue(d.redo.isEnabled() and d.none.isEnabled())   # やり直す・採用しないは途中でも押せる
        self.assertEqual(d.list.count(), 3)
        for im in ims:
            d.add(im)
        d.settle()
        self.assertEqual([d.list.item(i).text() for i in range(3)], ["A 案", "B 案", "C 案"])
        self.assertEqual(d.list.currentRow(), 0)                 # 初めの案を選んだ形で出す
        d.list.setCurrentRow(1)
        self.assertTrue(d.adopt.isEnabled())
        self.assertEqual(d.adopt.text(), "B 案を採用する")
        self.assertEqual(len(seen), 2)
        small = d.list.iconSize().width()
        d.resize(d.width() + 500, d.height() + 300)
        QTest.qWait(30)
        self.assertGreater(d.list.iconSize().width(), small)     # 窓を広げると、並べた絵も大きくなる
        self.assertGreater(d.view.pixmap().height(), d.list.iconSize().height())   # 選んだ案は、並べた絵より大きく見える
        for b in (d.adopt, d.redo, d.none):
            self.assertTrue(b.toolTip())
        d.adopt.click()
        self.assertEqual(d.choice, (ADOPT, 1))
        self.assertEqual(got, [(ADOPT, 1)])
        self.assertFalse(d.isVisible())
        d = ProposalDialog(2, fix=True, parent=self.w)
        d.chosen.connect(lambda how, i: got.append((how, i)))
        d.show()
        d.redo.click()
        self.assertEqual(d.choice, (REDO, None))
        d = ProposalDialog(2, parent=self.w)
        d.chosen.connect(lambda how, i: got.append((how, i)))
        d.show()
        d.add(ims[0])
        d.close()                                                # × で閉じたら、どれも採用しない
        self.assertEqual(got[1:], [(REDO, None), (NONE, None)])
        self.assertEqual(label(26), "27 番の案")


class NoRefineTest(Flow):
    painter_class = NoRefinePainter

    def test_proposal_is_stretched_without_refine(self):
        """描き重ねの無い描き手でも、採用した案は頼まれた大きさで置かれる（引き伸ばすだけ。描き直して別の絵にしない）"""
        self.painter.output_scale = 0.5
        self.w.proposal_spin.setValue(2)
        self.draw()
        self.pick(ADOPT, 1)
        self.assertEqual(self.paints(), [100, 101])
        self.assertEqual(self.w.canvas.size_px(), self.full)
        self.assertEqual(self.color(), (60, 40, 40))
        self.assertTrue(any("引き伸ばして置きました" in t for t in self.said), self.said)


if __name__ == "__main__":
    unittest.main()
