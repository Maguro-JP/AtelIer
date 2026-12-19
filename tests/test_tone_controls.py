"""Pro の「トーン」レイヤーの模様と配置量を、別々に変えて保存できるかの試験（#406 の残り）。

確かめること:
- 模様を変えても置く場所と量は変わらず、配置量を変えても模様は変わらない（別々に変えられる）
- 変えても、トーンより下と上のレイヤーの画素は 1 画素も変わらない
- 変えたらその場で見えている絵が変わり、元に戻すで絵と設定が一緒に戻る
- 配置量を下げてから上げ直すと、元の場所まで戻る（置く場所をレイヤーが持つ）
- 作業ファイルに保存して開き直しても、模様・配置量・置く場所が残る
- レイヤーの欄は、トーンを選んだときだけ模様と配置量の欄を出し、欄から変えるとトーンが描き直る
"""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from atelier.paint import tone_layer as tl

W, H = 80, 60


def _app():
    return QApplication.instance() or QApplication([])


def _q(rgba: np.ndarray) -> QImage:
    h, w = rgba.shape[:2]
    return QImage(np.ascontiguousarray(rgba).data, w, h, w * 4, QImage.Format_RGBA8888).convertToFormat(
        QImage.Format_ARGB32_Premultiplied)


def _np(img: QImage) -> np.ndarray:
    from atelier.paint.canvas import _rgba
    return _rgba(img)


def _under() -> np.ndarray:
    """左が明るい塗り、右が影（右へ行くほど暗い）の下の絵"""
    a = np.full((H, W, 3), 220, np.uint8)
    for x in range(W // 2, W):
        a[:, x] = 200 - (x - W // 2) * 3
    return a


def _shadow() -> np.ndarray:
    m = np.zeros((H, W), bool)
    m[:, W // 2:] = True
    return m


def _canvas():
    """紙・塗り・トーン・線の重ねの 4 枚。トーンは Pro が入れたのと同じ網点（影の側の全部）"""
    from atelier.paint.canvas import Canvas, Layer, blank
    _app()
    c = Canvas()
    paint = np.dstack([_under(), np.full((H, W), 255, np.uint8)])
    tone = tl.render(_under(), _shadow(), "halftone", 100)
    top = np.zeros((H, W, 4), np.uint8)
    top[5:8, 5:70] = (10, 10, 10, 255)
    c._reset([Layer("紙", blank(W, H, QColor("white"))), Layer("塗り", _q(paint)), Layer("トーン", _q(tone)),
              Layer("線の重ね", _q(top))], 2)
    return c


class RenderTest(unittest.TestCase):
    def test_pattern_and_amount_are_separate(self):
        under, region = _under(), _shadow()
        dots = tl.render(under, region, "dots", 100)[..., 3] > 0
        stripes = tl.render(under, region, "stripes", 100)[..., 3] > 0
        self.assertFalse(np.array_equal(dots, stripes))   # 模様を変えると柄が変わる
        self.assertFalse((dots | stripes)[:, :W // 2].any())   # 置く場所の外には置かない
        few = tl.render(under, region, "stripes", 30)[..., 3] > 0
        self.assertLess(few.sum(), stripes.sum())   # 量を減らすと減る
        self.assertTrue(np.array_equal(few, stripes & few))   # 減らしても模様は同じ（同じ柄の一部）
        self.assertGreater(few[:, -10:].sum(), few[:, W // 2:W // 2 + 10].sum())   # 暗い所から残る
        self.assertFalse(tl.render(under, region, "stripes", 0)[..., 3].any())

    def test_region_is_read_back_from_dots(self):
        tone = tl.render(_under(), _shadow(), "halftone", 100)
        region = tl.region_of(tone[..., 3])
        self.assertGreater((region & _shadow()).sum() / _shadow().sum(), 0.8)
        self.assertFalse(region[:, :W // 2 - tl.SCALE].any())

    def test_row_round_trip(self):
        region = _shadow()
        back = tl.from_row(tl.to_row({"pattern": "check", "amount": 42, "region": region}))
        self.assertEqual((back["pattern"], back["amount"]), ("check", 42))
        self.assertTrue(np.array_equal(back["region"], region))


class CanvasToneTest(unittest.TestCase):
    def test_change_only_tone_layer_and_undo(self):
        c = _canvas()
        before = [_np(layer.image) for layer in c.layers]
        shown = _np(c.flatten())
        self.assertTrue(c.set_tone(2, pattern="stripes"))
        after = [_np(layer.image) for layer in c.layers]
        for i in (0, 1, 3):
            self.assertTrue(np.array_equal(before[i], after[i]), c.layers[i].name)
        self.assertFalse(np.array_equal(before[2], after[2]))
        self.assertFalse(np.array_equal(shown, _np(c.flatten())))   # 見えている絵に答えが返る
        self.assertEqual(tl.settings(c.layers[2].tone), ("stripes", 100))
        stripes = after[2][..., 3] > 0
        self.assertTrue(c.set_tone(2, amount=25))
        self.assertEqual(tl.settings(c.layers[2].tone), ("stripes", 25))   # 模様はそのまま
        quarter = _np(c.layers[2].image)[..., 3] > 0
        self.assertLess(quarter.sum(), stripes.sum())
        c.undo()
        self.assertEqual(tl.settings(c.layers[2].tone), ("stripes", 100))
        self.assertTrue(np.array_equal(_np(c.layers[2].image)[..., 3] > 0, stripes))
        c.undo()
        self.assertIsNone(c.layers[2].tone)
        self.assertTrue(np.array_equal(_np(c.layers[2].image), before[2]))
        c.redo()
        self.assertEqual(tl.settings(c.layers[2].tone), ("stripes", 100))

    def test_amount_back_up_restores_place(self):
        c = _canvas()
        c.set_tone(2, pattern="stripes")
        full = _np(c.layers[2].image)[..., 3] > 0
        c.set_tone(2, amount=10)
        c.set_tone(2, amount=100)
        self.assertTrue(np.array_equal(_np(c.layers[2].image)[..., 3] > 0, full))

    def test_other_layers_are_not_tone(self):
        c = _canvas()
        self.assertFalse(c.set_tone(1, pattern="dots"))
        self.assertIsNone(c.layers[1].tone)

    def test_saved_and_reopened(self):
        from atelier.files import project_file as project
        c = _canvas()
        c.set_tone(2, pattern="dots")
        c.set_tone(2, amount=40)
        img = _np(c.layers[2].image)
        with tempfile.TemporaryDirectory(dir="/dev/shm" if os.path.isdir("/dev/shm") else None) as d:
            path = os.path.join(d, "a.atelier")
            project.save(c, path)
            c2 = _canvas()
            project.load(c2, path)
        tone = c2.layers[2].tone
        self.assertEqual(tl.settings(tone), ("dots", 40))
        self.assertTrue(np.array_equal(tone["region"], c.layers[2].tone["region"]))
        self.assertTrue(np.array_equal(_np(c2.layers[2].image), img))
        c2.set_tone(2, amount=100)   # 開き直したあとも、元の場所まで戻せる
        c.set_tone(2, amount=100)
        self.assertTrue(np.array_equal(_np(c2.layers[2].image), _np(c.layers[2].image)))

    def test_work_keep_keeps_tone(self):
        # 絵を替えて戻ったとき（絵ごとの作業）にも残る
        from atelier.files import work_keep
        c = _canvas()
        c.set_tone(2, pattern="stripes", amount=60)
        with tempfile.TemporaryDirectory(dir="/dev/shm" if os.path.isdir("/dev/shm") else None) as d:
            key = os.path.join(d, "a.png")
            work_keep.write(work_keep.capture(c), key)
            back = work_keep.read(key)
        tone = back["layers"][2].tone
        self.assertEqual(tl.settings(tone), ("stripes", 60))
        self.assertTrue(np.array_equal(tone["region"], c.layers[2].tone["region"]))

    def test_work_state_keeps_tone(self):
        from atelier.files import project_file as project
        c = _canvas()
        c.set_tone(2, pattern="check", amount=55)
        snap = project.snapshot_of({"info": {"size": [W, H], "current": 2}, "layers": c.layers})
        row = snap["manifest"]["layers"][2]["tone"]
        self.assertEqual((row["pattern"], row["amount"]), ("check", 55))


class PanelTest(unittest.TestCase):
    def test_controls_only_for_tone_and_apply(self):
        from atelier.panels.layer_panel import LayerPanel
        c = _canvas()
        p = LayerPanel(c)
        p.show()
        self.assertTrue(p.tone_box.isVisibleTo(p))
        self.assertTrue(p.tone_pattern.toolTip() and p.tone_amount.toolTip())   # 説明はツールチップ
        before = _np(c.layers[2].image)
        p.tone_pattern.setCurrentIndex(p.tone_pattern.findData("diagonal"))
        self.assertEqual(tl.settings(c.layers[2].tone)[0], "diagonal")
        self.assertFalse(np.array_equal(before, _np(c.layers[2].image)))
        p.tone_amount.setValue(30)
        p._tone_timer.stop()
        p._tone_apply()
        self.assertEqual(tl.settings(c.layers[2].tone), ("diagonal", 30))
        self.assertEqual(p.tone_value.text(), "30%")
        c.select(1)
        self.assertFalse(p.tone_box.isVisibleTo(p))
        c.select(2)
        self.assertEqual(p.tone_pattern.currentData(), "diagonal")
        self.assertEqual(p.tone_amount.value(), 30)
        p.close()


if __name__ == "__main__":
    unittest.main()
