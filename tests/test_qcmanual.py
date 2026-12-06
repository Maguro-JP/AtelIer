"""手で呼ぶ検品を、窓から押す経路で通す（偽の模型と偽の検品）。
検品は崩れた所を赤ペンで囲んで指示を書くだけで直さない。指示の空の囲みで直しを押すと、その中を検品して 1 回だけ直す"""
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

from atelier.qc import manual_check as qcmanual  # noqa: E402
from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, needs_models, wait_bg, wait_idle  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402


def hand_flaw(box=(40, 40, 90, 90)):
    return {"readable": True, "bad": ["手 1: 指が 6 本"], "feet": [], "faces": [], "face": {"readable": True},
            "hands": [{"box": list(box), "bad": ["指が 6 本"], "seen": True}]}


CLEAN = {"readable": True, "bad": [], "hands": [{"box": [1, 1, 5, 5], "bad": [], "seen": True}], "feet": [], "faces": [],
         "face": {"readable": True}}


class QcManualTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.painter = FakePainter()
        self.w = Window(Studio(FakeWords(), self.painter, self.d))
        self.w.settings.set("output_dir", str(self.d / "out"))
        src = self.d / "a.png"
        figure().save(src)   # 人が描いた絵として開く（AI の描いた履歴は無い）
        self.w.resize(1200, 800)
        self.w.show()
        self.w.canvas.replace_with_image(str(src))
        QTest.qWait(50)
        self.said = []
        self.w.notify = lambda title, kind="", body="", **k: self.said.append(f"{title} {body}")
        self.old = qcmanual.inspect
        self.seen, self.asked = [], []

    def tearDown(self):
        qcmanual.inspect = self.old
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def fake(self, res):
        def run(img, asked=""):
            self.seen.append(img.size)
            self.asked.append(asked)
            return res
        qcmanual.inspect = run

    def settle(self):
        wait_idle(self.qapp, self.w, 60)
        wait_bg(self.qapp, self.w)

    def redraws(self):
        return [x for x in self.painter.calls if x[0] == "redraw"]

    def test_menu_marks_flaws_without_fixing(self):
        self.fake(hand_flaw())
        # 検品は AI のメニューに置く（編集の元に戻す・コピー・貼り付けとは意味が違う）
        top = {a.text(): a.menu() for a in self.w.menuBar().actions()}
        self.assertNotIn("検品する", [a.text() for a in top["編集"].actions()])
        acts = top["AI"].actions()
        inspect = [a for a in acts if a.text() == "検品する"][0]
        # 移した先でも、何をするかの説明がカーソルを合わせたときに出る（編集のメニューでは出ていた）
        self.assertTrue(top["AI"].toolTipsVisible())
        self.assertIn("手・足・顔", inspect.toolTip())
        inspect.trigger()
        self.settle()
        pen = self.w.canvas.redpen
        self.assertEqual(len(pen.marks), 1, self.said)
        self.assertIn("指が 6 本", pen.texts[0])
        self.assertEqual(self.redraws(), [])          # 検品は直さない
        self.assertEqual(self.w.mode.currentIndex(), 2)   # そのまま「囲んだ所を直す」を押せる
        self.assertTrue(any("1 か所" in t for t in self.said), self.said)
        mask = pen.masks()[0]
        from atelier.app.main_window import gray_to_pil
        x0, y0, x1, y1 = gray_to_pil(mask).getbbox()
        self.assertTrue(x0 <= 40 and y0 <= 40 and x1 >= 90 and y1 >= 90)   # 枠を囲む

    def test_right_click_menu_has_inspect(self):
        self.fake(CLEAN)
        m = self.w.build_canvas_menu()
        [a for a in m.actions() if a.text() == "検品する"][0].trigger()
        self.settle()
        self.assertEqual(self.w.canvas.redpen.marks, [])
        self.assertTrue(any("崩れは見つかりませんでした" in t for t in self.said), self.said)

    def test_cannot_check_is_said(self):
        self.fake({"readable": False, "bad": [], "hands": [], "reason": "検品の部品がありません"})
        self.w.inspect_now()
        self.settle()
        self.assertTrue(any("検品できなかった" in t and "部品" in t for t in self.said), self.said)

    def test_opened_picture_gets_no_old_prompt(self):
        # 描いた絵の言葉を、あとで開いた別の絵の検品に渡さない
        self.asked = []
        self.fake(CLEAN)
        self.w.inspect_prompt = "1girl, red scarf"
        src = Path(self.tmp.name) / "other.png"
        from PIL import Image
        im = Image.new("RGB", (120, 90), (200, 80, 80))
        im.paste((20, 20, 200), (10, 10, 60, 50))   # 一色の絵は「絵がありません」になるので、色を 2 つにする
        im.save(src)
        self.w.open_path(str(src))
        self.settle()
        self.w.inspect_now()
        self.settle()
        self.assertEqual(self.asked, [""])

    def test_drawn_picture_prompt_is_passed(self):
        self.asked = []
        self.fake(CLEAN)
        self.w.inspect_prompt = "1girl, red scarf"
        self.w.inspect_now()
        self.settle()
        self.assertEqual(self.asked, ["1girl, red scarf"])

    def test_blank_canvas_says_one_line(self):
        self.fake(hand_flaw())
        self.w.canvas.new_canvas(200, 200)
        self.w.inspect_now()
        self.settle()
        self.assertEqual(self.seen, [])
        self.assertTrue(any("絵がありません" in t for t in self.said), self.said)

    def mark(self):
        c = self.w.canvas
        self.w.tool_actions["redpen"].trigger()
        vp = c.viewport()
        start = c.mapFromScene(c.sceneRect().center()) + QPoint(-30, -30)
        QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, start)
        for i in range(1, 16):
            QTest.mouseMove(vp, start + QPoint(4 * i, 4 * i))
        QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, start + QPoint(60, 60))
        QTest.qWait(20)

    @needs_models
    def test_empty_note_inspects_inside_and_fixes_once(self):
        # 直しまで通すので、描く部品（diffusers）の有無を入口で見る check_ai を通る。部品の無い環境では飛ばす
        # （tests/test_draw.py の needs_models と同じ扱い。部品を置いた環境では通ることを別に確かめた）
        self.fake(hand_flaw((2, 2, 20, 20)))
        self.mark()
        n = len(self.w.canvas.layers)
        pen = self.w.canvas.redpen
        notes, put = [], pen.set_text
        pen.set_text = lambda i, t: (notes.append(t), put(i, t))
        QTest.mouseClick(self.w.button, Qt.LeftButton)
        self.settle()
        self.settle()
        self.assertEqual(len(self.seen), 1)
        self.assertLess(self.seen[0][0], self.w.canvas.size_px()[0])   # 囲みの中だけを検品する
        self.assertTrue(any("指が 6 本" in t for t in notes), notes)   # 見つけた崩れを指示にする
        self.assertEqual(len(self.redraws()), 1, self.said)             # 1 回だけ直す
        self.assertEqual(len(self.w.canvas.layers), n + 1)
        self.assertEqual(len(self.seen), 1)                              # 直したあとに検品し直さない

    def test_empty_note_without_flaws_does_nothing(self):
        self.fake(CLEAN)
        self.mark()
        n = len(self.w.canvas.layers)
        QTest.mouseClick(self.w.button, Qt.LeftButton)
        self.settle()
        self.assertEqual(self.redraws(), [])
        self.assertEqual(len(self.w.canvas.layers), n)
        self.assertTrue(any("見つからなかった" in t for t in self.said), self.said)


if __name__ == "__main__":
    unittest.main()


class RequestLinesTest(unittest.TestCase):
    """「検品する」に頼みの言葉を渡したとき、頼んだ物と頼んでいない物を場所の分からない崩れとして出す"""
    def test_unplaced_and_missed(self):
        from atelier.qc import manual_check as qcmanual
        res = {"bad": [], "request": {"readable": True, "missing": ["umbrella"], "extra": ["bracelet"], "people": []}}
        self.assertEqual(qcmanual.unplaced(res), ["頼んだのに描かれていない: umbrella", "頼んでいない物: bracelet"])
        lost = qcmanual.missed({"request": {"readable": False, "reason": "部品が無い"}, "readable": True, "hands": [1]})
        self.assertIn("頼んだ物: 部品が無い", lost)
