"""履歴の絵を行き来したあと、元に戻すで別の絵の前の回の状態へ戻ってから絵を替えても、その絵にあとから描き足した作業を
前の回の古い絵で上書きしないこと。元に戻すの記録に積んだ前の回の状態に今の鍵を付けて戻すと、絵を替えるときの保存が
新しい作業を古い絵で書き換え、描き足した線が元に戻すでもやり直すでも戻らなくなった"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")

A1 = ([(2, 2), (20, 14)], "#e02030")    # 1 回目に A に描く線
A2 = ([(4, 17), (26, 17)], "#20c040")   # A を出し直して描き足す線
B1 = ([(3, 3), (35, 25)], "#2040e0")
B2 = ([(5, 26), (36, 26)], "#e0a020")


class UndoOldVisitKeepsNewerWorkTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtGui import QColor, QImage
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        self.app = app()
        self.tmp = TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.w = Window(Studio(FakeWords(), FakePainter(), self.dir))
        self.w.tour_first = lambda *a, **k: False   # 機能ごとの案内は、この試験で確かめる中身ではない
        self.paths = {}
        self.ink = {}   # 線ごとの、描いた直後のレイヤーでの真ん中の色
        for name, size, color in (("a", (30, 20), "white"), ("b", (40, 30), "white"), ("c", (24, 24), "white")):
            img = QImage(*size, QImage.Format_ARGB32)
            img.fill(QColor(color))
            path = self.dir / f"{name}.png"
            img.save(str(path))
            self.paths[name] = str(path)

    def tearDown(self):
        self.w.dirty = False   # 閉じるときの「保存しますか」の窓で止めない
        if not getattr(self, "closed", False):
            self.w.close()
        self.tmp.cleanup()

    def show(self, name):
        """履歴で絵を選ぶのと同じ経路で出す（前の絵の作業を残し、この絵の作業が残っていれば戻す）"""
        from tests.test_draw import wait_bg
        self.w.show_history_image(self.paths[name])
        wait_bg(self.app, self.w)

    @staticmethod
    def mid(line):
        (x0, y0), (x1, y1) = line[0]
        return (x0 + x1) // 2, (y0 + y1) // 2

    def draw(self, line):
        pts, color = line
        c = self.w.canvas
        c.draw_stroke(pts, color=color, size=5)   # 人の筆と同じ経路の 1 本
        self.app.processEvents()
        self.ink[color] = c.layers[c.current].image.pixelColor(*self.mid(line)).name()
        self.assertNotEqual(self.ink[color], "#ffffff")   # 線の真ん中は絵の地の色と見分けられる
        return c.flatten()

    def press(self, action, until, limit=20):
        """元に戻す・やり直すを、キャンバスが until の絵になるまで押す（メニューと Ctrl+Z・Ctrl+Y と同じ操作）"""
        for _ in range(limit):
            if self.w.canvas.flatten() == until:
                return
            self.w.shared[action].trigger()
            self.app.processEvents()
        self.assertEqual(self.w.canvas.flatten(), until, f"{action} を押しても、目当ての絵に着かない")

    def kept_color(self, name, line) -> str | None:
        """name の絵の隣に残っている作業で、line の線の真ん中の色（作業が無ければ None）。アプリを開き直したときに戻る物"""
        from atelier.files import work_keep
        self.w.wait_io()
        state = work_keep.read(self.paths[name])
        if state is None:
            return None
        return state["layers"][state["info"]["current"]].image.pixelColor(*self.mid(line)).name()

    def go_back_to_first_a(self):
        """A に描き、B に描き、A に戻って描き足し、B に戻る。元に戻すで B の記録に積んである A の 1 回目の状態まで戻る"""
        self.show("a")
        a1 = self.draw(A1)
        self.show("b")
        b1 = self.draw(B1)
        self.show("a")
        a2 = self.draw(A2)
        self.show("b")   # A を離れるので、描き足した A の作業がファイルに書かれる
        self.assertEqual(self.w.canvas.flatten(), b1)
        self.assertEqual(self.kept_color("a", A2), self.ink[A2[1]])
        self.press("undo", a1)
        return a1, a2, b1

    def test_moving_on_from_old_state_keeps_newer_work(self):
        a1, a2, b1 = self.go_back_to_first_a()
        self.show("c")
        self.assertEqual(self.kept_color("a", A2), self.ink[A2[1]], "A に描き足した線が、前の回の A の絵で上書きされた")
        self.assertEqual(self.kept_color("b", B1), self.ink[B1[1]], "B の作業に、A の前の回の絵を書いた")
        self.show("a")   # 出し直すと、描き足したあとの A が出る
        self.assertEqual(self.w.canvas.flatten(), a2, "A を出し直しても、描き足した線が出ない")
        self.show("b")
        self.assertEqual(self.w.canvas.flatten(), b1)

    def test_closing_on_old_state_keeps_newer_work(self):
        self.go_back_to_first_a()
        self.w.dirty = False
        self.w.close()   # 閉じるときも絵ごとの作業を残す（work_save）
        self.closed = True
        self.assertEqual(self.kept_color("a", A2), self.ink[A2[1]], "閉じると、A に描き足した線が前の回の A の絵で上書きされた")
        self.assertEqual(self.kept_color("b", B1), self.ink[B1[1]], "閉じると、B の作業に A の前の回の絵を書いた")

    def test_line_drawn_on_undone_state_survives_other_undo(self):
        """元に戻すで A へ戻って描き足し（A を出し直さずに）別の絵へ移ったあと、ほかの絵の元に戻すの記録にある前の A へ戻っても、
        描き足した A の作業を前の A の絵で上書きしないこと"""
        self.show("a")
        a1 = self.draw(A1)
        self.show("b")
        self.draw(B1)
        self.show("c")
        self.press("undo", a1)   # C から元に戻すで B を通り、A まで戻る
        # レイヤーを足して元に戻してから描く。戻ったときの控えのまま描くと、B の記録に積んである A の 1 手も一緒に描き変わり、
        # 前の A の絵が記録に残らない（この試験は前の A が残っている場面を確かめる）
        self.w.canvas.add_layer()
        self.w.shared["undo"].trigger()
        self.app.processEvents()
        self.assertEqual(self.w.canvas.flatten(), a1)
        a3 = self.draw(A2)
        self.show("b")   # A を離れるので、描き足した A の作業が残る
        self.assertEqual(self.kept_color("a", A2), self.ink[A2[1]])
        self.press("undo", a1)   # B の記録に積んである前の A まで戻る
        self.show("c")
        self.assertEqual(self.kept_color("a", A2), self.ink[A2[1]], "A に描き足した線が、前の A の絵で上書きされた")
        self.show("a")
        self.assertEqual(self.w.canvas.flatten(), a3, "A を出し直しても、描き足した線が出ない")

    def test_redo_back_to_picture_keeps_saving_it(self):
        """前の回の状態からやり直すで B へ戻れば、そのあと B に描いた線は B の作業に残ること（鍵を外したままにしない）"""
        a1, a2, b1 = self.go_back_to_first_a()
        self.press("redo", b1)
        b2 = self.draw(B2)
        self.show("c")
        self.assertEqual(self.kept_color("b", B2), self.ink[B2[1]], "やり直すで戻った B に描いた線が、B の作業に残らない")
        self.assertEqual(self.kept_color("a", A2), self.ink[A2[1]])
        self.show("b")
        self.assertEqual(self.w.canvas.flatten(), b2)


if __name__ == "__main__":
    unittest.main()
