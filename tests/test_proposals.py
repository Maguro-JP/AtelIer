"""提案数を 2 以上にしたとき、描いた案を並べて採用する 1 枚を選ぶ流れを、窓から通す（偽の模型）。
描く → 選ぶ → 赤ペンで指示 → 直しの案を選ぶ、やり直す、どれも採用しない、提案数 1 は今までどおり"""
import os
import sys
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
from atelier.app.settings import AI_MODE as AI_WAY, PRECISE as PRO_WAY, SELECT as SELECT_WAY  # noqa: E402
from atelier.panels.proposal_dialog import ADOPT, NONE, REDO, ProposalDialog, label  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, wait_bg, wait_idle  # noqa: E402
from tests.test_editing import app  # noqa: E402


class SeedPainter(FakePainter):
    """種ごとに違う色の絵を描く（どの案が置かれたかを色で見分ける）"""

    def paint(self, prompt, seed, on_step=None, **kw):
        from PIL import Image
        self.calls.append((prompt, seed))
        return Image.new("RGB", (64, 96), (seed % 5 * 40 + 20, 40, 40))

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        from PIL import Image
        self.calls.append(("redraw", prompt, seed))
        out = image.copy()
        out.paste(Image.new("RGB", image.size, (40, seed % 5 * 40 + 20, 40)), (0, 0), mask)
        return out


class ProposalsTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.painter = SeedPainter()
        self.w = Window(Studio(FakeWords(), self.painter, self.d))
        self.w.settings.set("output_dir", str(self.d / "out"))
        self.w.check_ai = lambda: {"torch": True, "image": True, "words": True, "reason": ""}
        self.w.choose_way(SELECT_WAY)   # Select モード
        self.w.ai_panel.seed.setValue(100)
        self.w.ai_panel.seed_lock.setChecked(True)
        self.w.resize(1200, 800)
        self.w.show()
        self.asked = []
        self.answers = []

        def ask(images, fix):
            self.asked.append((len(images), fix))
            return self.answers.pop(0)
        self.w.ask_pick = ask

    def tearDown(self):
        self.w.choose_way(AI_WAY)
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def draw(self, text="1girl, red scarf"):
        self.w.mode.setCurrentIndex(0)
        self.w.entry.setPlainText(text) if hasattr(self.w.entry, "setPlainText") else self.w.entry.setText(text)
        QTest.mouseClick(self.w.button, Qt.LeftButton)
        self.settle()

    def settle(self):
        for _ in range(6):   # やり直しは終わりの処理のあとに始まるので、落ち着くまで何回か待つ
            wait_idle(self.qapp, self.w, 60)
            wait_bg(self.qapp, self.w)
            QTest.qWait(30)

    def color(self):
        from atelier.app.main_window import qimage_to_pil
        im = qimage_to_pil(self.w.canvas.flatten()).convert("RGB")
        return im.getpixel((im.width // 2, im.height // 2))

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

    def test_ai_mode_is_as_before(self):
        """AI モードは提案数があっても今までどおり 1 回で描き、選ぶ窓を出さない"""
        self.w.proposal_spin.setValue(3)
        self.w.choose_way(AI_WAY)
        self.draw()
        self.assertEqual(self.asked, [])
        self.assertEqual(self.paints(), [100])
        self.assertEqual(self.color(), (20, 40, 40))

    def test_pick_one_of_three(self):
        """3 案を描き、選ぶまでキャンバスに置かず、選んだ B 案（種 101）だけを置く。描く枚数は使わない"""
        self.w.proposal_spin.setValue(3)
        self.answers = [(ADOPT, 1)]
        self.draw()
        self.assertEqual(self.asked, [(3, False)])
        self.assertEqual(self.paints(), [100, 101, 102])
        self.assertEqual(self.color(), (60, 40, 40))

    def test_redo_draws_again_then_none_keeps_canvas(self):
        """やり直すと同じ頼みでもう一度 3 案を描く。どれも採用しなければキャンバスは元のまま"""
        self.w.proposal_spin.setValue(3)
        before = self.color()
        self.answers = [(REDO, None), (NONE, None)]
        self.draw()
        self.assertEqual(self.asked, [(3, False), (3, False)])
        self.assertEqual(len(self.paints()), 6)
        self.assertEqual(self.color(), before)

    def test_redpen_fix_offers_proposals(self):
        """採用した絵に赤ペンで指示すると、直しも 3 案を並べる。採用した 1 つだけがレイヤーになり、印は消え、ほかの案は残らない"""
        self.w.proposal_spin.setValue(3)
        self.answers = [(ADOPT, 0), (NONE, None), (ADOPT, 2)]
        self.draw()
        layers = len(self.w.canvas.layers)
        self.mark()
        QTest.mouseClick(self.w.button, Qt.LeftButton)
        self.settle()
        self.assertEqual(self.asked[-1], (3, True))
        self.assertEqual(len(self.w.canvas.layers), layers)          # 採用しないときはレイヤーを足さない
        self.assertEqual(len(self.w.canvas.redpen.marks), 1)         # 印は残す
        QTest.mouseClick(self.w.button, Qt.LeftButton)
        self.settle()
        self.assertEqual(len(self.w.canvas.layers), layers + 1)
        self.assertEqual(len(self.w.canvas.redpen.marks), 0)
        redraws = [c[2] for c in self.painter.calls if c[0] == "redraw"]
        self.assertEqual(len(redraws), 6)
        self.assertLessEqual(abs(self.color()[1] - (redraws[-1] % 5 * 40 + 20)), 3, self.color())   # 3 つ目の案（C 案）の色
        self.assertEqual(len(set(redraws[3:])), 3)
        self.assertEqual(self.w._fix_cands, [])

    def test_proposal_box_only_in_select_mode(self):
        """提案数の欄は Select モードのときだけ出し、幅が潰れない。studio の描き方は AI モードと同じ"""
        from atelier.app.settings import SELECT, studio_way
        self.assertTrue(self.w.proposal_spin.isVisible())
        self.assertFalse(self.w.ai_panel.count_spin.isVisible())   # Select モードでは使わない枚数の欄を出さない
        self.assertFalse(self.w.count_label.isVisible())
        self.assertGreaterEqual(self.w.proposal_spin.width(), 40)
        self.assertEqual(self.w.proposal_spin.minimum(), 2)
        self.assertEqual(self.w.settings.get("draw_way"), SELECT)
        self.assertEqual(studio_way(SELECT, "おまかせ"), "auto")
        for way in (AI_WAY, PRO_WAY):
            self.w.choose_way(way)
            self.assertFalse(self.w.proposal_spin.isVisible())
            self.assertFalse(self.w.proposal_label.isVisible())
            self.assertEqual(self.w._proposals(), 1)
            self.assertTrue(self.w.ai_panel.count_spin.isVisible())
            self.assertTrue(self.w.count_label.isVisible())

    def test_old_precise_name_is_read_as_pro_mode(self):
        """前の版の呼び名（精度優先）で保存された描き方は、Pro モードとして読む。欄の見出しは「Pro モード」"""
        from atelier.app.settings import PRECISE
        self.assertTrue(PRECISE.startswith("Pro モード"))
        self.assertEqual(self.w.way_pick.itemText(0), "Pro モード")   # 並びは Pro・Select・AI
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
            self.answers = [(ADOPT, 0)]
            self.draw()
            self.assertEqual(self.paints(), [100, 101, 102])
            self.assertEqual(calls, [])                      # 案の回は検品を呼ばない
            self.assertFalse(self.w.studio.proposal)         # 回が終わったら元に戻る
            self.w.choose_way(AI_WAY)
            self.draw()
            self.assertIn("頼んだ物", calls)                 # AI モードは今までどおり検品する
        finally:
            request_check.check, sanity.check = real_req, real_san

    def test_dialog_choices(self):
        from PySide6.QtGui import QImage
        ims = [QImage(64, 96, QImage.Format_RGB32) for _ in range(3)]
        seen = []
        d = ProposalDialog(ims, parent=self.w, on_preview=seen.append)
        self.assertEqual([d.list.item(i).text() for i in range(3)], ["A 案", "B 案", "C 案"])
        self.assertFalse(d.adopt.isEnabled())
        d.list.setCurrentRow(1)
        self.assertTrue(d.adopt.isEnabled())
        self.assertEqual(len(seen), 1)
        d.adopt.click()
        self.assertEqual(d.choice, (ADOPT, 1))
        d = ProposalDialog(ims, fix=True, parent=self.w)
        d.redo.click()
        self.assertEqual(d.choice, (REDO, None))
        self.assertEqual(label(26), "27 番の案")


if __name__ == "__main__":
    unittest.main()
