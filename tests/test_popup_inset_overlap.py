"""進みのポップアップ（atelier/ui/popup.py）と、細かい所の拡大の小窓（atelier/paint/detail_inset.py）が重ならない試験。

どちらも絵の欄の右下に置いていたため、AI が細かい所を描いている間に、進みのポップアップが小窓に重なって見えた。
確かめること:
- ポップアップが出ている間に小窓が出ても、2 つの矩形（画面の座標）が重ならない
- 筆が動いて小窓が置き直されても、重ならない（筆の所も小窓で隠さない）
- 小窓が出たあとにポップアップが出ても、小窓がよけ直す
"""
from PySide6.QtCore import QRect
from PySide6.QtTest import QTest

from tests.test_proposals import Flow


def global_rect(widget) -> QRect:
    return QRect(widget.mapToGlobal(widget.rect().topLeft()), widget.size())


class PopupInsetOverlapTest(Flow):
    def feed(self, x, y, frames=6):
        c = self.w.canvas
        for _ in range(frames):
            c.show_detail(x, y, 1.0)
        return c._detail

    def assert_apart(self, d, where):
        popup = self.w.progress_popup
        self.assertTrue(popup.isVisible(), "進みのポップアップが出ていない")
        self.assertTrue(d.widget.isVisible(), "小窓が出ていない")
        a, b = global_rect(popup), global_rect(d.widget)
        self.assertFalse(a.intersects(b), f"{where}: ポップアップ {a} と小窓 {b} が重なっている")
        vp = self.w.canvas.viewport()
        inside = QRect(vp.mapToGlobal(vp.rect().topLeft()), vp.size())
        self.assertTrue(inside.contains(b), f"{where}: 小窓 {b} が絵の欄 {inside} からはみ出した")
        if d._dirty is not None:   # 描いている所（枠と円）も小窓で隠さない
            box = QRect(vp.mapToGlobal(d._dirty.topLeft()), d._dirty.size())
            self.assertFalse(box.intersects(b), f"{where}: 描いている所 {box} を小窓 {b} が隠した")

    def test_inset_avoids_popup_while_brush_moves(self):
        w = self.w
        w.canvas.new_canvas(1200, 1200)
        w.canvas.fit()
        w.activity.begin('portrait', '新規')
        QTest.qWait(350)   # せり上がりが止まるまで
        # 真ん中・左下・右下・右上・左上と筆を動かす（小窓は筆を追って置き直される）
        for x, y in ((600, 600), (80, 1120), (1120, 1120), (1120, 80), (80, 80), (600, 1150)):
            d = self.feed(x, y)
            self.assert_apart(d, f"筆 ({x}, {y})")

    def test_inset_moves_away_when_popup_appears_later(self):
        w = self.w
        w.canvas.new_canvas(1200, 1200)
        w.canvas.fit()
        d = self.feed(600, 600)
        self.assertTrue(d.widget.isVisible())
        w.activity.begin('portrait', '新規')   # 小窓が出たあとにポップアップが出る
        QTest.qWait(350)
        self.assert_apart(d, "あとから出たポップアップ")


if __name__ == "__main__":
    import unittest
    unittest.main()
