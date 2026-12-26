"""Pro モードの描く様子を、アプリの道具が描いているかで測る試験（N1〜N10）。

確かめたいのは「道具が描いている」こと。前の作りは、出来上がった絵を筆の形の窓からのぞかせていたので、
なぞると絵が現れ、線の周りの色も出て、筆を上げると残りがまとめて入れ替わった。ここでは本物の Canvas を画面無しで動かし、
コマごとに見える絵・道具の先の位置・道具の経路（brush.stamp）が置いた所を取り、次を数える。
- N1 道具の先の外で変わった画素（紙に付いた先がそのコマで通った道の、穂先の丸の外）。0 であること
- N2 道具の色でない向きに変わった画素（前の色からそのストロークの 1 色へ寄っていない。消しゴムは下の見え方へ）。0 であること
- N3 道具が紙に付いていないコマで変わった画素（描き終わりのあとも含む）と、重ね絵を出した回数。0 であること
- N4 1 コマで進んだストロークの数の最大。1 であること
- N5 1 本のストロークが置いた色の数（白い紙の上で変わった画素の、紙からの色の向き）。1 であること
- N6 描いているコマのうち、窓の写しに道具の先（筆の印）が写っている割合。Pro は筆の印を出さないので、どの工程も 0 であること（F103）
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


def _multiply_tool(tool) -> bool:
    """tool（tool_ops の道具の名前）のブラシが、透明な色の掛け算で重ねる画材か（色鉛筆・水彩・マーカー。brush.Brush.blend）"""
    from atelier.paint import brush, tool_ops
    name = tool_ops.BRUSH_OF.get(tool, tool)
    return any(b.name == name and b.blend == "multiply" for b in brush.PRESETS)


def stroke_off(old, new, color, tool):
    """1 本のストロークが変えた画素のうち、その道具の 1 色の置き方で説明できない画素（N2）。
    普通の画材は、前の色から道具の 1 色への線の上（off_color）。掛け算の画材（色鉛筆など。2026-12-13 の decisions.md
    「ブラシは実在の画材の重ね方で役目を分ける」）は、下の色と混ざって暗くなるので道具の色への線からは外れるが、
    掛け算は明るくしない。線から外れたうえに、どれかの色で FIT_TOL より明るくした画素だけを数える"""
    off = off_color(old, new, color)
    if _multiply_tool(tool):
        # 掛け算は、そのレイヤーの中で明るくしない。ただ、透明なレイヤーに置いた色は下の絵へ普通に重なるので、道具の色の方へ
        # 寄る分（道具の色が前の色より明るいチャンネル）は明るくなってよい。それより明るくした画素だけを数える
        o = old.astype(np.float64)
        toward = np.maximum(o, np.broadcast_to(np.asarray(color, np.float64), o.shape))
        off &= (new.astype(np.float64) > toward + FIT_TOL).any(axis=1)
    return off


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
        self.dabs = []   # 色の工程の Plus の筆（atelier/paint/replay_job.py）がこのコマで画素を置いた区切り (始め, 終わり, 半径)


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
        # 覗く窓（Canvas.show_overlay）は外した。前の作りを測るときだけ、重ね絵を出した回数を数える
        orig_overlay = getattr(canvas, "show_overlay", None)

        def begin(x, y, brush, color, size, pressure=1.0, **more):
            orig_begin(x, y, brush, color, size, pressure, **more)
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
        canvas.tool_stroke_begin, canvas.tool_stroke_to = begin, to
        if orig_overlay is not None:
            canvas.show_overlay = overlay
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
                    n["N2"] += int(stroke_off(prev[ys, xs], cur[ys, xs], f.colors[ids[0]], getattr(f, "tool", None)).sum())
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


def _path_pixels(path, w, h):
    """通り道が真ん中の近く（0.35 画素の内）を通る画素の番号（画素合わせの点が覆う画素）"""
    path = np.asarray(path, np.float64)
    if len(path) > 1:
        seg = np.diff(path, axis=0)
        n = np.maximum(1, np.ceil(np.hypot(seg[:, 0], seg[:, 1]) / 0.25)).astype(int)
        path = np.vstack([path[:1]] + [path[i] + seg[i] * (np.arange(1, n[i] + 1) / n[i])[:, None] for i in range(len(seg))])
    near = np.abs(path - np.rint(path)).max(axis=1) <= 0.35
    xy = np.rint(path[near]).astype(int)
    ok = (xy[:, 0] >= 0) & (xy[:, 0] < w) & (xy[:, 1] >= 0) & (xy[:, 1] < h)
    return np.unique(xy[ok, 1] * w + xy[ok, 0])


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

    def test_pixel_finish_reaches_every_pixel_off_the_sample(self):
        """仕上げの画素合わせは、手本と違う画素を全部、その工程の道具の通り道に入れ、その画素の手本の色で塗る。
        塗りの縁の 1 画素・紙のまま残った角・紙に付いた色を、1 つも拾い残さない。通り道は横か縦にだけ動き、点は画素の真ん中に置く
        （斜めに動くと点が画素の角に寄り、隣の画素に掛かった）"""
        from atelier.paint.refine_ops import FINISH_MARGIN, FINISH_SIZE, FINISH_TOL, composite, finish_pixels
        sample = np.asarray(sample_line_next_to_red())
        h, w = sample.shape[:2]
        below = np.full_like(sample, 255)
        layer = np.zeros((h, w, 4), np.uint8)
        paint = sample.min(axis=2) < 250
        layer[paint, :3] = sample[paint]
        layer[paint, 3] = 255
        layer[30:211, 200, 3] = 120        # 右の縁の 1 画素が薄い
        layer[210, 120:201, 3] = 0         # 下の縁の 1 画素が塗り残り
        layer[100:104, 116:118] = (210, 40, 40, 90)   # 線と面の間の紙に付いた色
        bad = np.abs(composite(below, layer).astype(int) - sample.astype(int)).max(axis=2) > FINISH_TOL - FINISH_MARGIN
        sc, ops = finish_pixels(layer, below, sample, "brush")
        self.assertEqual(int(bad.sum()), sc["pixels"])
        reach = set()
        for op in ops:
            self.assertEqual((FINISH_SIZE, "brush", "fill"), (op.size, op.tool, op.kind))
            d = np.abs(np.diff(op.points, axis=0))
            self.assertTrue(np.all((d[:, 0] < 0.1) | (d[:, 1] < 0.1)), "斜めに動いた")
            got = set(_path_pixels(op.points, w, h).tolist())
            reach |= got
            for i in got:
                y, x = divmod(i, w)
                self.assertTrue(bad[y, x], (y, x, "違っていない画素を塗った"))
                self.assertLessEqual(int(np.abs(np.asarray(op.color) - sample[y, x].astype(int)).max()), FINISH_TOL // 2 + 1)
        self.assertEqual(set(), set(np.flatnonzero(bad).tolist()) - reach, "拾い残した画素がある")
        _, none = finish_pixels(np.dstack([sample, np.full((h, w), 255, np.uint8)]), below, sample)
        self.assertEqual([], none)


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
        self.assertEqual(0.0, n["N6_share"], n)   # Pro の描く様子に筆の印を出さない（F103）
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
        # 1 色ごとの画素合わせで、初めの比べで既に 1.0 になることがある。そのときは 1.0 のまま終わる（下がらない）
        if closes[0] < 1.0:
            self.assertGreater(closes[-1], closes[0])
        else:
            self.assertEqual(1.0, closes[-1], closes)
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
        for nm in ("色鉛筆", "細いペン", "Gペン", "鉛筆", "筆", "消しゴム", "ペン"):
            self.assertIn(nm, names)
        c = make_canvas(120, 120)
        for nm in ("色鉛筆", "細いペン", "Gペン"):
            c.draw_stroke([(10, 20), (110, 20 + 20 * names.index(nm) % 80)], color="#3366cc", size=6, brush=nm)
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        self.assertGreater(int((np.asarray(qimage_to_pil_rgba(c.layers[c.current].image))[..., 3] > 0).sum()), 200)


# ---- 本物の窓で、Pro モードの 1 回を流して測る ----
WW, WH = 128, 192


def _figure(width, color, perspective=False):
    im = Image.new("RGB", (WW, WH), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([20, 15, 108, 100], outline=color, width=width)
    g.rectangle([35, 100, 93, 180], outline=color, width=width)
    if perspective:
        g.line([(0, WH - 1), (WW // 2, 40)], fill=(40, 90, 220), width=1)
        g.line([(WW // 2, 15), (WW // 2, 180)], fill=(220, 60, 60), width=1)
    return im


def _painted():
    im = Image.new("RGB", (WW, WH), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([20, 15, 108, 100], fill=(240, 200, 170), outline=(20, 20, 20), width=3)
    g.rectangle([35, 100, 93, 180], fill=(80, 90, 200), outline=(20, 20, 20), width=3)
    return im


# (工程, 手本, レイヤー, 道具)。描く側（atelier/ai/phases.py）が付ける印と同じ組
WINDOW_SEQ = [("構図ラフ", _figure(2, (150, 150, 150)), "構図ラフ", "pencil"),
              ("アタリ", _figure(2, (200, 60, 60), perspective=True), "アタリ", "color_pencil"),
              ("線画", _figure(1, (30, 30, 30)), "線画", "pen"),
              ("清書", _figure(3, (0, 0, 0)), "清書", "gpen"),
              ("下塗り", _painted(), "塗り", "brush")]


def drain(win, rate: float = 50.0, limit: int = 2_000_000) -> int:
    """窓の道具の順番待ち（ToolQueue）を、描き終えるまでコマを進める（試験は PRO_TOOL_THREADED を外して使う）。
    rate は全体の速さの倍率で、操作は捨てない（何本描いたかは変わらない）。進めたコマの数を返す"""
    pl = getattr(win, "_pro_tool_queue", None)
    if pl is None or not hasattr(pl, "step"):
        return 0
    pl.rate = rate
    if getattr(pl, "threaded", False):
        # 本物の回（画面のタイマーと裏のスレッドで進む形）を試験の中で最後まで進める。タイマーを止めて step で進め、
        # 裏で計算中の操作は届くまで待つ（届く前にコマを空回りさせると、描き終わらないまま上限に達した）
        pl.threaded = pl.player.threaded = False
        pl.player.timer.stop()
        pl._kick.stop()
    n = 0
    while pl.active() and n < limit:
        p = pl.player
        if p.phase == "wait" and not p._ready and p.job is not None:
            end = time.time() + 120
            while not p._ready and time.time() < end:
                time.sleep(0.002)
        pl.step(DT)
        n += 1
    return n


class WindowDriver:
    """窓の Pro モードの描く道を 1 コマずつ進め、道具の経路が受けた点・重ね絵・レイヤーを立てたコマを取る。
    新しい作り（ToolQueue）は step(DT) で進め、前の作り（brush_reveal.Player のタイマー）は実の時間を DT ずつ流して進める"""

    def __init__(self, win, qapp):
        self.w, self.qapp, self.canvas = win, qapp, win.canvas
        self.frame = None
        self.stroke_id = -1
        self.cur = None
        self.overlays = 0
        self.last = None
        self.setup = False
        c = self.canvas
        orig_begin, orig_to, orig_end = (getattr(c, k, None) for k in ("tool_stroke_begin", "tool_stroke_to", "tool_stroke_end"))
        orig_overlay, orig_rebuild = getattr(c, "show_overlay", None), c.rebuild   # 覗く窓は外した（前の作りを測るときだけある）

        def begin(x, y, brush, color, size, pressure=1.0, **more):
            orig_begin(x, y, brush, color, size, pressure, **more)
            self.stroke_id += 1
            self.cur = (c.brushes[brush], float(size), None if brush == "消しゴム" else tuple(color))
            self.live = True
            self._add(x, y, pressure)

        def to(x, y, pressure=1.0):
            orig_to(x, y, pressure)
            self._add(x, y, pressure)

        def end():
            self.live = False
            orig_end()

        def overlay(img):
            if img is not None:
                self.overlays += 1
            orig_overlay(img)

        def rebuild():
            self.setup = True   # レイヤーの並びを変えた（工程のレイヤーを立てた）コマ
            orig_rebuild()
        self.live = False
        if hasattr(c, "tool_stroke_begin"):   # 道具の経路の無い前の作り（窓でのぞかせる筆）も同じ物差しで測る
            c.tool_stroke_begin, c.tool_stroke_to, c.tool_stroke_end = begin, to, end
        c.rebuild = rebuild
        if orig_overlay is not None:
            c.show_overlay = overlay

    def _add(self, x, y, pressure):
        b, size, color = self.cur
        k = max(b.min_size, pressure) if b.size_pressure else 1.0
        f = self.frame
        r = size * k / 2 + TIP_PAD
        self.last = (x, y, r)
        f.path.append((x, y))
        f.radii.append(r)
        f.strokes.add(self.stroke_id)
        f.colors[self.stroke_id] = color

    def player(self):
        return getattr(self.w, "_pro_tool_queue", None)

    def active(self):
        p = self.player()
        return p is not None and p.active()

    def step(self):
        self.frame = f = Frame()
        f.setup = False
        self.setup = False
        p = self.player()
        if self.live and self.last is not None:
            x, y, r = self.last
            f.path.append((x, y))
            f.radii.append(r)
        if p is not None and hasattr(p, "step"):
            p.step(DT)
        else:
            time.sleep(DT)
            self.qapp.processEvents()
        f.setup = self.setup
        job = getattr(getattr(p, "player", None), "job", None)
        if getattr(job, "replay_job", False) and job.dabs:
            f.dabs = list(job.dabs)
        st = p.player.tip_state() if p is not None and hasattr(p, "player") else None
        if st is not None:
            f.tip, f.drawing, f.tool = (st[0], st[1]), st[5], st[4]
        f.drawing = f.drawing or bool(f.strokes) or bool(f.dabs)
        return f

    def tip_items(self):
        t = getattr(self.canvas, "_tool_tip", None)
        return [] if t is None else [t.paper]


def under_hidden(canvas):
    """窓が、下の線の工程を薄くするために置いた、描いている間だけの薄め（Layer.veil。atelier/paint/under_fade.py）の、画素ごとの隠す量。無ければ None"""
    fade = getattr(canvas.window(), "_pro_under", None)
    got = [np.frombuffer(m.constBits(), np.uint8).reshape(m.height(), m.bytesPerLine() // 4, 4)[:, :m.width(), 3].copy()
           for _layer, m, _keep in (fade[3].items if fade else [])]
    return np.max(got, axis=0) if got else None


def window_measure(driver, max_frames=2_000_000, grab_every=0, on_frame=None):
    """窓の Pro モードの描く道を最後まで進め、N1〜N7・N9 を数える（レイヤーを立てたコマは別に数える）。
    on_frame(コマの番号, Frame) はコマごとに呼ぶ（写しを撮る台本が使う）。
    下の線の工程を、ペンが通った所から薄くした画素は、描いているレイヤーの筆の跡ではないので N1・N2・N9 と別に数える
    （under_px）。ペンが引き終えた線の決まりの幅（under_fade.REACH）より外で薄くした画素（under_far）は 0 であること"""
    import atelier.paint.canvas as cmod
    canvas = driver.canvas
    real = cmod.stamp
    rects = []

    def spy(target, *a, **k):
        r = real(target, *a, **k)
        if target is canvas.buffer or any(target is L.image for L in canvas.layers):
            rects.append(r[0].toAlignedRect())
        return r
    cmod.stamp = spy
    n = {"N1": 0, "N2": 0, "N3": 0, "N4": 0, "N9": 0, "frames": 0, "drawing_frames": 0, "setup_frames": 0,
         "setup_with_strokes": 0, "setup_changed_px": 0, "N6_seen": 0, "N6_checked": 0, "N6_screen_px": [], "N7_mm_s": {}, "N7_jump_px": 0.0,
         "frame_ms": [], "under_px": 0, "under_far": 0}
    stroke_before, stroke_after = {}, {}
    from atelier.paint import under_fade
    paths, hidden = {}, None   # ストロークごとの道、下の線を隠している量
    try:
        prev = visible(canvas, driver.tip_items())
        last_tip = None
        while driver.active() and n["frames"] < max_frames:
            rects.clear()
            t0 = time.perf_counter()
            f = driver.step()
            n["frame_ms"].append((time.perf_counter() - t0) * 1000)
            n["frames"] += 1
            w, h = canvas.size_px()
            cur = visible(canvas, driver.tip_items())
            if cur.shape != prev.shape:
                prev = cur
                n["setup_frames"] += 1
                continue
            ch = np.abs(cur - prev).max(axis=2) > CHANGE
            for i in f.strokes:
                got = paths.setdefault(i, ([], []))
                got[0].extend(f.path)
                got[1].extend(f.radii)
            was, hidden = hidden, under_hidden(canvas)
            if hidden is not None and not f.setup:
                faded = hidden > (0 if was is None else was)
                if faded.any():
                    near = np.zeros_like(ch)
                    reach = max(2, round(under_fade.REACH * min(w, h)))
                    for i in f.strokes | {max(paths, default=-1)} & set(paths):   # 引き終えたコマには、新しい点が無いことがある
                        near |= capsule_mask(ch.shape, paths[i][0], [v + reach + 1 for v in paths[i][1]])
                    n["under_far"] += int((faded & ~near).sum())
                    n["under_px"] += int((faded & ch).sum())
                    ch &= ~faded
            n["drawing_frames"] += int(f.drawing)
            n["N4"] = max(n["N4"], len(f.strokes))
            if f.setup and f.strokes:
                n["setup_with_strokes"] += 1   # レイヤーを立てたコマでストロークも進めた（見え方の変化がストロークに混ざる）
            if f.setup and not f.strokes:
                # 工程のレイヤーを立てた・下を薄くした・隠したコマ（見え方は変わるが、レイヤーの画素は置いていない）
                n["setup_frames"] += 1
                n["setup_changed_px"] += int(ch.sum())
            elif ch.any():
                if not f.drawing:
                    n["N3"] += int(ch.sum())
                inside = capsule_mask(ch.shape, f.path, f.radii) if f.path else np.zeros_like(ch)
                for a, b, r in f.dabs:
                    inside |= capsule_mask(ch.shape, [a, b], [r + 1.0, r + 1.0])
                n["N1"] += int((ch & ~inside).sum())
                ids = sorted(f.strokes)
                if f.dabs and not f.strokes:
                    # 色の工程は 1 色ずつの筆（筆の丸の中の色の面に、そのストロークの 1 色を置く）。見るのは筆の丸の外で変わらないこと（N1）だけ。
                    # 1 本の筆の 1 色（N2）と道具の判の四角（N9）は Canvas の筆の物差しなので、この工程には当てない
                    n["replay_frames"] = n.get("replay_frames", 0) + 1
                else:
                    stamped = np.zeros_like(ch)
                    for r in rects:
                        stamped[max(0, r.top()):r.bottom() + 1, max(0, r.left()):r.right() + 1] = True
                    n["N9"] += int((ch & ~stamped).sum())
                    ys, xs = np.nonzero(ch)
                    if len(ids) == 1 and f.colors.get(ids[0]) is not None:
                        n["N2"] += int(stroke_off(prev[ys, xs], cur[ys, xs], f.colors[ids[0]], getattr(f, "tool", None)).sum())
                    elif len(ids) != 1:
                        n["N2"] += int(ch.sum())
                for i in ids:
                    stroke_before.setdefault(i, prev.copy())
                    stroke_after[i] = cur
            if f.drawing and f.tip is not None:
                px_mm = max(w, h) / 257.0   # tool_motion.px_per_mm と同じ（前の作りにも当てるので直に書く）
                if last_tip is not None:
                    jump = float(np.hypot(f.tip[0] - last_tip[0], f.tip[1] - last_tip[1]))
                    n["N7_jump_px"] = max(n["N7_jump_px"], jump)
                    tool = getattr(f, "tool", "?")
                    n["N7_mm_s"][tool] = round(max(n["N7_mm_s"].get(tool, 0.0), jump / DT / px_mm), 1)
                if grab_every and n["drawing_frames"] % grab_every == 1:
                    seen, size = tip_on_screen(canvas, f.tip, driver.tip_items())
                    n["N6_checked"] += 1
                    n["N6_seen"] += int(seen)
                    n["N6_screen_px"].append(size)
                    by = n.setdefault("N6_tools", {}).setdefault(getattr(f, "tool", "?"), [0, 0])
                    by[0] += int(seen)
                    by[1] += 1
            last_tip = f.tip if f.drawing else None
            prev = cur
            if on_frame is not None:
                on_frame(n["frames"], f)
    finally:
        cmod.stamp = real
    n["N5"] = max([color_count(stroke_before[i].reshape(-1, 3).astype(np.float64), stroke_after[i].reshape(-1, 3).astype(np.float64))
                   for i in stroke_after] or [0])
    n["overlays"] = driver.overlays + int(hasattr(getattr(driver, "canvas", None), "overlay"))   # 重ね絵の部品が立っていても数える
    n["N6_share"] = (n["N6_seen"] / n["N6_checked"]) if n["N6_checked"] else None
    n["N6_screen_px"] = round(float(np.median(n["N6_screen_px"])), 1) if n["N6_screen_px"] else None
    ms = n.pop("frame_ms")
    n["frame_ms_median"] = round(float(np.median(ms)), 2) if ms else None
    n["frame_ms_max"] = round(float(np.max(ms)), 2) if ms else None
    n["N7_jump_px"] = round(n["N7_jump_px"], 2)
    return n


class ProWindowDrawsWithToolsTest(unittest.TestCase):
    """本物の窓（offscreen の Window）で Pro モードの 1 回を流す。工程の絵（手本）は描いている途中の窓に届き、
    描き終わりの絵も置く。見えている絵を置いたのが道具だけかを、コマごとに数える"""

    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        from tempfile import TemporaryDirectory
        self.qapp = app()
        self.d = Path(self.enterContext(TemporaryDirectory()))
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.tour_first = lambda *a, **k: False
        self.w.PRO_TOOL_THREADED = False   # 試験はコマを自分で進める（画面のタイマーを使わない）
        # ここは人の手の速さでの道具の運び（1 コマ 1 本、道具ごとの速さの上限）を数える。窓は工程を目安の秒に収めるため
        # 速めるが（ToolPlayer.paced）、速めた回の時間と全部描いたことは tests/test_pro_realsize_pace.py が確かめる
        self.w._tool_queue().player.paced = False
        self.w.resize(1100, 760)
        self.w.show()
        self.qapp.processEvents()
        self.addCleanup(self._close)

    def _close(self):
        pl = getattr(self.w, "_pro_tool_queue", None)
        if pl is not None:
            pl.finish()
        self.w.thread = None
        self.w.dirty = False
        self.w.close()

    def begin_run(self):
        """描いている途中の Pro モードの回にする（描く仕事・工程に分けて描いている）"""
        class FakeJob:
            phased = True
        w = self.w
        w.mode.setCurrentIndex(0)
        w._pro_reset()
        w.job = w._worker = FakeJob()
        w.thread = object()
        w.job_kind = "draw"

    def send(self, phase, img, k, layer, tool):
        from atelier.ai import phases
        img = img.copy()
        img.info[phases.PHASE_TAG] = {"phase": phase, "no": k, "need": len(WINDOW_SEQ), "total": k, "layer": layer, "tool": tool}
        self.w.show_preview(img)

    def run_all(self, final=None, grab_every=0):
        from atelier.paint import pro_layers as pro
        w = self.w
        self.begin_run()
        undo0 = len(w.canvas.undo_stack)
        drv = WindowDriver(w, self.qapp)
        for k, (phase, img, layer, tool) in enumerate(WINDOW_SEQ, 1):
            self.send(phase, img, k, layer, tool)
        if final is not None:
            path = self.d / "final.png"
            final.save(path)
            w.place(str(path))
        w.thread = None   # 模型は描き終えた。道具は順番待ちの工程を描き続ける
        n = window_measure(drv, grab_every=grab_every)
        n["undo_steps"] = len(w.canvas.undo_stack) - undo0
        n["layers"] = [(l.name, round(l.opacity, 2), l.visible) for l in w.canvas.layers if l.name in pro.KINDS]
        player = getattr(w, "_pro_tool_queue", None)
        n["log"] = [] if player is None or not hasattr(player, "log") else player.log
        return n

    def test_every_visible_pixel_is_put_by_a_tool(self):
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.paint import pro_layers as pro
        n = self.run_all(final=_painted(), grab_every=11)
        self.assertEqual(0, n["overlays"], "模型の絵を重ね絵で出した")
        self.assertEqual(0, n["N1"], n)
        self.assertEqual(0, n["N2"], n)
        self.assertEqual(0, n["N3"], n)
        self.assertEqual(1, n["N4"], n)
        self.assertEqual(1, n["N5"], n)
        self.assertEqual(0, n["N9"], n)
        self.assertEqual(0, n["under_far"], n)   # 下の工程の線を薄くするのは、ペンが通った所だけ
        self.assertEqual(0.0, n["N6_share"], n)   # Pro の描く様子に筆の印を出さない（F103）
        # 道具ごとにも見る（0.1.355 で色の工程と線の工程に筆の印を出したデグレを、どの道具の工程でも止める）
        tools = n.get("N6_tools", {})
        self.assertTrue(tools, n)
        for tool, (seen, checked) in tools.items():
            self.assertGreater(checked, 0, f"「{tool}」の工程で窓を写していない: {tools}")
            self.assertEqual(0, seen, f"「{tool}」の工程で筆の印が窓に写った（F103）: {tools}")
        from atelier.paint import tool_motion
        from atelier.paint.replay_job import ReplayJob
        from atelier.paint.tool_player import ToolPlayer
        for tool, v in n["N7_mm_s"].items():
            limit = tool_motion.TOOLS[tool].speed_mm_s
            if tool == "brush":
                # 色の工程の筆（replay_job）は Pro の一番遅い速さ（人の筆の PRO_SPEED 倍）で塗り、筆を上げて運ぶ所はその TRAVEL_X 倍。
                # 窓の paced を外しても、色の工程の筆はこの速さで動く（人の手の速さの上限は線の道具だけに当てる）
                # 色の工程は試験のコマ（DT 秒）ごとに筆を整数のコマ（1/REPLAY_FPS 秒）ずつ進めるので、DT が 1/60 秒より短い分だけ速く見える
                # 筆は経った秒の分だけ進み、端数は次のコマへ持ち越す（B-213）。1 コマの移りは持ち越しで筆の 1 コマ分まで
                fps = ToolPlayer.REPLAY_FPS
                limit *= tool_motion.PRO_SPEED * ReplayJob.TRAVEL_X * max(1, round(DT * fps)) / (DT * fps)
            self.assertLessEqual(v, limit + 0.5, n)
        # 工程ごとの新しいレイヤーと、下を薄くする・色を置くときに下描きを隠す決まりは今までどおり
        # この試験の回が送る工程は 5 つ（WINDOW_SEQ）。0.1.236 から影・明暗・ハイライト、0.1.244 から仕上げも工程の
        # レイヤーの種類（pro.KINDS）にあるが、送っていない工程のレイヤーは立てない。立てたレイヤーは種類の順に並ぶ
        self.assertEqual([x[0] for x in n["layers"]], [k for k in pro.KINDS if k in ("構図ラフ", "アタリ", "線画", "清書", "塗り")], n["layers"])   # 送った 5 つの工程のレイヤーだけ（描き込みラフは送っていない）
        # ラフ画とアタリは清書に移るとき（pro_guard.retire_sketches）、線画は清書を描き終えたとき（retire_line_art）に隠す。
        # 下塗りの間に見えるのは、清書の線と色だけ（docs/knowledge/decisions.md 2026-12-12）
        self.assertEqual(n["layers"], [("構図ラフ", 0.1, False), ("アタリ", 0.2, False), ("線画", 0.3, False),
                                       ("清書", 1.0, True), ("塗り", 1.0, True)])
        # 工程ごとに、その工程の道具で描いた（描いた工程の記録）。描き終わりの絵は塗りの筆で近づけた
        names = [r["name"] for r in n["log"]]
        self.assertEqual(names[:5], ["構図ラフ", "アタリ", "線画", "清書", "塗り"], names)
        for r in n["log"]:
            self.assertIsNone(r["error"], r)
        # 見えている絵は描き終わりの絵に近い（道具で描いたので同じにはならない。色の差の平均で見る）
        flat = np.asarray(qimage_to_pil(self.w.canvas.flatten()).convert("RGB"), np.float32)
        diff = float(np.abs(flat - np.asarray(_painted(), np.float32)).mean())
        self.assertLess(diff, 12.0, diff)
        # 元に戻すは工程 1 つぶんが 1 手。新しく描いた回は、描き終わりに前の絵を外す 1 手が増える（道具は描かない）
        self.assertEqual(names, ["構図ラフ", "アタリ", "線画", "清書", "塗り", "塗り"], names)
        self.assertEqual(n["undo_steps"], len(n["log"]) + 1, n)

    def test_stop_keeps_what_was_drawn_and_draws_nothing_after(self):
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        w = self.w
        self.begin_run()
        for k, (phase, img, layer, tool) in enumerate(WINDOW_SEQ, 1):
            self.send(phase, img, k, layer, tool)
        pl = w._pro_tool_queue
        for _ in range(200):
            pl.step(DT)
        self.assertEqual("構図ラフ", pl.current)
        w.thread = None   # 模型は描き終え、道具だけが描いている所で「止める」を押す
        w.stop()   # 描いている途中の線はそこで道具を上げる（引いた所までがレイヤーに入る）
        self.assertFalse(pl.active())
        layers = [(l, np.asarray(qimage_to_pil_rgba(l.image)).copy()) for l in w.canvas.layers]
        drawn = sum(int((a[..., 3] > 0).sum()) for l, a in layers if l.name == "構図ラフ")
        self.assertGreater(drawn, 0, "止める前に道具が描いていない")
        self.assertEqual(["構図ラフ"], [l.name for l, _a in layers if l.name in ("構図ラフ", "アタリ", "線画", "清書", "塗り")],
                         "まだ描いていない工程のレイヤーが立っている")
        for _ in range(50):
            pl.step(DT)
            self.qapp.processEvents()
        for l, a in layers:   # 止めたあとはどのレイヤーの画素も変わらない（模型の絵を貼らない、まとめて描き終えない）
            self.assertTrue(np.array_equal(a, np.asarray(qimage_to_pil_rgba(l.image))), l.name)
        self.assertFalse(getattr(w.canvas, "overlay", None) is not None and w.canvas.overlay.isVisible())

    def test_pause_and_resume_continue_the_same_stroke(self):
        w = self.w
        self.begin_run()
        self.send(*[WINDOW_SEQ[2][i] for i in (0, 1)], 1, "線画", "pen")
        pl = w._pro_tool_queue
        for _ in range(40):
            pl.step(DT)
        pl.pause()
        from atelier.app.window.image_convert import qimage_to_pil
        before = np.asarray(qimage_to_pil(w.canvas.flatten())).copy()
        for _ in range(40):
            pl.step(DT)
        self.assertTrue(np.array_equal(before, np.asarray(qimage_to_pil(w.canvas.flatten()))))
        pl.resume()
        while pl.active():
            pl.step(DT)
        self.assertGreater(pl.log[-1]["scores"][-1]["cover"], 0.9, pl.log)

    def test_late_phases_are_all_drawn_in_order(self):
        """描く方が遅れて工程の絵が次々届いても、捨てず・まとめず、届いた順に全部描く"""
        w = self.w
        self.begin_run()
        for k, (phase, img, layer, tool) in enumerate(WINDOW_SEQ[:3], 1):
            self.send(phase, img, k, layer, tool)
        pl = w._pro_tool_queue
        self.assertEqual(2, pl.waiting())
        while pl.active():
            pl.step(DT)
        self.assertEqual([r["name"] for r in pl.log], ["構図ラフ", "アタリ", "線画"])
        self.assertTrue(all(r["strokes"] > 0 for r in pl.log), pl.log)

    def test_ai_mode_preview_stays_plain(self):
        """AI モードの途中の絵はキャンバスに重ねない（覗く窓は外した）。道具も動かない"""
        from atelier.app.window.image_convert import qimage_to_pil
        w = self.w
        w.thread = object()
        w.job = w._worker = object()
        w.job_kind = "draw"
        w.show_preview(_painted())
        self.assertFalse(hasattr(w.canvas, "overlay"), "AI モードの途中の絵をキャンバスに重ねた")
        pl = getattr(w, "_pro_tool_queue", None)
        self.assertFalse(pl is not None and pl.active())
        _ = qimage_to_pil


class ReportedFailuresTest(unittest.TestCase):
    """確かめで落ちた所を、1 つずつ再現する試験（配列と本物の Canvas）"""

    def test_fill_next_to_a_line_does_not_draw_then_erase(self):
        """線の隣の面を塗るとき、はみ出してから消しゴムで消さない（描いてから消す動きを出さない）。手本に近く、手本の外に置かない"""
        from unittest import mock
        from atelier.paint.canvas import Canvas
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        orig = Canvas.tool_stroke_begin
        brushes = []

        def begin(self_, x, y, brush, color, size, pressure=1.0, **more):
            brushes.append(brush)
            return orig(self_, x, y, brush, color, size, pressure, **more)
        with mock.patch.object(Canvas, "tool_stroke_begin", begin):
            sample = sample_line_next_to_red()
            n, c, pl = run_tools(sample, "fill", "brush")
        self.assertEqual(0, brushes.count("消しゴム"), "塗ってから消しゴムで消した")
        self.assertGreaterEqual(n["N8"][-1]["close"], 0.98, n["N8"])
        lay = np.asarray(qimage_to_pil_rgba(c.layers[c.current].image))
        white = np.asarray(sample.convert("RGB")).min(axis=2) > 250
        self.assertLess(float(((lay[..., 3] > 32) & white).mean()), 0.005, "手本の白い所に置いた")
        # 仕上げの画素合わせのあとは、手本と FINISH_TOL より違う画素が 1 つも無い（前は縁の 1 画素の薄い所が 28 画素残った）
        from atelier.paint.refine_ops import FINISH_TOL, composite
        shown = composite(np.full_like(np.asarray(sample), 255), lay).astype(int)
        off = np.abs(shown - np.asarray(sample).astype(int)).max(axis=2) > FINISH_TOL
        self.assertEqual(0, int(off.sum()), np.argwhere(off)[:10].tolist())
        self.assertEqual(0, n["N8"][-1].get("pixels"), n["N8"][-3:])

    def test_line_tool_width_follows_the_real_tool(self):
        """線の道具の太さは本物の道具の太さの幅に収まる（細いペンで面を塗るような太さにしない）"""
        from atelier.paint import tool_motion
        from atelier.paint.line_ops import line_ops
        sample = sample_line_next_to_red()
        px_mm = tool_motion.px_per_mm(sample.size)
        for tool in ("pen", "pencil", "color_pencil", "gpen"):
            ops = line_ops(sample, tool)
            hi = tool_motion.size_range_px(tool, px_mm)[1]
            self.assertTrue(ops, tool)
            self.assertLessEqual(max(op.size for op in ops), hi + 1e-6, (tool, max(op.size for op in ops), hi))

    def test_noisy_fill_is_not_split_into_thousands_of_colors(self):
        """ざらついた手本でも、色を 1 画素ごとに持ち替えない（数千色・数万本にしない）"""
        from atelier.paint.fill_ops import fill_ops
        rng = np.random.default_rng(7)
        base = np.zeros((96, 96, 3), np.float32)
        base[:, :48] = (200, 160, 120)
        base[:, 48:] = (70, 80, 150)
        noisy = np.clip(base + rng.normal(0, 12, base.shape), 0, 255).astype(np.uint8)
        from atelier.paint.fill_ops import smooth_colors
        ops = fill_ops(Image.fromarray(smooth_colors(noisy)), Image.new("RGB", (96, 96), "white"), "brush")
        self.assertLessEqual(len({op.color for op in ops}), 24, len({op.color for op in ops}))
        self.assertLessEqual(len(ops), 600, len(ops))

    def test_tool_tip_is_shown_in_every_frame_while_drawing(self):
        """描いている間（ストロークの間の持ち上げたコマも）道具の先が出ていて、画面で 18 画素より小さくしない"""
        from atelier.paint import brush_tip
        from atelier.paint.tool_player import ToolJob
        self.assertGreaterEqual(2 * brush_tip.MIN_SCREEN_R, 18)
        c = make_canvas(240, 240)
        drv = ToolDriver(c, ToolJob(sample_five_lines(), "line", "pen"))
        seen = []
        while drv.active():
            f = drv.step()
            seen.append((drv.player.strokes_done, f.tip is not None, bool(f.path)))
        first = next(i for i, s in enumerate(seen) if s[2])
        last = max(i for i, s in enumerate(seen) if s[2])
        missing = [i for i in range(first, last + 1) if not seen[i][1]]
        self.assertEqual([], missing[:10], f"{len(missing)} コマで道具の先が消えた")


class ProReplayHasNoMarkerTest(unittest.TestCase):
    """Pro の道具の描く様子に、筆の印（道具の先の丸と柄）やカーソルの印を重ねない。線は描く（F103。0.1.355 で出したデグレを止める）"""

    def test_no_marker_item_is_painted_while_tools_draw(self):
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint.tool_player import ToolJob
        c = make_canvas(240, 240)
        calls = []
        real_show = c.show_tool_tip
        c.show_tool_tip = lambda *a, **k: (calls.append(a), real_show(*a, **k))

        def marks():   # レイヤーの絵の上に重なる物（筆の印・カーソル・赤ペンの枠など）の、見えているかどうか
            from atelier.paint.canvas import LayerItem
            return {id(it): it.isVisible() for it in c.scene().items() if not isinstance(it, LayerItem)}
        before = marks()
        drv = ToolDriver(c, ToolJob(sample_five_lines(), "line", "pen"))
        frames = drawing = 0
        while drv.active():
            f = drv.step()
            frames += 1
            drawing += int(f.drawing)
            self.assertEqual(before, marks(), f"{frames} コマ目で印が重なった")
        self.assertEqual([], calls, "筆の印を出した")
        tip = getattr(c, "_tool_tip", None)
        self.assertTrue(tip is None or not tip.paper.isVisible())
        self.assertGreater(drawing, 0)
        lay = np.asarray(qimage_to_pil_rgba(c.layers[c.current].image))
        self.assertGreater(int((lay[..., 3] > 0).sum()), 500, "線が描かれていない")


class ReportedFailuresWindowTest(unittest.TestCase):
    """確かめで落ちた所を、本物の窓で再現する試験"""
    setUp = ProWindowDrawsWithToolsTest.setUp
    _close = ProWindowDrawsWithToolsTest._close
    begin_run = ProWindowDrawsWithToolsTest.begin_run
    send = ProWindowDrawsWithToolsTest.send
    run_all = ProWindowDrawsWithToolsTest.run_all

    def _rows(self):
        p = self.d / "phase.png"
        _painted().save(p)
        return [{"phase": "線画", "image": str(p), "fixed": False, "found": [], "after": [], "seconds": 1}], p

    def test_phase_pictures_are_not_put_as_layers_in_pro(self):
        """Pro モードの回は、模型の工程の絵を（隠したレイヤーでも）キャンバスに貼らない"""
        import json
        w = self.w
        self.begin_run()
        self.send(*WINDOW_SEQ[0][:1], WINDOW_SEQ[0][1], 1, *WINDOW_SEQ[0][2:])
        calls = []
        w.canvas.add_phase_layers = lambda pairs: calls.append(pairs)
        rows, p = self._rows()
        w.studio.last_phases = rows
        w._put_phases()
        self.assertEqual([], calls, "工程の絵をレイヤーに貼った（終わったとき）")
        keep = self.d / "keep"
        keep.mkdir()
        (keep / "progress.json").write_text(json.dumps({"image": str(p), "names": ["線画"], "images": [str(p)],
                                                         "total": 1, "need": 5, "no": 1, "phase": "線画"}), encoding="utf-8")
        w.studio.last_phase_keep = str(keep)
        w._put_stopped_phases()
        self.assertEqual([], calls, "工程の絵をレイヤーに貼った（止めたとき）")

    def test_confirm_box_does_not_show_the_model_picture_in_pro(self):
        """Pro モードの回の「工程ごとに確かめる」窓に、模型の工程の絵を出さない（道具がまだ描いていない絵が先に見える）"""
        from unittest import mock
        from PySide6.QtWidgets import QMessageBox
        w = self.w
        self.begin_run()
        self.send(*WINDOW_SEQ[0][:1], WINDOW_SEQ[0][1], 1, *WINDOW_SEQ[0][2:])
        icons = []
        with mock.patch.object(QMessageBox, "exec", lambda self_: 0), \
                mock.patch.object(QMessageBox, "setIconPixmap", lambda self_, pm: icons.append(pm)):
            w.ask_phase(2, "線画", _painted(), {"decides": "", "found": []})
        self.assertEqual([], icons)

    def test_bigger_final_keeps_the_canvas_and_changes_layers_only_by_tools(self):
        """描き終わりの絵が大きい（高画質）ときも、道具で描いたレイヤーを引き伸ばさない（引き伸ばすと道具の経路の外で画素が変わる）。
        キャンバスの大きさはそのままで、描き終わりの絵はその大きさの手本として読み、道具で近づける"""
        final = _painted().resize((WW * 2, WH * 2), Image.NEAREST)
        sizes = set()
        orig = self.w.canvas.rebuild

        def rebuild():
            sizes.update(L.image.size().toTuple() for L in self.w.canvas.layers)
            orig()
        self.w.canvas.rebuild = rebuild
        n = self.run_all(final=final)
        self.assertEqual((WW, WH), tuple(self.w.canvas.size_px()))
        self.assertEqual({(WW, WH)}, sizes | {L.image.size().toTuple() for L in self.w.canvas.layers}, "レイヤーの大きさを変えた")
        self.assertEqual(0, n["N9"], n)
        self.assertEqual(0, n["overlays"], n)
        self.assertEqual(0, n["setup_with_strokes"], n)

    def test_stop_before_the_tools_get_a_phase_pastes_no_model_picture(self):
        """Pro モードの回で、工程の絵が道具にまだ届いていない（_pro_src が空）うちに止めても、模型の絵をレイヤーに貼らない"""
        import json
        w = self.w
        self.begin_run()
        calls = []
        w.canvas.add_phase_layers = lambda pairs: calls.append([nm for nm, _ in pairs])
        p = self.d / "p1.png"
        _painted().save(p)
        keep = self.d / "keep-early"
        keep.mkdir()
        (keep / "progress.json").write_text(json.dumps({"total": 1, "need": 6, "no": 1, "phase": "構図ラフ", "step": "構図ラフ",
                                                         "image": str(p), "names": ["構図ラフ"], "images": [str(p)]}), encoding="utf-8")
        w.studio.last_phase_keep = str(keep)
        w.job_studio = w.studio
        n0 = [L.name for L in w.canvas.layers]
        w.thread = None   # 止めた（_halt のあと）
        got = w._put_stopped_phases()
        self.assertIsNotNone(got)
        self.assertEqual([], calls, "止めたときに工程の絵をレイヤーに貼った")
        self.assertEqual(n0, [L.name for L in w.canvas.layers])


def _thick_arc(w=240, h=240, width=9):
    im = Image.new("RGB", (w, h), "white")
    ImageDraw.Draw(im).arc((30, 30, 210, 210), 190, 350, fill=(90, 90, 90), width=width)
    ImageDraw.Draw(im).line((40, 200, 200, 170), fill=(90, 90, 90), width=width)
    return im


def _core_alpha(c, y, x0, x1, half=1):
    from atelier.app.window.image_convert import qimage_to_pil_rgba
    a = np.asarray(qimage_to_pil_rgba(c.layers[c.current].image))[..., 3].astype(np.float64)
    return a[y - half:y + half + 1, x0:x1]


class ThirdRoundTest(unittest.TestCase):
    """2 回目の確かめで落ちた所を、1 つずつ再現する試験"""

    def test_thick_line_is_drawn_with_long_strokes_along_the_line(self):
        """道具より太い線は、線に沿って並べた長いストロークで引く。線を横切る往復（短い切れ端と点の山）にしない"""
        from atelier.paint.line_ops import line_ops
        from atelier.paint.tool_ops import PENCIL_COLOR
        ops = line_ops(_thick_arc(), "pencil", color=PENCIL_COLOR)
        L = np.array([o.length for o in ops])
        # この大きさでは鉛筆は 1 画素なので、9 画素の線は 4〜5 本を並べて引く（線 2 本で 30 本まで）。往復で塗ると 74 本で、点が半分あった
        self.assertLessEqual(len(ops), 30, (len(ops), np.round(np.sort(L), 1)))
        self.assertGreaterEqual(float(np.median(L)), 60.0, np.round(np.sort(L), 1))
        self.assertEqual(0, int((L == 0).sum()), np.round(np.sort(L), 1))

    def test_soft_rough_line_does_not_fill_the_paper_it_surrounds(self):
        """ぼけた太い鉛筆の線（中間の灰色が多く、線の絵とみられない絵）で囲んだ紙を、線の道具の面にしない。
        前は囲まれた紙の白を白く塗った物の面にして帯に分け、実寸の構図ラフで道具の計算が何分も終わらなかった"""
        from unittest import mock
        from PIL import ImageFilter
        from atelier.paint import line_ops as lo
        from atelier.paint.stroke_marks import line_like
        from atelier.paint.tool_ops import PENCIL_COLOR
        im = Image.new("RGB", (160, 240), "white")
        ImageDraw.Draw(im).rectangle((20, 20, 140, 220), outline=(110, 110, 110), width=16)
        im = im.filter(ImageFilter.GaussianBlur(3))
        self.assertFalse(line_like(np.asarray(im)), "この試験の場面（線の絵とみられない線）になっていない")
        ink = int((np.asarray(im).min(axis=2) < 255).sum())
        handed = []
        real = lo.bands

        def bands(pcs, *a, **k):
            handed.append(sum(len(pc.pix) for pc in pcs))
            return real(pcs, *a, **k)
        with mock.patch.object(lo, "bands", bands):
            ops = lo.line_ops(im, "pencil", color=PENCIL_COLOR)
        self.assertTrue(ops)
        self.assertLessEqual(sum(handed), ink, "線に囲まれた紙まで鉛筆の帯に分けた")

    def test_pencil_and_colored_pencil_show_the_paper_grain(self):
        """鉛筆と色鉛筆の線は紙の目でざらつき（同じ太さのペンはざらつかない）。同じ所を 2 回なぞっても、紙の凹は白く残る"""
        c = make_canvas(400, 120)
        rows = {"鉛筆": 20, "色鉛筆": 50, "ペン": 80}
        for nm, y in rows.items():
            c.draw_stroke([(20, y), (380, y)], color="#303030", size=7, brush=nm)
        share = {}
        for nm, y in rows.items():
            a = _core_alpha(c, y, 60, 340)
            share[nm] = float((a < 0.8 * a.max()).mean())
        self.assertGreater(share["鉛筆"], 0.15, share)
        self.assertGreater(share["色鉛筆"], 0.15, share)
        self.assertLess(share["ペン"], 0.02, share)
        y = rows["鉛筆"]
        before = _core_alpha(c, y, 60, 340)
        c.draw_stroke([(20, y), (380, y)], color="#303030", size=7, brush="鉛筆")
        after = _core_alpha(c, y, 60, 340)
        light = before < 0.8 * before.max()
        self.assertLess(float(after[light].mean()), float(after[~light].mean()) - 10, "なぞり直すと紙の凹まで埋まった")

    def test_watercolor_is_its_own_brush(self):
        """頼みで画材に水彩を指定したら、既定の「筆」と違う「水彩の筆」（1 本では透ける）で描く。人もブラシの欄から選べる"""
        from atelier.paint.brush import PRESETS
        from atelier.paint.tool_ops import BRUSH_OF
        self.assertEqual("水彩の筆", BRUSH_OF["watercolor"])
        self.assertIn("水彩の筆", [b.name for b in PRESETS])
        c = make_canvas(200, 120)
        c.draw_stroke([(20, 30), (180, 30)], color="#2050c0", size=20, brush="筆")
        c.draw_stroke([(20, 90), (180, 90)], color="#2050c0", size=20, brush="水彩の筆")
        self.assertGreater(_core_alpha(c, 30, 60, 140).max(), 240)
        self.assertLess(_core_alpha(c, 90, 60, 140).max(), 0.65 * 255)

    def test_fill_job_is_quick_to_make_on_the_ui_thread(self):
        """塗りの工程の ToolJob を作るのは画面の糸。重い計算（手本をならす・塗る所を決める）は裏の計算に回し、作るのは速い"""
        from atelier.paint.tool_player import ToolJob
        big = _painted().resize((1200, 1600), Image.BILINEAR)
        arr = np.asarray(big).astype(np.int16)
        arr = np.clip(arr + np.random.default_rng(3).normal(0, 6, arr.shape), 0, 255).astype(np.uint8)
        c0 = time.thread_time()
        job = ToolJob(Image.fromarray(arr), "fill", "brush")
        took = time.thread_time() - c0
        self.assertLess(took, 0.3, f"ToolJob を作るのに {took:.2f} 秒かかった")
        self.assertTrue(job.first_ops())   # 裏の計算で用意して、操作を作れる
        self.assertIsNotNone(job.region)


if __name__ == "__main__":
    unittest.main()
