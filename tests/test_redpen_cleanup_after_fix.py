"""赤ペンで直したあとの印の片付けを、窓から直して確かめる（偽の模型。本物と同じ Window の直しの道を通す）。
赤ペンの印は、隠す・1 つずつ消す・元に戻すができる形にする決まり（CLAUDE.md）なので、直したあとは直しに使った印だけを外す。
片付けを「元に戻す」の回数で行うと、印の操作の並びの最後が「1 つ消す」のとき、消した印が戻り、直した印が残り、
直していない隠した印まで外れた（戻った印の所は、次の「描く」でもう一度直される）。
- 印 1 つだけを直したあとに残りを直すと、印は 1 つも残らない
- 直す前に 1 つずつ消した印は、直したあとも消えたまま
- 隠した印は直していないので、直したあとも隠したまま残る
- 直している間に足した印は直していないので、直したあとも残る
- 囲みの中の検品で崩れの無かった印は隠して直さないので、直したあとも隠したまま残る（「レイヤーの欄で出し直せる」と知らせる）"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QPainterPath  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, assume_parts, wait_bg, wait_idle  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402

NOTES = ("目を大きく", "口を小さく", "髪を整える")
RECTS = ((4, 4, 24, 24), (36, 4, 24, 24), (60, 86, 30, 34))   # (左, 上, 幅, 高さ)


def rect(x, y, ww, hh):
    path = QPainterPath()
    path.addRect(QRectF(x, y, ww, hh))
    return path


class RedpenCleanupAfterFixTest(unittest.TestCase):
    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        assume_parts(self)   # 偽の描き手で直しを走らせる。torch の無い機械でも直しの道を通す
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.painter = FakePainter()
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
        for n, r in enumerate(RECTS, 1):
            self.assertEqual(pen.add_shape(rect(*r)), n)
            pen.set_text(n, NOTES[n - 1])
        self.w.entry.setText("")

    def tearDown(self):
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def wait(self):
        wait_idle(self.qapp, self.w, 60)
        wait_bg(self.qapp, self.w)
        self.assertIsNone(self.w.thread, "直しが終わらない")

    def fix(self):
        """「描く」を直すにして押すのと同じ道で、見えている印を直す"""
        self.w.fix_marked()
        self.wait()

    def redraws(self):
        return [c for c in self.painter.calls if c[0] == "redraw"]

    def test_fix_after_fixing_one_mark_leaves_no_marks(self):
        pen = self.w.canvas.redpen
        self.w.fix_with_text("目を大きく", mark=1)   # 印の右クリックの「言葉で指示…」と同じ道（印 1 だけを直す）
        self.wait()
        self.assertEqual(pen.texts, [NOTES[1], NOTES[2]])
        self.assertEqual(pen.shown(), [1, 2])
        self.fix()
        self.assertEqual(len(self.redraws()), 3)   # 印 1 を 1 回、残りの 2 か所を 1 回ずつ直した
        # 印 1 が戻る・残りの印が残ると、次の「描く」で直し終えた所をもう一度直す
        self.assertEqual(pen.texts, [])
        self.assertEqual(len(pen.marks), 0)

    def test_removed_mark_stays_removed_after_fix(self):
        pen = self.w.canvas.redpen
        pen.remove(2)   # レイヤーの欄の「－」・印の右クリックの「印 n を消す」と同じ関数
        self.assertEqual(pen.texts, [NOTES[0], NOTES[2]])
        self.fix()
        self.assertEqual(len(self.redraws()), 2)   # 残っていた印 1 と印 3 の 2 か所を直した
        # 消した「口を小さく」の印が戻ると、次の直しで利用者が消した所まで直される
        self.assertEqual(pen.texts, [])
        self.assertEqual(len(pen.marks), 0)

    def test_hidden_mark_stays_hidden_after_fix(self):
        pen = self.w.canvas.redpen
        pen.set_hidden(3, True)
        self.fix()
        self.assertEqual(len(self.redraws()), 2)   # 隠した印は直さない
        self.assertEqual(pen.texts, [NOTES[2]])    # 隠した印は直していないので残す（レイヤーの欄で出し直せる）
        self.assertEqual(pen.hidden, [True])       # 隠したまま（直したあとに絵の上へ赤い線を出さない）

    def test_mark_drawn_during_fix_stays(self):
        pen = self.w.canvas.redpen
        self.w.fix_marked()
        self.assertEqual(len(pen.marks), 3, "直しの片付けが、直しを始めた呼び出しの中で終わった（間に印を足せない）")
        self.assertEqual(pen.add_shape(rect(10, 60, 20, 20)), 4)   # 直している間に、次に直す所を囲んだ
        pen.set_text(4, "指を 5 本に")
        self.wait()
        self.assertEqual(len(self.redraws()), 3)   # 直したのは、直しを始めたときに見えていた 3 か所だけ
        self.assertEqual(pen.texts, ["指を 5 本に"])   # 直していない印は消さない
        self.assertEqual(pen.shown(), [1])

    def test_mark_hidden_by_inspection_stays_after_fix(self):
        pen = self.w.canvas.redpen
        for n in (1, 2, 3):
            pen.set_text(n, "")   # 指示の空の囲みを検品させる
        from atelier.qc import manual_check
        seen = []

        def inspect(img, asked=""):
            seen.append(img.size)
            return {"bad": len(seen) == 1}   # 囲みは印の番号の順に検品する。印 1 の囲みだけに崩れがある偽の検品

        with mock.patch.object(manual_check, "inspect", inspect), \
                mock.patch.object(manual_check, "flaws", lambda res, off=(0, 0): [([0, 0, 1, 1], "形を整える")] if res["bad"] else []), \
                mock.patch.object(manual_check, "unplaced", lambda res: []), \
                mock.patch.object(manual_check, "missed", lambda res: []):
            self.w.inspect_marks_then_fix()   # 赤ペンの「囲みの中を検品して直す」と同じ道
            wait_bg(self.qapp, self.w)   # 検品は裏の糸で動き、終わると直しを始める
            self.wait()
        self.assertEqual(len(seen), 3)
        self.assertEqual(len(self.redraws()), 1)   # 崩れのあった印 1 だけを直した
        # 崩れの無かった印 2・3 は「隠しました（レイヤーの欄で出し直せる）」と知らせたので、片付けで消さずに隠したまま残す
        self.assertEqual(len(pen.marks), 2)
        self.assertEqual(pen.hidden, [True, True])


if __name__ == "__main__":
    unittest.main()
