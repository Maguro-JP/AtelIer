"""ブラシ。線を「点（ダブ）」の連なりで描く。硬さ・流量・間隔・筆圧で太さと濃さが変わる。

1 本の線は線用の下書き（ストロークの一時の絵）に描き、手を離したときに濃さを掛けてレイヤーへ重ねる。
こうすると 1 本の線の中で点が重なっても濃くなりすぎず、作画ソフトの「不透明度」と同じ振る舞いになる。
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PIL import Image


@dataclass
class Brush:
    name: str
    hardness: float = 1.0        # 1 で縁がくっきり、0 でぼやける
    flow: float = 1.0            # 1 つの点の濃さ。小さいほど重ねて濃くなる
    spacing: float = 0.1         # 点の間隔（太さに対する割合）
    size_pressure: bool = True   # 筆圧で太さが変わる
    opacity_pressure: bool = False   # 筆圧で濃さが変わる
    grain: float = 0.0           # 紙の目（鉛筆のざらつき）。0 で無し
    min_size: float = 0.15       # 筆圧が弱いときの太さの下限（太さに対する割合）
    tip: Image.Image | None = None   # 穂先の画像（素材）。灰色の値がそのまま濃さになる。None なら丸い点
    max_alpha: float = 1.0       # 1 本の線の濃さの上限（水彩のように、1 本では透けて重ねた所だけ濃くなる絵の具）

    def to_dict(self) -> dict:
        # 穂先の画像は辞書にできない（素材ファイルの側で持つ）ので、形だけ返す
        from dataclasses import fields
        return {f.name: getattr(self, f.name) for f in fields(self) if f.name != "tip"}


def brush_from_material(material: dict, base: "Brush | None" = None) -> Brush:
    """読み込んだ素材（materials.load_material の結果）からブラシを作る。
    params のうちブラシの項目だけを土台のブラシに上書きし、穂先の画像を付ける。
    他の道具のブラシ形式を取り込む変換も、素材の辞書を作ればここに差し込める"""
    src = base if base is not None else PRESETS[0]
    b = Brush(name=material.get("name") or src.name, **{k: v for k, v in src.to_dict().items() if k != "name"})
    params = material.get("params") or {}
    for k in ("hardness", "flow", "spacing", "size_pressure", "opacity_pressure", "grain", "min_size", "max_alpha"):
        if k in params:
            setattr(b, k, params[k])
    tip = material.get("tip")
    b.tip = tip if tip is not None else src.tip
    return b


def _flat_tip(size: int = 96) -> Image.Image:
    """平筆（ペンキ）の穂先。横に平たい帯で、帯の中は一様に濃い。帯の上下が塗り跡の平らな縁になる。
    穂先は回らない（stamp の仕組み）ので、平らな縁が効くのは横方向のなぞり。値は私の推測"""
    from PIL import ImageDraw
    img = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(img)
    d.rectangle([0, int(size * 0.31), size - 1, int(size * 0.69)], fill=255)
    return img


def _spray_tip(size: int = 96, seed: int = 20261209) -> Image.Image:
    """スプレーの穂先。点の散布で、中心ほど密に、縁ほどまばらに間引く。点の大きさはばらつかせる。
    種を固定し、描くたびに同じ質になるようにした。値は私の推測"""
    import numpy as np
    from PIL import ImageDraw
    rng = np.random.default_rng(seed)
    img = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(img)
    c = size / 2
    for _ in range(300):
        r = c * math.sqrt(float(rng.random()))
        if float(rng.random()) > 1.0 - (r / c) ** 2:   # 縁ほど間引く
            continue
        a = float(rng.random()) * 2 * math.pi
        x, y = c + r * math.cos(a), c + r * math.sin(a)
        rad = 0.8 + 2.2 * float(rng.random())
        d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=255)
    return img


def _dry_tip(size: int = 48, seed: int = 20261210) -> Image.Image:
    """ドライブラシの穂先。毛の筋（横方向の帯）が不揃いに入り、筋の間と筋の途中が抜ける。
    穂先は描く大きさに縮むので、筋は太めに作らないと縮小で潰れて一様な灰色になる。
    穂先は回らない（stamp の仕組み）ので、筋が効くのは横方向のなぞり。値は私の推測"""
    import numpy as np
    from PIL import ImageDraw
    rng = np.random.default_rng(seed)
    img = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(img)
    y = 0
    while y < size:
        h = int(rng.integers(2, 6))          # 筋の太さ
        gap = int(rng.integers(4, 8))        # 筋と筋の間の抜け
        x = 0
        while x < size:                      # 筋は横にも途切れる
            w = int(rng.integers(size // 3, size))
            d.rectangle([x, y, min(size - 1, x + w), min(size - 1, y + h - 1)], fill=255)
            x += w + int(rng.integers(2, 10))
        y += h + gap
    return img


PRESETS = [
    Brush("ペン", hardness=0.95, flow=1.0, spacing=0.08, size_pressure=True),
    Brush("Gペン", hardness=1.0, flow=1.0, spacing=0.06, size_pressure=True, min_size=0.05),   # 値は私の推測。Gペンは筆圧の下限を小さくし、弱い筆圧で髪の毛ほど細く・強い筆圧で太くなる（入り抜き）
    Brush("鉛筆", hardness=0.8, flow=0.7, spacing=0.12, size_pressure=True, opacity_pressure=True, grain=0.55),
    Brush("筆", hardness=0.6, flow=0.5, spacing=0.06, size_pressure=True, opacity_pressure=True, min_size=0.3),
    Brush("ペンキ", hardness=1.0, flow=1.0, spacing=0.05, size_pressure=True, min_size=0.2, tip=_flat_tip()),   # 値は私の推測。平筆。太く均一で覆う力が強く、平たい穂先で縁が平らになる
    Brush("エアブラシ", hardness=0.0, flow=0.08, spacing=0.05, size_pressure=False, opacity_pressure=True, min_size=1.0),
    Brush("マーカー", hardness=0.9, flow=0.1, spacing=0.08, size_pressure=False, opacity_pressure=True, min_size=1.0),   # 値は私の推測。半透明で重ねて濃くなるのがマーカーの質。1 本の中で点が何度も重なるため、流量を小さくしないと 1 本で真っ黒になる
    Brush("スプレー", hardness=0.0, flow=0.22, spacing=0.09, size_pressure=True, opacity_pressure=True, min_size=0.5, tip=_spray_tip()),   # 値は私の推測。点の散布で描き、重ねるほど濃くなる
    Brush("ドライブラシ", hardness=0.9, flow=0.9, spacing=0.18, size_pressure=True, opacity_pressure=True, grain=0.45, min_size=0.2, tip=_dry_tip()),   # 値は私の推測。毛の筋と紙の目でかすれが出る特殊な筆。筆圧が低いと被覆が欠ける
    # 色鉛筆・細いペン・G ペンは実物の寸法と使い方から決めた（出典は docs/knowledge/tech/2026-12-06-drawing-tools.md）。
    # 色鉛筆: ろうの芯は紙の目に引っかかって薄くざらつき、押すほど濃く少し太くなる（芯は 3.8 mm、削った先は細い）
    Brush("色鉛筆", hardness=0.75, flow=0.55, spacing=0.1, size_pressure=True, opacity_pressure=True, grain=0.7, min_size=0.6),
    # 細いペン（ミリペン・丸ペン）: 決まった太さ（0.2〜0.5 mm）の線が筆圧によらず出る
    Brush("細いペン", hardness=0.95, flow=1.0, spacing=0.06, size_pressure=False, min_size=1.0),
    # G ペン: 筆圧で線の太さが大きく変わる（弱いと 0.1 mm、強いと 1 mm ほど）。濃さは変わらない（インク）
    Brush("G ペン", hardness=0.95, flow=1.0, spacing=0.05, size_pressure=True, min_size=0.1),
    # 水彩の筆: 水で薄めた絵の具は透けて、1 回では薄く、重ねた所だけ濃くなる。縁はやわらかい（穂先は筆と同じ丸筆。
    # 濃さは筆の半分ほど。値は私の推測）。頼みで画材に水彩を指定したときの塗りの道具
    Brush("水彩の筆", hardness=0.4, flow=0.35, spacing=0.05, size_pressure=True, opacity_pressure=True, min_size=0.3,
          max_alpha=0.55),
    Brush("消しゴム", hardness=0.85, flow=1.0, spacing=0.08, size_pressure=False, min_size=1.0),
]


PHASES_SMALL, PHASES_MID = 4, 2   # 点を画素の中のどこに置くかの刻み（1 辺あたり）。小さい点ほど細かくする
MIN_DIAMETER = 0.5                # これより細い点は作らない（弱い筆圧の線が消えないように）
CACHE_BYTES = 96_000_000          # 作り置きの点に使うメモリの上限


def quantize_diameter(diameter: float) -> float:
    """点の太さを作り置きの刻みに丸める。32 画素までは 1/8 画素、それより太い点は太さの 1/128〜1/256 の刻み。
    整数に丸めると、筆圧で太さが 1 画素ずつ段になって見えた"""
    d = max(MIN_DIAMETER, float(diameter))
    step = 0.125 if d < 32 else 2.0 ** math.floor(math.log2(d)) / 256
    return max(MIN_DIAMETER, round(d / step) * step)


def phases_for(diameter: float) -> int:
    """点の位置の端数を何段に分けて作り置きするか。太い点は端数の違いが縁に出にくいので段を減らし、メモリを抑える"""
    return PHASES_SMALL if diameter < 64 else PHASES_MID if diameter < 256 else 1


class Dabs:
    """点の絵を大きさ・硬さ・色・画素の中の位置ごとに作り置きする（同じ点を何度も作らない）。
    濃さは作り置きに入れず、置くときに掛ける（筆圧で濃さの変わる筆が、濃さの段ごとに点を作り直さないように）"""

    def __init__(self):
        self.cache: dict = {}
        self.bytes = 0

    def tip(self, diameter: float, hardness: float, color: QColor, grain: float, x: float, y: float) -> tuple[QImage, int, int]:
        """絵の座標 (x, y) を中心にした点の絵と、それを置く左上の画素（整数）を返す。
        点の中心を画素の境目に丸めず、端数ごとの絵を使う。丸めると、斜めの線や曲線の縁が 1 画素の階段になった"""
        d = quantize_diameter(diameter)
        n = phases_for(d)
        ix, iy = math.floor(x), math.floor(y)
        kx, ky = int(round((x - ix) * n)), int(round((y - iy) * n))
        if kx == n:
            ix, kx = ix + 1, 0
        if ky == n:
            iy, ky = iy + 1, 0
        key = (d, round(hardness, 2), color.rgb(), round(grain, 2), n, kx, ky)
        img = self.cache.get(key)
        side = int(math.ceil(d)) + 3
        mid = side // 2
        if img is None:
            img = self._make(d, hardness, color, grain, side, mid + kx / n, mid + ky / n)
            if self.bytes > CACHE_BYTES:
                self.cache.clear()
                self.bytes = 0
            self.cache[key] = img
            self.bytes += side * side * 4
        return img, ix - mid, iy - mid

    def tip_dab(self, diameter: float, tip: Image.Image, color: QColor, grain: float, x: float, y: float) -> tuple[QImage, int, int]:
        """穂先の画像から点を作る。穂先の灰色の値がそのまま点の濃さになる（硬さは穂先の形が決める）。
        置き方は tip() と同じ（絵の座標 (x, y) が中心、端数ごとの位置）。濃さは作り置きに入れず置くときに掛ける"""
        d = quantize_diameter(diameter)
        n = phases_for(d)
        ix, iy = math.floor(x), math.floor(y)
        kx, ky = int(round((x - ix) * n)), int(round((y - iy) * n))
        if kx == n:
            ix, kx = ix + 1, 0
        if ky == n:
            iy, ky = iy + 1, 0
        key = ("tip", d, hash(tip.tobytes()), tip.size, color.rgb(), round(grain, 2), n, kx, ky)
        img = self.cache.get(key)
        side = int(math.ceil(d)) + 3
        mid = side // 2
        if img is None:
            import numpy as np
            canvas = Image.new("L", (side, side), 0)
            t = tip.convert("L")
            dd = max(1, int(round(d)))
            if t.size != (dd, dd):
                t = t.resize((dd, dd), Image.LANCZOS)
            canvas.paste(t, (int(round(mid + kx / n - dd / 2)), int(round(mid + ky / n - dd / 2))))
            alpha = np.asarray(canvas).astype(np.float32) / 255.0
            if grain > 0 and d > 2:
                hit = np.random.default_rng(side).random(alpha.shape) < grain * 0.5
                alpha[hit] *= 1 - grain
            img = QImage(side, side, QImage.Format_ARGB32_Premultiplied)
            buf = np.frombuffer(img.bits(), np.uint8).reshape(side, img.bytesPerLine() // 4, 4)
            buf[:, :side, 0] = np.rint(alpha * color.blue())
            buf[:, :side, 1] = np.rint(alpha * color.green())
            buf[:, :side, 2] = np.rint(alpha * color.red())
            buf[:, :side, 3] = np.rint(alpha * 255)
            if self.bytes > CACHE_BYTES:
                self.cache.clear()
                self.bytes = 0
            self.cache[key] = img
            self.bytes += side * side * 4
        return img, ix - mid, iy - mid

    @staticmethod
    def _make(d: float, hardness: float, color: QColor, grain: float, side: int, cx: float, cy: float) -> QImage:
        """点の絵を作る。芯（半径の hardness 倍まで）は濃さ 1、そこから縁へ真っすぐ薄くなる丸。
        濃さは画素の中を細かく分けた平均で決める。絵の部品の放射グラデーションで描くと、細い点（1〜3 画素）は
        中心の端数で面積が 0〜8 割まで変わり、細い線が途切れたり太さがむらになったりした"""
        import numpy as np
        r = d / 2
        sub = 4 if d <= 16 else 2 if d <= 64 else 1
        ramp = max(r * (1.0 - max(0.0, min(1.0, hardness))), 1.0 / sub)   # 縁の薄くなる幅（細かく分けた 1 つより狭くしない）
        mid = r * (1.0 + max(0.0, min(1.0, hardness))) / 2                # 濃さが半分になる半径
        at = (np.arange(side * sub) + 0.5) / sub
        rho = np.hypot((at - cx)[None, :], (at - cy)[:, None])
        alpha = np.clip((mid - rho) / ramp + 0.5, 0.0, 1.0)
        if sub > 1:
            alpha = alpha.reshape(side, sub, side, sub).mean(axis=(1, 3))
        if grain > 0 and d > 2:
            # 紙の目: 点のいくつかの画素を薄くして、鉛筆のようなざらつきを出す
            hit = np.random.default_rng(side).random(alpha.shape) < grain * 0.5
            alpha[hit] *= 1 - grain
        img = QImage(side, side, QImage.Format_ARGB32_Premultiplied)
        buf = np.frombuffer(img.bits(), np.uint8).reshape(side, img.bytesPerLine() // 4, 4)
        # 前乗算の色（青・緑・赤・濃さの順）
        buf[:, :side, 0] = np.rint(alpha * color.blue())
        buf[:, :side, 1] = np.rint(alpha * color.green())
        buf[:, :side, 2] = np.rint(alpha * color.red())
        buf[:, :side, 3] = np.rint(alpha * 255)
        return img


def stamp(target: QImage, brush: Brush, dabs: Dabs, a: QPointF, b: QPointF, size: float, color: QColor,
          pressure: float, carry: float, erase: bool = False, pressure_from: float | None = None) -> tuple[QRectF, float]:
    """a から b まで点を並べて描く。carry は前の区切りから持ち越した距離（間隔をそろえるため）。描いた四角と次の carry を返す。
    pressure_from を渡すと、a での筆圧 pressure_from から b での筆圧 pressure へ、点ごとになめらかに変える
    （区切りごとに同じ筆圧で描くと、太さと濃さが区切りの境で段になった）"""
    p0 = pressure if pressure_from is None else pressure_from
    dx, dy = b.x() - a.x(), b.y() - a.y()
    dist = math.hypot(dx, dy)
    p = QPainter(target)
    if erase:
        p.setCompositionMode(QPainter.CompositionMode_DestinationOut)
    widest = 0.0

    def put(x: float, y: float, pr: float) -> float:
        nonlocal widest
        psize = size * (max(brush.min_size, pr) if brush.size_pressure else 1.0)
        if brush.tip is not None:
            img, ox, oy = dabs.tip_dab(psize, brush.tip, color, brush.grain, x, y)
        else:
            img, ox, oy = dabs.tip(psize, brush.hardness, color, brush.grain, x, y)
        p.setOpacity(max(0.0, min(1.0, brush.flow * (max(0.05, pr) if brush.opacity_pressure else 1.0))))
        p.drawImage(ox, oy, img)
        widest = max(widest, img.width())
        return max(0.5, psize * brush.spacing)

    t = carry
    if dist == 0:
        t = put(a.x(), a.y(), pressure)
    while t <= dist:
        k = t / dist
        t += put(a.x() + dx * k, a.y() + dy * k, p0 + (pressure - p0) * k)
    p.end()
    pad = widest / 2 + 2
    return QRectF(a, b).normalized().adjusted(-pad, -pad, pad, pad), t - dist


# ---- 紙の目（鉛筆・色鉛筆のざらつき） ----
# 鉛筆の芯（黒鉛）や色鉛筆の芯（ろう）は、紙の凸の所にだけ付き、凹の所は白く残る。凹凸は紙に付いた物なので、
# 点ごとに乱数で薄くしても（Dabs._make の grain）、点が 1 本の線の中で何十回も重なると平均されて消え、なめらかな線になった。
# そこで紙の凹凸を絵の座標で 1 枚の模様として持ち、1 本の線の濃さの上限をその場所の紙の高さで決める（同じ場所は何度なぞっても
# 同じ凹が白く残る）。上限は筆圧によらず場所だけで決める（筆圧で上限を変えると、同じ線の前に置いた所まで薄くなり、
# 道具の先から離れた所の見え方が変わった）。
TOOTH_SIDE = 128     # 紙の凹凸の模様の 1 辺（画素）。絵の上に敷き詰める
_TOOTH = None


def paper_tooth():
    """紙の高さ（0〜1）の模様（TOOTH_SIDE の正方形、float32）。種は決めてあり、毎回同じ紙になる"""
    global _TOOTH
    if _TOOTH is None:
        import numpy as np
        rng = np.random.default_rng(20261206)
        n = rng.random((TOOTH_SIDE, TOOTH_SIDE)).astype(np.float32)
        # 紙の繊維の粒（1〜2 画素）にする: 隣とならし、横に少し長い粒にする（画用紙の目）
        sm = (n + 0.6 * np.roll(n, 1, 1) + 0.6 * np.roll(n, -1, 1) + 0.3 * np.roll(n, 1, 0) + 0.3 * np.roll(n, -1, 0)) / 2.8
        lo, hi = float(sm.min()), float(sm.max())
        _TOOTH = (sm - lo) / max(1e-6, hi - lo)
    return _TOOTH


def tooth_cap(x0: int, y0: int, w: int, h: int, grain: float):
    """絵の (x0, y0) から幅 w・高さ h の所の、1 本の線の濃さの上限（0〜1、float32 の (h, w)）。
    紙の凸（高さ 1）は 1、凹（高さ 0）は 1 - 0.7·grain まで"""
    import numpy as np
    t = paper_tooth()
    ys = (np.arange(y0, y0 + h) % TOOTH_SIDE)[:, None]
    xs = (np.arange(x0, x0 + w) % TOOTH_SIDE)[None, :]
    depth = np.clip((0.8 - t[ys, xs]) / 0.6, 0.0, 1.0)          # 凹の深さ（凸の上の方は 0）
    return np.clip(1.0 - 0.7 * float(grain) * depth, 0.0, 1.0).astype(np.float32)


def apply_tooth(target: QImage, rect: QRectF, grain: float, ceiling: float = 1.0):
    """線用の下書き target（前乗算の ARGB32）の rect の中で、濃さを紙の目の上限（と ceiling）で抑える（色も同じ割合で抑える）。
    上限は場所だけで決まるので、何度掛けても、もう上限の下にある画素（前に置いた所）は変わらない"""
    import numpy as np
    if grain <= 0 and ceiling >= 1.0:
        return
    r = rect.toAlignedRect().intersected(target.rect())
    if r.isEmpty():
        return
    bpl = target.bytesPerLine() // 4
    buf = np.frombuffer(target.bits(), np.uint8).reshape(target.height(), bpl, 4)
    view = buf[r.top():r.bottom() + 1, r.left():r.right() + 1]
    a = view[..., 3].astype(np.float32)
    cap = tooth_cap(r.left(), r.top(), r.width(), r.height(), max(0.0, grain)) * (255.0 * min(1.0, ceiling))
    over = a > cap + 0.5
    if not over.any():
        return
    k = np.where(over, cap / np.maximum(a, 1.0), 1.0)[..., None]
    view[...] = np.where(over[..., None], np.rint(view * k), view).astype(np.uint8)
