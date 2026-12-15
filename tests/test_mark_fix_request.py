"""赤ペンの印の番号の上の右クリックから選んだ修正依頼と「整える・消す」が、その印の囲みの中だけに掛かるかを、
窓から押して確かめる（偽の模型）。印の右クリックからは、その囲みの中だけに加工を掛ける決まり（CLAUDE.md、依頼の C8）。
- 「印 n に修正依頼」は印 n だけを直し、ほかの印の所は変えない。ほかの印は直したあとも指示ごと残る
- ほかの印に指示が無くても、印 n の直しを止めない（AI の決まりで利用者の指示を止めない）
- 「整える・揃える・消す」の「囲んだ物を消す」は、印 n の囲みの中だけを変える"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import ImageChops  # noqa: E402
from PySide6.QtCore import QPointF, QRectF  # noqa: E402
from PySide6.QtGui import QPainterPath  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, assume_parts, wait_bg, wait_idle  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402

# 囲みはどれも絵の輪郭の線にかかる所（消すと変わる所）に置く。(左, 上, 幅, 高さ)
RECTS = ((14, 30, 14, 30), (68, 30, 14, 30), (30, 100, 36, 24))


def box(n):
    x, y, ww, hh = RECTS[n - 1]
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


class MarkFixRequestTest(unittest.TestCase):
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
        pts = c.redpen.marks[n - 1]
        r = 13 / max(0.05, c.zoom())
        at = c.viewport().mapToGlobal(c.mapFromScene(pts[0] + QPointF(-r, -r)))
        self.menu = self.w.build_canvas_menu(at)   # メニューを持っておかないと、中の項目が消える
        self.assertIsNotNone(find(self.menu, f"印 {n} を消す"), "印の上の右クリックになっていない")
        return self.menu

    def request(self, n, name):
        act = find(submenu(self.menu_on_mark(n), f"印 {n} に修正依頼"), name)
        self.assertIsNotNone(act)
        act.trigger()
        wait_idle(self.qapp, self.w, 60)
        wait_bg(self.qapp, self.w)
        self.assertIsNone(self.w.thread, "直しが終わらない")
        return [c for c in self.painter.calls if c[0] == "redraw"]

    def fixed_alpha(self):
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        c = self.w.canvas
        top = c.layers[-1]   # 直しは一番上に置く（利用者の選んだレイヤーは動かさないので、選んでいるレイヤーではない）
        self.assertTrue(top.redpen, "赤ペンの直しのレイヤーが一番上に無い")
        return qimage_to_pil_rgba(top.image).getchannel("A")

    def test_request_on_mark_fixes_only_that_mark(self):
        from atelier.ai import fix_requests as fixrequests
        pen = self.w.canvas.redpen
        pen.set_text(1, "目を大きく")
        pen.set_text(2, "口を小さく")
        fixes = self.request(3, "指を 5 本に")
        self.assertEqual(len(fixes), 1)   # 印 3 の 1 か所だけを直す
        self.assertIn(fixrequests.lookup("指を 5 本に")["prompt"], fixes[0][1])
        alpha = self.fixed_alpha()
        self.assertIsNotNone(alpha.crop(box(3)).getbbox())
        self.assertIsNone(alpha.crop(box(1)).getbbox(), "印 1 の所まで直した")
        self.assertIsNone(alpha.crop(box(2)).getbbox(), "印 2 の所まで直した")
        self.assertEqual(pen.texts, ["目を大きく", "口を小さく"])   # ほかの印は直さずに指示ごと残す
        self.assertEqual(pen.shown(), [1, 2])                      # 直している間だけ隠した印を戻す

    def test_request_on_mark_not_stopped_by_other_empty_marks(self):
        pen = self.w.canvas.redpen
        pen.set_text(1, "目を大きく")
        notes = []
        real = self.w.notify
        self.w.notify = lambda title, *a, **k: (notes.append(title), real(title, *a, **k))[1]
        fixes = self.request(3, "指を 5 本に")
        self.assertNotIn("ほかの印にも指示を書いてください", notes)
        self.assertEqual(len(fixes), 1)
        self.assertIsNotNone(self.fixed_alpha().crop(box(3)).getbbox())
        self.assertEqual(pen.texts, ["目を大きく", ""])

    def test_erase_tool_on_mark_changes_only_that_mark(self):
        from atelier.app.main_window import qimage_to_pil
        c = self.w.canvas
        before = qimage_to_pil(c.flatten()).convert("RGB")
        act = find(submenu(self.menu_on_mark(3), "整える・揃える・消す"), "囲んだ物を消す")
        self.assertIsNotNone(act)
        act.trigger()
        QTest.qWait(20)
        after = qimage_to_pil(c.flatten()).convert("RGB")
        diff = ImageChops.difference(before, after).convert("L").point(lambda v: 255 if v else 0)
        self.assertIsNotNone(diff.crop(box(3)).getbbox())
        self.assertIsNone(diff.crop(box(1)).getbbox(), "印 1 の囲みの中まで消した")
        self.assertIsNone(diff.crop(box(2)).getbbox(), "印 2 の囲みの中まで消した")


if __name__ == "__main__":
    unittest.main()
