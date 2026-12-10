"""描くための道具: ブラシ・色・柄・図形。

AI（Pro モードの工程）が、模型の描き直しだけに頼らず、道具の機能で描くための
決まった描き方をする道具一式。どれも純粋な加工で、同じ入力には同じ結果を返し、
新しい物を勝手に足したり消したりはしない。使う側（工程）が「どこに・何色で」を決め、
道具は「どう描くか」だけを引き受ける。

道具の一覧は TOOLS（名前 → 説明と関数）。工程や将来の計画側は tool_list() で
使える道具を数えられる。
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

BRUSHES = ("pen", "gpen", "pencil", "watercolor", "paint", "spray", "drybrush")
PATTERNS = ("dots", "stripes", "diagonal", "check", "halftone")


def _overlay(image):
    return Image.new("RGBA", image.size, (0, 0, 0, 0))


def _path_points(points, steps_per_unit=2.0):
    """点の並びを、区間ごとに細かく割った点の並びにする（線が点の間をまっすぐつなぐ）。
    点の3つ目に筆圧（0〜1）があれば一緒に割る。無ければ 1.0 として扱う。
    返すのは (x, y, 筆圧) の並び"""
    pts = []
    for pt in points:
        p = float(pt[2]) if len(pt) > 2 else 1.0
        pts.append((float(pt[0]), float(pt[1]), min(1.0, max(0.0, p))))
    if len(pts) < 2:
        return pts
    out = [pts[0]]
    for (x0, y0, p0), (x1, y1, p1) in zip(pts, pts[1:]):
        dist = max(abs(x1 - x0), abs(y1 - y0))
        n = max(2, int(dist * steps_per_unit))
        for j in range(1, n + 1):
            out.append((x0 + (x1 - x0) * j / n, y0 + (y1 - y0) * j / n,
                        p0 + (p1 - p0) * j / n))
    return out


def _brush_profile(kind, t, pressure=1.0):
    """線の位置 t（0〜1）と筆圧での太さの倍率。
    gpen: 入りと抜きで細く、真ん中で太い。筆圧が低いほど全体に細い。
    paint: ペンより太い（面を覆う）。spray: 散布の広がり（筆圧で広がる）。
    drybrush: 筆圧が低いほど細く、付きも欠ける（付き方は stroke 側）"""
    p = min(1.0, max(0.0, pressure))
    if kind == "gpen":
        taper = float(np.sin(np.pi * min(1.0, max(0.0, t))) ** 0.7) * 0.85 + 0.15
        return taper * (0.3 + 0.7 * p)
    if kind == "paint":
        return 1.5 * (0.8 + 0.2 * p)
    if kind == "spray":
        return 0.5 + 0.5 * p
    if kind == "drybrush":
        return 0.6 + 0.4 * p
    return 1.0


def _tip_dab(tip, d, color, alpha, cache):
    """穂先の画像を直径 d の点（RGBA）にする。穂先の灰色の値がそのまま濃さになる。
    同じ大きさ・濃さの点は作り置きする"""
    key = (d, alpha)
    dab = cache.get(key)
    if dab is None:
        t = tip.convert("L")
        if t.size != (d, d):
            t = t.resize((d, d), Image.LANCZOS)
        dens = np.asarray(t).astype(np.float32) / 255.0
        arr = np.zeros((d, d, 4), np.uint8)
        arr[..., 0], arr[..., 1], arr[..., 2] = color
        arr[..., 3] = np.clip(dens * alpha, 0, 255).astype(np.uint8)
        dab = Image.fromarray(arr, "RGBA")
        cache[key] = dab
    return dab


def _stamp_tip(ov, x, y, r, color, alpha, tip, cache):
    """穂先の点を (x, y) に重ねる（楕円の代わりに穂先の形で打つ）"""
    d = max(1, int(round(2 * r)))
    dab = _tip_dab(tip, d, color, alpha, cache)
    x0, y0 = int(round(x - d / 2)), int(round(y - d / 2))
    region = ov.crop((x0, y0, x0 + d, y0 + d))
    region.alpha_composite(dab)
    ov.paste(region, (x0, y0))


def stroke(image, points, color=(30, 30, 30), width=3, kind="pen", seed=0, tip=None, material=None):
    """ブラシで線を引く。points は [(x, y), ...]（3つ目に筆圧 0〜1 を付けられる）。
    kind は BRUSHES のどれか。筆圧とサイズ（width）は全ての筆に効く。
    pen: 均一な太さ。gpen: 入り抜きと膨らみのある太さ（筆圧でも変わる）。
    pencil: 薄くざらついた線。watercolor: 透明で縁の濃い線（塗りの輪郭向き）。
    paint: 太く均一で不透明な塗り跡（面を覆う向き）。
    spray: 点の散布。筆圧とサイズで密度と広がりが変わり、重ねると濃くなる。
    drybrush: かすれのある跡。筆圧が低いほど被覆が欠ける。
    色は (r, g, b)。spray と drybrush は穂先（tip）を使わない。
    tip に穂先の画像（灰色の値が濃さ）を渡すと、丸い点の代わりに穂先の形で打つ。
    material に読み込んだ素材（materials.load_material の結果）を渡すと、その穂先を使う"""
    if kind not in BRUSHES:
        raise ValueError(f"知らないブラシです: {kind}")
    if tip is None and material is not None:
        tip = material.get("tip")
    if len(points) < 2 or width <= 0:
        return image
    ov = _overlay(image)
    dr = ImageDraw.Draw(ov)
    dense = _path_points(points)
    n = len(dense)
    rng = np.random.default_rng(seed)
    cache: dict = {}
    dry = {"block": -1, "on": None}   # drybrush の毛束の付き（区間ごとに決める）
    for j, (x, y, p) in enumerate(dense):
        t = j / max(1, n - 1)
        r = max(0.4, width * _brush_profile(kind, t, p) / 2)
        if kind == "spray":
            # スプレー: 半径 R の中に点を散布する。筆圧で粒の数と広がりが変わり、
            # 重なった所から濃くなる（決まった種でばらまく）
            big_r = max(1.0, width * _brush_profile(kind, t, p))
            grains = int(round(3 + 9 * p))
            rad = max(0.5, width * 0.07)
            for _ in range(grains):
                rr = big_r * float(np.sqrt(rng.random()))
                th = float(rng.random()) * 2 * np.pi
                sx, sy = x + rr * np.cos(th), y + rr * np.sin(th)
                dr.ellipse([sx - rad, sy - rad, sx + rad, sy + rad], fill=color + (60,))
        elif kind == "drybrush":
            # 特殊な筆（かすれ）: 穂先を毛束に分け、区間ごとに付く束が決まる。
            # 筆圧が低いほど付く束が減って被覆が欠ける。付き外れは区間の中で
            # 変わらないので、流れの方向に筋になる
            block = j // 5
            if block != dry["block"]:
                prob = 0.1 + 0.9 * p
                dry["on"] = [bool(rng.random() < prob) for _ in range(7)]
                dry["block"] = block
            (x0, y0, _), (x1, y1, _) = dense[max(0, j - 1)], dense[min(n - 1, j + 1)]
            dx, dy = x1 - x0, y1 - y0
            ln = max(1e-6, float(np.hypot(dx, dy)))
            nx, ny = -dy / ln, dx / ln
            rb = max(0.4, r * 0.16)
            for b, on in enumerate(dry["on"]):
                if not on:
                    continue
                off = (b / 6 - 0.5) * 2 * r * 0.85
                cx, cy = x + nx * off, y + ny * off
                dr.ellipse([cx - rb, cy - rb, cx + rb, cy + rb], fill=color + (255,))
        elif kind == "pencil":
            # 鉛筆: 薄い芯で何度か撫でた質感（決まった種でずらす）
            for _ in range(3):
                dx, dy = rng.normal(0, r * 0.35, 2)
                if tip is not None:
                    _stamp_tip(ov, x + dx, y + dy, r, color, 70, tip, cache)
                else:
                    dr.ellipse([x - r + dx, y - r + dy, x + r + dx, y + r + dy],
                               fill=color + (70,))
        elif kind == "watercolor":
            if tip is not None:
                _stamp_tip(ov, x, y, r, color, 60, tip, cache)
            else:
                dr.ellipse([x - r, y - r, x + r, y + r], fill=color + (60,))
        elif tip is not None:
            _stamp_tip(ov, x, y, r, color, 255, tip, cache)
        else:
            dr.ellipse([x - r, y - r, x + r, y + r], fill=color + (255,))
    if kind == "watercolor":
        # 水彩: 内側をもう一度薄く撫でて、縁だけ濃く残す
        for j, (x, y, p) in enumerate(dense):
            t = j / max(1, n - 1)
            r = max(0.3, width * _brush_profile(kind, t, p) / 2 * 0.55)
            if tip is not None:
                _stamp_tip(ov, x, y, r, color, 40, tip, cache)
            else:
                dr.ellipse([x - r, y - r, x + r, y + r], fill=color + (40,))
    base = image.convert("RGBA")
    base.alpha_composite(ov)
    return base.convert(image.mode if image.mode in ("RGB", "L") else "RGB")


def draw_line(image, p0, p1, color=(30, 30, 30), width=3, kind="pen", tip=None, material=None):
    """図形: 直線（ブラシで引く）"""
    return stroke(image, [p0, p1], color=color, width=width, kind=kind, tip=tip, material=material)


def draw_curve(image, points, color=(30, 30, 30), width=3, kind="pen", tip=None, material=None):
    """図形: 曲線。点の並びを Catmull-Rom 補間でなめらかにつないでブラシで引く"""
    pts = [(float(x), float(y)) for x, y in points]
    if len(pts) < 2:
        return image
    ext = [pts[0]] + pts + [pts[-1]]
    curve = []
    for i in range(len(ext) - 3):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        for j in range(12):
            t = j / 12
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            curve.append((x, y))
    curve.append(pts[-1])
    return stroke(image, curve, color=color, width=width, kind=kind, tip=tip, material=material)


def draw_circle(image, center, radius, color=(30, 30, 30), width=3, fill=None, kind="pen"):
    """図形: 円。fill を色にすると中を塗る。輪郭はブラシで引く"""
    cx, cy = center
    if fill is not None:
        ov = _overlay(image)
        ImageDraw.Draw(ov).ellipse([cx - radius, cy - radius, cx + radius, cy + radius],
                                   fill=fill + (255,))
        base = image.convert("RGBA")
        base.alpha_composite(ov)
        image = base.convert(image.mode if image.mode in ("RGB", "L") else "RGB")
    if width > 0:
        ring = [(cx + radius * float(np.cos(a)), cy + radius * float(np.sin(a)))
                for a in np.linspace(0, 2 * np.pi, max(24, int(radius * 4)))]
        image = stroke(image, ring + [ring[0]], color=color, width=width, kind=kind)
    return image


def _mask_array(mask):
    return np.asarray(mask.convert("L")) > 0


def fill_region(image, mask, color):
    """色: 囲み（L の絵）の中をベタ塗りする"""
    m = _mask_array(mask)
    a = np.asarray(image.convert("RGB")).astype(float)
    a[m] = np.array(color, dtype=float)
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"))


def paint_field(image, coverage, pigment):
    """塗り: 部位のマスクに沿って RGB の色面を置く。輪郭の被覆率を保つ。"""
    field = np.asarray(pigment)
    if field.shape != (image.height, image.width, 3) or coverage.size != image.size:
        raise ValueError("paint field and coverage must match the drawing")
    if field.dtype != np.uint8:
        raise ValueError("paint field must contain byte RGB pigment values")
    return Image.composite(Image.fromarray(field), image.convert("RGB"), coverage.convert("L"))


def gradient_fill(image, mask, color_top, color_bottom, horizontal=False):
    """色: 囲みの中をグラデーションで塗る（縦、または横）"""
    m = _mask_array(mask)
    h, w = m.shape
    if horizontal:
        t = np.tile((np.arange(w, dtype=float) / max(1, w - 1))[None, :], (h, 1))
    else:
        t = np.tile((np.arange(h, dtype=float) / max(1, h - 1))[:, None], (1, w))
    top = np.array(color_top, dtype=float)
    bot = np.array(color_bottom, dtype=float)
    grad = top[None, None, :] * (1 - t[..., None]) + bot[None, None, :] * t[..., None]
    a = np.asarray(image.convert("RGB")).astype(float)
    a[m] = grad[m]
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"))


def tint(image, mask, color, strength=0.35):
    """色: 囲みの中の明るさを保ったまま、色味を指定の色へ寄せる"""
    m = _mask_array(mask)
    a = np.asarray(image.convert("RGB")).astype(float)
    lum = (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2])[..., None]
    c = np.array(color, dtype=float)
    c_lum = 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]
    shaded = c[None, None, :] * (lum / max(1.0, c_lum))
    out = a * (1 - strength) + shaded * strength
    a[m] = out[m]
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"))


def pattern_fill(image, mask, kind="dots", fg=(60, 60, 60), bg=None, scale=12):
    """柄: 囲みの中を柄で塗る。kind は PATTERNS のどれか。
    dots: 水玉。stripes: 横の縞。diagonal: 斜めの縞。check: チェック。
    halftone: 網点（下の絵の明るさで点の大きさが変わる。bg は使わない）。
    bg を None にすると、柄の地は元の絵のまま（fg だけを重ねる）"""
    if kind not in PATTERNS:
        raise ValueError(f"知らない柄です: {kind}")
    m = _mask_array(mask)
    a = np.asarray(image.convert("RGB")).astype(float)
    h, w = m.shape
    yy, xx = np.mgrid[0:h, 0:w]
    s = max(2, int(scale))
    if kind == "dots":
        cx = (xx % s) - s / 2
        cy = (yy % s) - s / 2
        on = (cx * cx + cy * cy) <= (s * 0.28) ** 2
    elif kind == "stripes":
        on = (yy % s) < s / 2
    elif kind == "diagonal":
        on = ((xx + yy) % s) < s / 2
    elif kind == "check":
        on = ((xx // s) + (yy // s)) % 2 == 0
    else:  # halftone: 下の絵が暗い所ほど大きな点
        lum = (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]) / 255.0
        cx = (xx % s) - s / 2
        cy = (yy % s) - s / 2
        r = (1.0 - lum) * s * 0.45
        on = (cx * cx + cy * cy) <= r * r
    if bg is not None:
        a[m] = np.array(bg, dtype=float)
    a[m & on] = np.array(fg, dtype=float)
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"))


def pattern_image_fill(image, mask, pattern=None, material=None, scale=None):
    """柄: 囲みの中を、画像の柄をタイル状に敷いて塗る。pattern は柄の画像（PIL）。
    material に読み込んだ素材（materials.load_material の結果）を渡すと、その柄を使う。
    scale を渡すと、タイルをその大きさ（正方形）に伸縮してから敷く。
    柄は原点から繰り返すので、materials.pattern_from_image で作ったタイルなら継ぎ目が出ない"""
    if pattern is None and material is not None:
        pattern = material.get("pattern")
    if pattern is None:
        raise ValueError("柄の画像がありません")
    tile = pattern.convert("RGB")
    if scale:
        s = max(2, int(scale))
        tile = tile.resize((s, s), Image.LANCZOS)
    m = _mask_array(mask)
    a = np.asarray(image.convert("RGB")).astype(float)
    h, w = m.shape
    ta = np.asarray(tile).astype(float)
    th, tw = ta.shape[:2]
    tiled = np.tile(ta, (h // th + 1, w // tw + 1, 1))[:h, :w]
    a[m] = tiled[m]
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"))


def material_texture(image, mask, *, material, count=16, density=35, angle=0, seed=7, protect_ink=True):
    """選択範囲にだけ、線や明暗と独立した素材の細かい質感を掛ける。"""
    from atelier.paint.material_texture import apply
    return apply(image, mask, material=material, count=count, density=density, angle=angle,
                 seed=seed, protect_ink=protect_ink)


TOOLS = {
    "stroke": ("ブラシで線を引く（pen/gpen/pencil/watercolor/paint/spray/drybrush）", stroke),
    "draw_line": ("直線を引く", draw_line),
    "draw_curve": ("曲線を引く", draw_curve),
    "draw_circle": ("円を描く", draw_circle),
    "fill_region": ("囲みの中をベタ塗りする", fill_region),
    "gradient_fill": ("囲みの中をグラデーションで塗る", gradient_fill),
    "tint": ("囲みの中の色味を寄せる", tint),
    "pattern_fill": ("囲みの中を柄で塗る（水玉・縞・チェック・網点）", pattern_fill),
    "material_texture": ("選択範囲に素材の質感（布、革、木、金属、陶器、石、ガラス、紙）。数と濃度は独立", material_texture),
    "pattern_image_fill": ("囲みの中を画像の柄で塗る（素材の柄をタイル状に敷く）", pattern_image_fill),
}


def tool_list():
    """使える道具の一覧（名前と説明）。AI が道具を選ぶときに見る"""
    return [(name, desc) for name, (desc, _fn) in TOOLS.items()]


def apply(name, image, **kw):
    """名前で道具を使う。知らない名前は ValueError"""
    if name not in TOOLS:
        raise ValueError(f"知らない道具です: {name}")
    return TOOLS[name][1](image, **kw)
