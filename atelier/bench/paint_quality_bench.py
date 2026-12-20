"""人が描く道具（ペン・ブラシ・消しゴム・塗りつぶし）の描き味を数字で測る台。模型は使わない。

線が角ばる、縁が階段になる、筆の跡が数珠つなぎに見える、筆圧で太さが段になる、塗りつぶしと線の間に白が残る、
動きが重い、を別々の数字にする。直す前と後を同じ入力で比べられるよう、入力は決まった点の列で作る
（乱数を使わない）。人の入力と同じ経路（押す・動かす・離す）を通して描く。

  QT_QPA_PLATFORM=offscreen python -m atelier.bench.paint_quality_bench [結果の JSON] [--fast]

--fast は軽さの測りを小さいキャンバスだけにする（試験から呼ぶとき）。数字の読み方は docs/knowledge/paint-quality.md。
"""
from __future__ import annotations

import json
import math
import sys
import time

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from atelier.paint.canvas import Canvas, Layer, blank


def app() -> QApplication:
    return QApplication.instance() or QApplication([])


def alpha_of(img: QImage) -> np.ndarray:
    """絵の透明度（0〜1）の配列"""
    src = img.convertToFormat(QImage.Format_RGBA8888)
    arr = np.frombuffer(src.constBits(), np.uint8).reshape(src.height(), src.bytesPerLine() // 4, 4)
    return arr[:, :src.width(), 3].astype(np.float64) / 255.0


def rgb_of(img: QImage) -> np.ndarray:
    src = img.convertToFormat(QImage.Format_RGBA8888)
    arr = np.frombuffer(src.constBits(), np.uint8).reshape(src.height(), src.bytesPerLine() // 4, 4)
    return arr[:, :src.width(), :3].astype(np.float64)


def canvas(w: int = 800, h: int = 600, layers: int = 1) -> Canvas:
    app()
    c = Canvas()
    c._reset([Layer("背景", blank(w, h, QColor("white")))] + [Layer(f"レイヤー {i + 1}", blank(w, h)) for i in range(layers)], 1)
    return c


def live(c: Canvas, pts, pressures=None, brush: str = "ペン", size: int = 6, color: str = "#000000"):
    """人の入力と同じ順（押す、動かす、離す）で 1 本の線を描く"""
    c.set_brush(brush)
    c.size = size
    c.color = QColor(color)
    pressures = pressures or [1.0] * len(pts)
    c.pressure = pressures[0]
    c._press(QPointF(*pts[0]), pressures[0])
    for q, pr in zip(pts[1:], pressures[1:]):
        c.pressure = pr
        c._brush_move(QPointF(*q))
    c._end_brush(QPointF(*pts[-1]))
    c.last = None
    c.pressure = 1.0


def profile(alpha: np.ndarray, curve, reach: float, step: float = 0.25):
    """理想の曲線 curve（点の列。1 画素おき）に沿って、法線の向きに濃さを読む。
    返すのは、中心のずれ（濃さの重心。画素）と、太さ（濃さの合計。画素）の並び"""
    p = np.asarray(curve, float)
    d = np.gradient(p, axis=0)
    d /= np.maximum(np.hypot(d[:, 0], d[:, 1])[:, None], 1e-9)
    n = np.stack([-d[:, 1], d[:, 0]], axis=1)
    t = np.arange(-reach, reach + step / 2, step)
    xs = p[:, 0, None] + n[:, 0, None] * t[None, :] - 0.5   # 画素の中心は +0.5 の所
    ys = p[:, 1, None] + n[:, 1, None] * t[None, :] - 0.5
    pad = np.pad(alpha, 1)
    x0, y0 = np.floor(xs).astype(int), np.floor(ys).astype(int)
    fx, fy = xs - x0, ys - y0
    xi, yi = np.clip(x0 + 1, 0, pad.shape[1] - 2), np.clip(y0 + 1, 0, pad.shape[0] - 2)
    a = (pad[yi, xi] * (1 - fx) * (1 - fy) + pad[yi, xi + 1] * fx * (1 - fy)
         + pad[yi + 1, xi] * (1 - fx) * fy + pad[yi + 1, xi + 1] * fx * fy)
    total = a.sum(axis=1)
    off = (a * t[None, :]).sum(axis=1) / np.maximum(total, 1e-9)
    return off, total * step, n


def kink(curve, off, n, window: int = 10) -> float:
    """描けた線の中心が、理想の曲線より余分に折れている角（度）の最大。window 画素ごとの向きの変わりで見る"""
    p = np.asarray(curve, float)
    got = p + n * off[:, None]

    def turns(q):
        v = q[window:] - q[:-window]
        ang = np.unwrap(np.arctan2(v[:, 1], v[:, 0]))
        return ang[window:] - ang[:-window]
    return float(np.degrees(np.abs(turns(got) - turns(p)).max()))


def arc_curve(cx, cy, r, a0, a1):
    k = int(abs(a1 - a0) * r)
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / k), cy + r * math.sin(a0 + (a1 - a0) * i / k)) for i in range(k + 1)]


def s_curve():
    return [(x, 300 + 100 * math.sin(2 * math.pi * (x - 100) / 500)) for x in np.arange(100.0, 600.5, 1.0)]


def measure_smoothness(size: int = 6, gap: int = 30) -> dict:
    """速く引いた線（点が gap 画素おき）の折れ。円弧と S 字"""
    out = {}
    for name, curve in (("arc", arc_curve(300, 300, 150, 0.0, 1.5 * math.pi)), ("s", s_curve())):
        # 曲線の長さで gap 画素おきに点を取る（最後の点は必ず入れる）
        acc, pts, prev = 0.0, [curve[0]], curve[0]
        for q in curve[1:]:
            acc += math.hypot(q[0] - prev[0], q[1] - prev[1])
            prev = q
            if acc >= gap:
                pts.append(q)
                acc = 0.0
        if pts[-1] != curve[-1]:
            pts.append(curve[-1])
        c = canvas()
        live(c, pts, size=size)
        off, _w, n = profile(alpha_of(c.layers[1].image), curve, size * 1.5)
        cut = 2 * size
        # 点が 1 画素おきに届いたとき（理想の入力）の折れ。測り方そのものの揺れで、これより小さくはならない
        c2 = canvas()
        live(c2, curve, size=size)
        off2, _w2, n2 = profile(alpha_of(c2.layers[1].image), curve, size * 1.5)
        out[name] = {"points": len(pts), "kink_deg": round(kink(curve[cut:-cut], off[cut:-cut], n[cut:-cut]), 2),
                     "kink_floor_deg": round(kink(curve[cut:-cut], off2[cut:-cut], n2[cut:-cut]), 2),
                     "center_max_px": round(float(np.abs(off[cut:-cut]).max()), 3),
                     "center_rms_px": round(float(np.sqrt((off[cut:-cut] ** 2).mean())), 3)}
    return out


def slow_line(length: int = 400, deg: float = 7.8, start=(50.3, 60.7)):
    t = math.radians(deg)
    return [(start[0] + i * math.cos(t), start[1] + i * math.sin(t)) for i in range(length + 1)]


def measure_edges() -> dict:
    """ゆっくり引いた斜めの細い線の縁。中心の揺れ（階段）と太さのむら、中間の濃さの画素の割合"""
    out = {}
    for size in (1, 2, 3, 6):
        c = canvas()
        pts = slow_line()
        live(c, pts, size=size)
        a = alpha_of(c.layers[1].image)
        off, w, _n = profile(a, pts, size + 3)
        off, w = off[10:-10], w[10:-10]
        ink = a > 0.05
        out[f"pen{size}"] = {"center_rms_px": round(float(off.std()), 3), "center_range_px": round(float(off.max() - off.min()), 3),
                             "width_mean_px": round(float(w.mean()), 3), "width_cv_pct": round(float(100 * w.std() / max(w.mean(), 1e-9)), 2),
                             "soft_pixels_pct": round(float(100 * (ink & (a < 0.95)).sum() / max(1, ink.sum())), 1)}
    return out


def measure_spacing(size: int = 60) -> dict:
    """太い筆の跡の数珠つなぎ。真っすぐ引いた線の、太さのむら（縁のでこぼこ）と中心の濃さのむら"""
    out = {}
    for name in ("ペン", "筆", "エアブラシ", "マーカー"):
        c = canvas()
        live(c, [(100.0, 300.0), (700.0, 300.0)], brush=name, size=size)
        a = alpha_of(c.layers[1].image)[:, 200:600]
        width = a.sum(axis=0)
        centre = a[299:301].mean(axis=0)
        out[name] = {"spacing_pct": round(100 * c.brushes[name].spacing, 1),
                     "width_ripple_px": round(float(width.max() - width.min()), 3),
                     "centre_ripple_pct": round(float(100 * (centre.max() - centre.min()) / max(centre.mean(), 1e-9)), 2)}
    return out


def measure_pressure(size: int = 20) -> dict:
    """筆圧を 0 から 1 へなめらかに上げた線の、太さと濃さの段差の最大（隣の列との差）"""
    xs = list(range(100, 501, 8))
    pts = [(float(x), 300.0) for x in xs]
    pr = [0.05 + 0.95 * i / (len(xs) - 1) for i in range(len(xs))]
    out = {}
    c = canvas()
    live(c, pts, pr, brush="ペン", size=size)
    w = alpha_of(c.layers[1].image)[:, 120:480].sum(axis=0)
    out["width_step_max_px"] = round(float(np.abs(np.diff(w)).max()), 3)
    out["width_ideal_step_px"] = round(size * 0.85 / 400, 3)
    out["width_start_px"], out["width_end_px"] = round(float(w[0]), 2), round(float(w[-1]), 2)
    c = canvas()
    live(c, pts, pr, brush="エアブラシ", size=size * 3)
    a = alpha_of(c.layers[1].image)[299:301, 140:460].mean(axis=0)
    out["opacity_step_max_pct"] = round(float(100 * np.abs(np.diff(a)).max()), 3)
    return out


def measure_eraser(size: int = 10) -> dict:
    """消しゴムの縁の揺れと、消した芯の消し残し"""
    c = canvas()
    c.layers[1].image.fill(QColor(0, 0, 0))
    pts = slow_line()
    live(c, pts, brush="消しゴム", size=size)
    gone = 1.0 - alpha_of(c.layers[1].image)
    off, w, _n = profile(gone, pts, size + 3)
    core, _w2, _n2 = profile(gone, pts, 1.0)
    off, w = off[12:-12], w[12:-12]
    return {"center_rms_px": round(float(off.std()), 3), "width_cv_pct": round(float(100 * w.std() / w.mean()), 2),
            "left_in_core_pct": round(float(100 * (1 - _w2[12:-12].min() / 2.25)), 2)}


def measure_fill() -> dict:
    """アンチエイリアスの線で囲んだ面を塗ったとき、線の内側に残る白。線と同じレイヤーに塗る場合と、線の下のレイヤーに塗る場合"""
    out = {}
    ring = arc_curve(200, 200, 100, 0.0, 2 * math.pi)
    yy, xx = np.mgrid[0:400, 0:400]
    inside = np.hypot(xx + 0.5 - 200, yy + 0.5 - 200) < 100
    # 線を描くレイヤーと塗るレイヤーの組: 同じ透明のレイヤー、線の下のレイヤー、線の上のレイヤー、不透明の絵にじかに描いた線
    for name, line_on, fill_on in (("same_layer", 2, 2), ("layer_below", 2, 1), ("layer_above", 1, 2), ("opaque_layer", 0, 0)):
        c = canvas(400, 400, layers=2)
        c.current = line_on
        live(c, ring, size=3)
        c.current = fill_on
        c.color = QColor("#ff0000")
        t0 = time.perf_counter()
        c.fill(QPointF(200, 200))
        ms = (time.perf_counter() - t0) * 1000
        white = rgb_of(c.flatten())[:, :, 1] / 255.0   # 赤と黒は緑が 0。緑の量が白の残り
        out[name] = {"gap_pixels": int((inside & (white > 0.125)).sum()), "white_area_px": round(float(white[inside].sum()), 1),
                     "ms": round(ms, 1)}
    c = canvas(1200, 1600)
    t0 = time.perf_counter()
    c.fill(QPointF(600, 800))
    out["empty_1200x1600_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return out


def measure_view(scale: float = 0.25) -> dict:
    """縮めて表示したときの線の荒れ。細い線の束を描き、画面の絵と、面積で平均して縮めた絵（理想）との差を見る"""
    c = canvas(2000, 2000)
    for i in range(24):
        t = math.pi * i / 24
        live(c, [(1000 - 900 * math.cos(t), 1000 - 900 * math.sin(t)), (1000 + 900 * math.cos(t), 1000 + 900 * math.sin(t))], size=3)
    c.resize(int(2000 * scale) + 140, int(2000 * scale) + 140)
    c.show()
    c.auto_fit = False
    c.resetTransform()
    c.scale(scale, scale)
    app().processEvents()
    shot = rgb_of(c.viewport().grab().toImage())[:, :, 1]
    o = c.mapFromScene(QPointF(0, 0))
    k = int(round(1 / scale))
    n = 2000 // k
    ref = rgb_of(c.flatten())[:, :, 1].reshape(n, k, n, k).mean(axis=(1, 3))
    got = shot[o.y():o.y() + n, o.x():o.x() + n]
    c.hide()
    if got.shape != ref.shape:
        return {"error": f"画面の絵を切り出せなかった {got.shape}"}
    ink = ref < 250
    return {"scale": scale, "ink_error_mean": round(float(np.abs(got - ref)[ink].mean()), 2),
            "ink_error_p95": round(float(np.percentile(np.abs(got - ref)[ink], 95)), 2)}


def measure_speed(fast: bool = False) -> dict:
    """入力 1 点あたりの処理の時間（ミリ秒）。move は線を引く計算、paint は画面の描き直しまで"""
    cases = [("1200x1600 ペン 6", 1200, 1600, 1, "ペン", 6), ("1200x1600 ペン 200", 1200, 1600, 1, "ペン", 200),
             ("1200x1600 筆 200", 1200, 1600, 1, "筆", 200), ("1200x1600 消しゴム 200", 1200, 1600, 1, "消しゴム", 200)]
    if not fast:
        cases += [("1200x1600 レイヤー 20 枚 ペン 200", 1200, 1600, 20, "ペン", 200),
                  ("4000x4000 ペン 6", 4000, 4000, 1, "ペン", 6), ("4000x4000 ペン 200", 4000, 4000, 1, "ペン", 200),
                  ("4000x4000 レイヤー 20 枚 ペン 200", 4000, 4000, 20, "ペン", 200)]
    out = {}
    for name, w, h, layers, brush, size in cases:
        c = canvas(w, h, layers)
        c.resize(1200, 900)
        c.show()
        app().processEvents()
        c.set_brush(brush)
        c.size = size
        pts = [(w * 0.2 + 5.0 * i * 0.8, h * 0.3 + 5.0 * i * 0.6 + 40 * math.sin(i / 15)) for i in range(300)]
        t0 = time.perf_counter()
        c.pressure = 0.3
        c._press(QPointF(*pts[0]), 0.3)
        press = (time.perf_counter() - t0) * 1000
        move, paint = [], []
        for i, q in enumerate(pts[1:]):
            c.pressure = 0.3 + 0.7 * abs(math.sin(i / 40))
            t0 = time.perf_counter()
            c._brush_move(QPointF(*q))
            t1 = time.perf_counter()
            app().processEvents()
            t2 = time.perf_counter()
            move.append((t1 - t0) * 1000)
            paint.append((t2 - t0) * 1000)
        t0 = time.perf_counter()
        c._end_brush(QPointF(*pts[-1]))
        c.last = None
        release = (time.perf_counter() - t0) * 1000
        # 2 本目の描き始め（1 本目は線の下書きを作る時間が入る）
        t0 = time.perf_counter()
        c._press(QPointF(*pts[0]), 0.3)
        again = (time.perf_counter() - t0) * 1000
        c._end_brush(QPointF(*pts[0]))
        c.last = None
        c.hide()

        def stat(v):
            return {"median": round(float(np.median(v)), 3), "p95": round(float(np.percentile(v, 95)), 3), "max": round(float(max(v)), 3)}
        out[name] = {"move_ms": stat(move), "move_and_paint_ms": stat(paint), "press_ms": round(press, 1), "press_again_ms": round(again, 1),
                     "release_ms": round(release, 1)}
        del c
    return out


# ---- 本物の入力の知らせ（ペンタブレットとマウス）で描く ----
# 上の live は押す・動かす・離すの関数をじかに呼ぶ。下は Qt の入力の知らせ（QTabletEvent・QMouseEvent）を作って
# キャンバスの tabletEvent・mouse*Event へ渡す。筆圧の曲線・手ぶれ補正・入り抜きのように、知らせを受け取る所で掛かる物を測るため
_PEN = None


def _pen_device():
    global _PEN
    if _PEN is None:
        from PySide6.QtGui import QInputDevice, QPointingDevice
        _PEN = QPointingDevice("bench pen", 1, QInputDevice.DeviceType.Stylus, QPointingDevice.PointerType.Pen,
                               QInputDevice.Capability.Position | QInputDevice.Capability.Pressure, 1, 3)
    return _PEN


def _view_pos(c: Canvas, x: float, y: float) -> QPointF:
    return c.viewportTransform().map(QPointF(x, y))


def tablet_live(c: Canvas, pts, pressures, brush: str = "Gペン", size: int = 20, color: str = "#000000"):
    """ペンタブレットの知らせで 1 本の線を描く。離す知らせの筆圧は 0（本物のペンと同じ）"""
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QTabletEvent
    c.set_brush(brush)
    c.size = size
    c.color = QColor(color)
    dev = _pen_device()

    def send(kind, q, pr, buttons):
        v = _view_pos(c, *q)
        c.tabletEvent(QTabletEvent(kind, dev, v, v, float(pr), 0.0, 0.0, 0.0, 0.0, 0.0, Qt.NoModifier, Qt.LeftButton, buttons))
    send(QEvent.TabletPress, pts[0], pressures[0], Qt.LeftButton)
    for q, pr in zip(pts[1:], pressures[1:]):
        send(QEvent.TabletMove, q, pr, Qt.LeftButton)
    send(QEvent.TabletRelease, pts[-1], 0.0, Qt.NoButton)


def mouse_live(c: Canvas, pts, brush: str = "Gペン", size: int = 12, color: str = "#000000"):
    """マウスの知らせで 1 本の線を描く"""
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QMouseEvent
    c.set_brush(brush)
    c.size = size
    c.color = QColor(color)

    def ev(kind, q, button, buttons):
        v = _view_pos(c, *q)
        return QMouseEvent(kind, v, v, v, button, buttons, Qt.NoModifier)
    c.mousePressEvent(ev(QEvent.MouseButtonPress, pts[0], Qt.LeftButton, Qt.LeftButton))
    for q in pts[1:]:
        c.mouseMoveEvent(ev(QEvent.MouseMove, q, Qt.NoButton, Qt.LeftButton))
    c.mouseReleaseEvent(ev(QEvent.MouseButtonRelease, pts[-1], Qt.LeftButton, Qt.NoButton))


def wobble(i: int, amp: float) -> float:
    """決まった揺れ（乱数を使わない）。周期の違う 3 つの波を足し、手のふるえとペンの読み取りのむらに見立てる"""
    return amp * (0.5 * math.sin(i * 1.7) + 0.3 * math.sin(i * 0.61 + 1.0) + 0.2 * math.sin(i * 3.3 + 2.0))


def width_along_x(a: np.ndarray, x0: int, x1: int) -> np.ndarray:
    return a[:, x0:x1].sum(axis=0)


def measure_pressure_curve(size: int = 20) -> dict:
    """筆圧の効き方。ペンタブレットで筆圧を 0 から 1 へ上げた線の、筆圧ごとの太さ（いちばん太い所に対する割合 %）。
    pressure_curve（キャンバスの筆圧の曲線）を変えた値も並べる"""
    xs = [100.0 + 2.0 * i for i in range(201)]
    pr = [i / 200 for i in range(201)]
    out = {}
    for curve in (None, 0.5, 1.0, 2.0):
        c = canvas()
        if curve is not None:
            if not hasattr(c, "pressure_curve"):
                out[f"curve_{curve}"] = "無い"
                continue
            c.pressure_curve = curve
        tablet_live(c, [(x, 300.0) for x in xs], pr, brush="Gペン", size=size)
        w = width_along_x(alpha_of(c.layers[1].image), 0, 800)
        full = float(w[480:495].mean())
        at = {}
        for p in (0.1, 0.25, 0.5, 0.75):
            x = int(100 + 400 * p)
            at[str(p)] = round(100 * float(w[x - 2:x + 3].mean()) / max(full, 1e-9), 1)
        out["default" if curve is None else f"curve_{curve}"] = at
    return out


def measure_pressure_jitter(size: int = 20) -> dict:
    """読み取りのむらのある筆圧（0.5 の前後に ±0.1 の揺れ。2 画素おき）で引いた線の、太さのむら（%）と隣の列との差の最大（画素）"""
    xs = [100.0 + 2.0 * i for i in range(201)]
    pr = [0.5 + wobble(i, 0.1) for i in range(201)]
    c = canvas()
    tablet_live(c, [(x, 300.0) for x in xs], pr, brush="Gペン", size=size)
    w = width_along_x(alpha_of(c.layers[1].image), 160, 460)
    return {"width_cv_pct": round(float(100 * w.std() / max(w.mean(), 1e-9)), 2),
            "width_step_max_px": round(float(np.abs(np.diff(w)).max()), 3)}


def _taper_lengths(w: np.ndarray, x0: int, x1: int) -> dict:
    """線の太さの並び w（x0〜x1 が線）の、入り（始めから太さの 90% に届くまで）と抜き（90% を切ってから終わりまで）の長さ（画素）"""
    seg = w[x0:x1]
    full = float(np.median(seg[len(seg) // 3: 2 * len(seg) // 3]))
    thick = np.flatnonzero(seg >= 0.9 * full)
    if thick.size == 0:
        return {"entry_px": None, "exit_px": None}
    return {"entry_px": int(thick[0]), "exit_px": int(len(seg) - 1 - thick[-1]),
            "start_width_pct": round(100 * float(seg[:3].mean()) / max(full, 1e-9), 1),
            "end_width_pct": round(100 * float(seg[-3:].mean()) / max(full, 1e-9), 1)}


def measure_taper() -> dict:
    """入りと抜き。マウス（筆圧なし）で Gペン・筆ペンを真っすぐ引いた線と、ペンタブレットで筆圧を上げて下げた線"""
    out = {}
    pts = [(100.0 + 5.0 * i, 300.0) for i in range(81)]   # 100〜500
    for brush in ("Gペン", "筆ペン"):
        c = canvas()
        mouse_live(c, pts, brush=brush, size=12)
        w = width_along_x(alpha_of(c.layers[1].image), 0, 800)
        out[f"mouse_{brush}"] = _taper_lengths(w, 100, 501)
    pr = [min(1.0, 4 * min(i, 80 - i) / 80) for i in range(81)]
    c = canvas()
    tablet_live(c, pts, pr, brush="Gペン", size=12)
    w = width_along_x(alpha_of(c.layers[1].image), 0, 800)
    out["tablet_Gペン"] = _taper_lengths(w, 100, 501)
    # ペンタブレットで描いたあとのマウスの線（前のペンの筆圧が残っていないか）
    c = canvas()
    tablet_live(c, pts, [0.6] * len(pts), brush="ペン", size=12)
    c.layers[1].image.fill(0)
    mouse_live(c, pts, brush="筆", size=12)
    w = width_along_x(alpha_of(c.layers[1].image), 0, 800)
    a = alpha_of(c.layers[1].image)[300, 200:400]
    out["mouse_after_tablet_筆"] = {"width_px": round(float(np.median(w[200:400])), 2),
                                    "centre_alpha_pct": round(100 * float(np.median(a)), 1)}
    c = canvas()
    mouse_live(c, pts, brush="筆", size=12)
    w = width_along_x(alpha_of(c.layers[1].image), 0, 800)
    a = alpha_of(c.layers[1].image)[300, 200:400]
    out["mouse_only_筆"] = {"width_px": round(float(np.median(w[200:400])), 2),
                            "centre_alpha_pct": round(100 * float(np.median(a)), 1)}
    return out


def measure_stabilizer() -> dict:
    """手ぶれ補正。揺れ（±3 画素）のある真っすぐな線の中心の揺れ（画素）と、半径 120 の円を、入力の間隔を
    2 画素と 8 画素（ペンタブレットとマウスの速さの違い）で描いたときの縮み（画素）。縮みが間隔で変わると、
    同じ強さでも機械と速さで効きが変わる"""
    out = {}
    for strength in (0, 20, 50):
        row = {}
        c = canvas()
        c.stabilizer = strength
        pts = [(100.0 + 3.0 * i, 300.0 + wobble(i, 3.0)) for i in range(201)]
        mouse_live(c, pts, brush="ペン", size=4)
        a = alpha_of(c.layers[1].image)
        ys = np.arange(a.shape[0])[:, None] + 0.5
        col = a[:, 160:640]
        centre = (col * ys).sum(axis=0) / np.maximum(col.sum(axis=0), 1e-9)
        row["wobble_rms_px"] = round(float(np.sqrt(((centre - 300.0) ** 2).mean())), 3)
        row["end_gap_px"] = round(float(700 - np.flatnonzero(a.max(axis=0) > 0.5).max()), 1)
        for gap in (2.0, 8.0):
            c = canvas()
            c.stabilizer = strength
            n = int(2 * math.pi * 120 / gap)
            ring = [(400 + 120 * math.cos(2 * math.pi * k / n), 300 + 120 * math.sin(2 * math.pi * k / n)) for k in range(n + 1)]
            mouse_live(c, ring, brush="ペン", size=4)
            a = alpha_of(c.layers[1].image)
            yy, xx = np.nonzero(a > 0.5)
            r = np.hypot(xx + 0.5 - 400, yy + 0.5 - 300)
            sel = (np.arctan2(yy + 0.5 - 300, xx + 0.5 - 400) % (2 * math.pi)) > 1.0   # 描き始めの近くは除く
            row[f"ring_shrink_gap{int(gap)}_px"] = round(float(120 - np.median(r[sel])), 2)
        out[f"strength_{strength}"] = row
    return out


def run_tools() -> dict:
    """道具の欄で変えられる物（筆圧の曲線・手ぶれ補正・入り抜き）の測り"""
    return {"pressure_curve": measure_pressure_curve(), "pressure_jitter": measure_pressure_jitter(),
            "taper": measure_taper(), "stabilizer": measure_stabilizer()}


def run(fast: bool = False) -> dict:
    return {"smoothness": measure_smoothness(), "edges": measure_edges(), "spacing": measure_spacing(),
            "pressure": measure_pressure(), "eraser": measure_eraser(), "fill": measure_fill(),
            "view": {"x0.25": measure_view(0.25), "x0.5": measure_view(0.5)}, "speed": measure_speed(fast),
            "tools": run_tools()}


def main(argv: list[str]) -> int:
    fast = "--fast" in argv
    paths = [a for a in argv if not a.startswith("--")]
    result = run_tools() if "--tools" in argv else run(fast)
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if paths:
        with open(paths[0], "w", encoding="utf-8") as f:
            f.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
