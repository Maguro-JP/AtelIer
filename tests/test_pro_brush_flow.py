"""Pro モードで描いている間の筆（atelier/paint/brush_reveal.py の Player）と作業用のレイヤーが、本物の回の形で崩れないかを確かめる。

本物の模型の回は、偽の模型の理想の回と違う。
- 拡散の途中の絵はノイズの多い絵で、運びの計算に何十秒もかかる。計算が済むまで画面には移りの出発点の絵が見えている。
  そこへ描き上がった工程の絵が届いて途中の絵の運びを打ち切るとき、途中の絵の最後の形から始めると、
  一度も画面に出ていないノイズの絵が筆の途中でいきなり出る。
- 工程の絵の縦横の比はキャンバスと揃わないことがある（模型の描く大きさは 64 の倍数に丸める）。

窓とキャンバスは本物で、運びの計算の糸だけを止める（計算が済まない間の、本物の回で 30 秒以上続いた状態を作る）。
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageChops, ImageDraw  # noqa: E402

from tests import test_reveal_pro_only as RP  # noqa: E402


def noise(size, seed):
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 256, (size[1], size[0], 3), dtype=np.uint8), "RGB")


def stripes(size):
    """前の絵の代わり（縦の縞）"""
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    for x in range(0, size[0], 40):
        d.rectangle((x, 0, x + 19, size[1]), fill=(30, 120, 200))
    return im


class CutFromScreenTest(RP.Base):
    """途中の絵の運びの計算が済まないうちに描き上がった工程の絵が届いたら、画面に見えている絵から移る"""

    def test_cut_before_plan_starts_from_what_is_on_screen(self):
        from atelier.paint import brush_reveal as br
        size = self.w.canvas.size_px()
        white = Image.new("RGB", size, "white")
        befores = []
        real = br.Plan

        def spy_plan(before, after, *a, **k):
            befores.append(before)
            return real(before, after, *a, **k)
        p = br.Player(self.w.canvas)
        self.addCleanup(p.finish)
        a = noise(size, 7)
        with mock.patch("atelier.paint.brush_reveal.threading.Thread.start"):
            p.show(white, a, keep=True)   # ノイズの途中の絵。運びの計算は終わらない（糸を止めている）
        self.assertTrue(p.active())
        self.assertLess(p.t, 0)
        done = ImageChops.invert(white)
        # 描き上がった絵の運びの計算はその場で済ませる（どの絵から移ったかを見る）
        with mock.patch.object(br, "Plan", spy_plan), \
                mock.patch("atelier.paint.brush_reveal.threading.Thread.start", lambda th: th.run()):
            p.show(None, done, keep=False)
        self.assertEqual(len(befores), 1, "描き上がった絵の運びが始まらない")
        start = np.asarray(befores[0].convert("RGB"))
        self.assertFalse(np.array_equal(start, np.asarray(a)),
                         "画面に一度も出ていないノイズの途中の絵から描き上がった絵へ移った（筆の途中でノイズの絵がいきなり出る）")
        self.assertTrue(np.array_equal(start, np.asarray(white)), "画面に見えていた絵から移っていない")
        self.assertIs(p.final, done)
        self.assertFalse(p.keep)


class WorkLayerCoversCanvasTest(RP.Base):
    """工程の絵の縦横の比がキャンバスと違っても、作業用のレイヤーはキャンバス全体を覆い、前の絵が横に見えない"""

    def test_narrow_stage_picture_covers_the_whole_canvas(self):
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        w = self.w
        self.open_picture(stripes((1200, 1600)), "before.png")
        self.assertEqual(w.canvas.size_px(), (1200, 1600))
        line = Image.new("RGB", (768, 1152), "white")   # 2:3。キャンバスは 3:4 なので、比を保って置くと右に隙間が出る
        ImageDraw.Draw(line).ellipse((200, 200, 560, 900), outline="black", width=6)
        w.show_phase_work(line, {"no": 31, "need": 52, "phase": "線画"})
        player = w._phase_player
        player.finish()
        self.pump(30)
        layer = w._work_layer
        self.assertIs(w.canvas.layers[-1], layer)
        alpha = np.asarray(qimage_to_pil_rgba(layer.image))[..., 3]
        self.assertEqual(int(alpha.min()), 255, "作業用のレイヤーに透明な所があり、下の前の絵が見えている")
        got = np.asarray(RP.flat(w).convert("RGB"))
        right = got[:, 1150:]
        self.assertFalse(((right[..., 2] > 150) & (right[..., 0] < 80)).any(), "右の端に前の縞の絵が残っている")
        # 2 回目に差し替えるときと同じ形（キャンバス全体に合わせる）で置く。1 回目と 2 回目で絵の位置が跳ねない
        col = line.copy()
        ImageDraw.floodfill(col, (380, 550), (200, 60, 60))
        first = got.copy()
        w.show_phase_work(col, {"no": 34, "need": 52, "phase": "下塗り"})
        w._phase_player.finish()
        self.pump(30)
        second = np.asarray(RP.flat(w).convert("RGB"))
        ys, xs = np.nonzero(first.min(axis=2) < 60)        # 1 回目の黒い線
        ys2, xs2 = np.nonzero(second.min(axis=2) < 60)     # 2 回目の黒い線
        self.assertLess(abs(int(xs.max()) - int(xs2.max())), 12, "1 回目と 2 回目で線の位置が跳ねた")


class StepCountTest(unittest.TestCase):
    """直しを飛ばして要る工程が減っても、今の工程の番号が要る工程の数を超えない"""

    def test_number_never_exceeds_need(self):
        from tests.test_editing import app
        app()
        from atelier.panels.activity_panel import ActivityPanel
        panel = ActivityPanel()
        panel.begin("1girl", "新規")
        panel.status("工程 50/51「仕上げ／確かめる 遠近の収束」（直し 1 回）: 見る物: 縮めて見る")
        panel.status("工程 52/52「仕上げ／直す 手」（直し 1 回）: 手 1: 指が 6 本")
        panel.status("要る工程 52→51")
        i, n, _name = panel.phase
        self.assertLessEqual(i, n, f"工程 {i}/{n} と、今の工程が要る工程の数を超えた")
        self.assertIn("工程 51/51", panel.state.text())


if __name__ == "__main__":
    unittest.main()
