"""筆で描き込む見せ方（brush_reveal）の試験。

ユーザーの指示：線画をなぞって描いている風に見せる。線の太さ・強弱を付け、はらいやブラシで描く。
前の作りは 1 回の移りが 2.4 秒で、線画の段は 0.72 秒しかなく、筆先も縁だけの薄い丸だったので、
線をなぞる様子が目に見えなかった。線の多い移りは線画の段だけで数秒かけ、筆先は線の色で塗った丸にする。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402


def line_art(size=192) -> Image.Image:
    """白い紙に、太さの違う線を何本か描いた線画。外の輪郭は太く、内側は細い"""
    im = Image.new("RGB", (size, size), "white")
    d = ImageDraw.Draw(im)
    d.ellipse((20, 20, 172, 172), outline="black", width=5)   # 外の輪郭（太い）
    d.line((30, 100, 162, 100), fill="black", width=2)        # 内側の線（細い）
    d.line((96, 30, 96, 162), fill="black", width=2)
    d.arc((60, 60, 132, 132), 0, 180, fill="black", width=3)
    return im


class BrushRevealTest(unittest.TestCase):
    def test_line_phase_takes_seconds_not_a_flash(self):
        """線の多い移りは、線画の段だけで数秒かける（前は 2.4 秒の移りのうち 0.72 秒）"""
        from atelier.paint import brush_reveal as br
        before = Image.new("RGB", (192, 192), "white")
        plan = br.Plan(before, line_art())
        plan.fill()
        # 線画の段が終わる時刻 × 移り全体の秒が、線をなぞるのに足る長さであること
        l0, l1 = plan.stage["outline"]
        line_seconds = (l1 - l0) * plan.seconds
        self.assertGreaterEqual(line_seconds, 4.0)

    def test_line_is_traced_gradually(self):
        """線画の段の途中では、線の一部だけが見えている（端から線に沿って伸びる）"""
        from atelier.paint import brush_reveal as br
        before = Image.new("RGB", (192, 192), "white")
        after = line_art()
        plan = br.Plan(before, after)
        plan.fill()
        total_line = int(plan.line.sum())
        self.assertGreater(total_line, 100)
        mid = plan.frame(sum(plan.stage["outline"]) / 2)
        shown = (np.asarray(mid.convert("L")) < 128).sum()
        self.assertGreater(shown, 0)
        self.assertLess(shown, total_line)

    def test_tip_is_a_filled_brush_sized_to_the_line(self):
        """筆先は線の色で塗った丸で、太さはその場の線の太さに合わせる（前は縁だけの薄い丸）"""
        from atelier.paint import brush_reveal as br
        before = Image.new("RGB", (192, 192), "white")
        plan = br.Plan(before, line_art())
        plan.fill()
        tip = plan.tip(sum(plan.stage["outline"]) / 2)
        self.assertIsNotNone(tip)
        x, y, r = tip
        self.assertGreater(r, 2.0)   # 画面で見える大きさ
        self.assertLess(r, 20.0)

    def test_big_faces_are_painted_before_lines_and_details(self):
        """大きい面から先に、細部は後。面は塊ごとに 1 本の筆で往復して塗る（前は全部の塊が同時に真ん中から広がった）"""
        from atelier.paint import brush_reveal as br
        before = Image.new("RGB", (192, 192), "white")
        after = line_art().convert("RGB")
        d = ImageDraw.Draw(after)
        d.rectangle((40, 40, 80, 80), fill=(220, 60, 60))
        d.rectangle((110, 110, 150, 150), fill=(60, 120, 220))
        plan = br.Plan(before, after)
        # 人の描き方の順: 形（長い線）→ 大きな面。面は 1 つずつ塗る
        self.assertLessEqual(plan.stage["outline"][1], plan.stage["fill"][0] + 1e-6)
        fills = [s_ for s_ in plan.strokes if s_[2] == "fill"]
        area = 41 * 41
        # 1 つの面は何本かの筆で塗る。1 つ目の面を塗り終えた時刻（面の半分を超えた最初の筆の終わり）には、
        # 2 つ目の面はまだ出ていない
        for _a0, t, _k in fills:
            a = np.asarray(plan.frame(t).convert("RGB"), np.int16)
            red = (np.abs(a - (220, 60, 60)).max(axis=2) < 30).sum()
            blue = (np.abs(a - (60, 120, 220)).max(axis=2) < 30).sum()
            if max(red, blue) > 0.5 * area:
                break
        # 線と接する縁の数画素は線と一緒に出るので、もう一方の面は面積の 1 割未満であること
        self.assertTrue(min(red, blue) < 0.1 * area, (red, blue))
        self.assertGreater(max(red, blue), 0.5 * area)

    def test_specks_are_not_traced_as_lines(self):
        """小さな点々は線としてなぞらない。筆で 1 点ずつ描くと、筆と関係ない所に
        点々が出現して見える。点は線の段から外し、塗りの段で一緒に出す"""
        from atelier.paint import brush_reveal as br
        from scipy import ndimage
        im = Image.new("RGB", (192, 192), "white")
        d = ImageDraw.Draw(im)
        d.line((20, 96, 172, 96), fill="black", width=3)   # 本物の線
        for x, y in ((30, 30), (160, 40), (90, 160), (50, 170)):   # 離れた点々
            d.rectangle([x, y, x + 1, y + 1], fill="black")
        plan = br.Plan(Image.new("RGB", (192, 192), "white"), im)
        lab, n = ndimage.label(plan.line)
        sizes = ndimage.sum(np.ones_like(lab), lab, index=np.arange(1, n + 1)) if n else []
        self.assertTrue(all(s >= br.MIN_LINE_PX for s in sizes), sizes)
        for x, y in ((30, 30), (160, 40), (90, 160), (50, 170)):
            self.assertFalse(bool(plan.line[y, x]), f"点 ({x},{y}) が線として残っている")

    def test_brush_moves_to_the_nearest_line(self):
        """線の順は、前の線の終わりから一番近い線へ。画面の上から順に飛ぶと、
        筆が関係ない所へ跳んで、線があちこちに出現して見える"""
        from atelier.paint import brush_reveal as br
        im = Image.new("RGB", (192, 192), "white")
        d = ImageDraw.Draw(im)
        d.line((10, 10, 40, 10), fill="black", width=3)      # A: 左上（最初）
        d.line((10, 60, 60, 60), fill="black", width=3)      # B: A の近く（下）
        d.line((165, 50, 185, 50), fill="black", width=3)    # C: B より上だが、ずっと右（遠い）
        plan = br.Plan(Image.new("RGB", (192, 192), "white"), im)

        def first_tip(x0, y0, x1, y1):
            ts = [t for t, x, y in plan.tips if x0 <= x <= x1 and y0 <= y <= y1]
            return min(ts) if ts else None
        tb = first_tip(5, 55, 65, 65)
        tc = first_tip(160, 45, 190, 55)
        self.assertIsNotNone(tb)
        self.assertIsNotNone(tc)
        self.assertLess(tb, tc, "近い線（B）より先に遠い線（C）を描いている")



    def test_branches_are_drawn_one_at_a_time(self):
        """枝分かれした線は、枝ごとに順に描く。距離の順だと、種から同じ距離の枝が
        同時に伸びて、複数本を同時に描くことになる（ペンではありえない）"""
        from atelier.paint import brush_reveal as br
        im = Image.new("RGB", (192, 192), "white")
        d = ImageDraw.Draw(im)
        d.line((96, 30, 96, 90), fill="black", width=3)    # 縦
        d.line((66, 60, 126, 60), fill="black", width=3)   # 横（真ん中で交わる）
        plan = br.Plan(Image.new("RGB", (192, 192), "white"), im)
        ends = [plan.t[90, 96], plan.t[60, 66], plan.t[60, 126]]   # 3 つの腕の先
        l0, l1 = plan.stage["outline"]
        self.assertGreater(max(ends) - min(ends), (l1 - l0) * 0.25,
                           f"腕の先がほぼ同時に描かれている: {ends}")


class MidDrawBrushTest(unittest.TestCase):
    def test_mid_preview_moves_the_brush(self):
        """Pro モードの拡散の途中の絵は、なぞって見せない（Pro の工程は道具で 1 本ずつ描く。atelier/app/window/pro_tool_draw.py）。
        Plus モード（生成した絵をなぞる描き方）の途中の絵は、今までどおり筆の再生で見せる。
        どちらでもない回の途中の絵は、筆を通さず、キャンバスにも出さない（仕上がった絵を 1 回で置く）"""
        from tempfile import TemporaryDirectory

        from atelier.app.settings import PLUS, PRECISE
        from tests.test_uifix import app, spin
        from tests.test_works import window
        with TemporaryDirectory() as d:
            w = window(d)
            w.thread = object()   # 描いている最中にする（無ければ途中の絵は捨てられる）
            try:
                w.show_preview(line_art())
                player = getattr(w, "_phase_player", None)
                self.assertFalse(player is not None and player.active(), "Pro モードの回ではない途中の絵を筆で見せている")
                self.assertFalse(hasattr(w.canvas, "overlay"), "Pro モードの回ではない途中の絵を重ね絵で出している")
                # Pro モードで描いている最中にする（描く仕事が裏で動いていて、描き手が工程に分けて描いている）
                w.job = w._worker = object()
                w.job_kind = "draw"
                w.studio.last_phase_keep = Path(d) / "phases"
                w.settings.set("draw_way", PRECISE)
                frames = len(w.recorder.frames)
                mid = line_art()
                ImageDraw.Draw(mid).rectangle((2, 2, 8, 8), fill="black")   # 前の途中の絵と違う絵（同じ絵は記録に重ねない）
                w.show_preview(mid)
                player = getattr(w, "_phase_player", None)
                self.assertFalse(player is not None and player.active(), "Pro の途中の絵をなぞって見せた")
                queue = getattr(w, "_pro_tool_queue", None)
                self.assertFalse(queue is not None and queue.active(), "途中の絵を道具の手本にした（手本は工程の絵だけ）")
                self.assertFalse(hasattr(w.canvas, "overlay"))
                # 道具で描く Pro のタイムラプスには、道具で描いたキャンバスだけを残す。模型の途中の絵は描いた物ではない（#439）
                self.assertEqual(len(w.recorder.frames), frames)
                # Plus モードの回の途中の絵は筆の再生で見せる。移りは手数のままで縮めない（上限で筆を速めない）
                w.settings.set("draw_way", PLUS)
                w.show_preview(line_art())
                player = getattr(w, "_phase_player", None)
                self.assertIsNotNone(player)
                self.assertTrue(player.active())
                import time
                for _ in range(100):
                    app().processEvents()
                    if player.plan is not None:
                        break
                    time.sleep(0.02)
                self.assertIsNotNone(player.plan)
                self.assertAlmostEqual(player.seconds, player.plan.seconds)
            finally:
                w.settings.set("draw_way", PRECISE)
                pl = getattr(w, "_phase_player", None)
                if pl is not None:
                    pl.finish()
                w.hide()
                w.deleteLater()
                spin()

if __name__ == "__main__":
    unittest.main()

class FinishStageTest(unittest.TestCase):
    """仕上げの段は、残った細かい差を全体に薄く混ぜて出さない。混ぜると、筆と
    関係ない所に線でも何でもない物が薄く出現する（利用者の指摘）。出ている所から
    近い順に描き、仕上げの間も筆先は消さない"""

    def _plan(self):
        from atelier.paint import brush_reveal as br
        before = Image.new("RGB", (200, 200), "white")
        after = before.copy()
        d = ImageDraw.Draw(after)
        d.line((20, 20, 20, 180), fill="black", width=5)     # 先の段で描かれる線
        after.putpixel((190, 100), (225, 225, 225))          # 縮めた絵では拾えない細かい差（仕上げ行き）
        plan = br.Plan(before, after, work_side=100)
        plan.fill()
        return br, plan

    def test_finish_is_not_a_global_crossfade(self):
        br, plan = self._plan()
        mid = plan.frame(0.92)
        # 仕上げの途中では、その画素はまだ出ていない。混ぜて出すと 240 のような中間の色になる
        self.assertEqual(mid.getpixel((190, 100)), (255, 255, 255))
        self.assertEqual(plan.frame(1.0).getpixel((190, 100)), (225, 225, 225))

    def test_tip_stays_during_finish(self):
        br, plan = self._plan()
        self.assertIsNotNone(plan.tip(0.95))


class ErasedLineStageTest(unittest.TestCase):
    """消えた線は、仕上げの段でじわっと薄れる（フェードアウト）のではなく、線の段で
    筆（消しゴム）が通った所から順に消える（利用者の指摘: まだ消すのがフェードアウトしてる）"""

    def _plan(self):
        from atelier.paint import brush_reveal as br
        before = Image.new("RGB", (200, 200), "white")
        d = ImageDraw.Draw(before)
        d.rectangle((80, 80, 120, 120), fill="black")     # 消える塊
        after = Image.new("RGB", (200, 200), "white")     # 消えたあと（真っ白）
        plan = br.Plan(before, after, work_side=100)
        plan.fill()
        return br, plan

    def test_erasure_happens_in_line_stage_not_finish(self):
        import numpy as np
        br, plan = self._plan()
        e0, e1 = plan.stage["erase"]
        a = np.asarray(plan.frame(e1).convert("L"))[80:121, 80:121]
        self.assertGreater((a == 255).mean(), 0.9)
        # 消す途中では、通った所から順に消えかけている（一斉に薄れるのではない）
        tm = (e0 + e1) / 2
        mid = np.asarray(plan.frame(tm).convert("L"))[80:121, 80:121]
        self.assertTrue((mid == 255).any() and (mid == 0).any())
        self.assertIsNotNone(plan.tip(tm))   # 消している間も消しゴムがある
        self.assertEqual(plan.tip_kind(tm), "erase")


class TipScrollTest(unittest.TestCase):
    def test_zoomed_scroll_leaves_no_old_tip_on_screen(self):
        """拡大して描く様子を見ながら絵を動かしても（スクロール）、前のコマの筆先の丸が画面に残らない。
        筆先の丸は拡大しても画面の大きさのまま（ItemIgnoresTransformations）で、前の所を Qt が覚えた画面の座標で描き直すと、
        スクロールで画面の画素がずれたコマで前の丸が残った（B-371 の測りで Plus の塗り・細部・影に 1 コマずつ）。
        筆先を動かした・隠したコマと同じコマで絵を動かす順も見る。画面の写し（実際に画面に出ている画素）と描き直した画面を比べる"""
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QColor, QGuiApplication, QPainter
        from PySide6.QtWidgets import QApplication
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.paint.brush_reveal import Player
        from tests.test_detail_inset import make_canvas
        c = make_canvas(600, 600)
        c.backdrop = None
        q = QPainter(c.layers[c.current].image)
        q.fillRect(0, 0, 600, 600, QColor(80, 90, 200))   # 塗りの上（筆先の丸が目立つ色）
        q.end()
        c.items[c.current].update()
        p = Player(c)

        def stale():
            for _ in range(4):
                QApplication.processEvents()
            vp = c.viewport()
            o = vp.mapTo(c, QPoint(0, 0))
            store = QGuiApplication.primaryScreen().grabWindow(c.winId()).toImage().copy(o.x(), o.y(), vp.width(), vp.height())
            a = np.asarray(qimage_to_pil(store).convert("RGB"), np.int16)
            b = np.asarray(qimage_to_pil(vp.grab().toImage()).convert("RGB"), np.int16)
            return int((np.abs(a - b).max(axis=2) > 24).sum())

        x, y = 300.0, 300.0
        c.centerOn(x, y)
        p._tip((x, y, 6.0))
        worst = stale()
        c.set_zoom(3.0)   # 描いている途中に拡大する
        c.centerOn(x, y)
        bar = c.verticalScrollBar()
        for i in range(12):
            if i % 3 == 2:
                p._tip(None)   # 筆が紙から離れて丸を隠したコマ
            else:
                x, y = x + 3.0, y + 2.0
                p._tip((x, y, 6.0))
            bar.setValue(bar.value() + 9)   # 同じコマで利用者が絵を少し動かす
            worst = max(worst, stale())
        self.assertEqual(worst, 0, f"スクロールのあとに前のコマの筆先の丸が画面に残った（最大 {worst} 画素）")
