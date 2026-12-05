"""Pro モードの描く様子を、アプリの道具が描いているかで測る試験（N1〜N10）。

確かめたいのは「道具が描いている」こと。前の作りは、出来上がった絵を筆の形の窓からのぞかせていたので、
なぞると絵が現れ、線の周りの色も出て、筆を上げると残りがまとめて入れ替わった。ここでは本物の Canvas を画面無しで動かし、
コマごとに見える絵・道具の先の位置・道具の経路（brush.stamp）が置いた所を取り、次を数える。
- N1 道具の先の外で変わった画素（紙に付いた先がそのコマで通った道の、穂先の丸の外）。0 であること
- N2 道具の色でない向きに変わった画素（前の色からそのストロークの 1 色へ寄っていない。消しゴムは下の見え方へ）。0 であること
- N3 道具が紙に付いていないコマで変わった画素（描き終わりのあとも含む）と、重ね絵を出した回数。0 であること
- N4 1 コマで進んだストロークの数の最大。1 であること
- N5 1 本のストロークが置いた色の数（白い紙の上で変わった画素の、紙からの色の向き）。1 であること
- N6 描いているコマのうち、窓の写しに道具の先が写っている割合と、画面での大きさ
- N7 描いている間の先の速さの最大（mm/秒）とコマの間の飛び
- N8 描いたレイヤーが手本にどこまで近いか（回ごと）。回を重ねると近づき、進みが止まったら終わること
- N9 道具の経路（brush.stamp がレイヤーか線用の下書きに置いた四角）の外で変わった画素。0 であること
- N10 手本から操作を作る秒、1 コマの秒、操作の数
measure と Driver は、前の作り（窓でのぞかせる brush_reveal.Player）を同じ物差しで測る台本からも使う。
"""
import os
import sys
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

DT = 0.016
CHANGE = 2          # これより小さい差は変わっていないとみる
TIP_PAD = 1.5       # 穂先の丸に足す余白（点の縁のなめらかさと、画素の中の位置の端数）
FIT_TOL = 8         # N2: 前の色から道具の色への線からの外れの許し


# ---- 作り物の手本 ----
def sample_line_next_to_red(w=240, h=240):
    """黒い線のすぐ隣に赤い面がある絵（窓の作りでは、線をなぞると赤も出た）"""
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.rectangle((120, 30, 200, 210), fill=(210, 40, 40))
    d.line((112, 20, 112, 220), fill=(15, 15, 15), width=4)
    return im


def sample_three_colors(w=240, h=240):
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.rectangle((15, 15, 110, 120), fill=(220, 60, 50))
    d.ellipse((120, 20, 225, 125), fill=(60, 120, 220))
    d.rectangle((30, 140, 210, 225), fill=(240, 200, 80))
    return im


def sample_five_lines(w=240, h=240):
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    for i in range(5):
        d.line((20, 40 + i * 9, 220, 60 + i * 9), fill=(20, 20, 20), width=2)
    return im


def sample_with_extra_line(w=240, h=240):
    """手本（線 2 本）と、描いたレイヤーに先に入っている要らない線（消しゴムで消す線）"""
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.line((30, 60, 210, 60), fill=(20, 20, 20), width=3)
    d.line((30, 160, 210, 180), fill=(20, 20, 20), width=3)
    return im


# ---- 本物の Canvas を測る ----
def make_canvas(w, h):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from atelier.paint.canvas import Canvas
    c = Canvas()
    c.resize(640, 640)
    c.new_canvas(w, h)
    c.add_layer()
    c.show()
    c.fit()
    return c


def visible(canvas, hide=()):
    """場面（レイヤーと重ね絵）を絵の大きさで写した RGB。道具の先は写さない"""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    w, h = canvas.size_px()
    was = [(it, it.isVisible()) for it in hide]
    for it, _ in was:
        it.setVisible(False)
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(0xFFFFFFFF)
    p = QPainter(img)
    canvas.scene().render(p, QRectF(0, 0, w, h), QRectF(0, 0, w, h))
    p.end()
    for it, v in was:
        it.setVisible(v)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(h, img.bytesPerLine() // 4, 4)[:, :w]
    return a[..., [2, 1, 0]].astype(np.int16).copy()


def capsule_mask(shape, pts, radii):
    """点の列（折れ線）と点ごとの半径で、通った道の丸の和（bool）"""
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w]
    m = np.zeros(shape, bool)
    if not pts:
        return m
    pts = np.asarray(pts, np.float64)
    radii = np.asarray(radii, np.float64)
    if len(pts) == 1:
        return np.hypot(xx - pts[0, 0], yy - pts[0, 1]) <= radii[0]
    for (x0, y0), (x1, y1), r0, r1 in zip(pts[:-1], pts[1:], radii[:-1], radii[1:]):
        r = max(r0, r1)
        x_lo, x_hi = int(max(0, min(x0, x1) - r - 1)), int(min(w, max(x0, x1) + r + 2))
        y_lo, y_hi = int(max(0, min(y0, y1) - r - 1)), int(min(h, max(y0, y1) + r + 2))
        if x_lo >= x_hi or y_lo >= y_hi:
            continue
        X, Y = xx[y_lo:y_hi, x_lo:x_hi], yy[y_lo:y_hi, x_lo:x_hi]
        dx, dy = x1 - x0, y1 - y0
        L2 = max(dx * dx + dy * dy, 1e-12)
        f = np.clip(((X - x0) * dx + (Y - y0) * dy) / L2, 0, 1)
        d = np.hypot(X - (x0 + f * dx), Y - (y0 + f * dy))
        m[y_lo:y_hi, x_lo:x_hi] |= d <= (r0 + (r1 - r0) * f)
    return m


def off_color(old, new, color):
    """前の色 old から new への変化が、道具の 1 色 color への寄りでない画素（bool）。color は (N,3) か (3,)"""
    old = old.astype(np.float64)
    new = new.astype(np.float64)
    c = np.broadcast_to(np.asarray(color, np.float64), old.shape)
    v = c - old
    L2 = (v * v).sum(axis=1)
    a = np.where(L2 > 1, ((new - old) * v).sum(axis=1) / np.maximum(L2, 1), 0.0)
    a = np.clip(a, 0.0, 1.0)
    fit = old + a[:, None] * v
    return np.abs(new - fit).max(axis=1) > FIT_TOL


def color_count(before, after, min_share=0.03):
    """白い紙の上で変わった画素の、紙から見た色の向きの数（1 色の道具なら濃さが違っても向きは 1 つ）"""
    sel = (before.min(axis=1) >= 235) & (np.abs(after - before).max(axis=1) >= 40)
    if sel.sum() < 4:
        return 0
    d = (after[sel] - 255.0)
    d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-6)
    left = np.ones(len(d), bool)
    n = 0
    need = max(4, int(min_share * len(d)))
    while left.any():
        i = int(np.argmax(left))
        near = left & ((d @ d[i]) >= np.cos(np.radians(12)))
        if near.sum() >= need:
            n += 1
        left &= ~near
    return n


class Frame:
    """1 コマで道具がしたこと。path は紙に付いた先の道 [(x, y)]、radii は点ごとの半径、strokes は進んだストロークの番号、
    colors はストロークごとの 1 色（消しゴムは None）、tip は (x, y) か None、drawing は紙に付いていたか"""

    def __init__(self):
        self.path, self.radii, self.strokes, self.colors = [], [], set(), {}
        self.erase_ids = set()
        self.tip = None
        self.drawing = False
        self.stamped = None


class ToolDriver:
    """新しい作り（atelier/paint/tool_player.py の ToolPlayer）を 1 コマずつ進め、道具の経路が受けた点を取る"""

    def __init__(self, canvas, job):
        from atelier.paint.tool_player import ToolPlayer
        self.canvas = canvas
        self.player = ToolPlayer(canvas, threaded=False)
        self.frame = None
        self.stroke_id = -1
        self.cur = None
        self.overlays = 0
        orig_begin, orig_to = canvas.tool_stroke_begin, canvas.tool_stroke_to
        orig_overlay = canvas.show_overlay

        def begin(x, y, brush, color, size, pressure=1.0):
            orig_begin(x, y, brush, color, size, pressure)
            self.stroke_id += 1
            b = canvas.brushes[brush]
            self.cur = (b, float(size), None if brush == "消しゴム" else tuple(color))
            self._add(x, y, pressure)

        def to(x, y, pressure=1.0):
            orig_to(x, y, pressure)
            self._add(x, y, pressure)

        def overlay(img):
            if img is not None:
                self.overlays += 1
            orig_overlay(img)
        canvas.tool_stroke_begin, canvas.tool_stroke_to, canvas.show_overlay = begin, to, overlay
        self.player.start(job)

    def _add(self, x, y, pressure):
        b, size, color = self.cur
        k = max(b.min_size, pressure) if b.size_pressure else 1.0
        f = self.frame
        self.last = (x, y, size * k / 2 + TIP_PAD, self.stroke_id)
        f.path.append((x, y))
        f.radii.append(size * k / 2 + TIP_PAD)
        f.strokes.add(self.stroke_id)
        f.colors[self.stroke_id] = color
        if color is None:
            f.erase_ids.add(self.stroke_id)

    def active(self):
        return self.player.active()

    def step(self):
        self.frame = Frame()
        before_strokes = self.player.strokes_done
        if self.player.phase == "draw" and getattr(self, "last", None) is not None:
            # 続きのストロークは、前のコマの最後に紙に付いていた所から、このコマの最初の点までも引く
            x, y, r, i = self.last
            self.frame.path.append((x, y))
            self.frame.radii.append(r)
        self.player.step(DT)
        st = self.player.tip_state()
        f = self.frame
        if st is not None:
            f.tip = (st[0], st[1])
            f.drawing = st[5]
            f.tool = st[4]
        f.drawing = f.drawing or bool(f.path) or self.player.strokes_done != before_strokes
        return f

    def tip_items(self):
        t = getattr(self.canvas, "_tool_tip", None)
        return [] if t is None else [t.paper]


def measure(canvas, driver, max_frames=400000, grab_every=0, px_mm=None):
    """driver を最後まで進めて N1〜N7・N9・N10 を数える。driver.step() は Frame を返す。
    stamp の置いた四角は atelier.paint.canvas の stamp を包んで取る（レイヤーか線用の下書きに置いた物だけ）"""
    import atelier.paint.canvas as cmod
    from atelier.paint import tool_motion
    real = cmod.stamp
    rects = []

    def spy(target, *a, **k):
        r = real(target, *a, **k)
        if target is canvas.buffer or any(target is L.image for L in canvas.layers):
            rects.append(r[0].toAlignedRect())
        return r
    cmod.stamp = spy
    w, h = canvas.size_px()
    px_mm = px_mm or tool_motion.px_per_mm((w, h))
    n = {"N1": 0, "N2": 0, "N3": 0, "N4": 0, "N9": 0, "frames": 0, "drawing_frames": 0,
         "N6_seen": 0, "N6_checked": 0, "N6_screen_px": [], "N7_mm_s": {}, "N7_jump_px": 0.0, "frame_ms": []}
    stroke_colors: dict = {}
    stroke_before: dict = {}
    try:
        hide = driver.tip_items()
        prev = visible(canvas, hide)
        last_tip = None
        while driver.active() and n["frames"] < max_frames:
            rects.clear()
            t0 = time.perf_counter()
            f = driver.step()
            n["frame_ms"].append((time.perf_counter() - t0) * 1000)
            n["frames"] += 1
            hide = driver.tip_items()
            cur = visible(canvas, hide)
            ch = np.abs(cur - prev).max(axis=2) > CHANGE
            if f.drawing:
                n["drawing_frames"] += 1
            n["N4"] = max(n["N4"], len(f.strokes))
            if ch.any():
                if not f.drawing:
                    n["N3"] += int(ch.sum())
                inside = capsule_mask(ch.shape, f.path, f.radii) if f.path else np.zeros_like(ch)
                n["N1"] += int((ch & ~inside).sum())
                stamped = np.zeros_like(ch)
                for r in rects:
                    stamped[max(0, r.top()):r.bottom() + 1, max(0, r.left()):r.right() + 1] = True
                n["N9"] += int((ch & ~stamped).sum())
                ys, xs = np.nonzero(ch)
                ids = sorted(f.strokes)
                if len(ids) == 1 and f.colors.get(ids[0]) is not None:
                    n["N2"] += int(off_color(prev[ys, xs], cur[ys, xs], f.colors[ids[0]]).sum())
                elif len(ids) == 1:
                    under = getattr(driver, "under", None)
                    if under is not None:
                        n["N2"] += int(off_color(prev[ys, xs], cur[ys, xs], under()[ys, xs]).sum())
                elif hasattr(f, "tip_color") and f.tip_color is not None:
                    n["N2"] += int(off_color(prev[ys, xs], cur[ys, xs], f.tip_color).sum())
                else:
                    n["N2"] += int(ch.sum())
                for i in ids:
                    stroke_before.setdefault(i, prev.copy())
                    stroke_colors[i] = cur
            if f.drawing and f.tip is not None:
                if last_tip is not None:
                    jump = float(np.hypot(f.tip[0] - last_tip[0], f.tip[1] - last_tip[1]))
                    n["N7_jump_px"] = max(n["N7_jump_px"], jump)
                    tool = getattr(f, "tool", "?")
                    n["N7_mm_s"][tool] = round(max(n["N7_mm_s"].get(tool, 0.0), jump / DT / px_mm), 1)
                if grab_every and n["drawing_frames"] % grab_every == 1:
                    seen, size = tip_on_screen(canvas, f.tip, hide)
                    n["N6_checked"] += 1
                    n["N6_seen"] += int(seen)
                    n["N6_screen_px"].append(size)
            last_tip = f.tip if f.drawing else None
            prev = cur
    finally:
        cmod.stamp = real
    n["N5"] = max([color_count(stroke_before[i].reshape(-1, 3).astype(np.float64), stroke_colors[i].reshape(-1, 3).astype(np.float64))
                   for i in stroke_colors] or [0])
    n["N6_share"] = (n["N6_seen"] / n["N6_checked"]) if n["N6_checked"] else None
    n["N6_screen_px"] = round(float(np.median(n["N6_screen_px"])), 1) if n["N6_screen_px"] else None
    ms = n.pop("frame_ms")
    n["frame_ms_median"] = round(float(np.median(ms)), 2) if ms else None
    n["frame_ms_max"] = round(float(np.max(ms)), 2) if ms else None
    n["N7_jump_px"] = round(n["N7_jump_px"], 2)
    return n


def tip_on_screen(canvas, tip, hide):
    """窓の写し（viewport の grab）で、道具の先の近くに、道具の部品で変わった画素があるか。と、変わった所の大きさ（画面の画素）"""
    from PySide6.QtCore import QPointF
    vp = canvas.viewport()
    a = vp.grab().toImage()
    for it in hide:
        it.setVisible(False)
    b = vp.grab().toImage()
    for it in hide:
        it.setVisible(True)

    def arr(img):
        img = img.convertToFormat(img.Format.Format_RGB32)
        return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4)[:, :img.width(), :3].astype(np.int16)
    A, B = arr(a), arr(b)
    d = np.abs(A - B).max(axis=2) > 30
    pt = canvas.mapFromScene(QPointF(*tip))
    dpr = A.shape[1] / max(1, vp.width())
    x, y = int(pt.x() * dpr), int(pt.y() * dpr)
    r = 40
    win = d[max(0, y - r):y + r, max(0, x - r):x + r]
    if not win.any():
        return False, 0.0
    ys, xs = np.nonzero(d)
    near = np.hypot(xs - x, ys - y) < 2.5 * r
    span = max(np.ptp(xs[near]), np.ptp(ys[near])) / dpr if near.any() else 0.0
    return True, float(span)


def run_tools(sample, kind, tool, below=None, color=None, prefill=None, grab_every=0):
    from atelier.paint.tool_player import ToolJob
    from PySide6.QtGui import QColor
    w, h = sample.size
    c = make_canvas(w, h)
    if prefill is not None:
        from atelier.app.window.image_convert import qimage_from_pil
        c.layers[c.current].image = qimage_from_pil(prefill).convertToFormat(c.layers[c.current].image.format())
        c.items[c.current].sync()
    job = ToolJob(sample, kind, tool, below=below, color=color)
    drv = ToolDriver(c, job)
    under_img = None

    def under():
        nonlocal under_img
        if under_img is None:   # 消しゴムで消すと見える、このレイヤーの下の見え方
            keep = c.layers[c.current].visible
            c.layers[c.current].visible = False
            for it in c.items:
                it.update()
            under_img = visible(c, drv.tip_items()).reshape(-1, 3)
            c.layers[c.current].visible = keep
            for it in c.items:
                it.update()
        return under_img.reshape(h, w, 3)
    drv.under = under
    _ = QColor
    t0 = time.perf_counter()
    n = measure(c, drv, grab_every=grab_every)
    n["seconds_wall"] = round(time.perf_counter() - t0, 2)
    n["plan_seconds"] = drv.player.plan_seconds
    n["strokes"] = drv.player.strokes_done
    n["N8"] = drv.player.scores
    n["undo_steps_added"] = None
    return n, c, drv.player


class ToolOpsTest(unittest.TestCase):
    """配列だけの試験: 手本から作る操作の形"""

    def test_each_line_is_one_stroke_and_one_color(self):
        from atelier.paint.line_ops import line_ops
        ops = line_ops(sample_five_lines(), "pen")
        self.assertEqual(5, len(ops))                       # 近い線 5 本は 5 本のストローク
        for op in ops:
            self.assertEqual(1, len({op.color}))
            self.assertGreater(op.length, 150)              # 1 本を始めから終わりまで続けて引く（切れ切れにしない）

    def test_fill_is_one_color_at_a_time(self):
        from atelier.paint.fill_ops import fill_ops
        ops = fill_ops(sample_three_colors(), Image.new("RGB", (240, 240), "white"), "brush")
        colors = [op.color for op in ops]
        switches = sum(1 for a, b in zip(colors, colors[1:]) if a != b)
        self.assertEqual(3, len(set(colors)))
        self.assertEqual(2, switches)                       # 3 色なら持ち替えは 2 回（1 色を塗り終えてから次へ）

    def test_color_given_wins(self):
        from atelier.paint.line_ops import line_ops
        from atelier.paint.tool_ops import ATARI_COLOR
        im = sample_five_lines()
        ImageDraw.Draw(im).line((20, 200, 220, 210), fill=(200, 30, 30), width=2)
        ops = line_ops(im, "color_pencil", color=ATARI_COLOR)
        self.assertEqual({ATARI_COLOR}, {op.color for op in ops})

    def test_refine_stops_when_progress_stops(self):
        from atelier.paint.refine_ops import progressed
        self.assertTrue(progressed([0.5, 0.3]))
        self.assertTrue(progressed([0.5, 0.3, 0.2]))
        self.assertFalse(progressed([0.2, 0.2, 0.2]))
        self.assertFalse(progressed([0.3, 0.0]))


class ToolsOnCanvasTest(unittest.TestCase):
    """本物の Canvas で、道具が描いているかを数える"""

    def check(self, n):
        self.assertEqual(0, n["N1"], n)
        self.assertEqual(0, n["N2"], n)
        self.assertEqual(0, n["N3"], n)
        self.assertEqual(1, n["N4"], n)
        self.assertEqual(1, n["N5"], n)
        self.assertEqual(0, n["N9"], n)

    def test_line_next_to_red_draws_only_the_line(self):
        sample = sample_line_next_to_red()
        line = Image.new("RGB", sample.size, "white")
        ImageDraw.Draw(line).line((112, 20, 112, 220), fill=(15, 15, 15), width=4)
        n, c, pl = run_tools(line, "line", "gpen", grab_every=7)
        self.check(n)
        self.assertEqual(1.0, n["N6_share"], n)
        self.assertGreaterEqual(n["N6_screen_px"], 12, n)
        from atelier.paint import tool_motion
        for tool, v in n["N7_mm_s"].items():                  # 道具ごとの速さの上限（G ペン 60 mm/秒、消しゴム 120 mm/秒）
            self.assertLessEqual(v, tool_motion.TOOLS[tool].speed_mm_s + 0.5, n)
        self.assertGreaterEqual(n["N8"][-1]["cover"], 0.95, n)
        # 赤い面には何も置かない（手本の線だけを描く）
        lay = np.asarray(__import__("atelier.app.window.image_convert", fromlist=["x"]).qimage_to_pil_rgba(c.layers[c.current].image))
        self.assertEqual(0, int((lay[40:200, 130:195, 3] > 0).sum()))

    def test_five_close_lines(self):
        n, _c, pl = run_tools(sample_five_lines(), "line", "pen")
        self.check(n)
        errs = [s["error"] for s in n["N8"]]
        self.assertLessEqual(errs[-1], errs[0])

    def test_three_color_fill(self):
        n, _c, pl = run_tools(sample_three_colors().resize((150, 150), Image.NEAREST), "fill", "brush")
        self.check(n)
        closes = [s["close"] for s in n["N8"]]
        self.assertGreater(closes[-1], closes[0])
        self.assertGreaterEqual(closes[-1], 0.95, n)

    def test_extra_line_is_erased_with_strokes(self):
        prefill = Image.new("RGBA", (240, 240), (0, 0, 0, 0))
        ImageDraw.Draw(prefill).line((30, 110, 210, 110), fill=(20, 20, 20, 255), width=3)
        n, c, pl = run_tools(sample_with_extra_line(), "line", "pen", prefill=prefill)
        self.check(n)
        lay = np.asarray(__import__("atelier.app.window.image_convert", fromlist=["x"]).qimage_to_pil_rgba(c.layers[c.current].image))
        self.assertLess(int((lay[105:116, 40:200, 3] > 48).sum()), 20)   # 要らない線は消しゴムのストロークで消えた


class ToolUndoAndPauseTest(unittest.TestCase):
    def test_one_phase_is_one_undo_and_pause_resume(self):
        from atelier.paint.tool_player import ToolJob, ToolPlayer
        c = make_canvas(160, 160)
        steps = len(c.undo_stack)
        pl = ToolPlayer(c, threaded=False)
        im = Image.new("RGB", (160, 160), "white")
        ImageDraw.Draw(im).line((20, 80, 140, 80), fill=(0, 0, 0), width=3)
        pl.start(ToolJob(im, "line", "pen"))
        for _ in range(30):
            pl.step(DT)
        pl.pause()
        before = c.layers[c.current].image.copy()
        for _ in range(30):
            pl.step(DT)
        self.assertEqual(before, c.layers[c.current].image)   # 止めている間は描かない
        pl.resume()
        while pl.active():
            pl.step(DT)
        self.assertEqual(steps + 1, len(c.undo_stack))
        c.undo()
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        self.assertEqual(0, int((np.asarray(qimage_to_pil_rgba(c.layers[c.current].image))[..., 3] > 0).sum()))


class ToolStrokeEdgeTest(unittest.TestCase):
    def test_stroke_past_the_paper_edge_is_not_pulled_to_the_edge(self):
        """紙の外から入る運びは、紙の外の点のまま描く（端に寄せると、運びと違う紙の縁を塗った。N1 が 29 → 0）"""
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        c = make_canvas(80, 80)
        c.tool_work_begin()
        c.tool_stroke_begin(-30, 10, "細いペン", (0, 0, 0), 3)
        c.tool_stroke_to(30, 70)
        c.tool_stroke_end()
        c.tool_work_end()
        a = np.asarray(qimage_to_pil_rgba(c.layers[c.current].image))[..., 3]
        self.assertEqual(0, int(a[8:20, 0:5].sum()))    # 端に寄せた始まり (0, 10) のそばは塗らない
        self.assertGreater(int(a[38:44, 0:4].sum()), 0)  # 本当の線は x=0 で y=40 を通る


class NewBrushesTest(unittest.TestCase):
    def test_new_tools_are_in_the_brush_list_and_draw(self):
        from atelier.paint.brush import PRESETS
        names = [b.name for b in PRESETS]
        for nm in ("色鉛筆", "細いペン", "G ペン", "鉛筆", "筆", "消しゴム", "ペン"):
            self.assertIn(nm, names)
        c = make_canvas(120, 120)
        for nm in ("色鉛筆", "細いペン", "G ペン"):
            c.draw_stroke([(10, 20), (110, 20 + 20 * names.index(nm) % 80)], color="#3366cc", size=6, brush=nm)
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        self.assertGreater(int((np.asarray(qimage_to_pil_rgba(c.layers[c.current].image))[..., 3] > 0).sum()), 200)


if __name__ == "__main__":
    unittest.main()
