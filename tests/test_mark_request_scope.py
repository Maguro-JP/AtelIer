"""赤ペンの印の番号の上の右クリックから選んだ「印 n に修正依頼」が、印 n の囲みの中だけを直すかを、窓から押して確かめる
（偽の模型）。印の右クリックからは、その囲みの中だけに加工を掛ける決まり（CLAUDE.md）。
- ほかの印の指示が空でも、印 n の直しを止めない
- ほかの印に指示があっても、一緒に直さない。ほかの印は直したあとも指示ごと残る
- 書く欄に前の描くワードが残っていても、それをほかの印の直しの指示にしない（描くワードと直しの指示は別の物）
- 四角の選択が残っていても、選択の所は直さない。同じ道を通る「赤ペン n の中だけ加工」の言葉の指示も同じ"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF, QRect, QRectF  # noqa: E402
from PySide6.QtGui import QPainterPath  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, assume_parts, wait_bg, wait_idle  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402

# 印はどれも絵の輪郭の線にかかる所（偽の模型が塗ると変わる所）に置く。(左, 上, 幅, 高さ)
RECTS = ((14, 30, 14, 30), (68, 30, 14, 30), (30, 100, 36, 24))
SEL = (40, 62, 10, 10)   # 四角の選択。どの印とも重ならない所
REQ = "指を 5 本に"


def box(r):
    x, y, ww, hh = r
    return (x, y, x + ww, y + hh)


def find(menu, text):
    for a in menu.actions():
        if a.text() == text:
            return a
        if a.menu():
            got = find(a.menu(), text)
            if got:
                return got
    return None


def submenu(menu, start):
    return next(a.menu() for a in menu.actions() if a.menu() and a.text().startswith(start))


class MarkRequestScopeTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        assume_parts(self)   # 偽の描き手で直しを走らせる。torch の無い機械でも直しの道を通す
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.old_home = os.environ.get("ATELIER_HOME")
        os.environ["ATELIER_HOME"] = str(self.d / "home")   # 修正依頼の自分の指示は試験の置き場に読む
        self.painter = FakePainter()
        # この試験は、どの印を直すかを描き直しの回数で数える。崩れの直し直し（tests/test_fix_responsibility.py）を
        # 数に混ぜないよう、崩れの検品は「崩れ無し」にする
        from unittest import mock
        flaws_off = mock.patch("atelier.ai.engine.flaws", lambda *a, **k: [])
        flaws_off.start()
        self.addCleanup(flaws_off.stop)
        self.w = Window(Studio(FakeWords(), self.painter, self.d))
        self.w.settings.set("output_dir", str(self.d / "out"))
        src = self.d / "a.png"
        figure().save(src)
        self.w.resize(1200, 800)
        self.w.show()
        self.w.canvas.replace_with_image(str(src))
        QTest.qWait(50)
        self.w.tool_actions["redpen"].trigger()
        pen = self.w.canvas.redpen
        for n, (x, y, ww, hh) in enumerate(RECTS, 1):
            path = QPainterPath()
            path.addRect(QRectF(x, y, ww, hh))
            self.assertEqual(pen.add_shape(path), n)
        self.w.entry.setText("")
        # 直しで模型に渡った囲みの指示の並び（fix_regions を呼んだ回ごと）
        self.regions = []
        real = self.w.fix_regions
        self.w.fix_regions = lambda text: (lambda r: (self.regions.append([t for _m, t in r]), r)[1])(real(text))
        self.notes = []
        real_notify = self.w.notify
        self.w.notify = lambda title, *a, **k: (self.notes.append(title), real_notify(title, *a, **k))[1]

    def tearDown(self):
        self.w.closing_checked = True
        self.w.close()
        if self.old_home is None:
            os.environ.pop("ATELIER_HOME", None)
        else:
            os.environ["ATELIER_HOME"] = self.old_home
        self.tmp.cleanup()

    def menu_on_mark(self, n):
        """印 n の番号の丸の上で右クリックしたときのメニュー（丸の場所は redpen.number_at と同じ計算）"""
        c = self.w.canvas
        r = 13 / max(0.05, c.zoom())
        at = c.viewport().mapToGlobal(c.mapFromScene(c.redpen.marks[n - 1][0] + QPointF(-r, -r)))
        self.menu = self.w.build_canvas_menu(at)   # メニューを持っておかないと、中の項目が消える
        self.assertIsNotNone(find(self.menu, f"印 {n} を消す"), "印の上の右クリックになっていない")
        return self.menu

    def wait(self):
        wait_idle(self.qapp, self.w, 60)
        wait_bg(self.qapp, self.w)
        self.assertIsNone(self.w.thread, "直しが終わらない")
        return [c for c in self.painter.calls if c[0] == "redraw"]

    def request(self, n, name=REQ):
        act = find(submenu(self.menu_on_mark(n), f"印 {n} に修正依頼"), name)
        self.assertIsNotNone(act)
        act.trigger()
        return self.wait()

    def fixed_alpha(self):
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        c = self.w.canvas
        top = c.layers[-1]   # 直しは一番上に置く（利用者の選んだレイヤーは動かさないので、選んでいるレイヤーではない）
        self.assertTrue(top.redpen, "赤ペンの直しのレイヤーが一番上に無い")
        return qimage_to_pil_rgba(top.image).getchannel("A")

    def assert_only_mark3_fixed(self, redraws, extra=()):
        from atelier.ai import fix_requests as fixrequests
        self.assertEqual(self.regions, [[REQ]])   # 印 3 の 1 か所だけを、その印の指示で直す
        self.assertEqual(len(redraws), 1)
        self.assertIn(fixrequests.lookup(REQ)["prompt"], redraws[0][1])   # 用意した言葉が模型に渡る
        alpha = self.fixed_alpha()
        self.assertIsNotNone(alpha.crop(box(RECTS[2])).getbbox(), "印 3 の所が直っていない")
        for name, r in (("印 1", RECTS[0]), ("印 2", RECTS[1])) + tuple(extra):
            self.assertIsNone(alpha.crop(box(r)).getbbox(), f"{name}の所まで直した")

    def test_other_empty_mark_does_not_stop_request(self):
        pen = self.w.canvas.redpen
        pen.set_text(1, "目を大きく")
        redraws = self.request(3)
        self.assertNotIn("ほかの印にも指示を書いてください", self.notes)
        self.assert_only_mark3_fixed(redraws)
        self.assertEqual(pen.texts, ["目を大きく", ""])   # ほかの印は直さずに指示ごと残す
        self.assertEqual(pen.shown(), [1, 2])             # 直している間だけ隠した印を戻す

    def test_other_marked_instruction_is_not_fixed_together(self):
        pen = self.w.canvas.redpen
        pen.set_text(1, "目を大きく")
        pen.set_text(2, "口を小さく")
        redraws = self.request(3)
        self.assert_only_mark3_fixed(redraws)
        self.assertEqual(pen.texts, ["目を大きく", "口を小さく"])
        self.assertEqual(pen.shown(), [1, 2])

    def test_leftover_drawing_word_is_not_used_for_other_marks(self):
        self.w.entry.setText("赤いマフラーの子")   # 前に描いたときの描くワードが書く欄に残っている
        redraws = self.request(3)
        self.assert_only_mark3_fixed(redraws)
        self.assertEqual(self.w.canvas.redpen.texts, ["", ""])
        self.assertEqual(self.w.entry.text(), "赤いマフラーの子")   # 描くワードの欄は書き換えない

    def test_selection_is_not_fixed_by_mark_request(self):
        self.w.canvas.set_selection(QRect(*SEL))   # 赤ペンに持ち替える前の四角の選択が残っている
        self.assertIsNotNone(self.w.canvas.selection_mask())
        redraws = self.request(3)
        self.assert_only_mark3_fixed(redraws, extra=(("四角の選択", SEL),))

    def test_selection_is_not_fixed_by_mark_text_instruction(self):
        # 「赤ペン n の中だけ加工」の登録した言葉の指示（mark_instruction）も、修正依頼と同じ fix_with_text の mark を通る
        self.w.canvas.set_selection(QRect(*SEL))
        self.w.mark_instruction(3, REQ)
        for _ in range(100):   # 直しは指示を確定したあとの次の回で始まる（QTimer.singleShot(0)）
            if self.regions or self.w.thread is not None:
                break
            QTest.qWait(10)
        redraws = self.wait()
        self.assert_only_mark3_fixed(redraws, extra=(("四角の選択", SEL),))


if __name__ == "__main__":
    unittest.main()
