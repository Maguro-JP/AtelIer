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
    size_curve: float = 1.0      # 筆圧と太さの曲がり（太さ = 筆圧 ** size_curve）。1 より大きいと、強く押すまで開かない硬いペン先（丸ペン）
    tip: Image.Image | None = None   # 穂先の画像（素材）。灰色の値がそのまま濃さになる。None なら丸い点
    max_alpha: float = 1.0       # 1 本の線の濃さの上限（水彩のように、1 本では透けて重ねた所だけ濃くなる絵の具）
    # ---- 画材の性質（docs/knowledge/tech/brush-media.md）。値はどれも私の推測 ----
    role: str = ""               # ブラシの欄のツールチップに出す役目と特徴（1〜2 行）
    blend: str = "normal"        # 1 本の線をレイヤーへ重ねる式。multiply は透明な色の掛け算（下の色が透け、重ねた所が濃くなる）
    wash: bool = False           # 1 本の線の中では濃さを足さず、いちばん濃い点の濃さにする（線の中が均一で、別の線を重ねた所だけ濃い）
    wet_edge: float = 0.0        # 乾くとき縁に色が溜まる強さ（水彩の wet-on-dry）。手を離したときに掛ける
    granulation: float = 0.0     # 顔料が紙の凹に溜まる粒の強さ（水彩）。紙の目の模様の凹ほど濃い
    dry_out: float = 0.0         # 筆の水分が尽きるまでの線の長さ（太さの何倍か）。0 は尽きない。尽きるほど薄く、紙の凸だけに付いてかすれる
    pickup: float = 0.0          # 塗り込み: レイヤーの下の色を筆に取り込んで混ぜる強さ（筆）
    taper: float = 0.0           # 入り: 描き始めから太さの何倍の長さで細い先から太くなるか（Gペン）
    crisp: bool = False          # 細い点でも芯を真っ黒にする（細いペン。1〜2 画素の線が灰色にぼけない）
    mix: float = 0.0             # 馴染ませ: 筆に取った色を、なぞった所の色と混ぜる強さ。0 より大きいと、色を置かずにレイヤーの色を混ぜる道具になる
    coarse: bool = False         # 紙の目を粗い粒（水彩の粒と同じ 2 倍の模様）で効かせる（木炭・パステルの粉が紙の凸に乗る粗さ）
    smear: float = 0.0           # なぞった所の、前に描いた粉を筆の進む向きへ引きずる強さ（木炭）。人の手の線だけ
    layer_cap: float = 0.0       # 重ねても濃くならない上限（硬い鉛筆の頭打ち）。0 は上限なし。1 本の線がレイヤーをこの濃さより上げない
    dry_fade: float = 1.0        # 水やインクが尽きたとき薄くなる割合（1 は水彩のように薄まる、0 に近いほど濃さを保って紙の凸だけに残る＝かすれ）

    def copy(self) -> "Brush":
        """同じ値のブラシ（穂先の画像も持つ）。to_dict から作り直すと穂先が落ちる"""
        from dataclasses import replace
        return replace(self)

    def to_dict(self) -> dict:
        # 穂先の画像は辞書にできない（素材ファイルの側で持つ）ので、形だけ返す
        from dataclasses import fields
        return {f.name: getattr(self, f.name) for f in fields(self) if f.name != "tip"}


def pressure_width(brush, pr: float) -> float:
    """筆圧 pr のときの太さの割合（太さに掛ける）。人の手の線・AI の線・筆の再生で同じ式にする"""
    if not brush.size_pressure:
        return 1.0
    return max(brush.min_size, max(0.0, pr) ** getattr(brush, "size_curve", 1.0))


def brush_from_material(material: dict, base: "Brush | None" = None) -> Brush:
    """読み込んだ素材（materials.load_material の結果）からブラシを作る。
    params のうちブラシの項目だけを土台のブラシに上書きし、穂先の画像を付ける。
    他の道具のブラシ形式を取り込む変換も、素材の辞書を作ればここに差し込める"""
    src = base if base is not None else PRESETS[0]
    b = Brush(name=material.get("name") or src.name, **{k: v for k, v in src.to_dict().items() if k != "name"})
    params = material.get("params") or {}
    for k in ("hardness", "flow", "spacing", "size_pressure", "opacity_pressure", "grain", "min_size", "size_curve", "max_alpha",
              "blend", "wash", "wet_edge", "granulation", "dry_out", "pickup", "taper", "crisp", "mix",
              "coarse", "smear", "layer_cap", "dry_fade"):
        if k in params:
            setattr(b, k, params[k])
    tip = material.get("tip")
    b.tip = tip if tip is not None else src.tip
    return b


def _flat_tip(size: int = 96) -> Image.Image:
    """平筆（ペンキ）の穂先。横に平たい帯で、帯の中は一様に濃い。帯の上下が塗り跡の平らな縁になる。
    穂先は回らない（stamp の仕組み）ので、平らな縁が効くのは横方向のなぞり。
    帯の高さは幅の 56%。4 割だと横に引いた線が細いペンほどになり、覆う塗りに使えなかった。値は私の推測"""
    from PIL import ImageDraw
    img = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(img)
    d.rectangle([0, int(size * 0.22), size - 1, int(size * 0.78)], fill=255)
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


# 各ブラシは実在の画材の性質に合わせて、そのブラシにしか出せない描き味と役目を持たせた（根拠は
# docs/knowledge/tech/brush-media.md と docs/knowledge/tech/2026-12-06-drawing-tools.md）。数値はどれも私の推測。
# 名前は変えない（AI の描く工程が名前で道具を選ぶ: tool_ops.BRUSH_OF、stroke_render.BRUSH_OF、brush_reveal）
PRESETS = [
    # ペン（サインペン・つけペンの硬いペン先）: 筆圧で太さが少しだけ変わる（7 割〜1 倍）。描き始めは少し細く入り、
    # 筆圧を抜くと細く抜ける（docs/knowledge/tech/2026-12-20-pressure-all-tools.md）
    Brush("ペン", hardness=0.9, flow=1.0, spacing=0.08, size_pressure=True, min_size=0.7, taper=0.6,
          role="普段使いの線画用。筆圧で太さが少し変わり、入りと抜きが付く。"),
    # Gペン: 柔らかいペン先が開いて、筆圧で髪の毛ほどから太い線まで変わる。描き始めは細い先から太くなる（入り）
    Brush("Gペン", hardness=1.0, flow=1.0, spacing=0.06, size_pressure=True, min_size=0.05, taper=1.2,
          role="入り抜きと強弱のある主線（清書）用。描き始めは細く入り、筆圧で細い線から太い線まで変わる。"),
    # 鉛筆: 黒鉛は紙の凸にだけ付き、凹が白く残る。押すほど濃い
    Brush("鉛筆", hardness=0.8, flow=0.7, spacing=0.12, size_pressure=True, opacity_pressure=True, grain=0.55,
          role="下描き・ラフ画用。紙の目が白く残るざらつき。押すほど濃い。"),
    # 筆（油彩・アクリルの丸筆）: 塗った先の色を筆に取り込み、混ぜながら塗り込む
    # 穂先がとがった丸筆は、軽く触れると穂先だけの細い線、押すと腹まで付いた太い線になる（太さ 0.12〜1 倍）
    Brush("筆", hardness=0.6, flow=0.5, spacing=0.06, size_pressure=True, opacity_pressure=True, min_size=0.12, pickup=0.35,
          role="塗り込み用。下に塗った色を筆に取り込み、混ぜながら塗る。"),
    # ペンキ（ガッシュ・平筆）: 顔料が多く不透明で、下の色を覆い隠す。平たい穂先で縁が平ら
    Brush("ペンキ", hardness=1.0, flow=1.0, spacing=0.05, size_pressure=True, min_size=0.2, tip=_flat_tip(),
          role="覆う塗り用。不透明で下の色を隠す。平筆の平らな縁で面を塗る。"),
    # エアブラシ: 霧で縁が無く、同じ所に吹くほど少しずつ濃くなる
    Brush("エアブラシ", hardness=0.0, flow=0.08, spacing=0.05, size_pressure=False, opacity_pressure=True, min_size=1.0,
          role="ぼかし用。縁の無い霧で、吹き重ねるほど少しずつ濃くなる。陰影やグラデーションに。"),
    # マーカー（アルコールマーカー）: 1 本の中は均一な透明色で、乾いた上に重ねた所だけ濃くなる。筆圧は濃さに出す
    # （前からの決まり。tests/test_stroke_new_tools.py）。同じ筆圧で引いた 1 本の中は均一
    Brush("マーカー", hardness=0.9, flow=0.1, spacing=0.08, size_pressure=False, opacity_pressure=True, min_size=1.0,
          max_alpha=0.45, wash=True, blend="multiply",
          role="均一な透明色。1 本の中はむらが無く、線を重ねた所だけ濃くなる（アルコールマーカー）。"),
    # スプレー: 点を散らして吹き付ける。重ねるほど点が増える
    Brush("スプレー", hardness=0.0, flow=0.22, spacing=0.09, size_pressure=True, opacity_pressure=True, min_size=0.5, tip=_spray_tip(),
          role="散布用。細かな点を吹き付ける。重ねるほど点が増える。"),
    # ドライブラシ: ほとんど乾いた筆で、毛の筋と紙の凸だけに絵の具が付いてかすれる
    Brush("ドライブラシ", hardness=0.9, flow=0.9, spacing=0.18, size_pressure=True, opacity_pressure=True, grain=0.45, min_size=0.2,
          tip=_dry_tip(),
          role="かすれ用。乾いた筆の毛の筋と紙の目で、途切れたかすれが出る。質感や光に。"),
    # 色鉛筆: ろうの芯は紙の目に引っかかって薄くざらつき、透けるので重ねると色が混ざって深まる（不透明に塗りつぶさない）
    Brush("色鉛筆", hardness=0.75, flow=0.55, spacing=0.1, size_pressure=True, opacity_pressure=True, grain=0.7, min_size=0.6,
          max_alpha=0.8, blend="multiply",
          role="紙の目のざらつきと透ける色。重ねると下の色と混ざって深まる。"),
    # 細いペン（丸ペン）: 細く硬いペン先でも、筆圧で開いて太さが大きく変わる（0.2 倍〜1 倍）。G ペンより硬く、強く押すまで開かない（太さ = 筆圧の 1.6 乗。私の推測）。
    # 細い線でも芯が濃い（docs/knowledge/tech/2026-12-20-pressure-all-tools.md）
    Brush("細いペン", hardness=1.0, flow=1.0, spacing=0.06, size_pressure=True, min_size=0.2, size_curve=1.6, crisp=True,
          role="細部用の丸ペン。縁がくっきりで、筆圧で髪の毛ほどの線から太い線まで変わる。細い線も濃く出る。"),
    # 水彩の筆: 透明な色を掛け算で重ね、乾くと縁に色が溜まり、顔料が紙の凹に溜まる。水が減ると薄くかすれる
    Brush("水彩の筆", hardness=0.7, flow=0.35, spacing=0.05, size_pressure=True, opacity_pressure=True, min_size=0.15,
          max_alpha=0.55, wash=True, blend="multiply", wet_edge=0.6, granulation=0.45, dry_out=60.0,
          role="透明な水彩。下の色が透け、重ねた所が濃くなる。乾くと縁に色が溜まり、紙の目に粒が出る。\n"
               "長く引くと水が減って薄くかすれる。"),
    # 馴染ませ（色混ぜ）: 色を置かず、筆に取った色となぞった所の色を混ぜながら塗り広げる。境目の色の差が小さくなる。
    # 指先（道具の帯）はつまんだ絵をなぞった向きへ引き伸ばし、ぼかし（道具の帯）は形ごとぼかす。馴染ませは形を残して色だけを混ぜる
    Brush("馴染ませ", hardness=0.5, flow=0.4, spacing=0.15, size_pressure=True, opacity_pressure=True, min_size=0.3, mix=0.2,
          role="色を馴染ませる。色を置かず、なぞった所の色を筆に取って周りと混ぜ、境目の色の差を小さくする。\n"
               "指先は色を引き伸ばし、ぼかしは形ごとぼかす。"),
    # 消しゴム: 軽くこすると表面だけが取れ、押し当てるほどよく消える（筆圧で消す強さが変わる）
    Brush("消しゴム", hardness=0.85, flow=1.0, spacing=0.08, size_pressure=False, opacity_pressure=True, min_size=1.0,
          role="描いた所を消す。筆圧が強いほどよく消える。"),
    # ---- 足した画材（docs/knowledge/tech/2026-12-15-more-media.md）。今の画材と重ね方が違う物だけ。値はどれも私の推測 ----
    # 硬い鉛筆（H）: 粘土が多く黒鉛の付く量が少ない。何度重ねても暗くならない（真っ黒は柔らかい芯でしか出ない）
    Brush("鉛筆（H）", hardness=0.85, flow=0.6, spacing=0.12, size_pressure=True, opacity_pressure=True, grain=0.55,
          max_alpha=0.42, layer_cap=0.42,
          role="硬い鉛筆（H）。薄く細い線で、何度重ねても濃くならない。アタリや明るい調子用。"),
    # 木炭: 粉が粗い紙の目に乗り、なぞると前の粉が引きずられて伸びる（こすれる・ぼける）
    Brush("木炭", hardness=0.5, flow=0.85, spacing=0.1, size_pressure=True, opacity_pressure=True, grain=0.8, coarse=True,
          min_size=0.4, smear=0.5,
          role="木炭。粗い紙の目で黒くざらつき、上をなぞると前に描いた粉が引きずられて伸びる。"),
    # ソフトパステル: 不透明な粉で、暗い色の上にも明るい色が乗る。紙の凹には下の色が残り、下の粉を拾って混ざる
    Brush("パステル", hardness=0.6, flow=0.9, spacing=0.08, size_pressure=True, opacity_pressure=True, grain=1.0, coarse=True,
          min_size=0.6, pickup=0.1,
          role="ソフトパステル。不透明で暗い色の上にも明るい色が乗り、紙の凹に下の色が残る。下の粉を拾って混ざる。"),
    # 筆ペン（墨）: 柔らかい穂先で入りが細く、筆圧で太さが大きく変わる。墨が減ると濃さを保ったまま紙の凸にだけ付いてかすれる
    Brush("筆ペン", hardness=0.95, flow=1.0, spacing=0.05, size_pressure=True, opacity_pressure=False, min_size=0.05,
          taper=1.5, wash=True, max_alpha=1.0, dry_out=45.0, dry_fade=0.15,
          role="筆ペン（墨）。入りが細く筆圧で太さが大きく変わり、長く引くと墨が減って黒いままかすれる。"),
    # 練り消し: 押し当てた所の粉を少しずつ持ち上げる。1 回では消えきらず、重ねるほど白くなる
    Brush("練り消し", hardness=0.4, flow=1.0, spacing=0.08, size_pressure=False, opacity_pressure=True, min_size=1.0,
          wash=True, max_alpha=0.5, blend="erase",
          role="練り消し。なぞった所を半分ほど持ち上げて薄くする。1 回では消えきらず、重ねるほど白くなる。"),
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

    def tip(self, diameter: float, hardness: float, color: QColor, grain: float, x: float, y: float,
            crisp: bool = False) -> tuple[QImage, int, int]:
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
        key = (d, round(hardness, 2), color.rgb(), round(grain, 2), n, kx, ky, crisp)
        img = self.cache.get(key)
        side = int(math.ceil(d)) + 3
        mid = side // 2
        if img is None:
            img = self._make(d, hardness, color, grain, side, mid + kx / n, mid + ky / n, crisp)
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
    def _make(d: float, hardness: float, color: QColor, grain: float, side: int, cx: float, cy: float,
              crisp: bool = False) -> QImage:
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
        if crisp:
            # 細いペン: 1〜2 画素の点は、面積で割った濃さが芯でも 1 に届かず、細い線が灰色にぼけた。芯を 1 にそろえる
            peak = float(alpha.max())
            if 0.0 < peak < 1.0:
                alpha = alpha / peak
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


def erase_strength(pr: float) -> float:
    """消しゴムを 1 回なぞって消える割合。軽くこすると表面だけが取れ、押し当てるとほぼ消えきる（1 − (1 − 筆圧)²。
    形は私の推測。筆圧 0.25 で 44%、0.5 で 75%、0.85 で 98%）"""
    pr = max(0.0, min(1.0, pr))
    return 1.0 - (1.0 - pr) ** 2


def erase_opacity(brush: "Brush", pr: float) -> float:
    """消しゴムの 1 つの点の濃さ。点は太さの spacing ごとに重なり、1 か所におよそ 1 / spacing 個が掛かる。
    点ごとに筆圧の濃さで消すと、軽い筆圧でも重なりで消えきった（筆圧 0.1 で 68% 消えた）ので、
    重なった全体で erase_strength になる濃さにする"""
    s = brush.flow * erase_strength(pr)
    if s >= 0.999999:
        return 1.0   # 押し切ったときは消えきる（0.999999 で抑えると、1 点だけのときに 3 分の 1 が残った）
    return 1.0 - (1.0 - s) ** max(0.02, brush.spacing)


def stamp(target: QImage, brush: Brush, dabs: Dabs, a: QPointF, b: QPointF, size: float, color: QColor,
          pressure: float, carry: float, erase: bool = False, pressure_from: float | None = None,
          gain=None) -> tuple[QRectF, float]:
    """a から b まで点を並べて描く。carry は前の区切りから持ち越した距離（間隔をそろえるため）。描いた四角と次の carry を返す。
    pressure_from を渡すと、a での筆圧 pressure_from から b での筆圧 pressure へ、点ごとになめらかに変える
    （区切りごとに同じ筆圧で描くと、太さと濃さが区切りの境で段になった）。
    gain は区切りの始めからの道のり t で筆圧に掛ける倍率（入り）。両端の筆圧に掛けて間を直線で結ぶと、長い区切りでは
    入りが区切りの全体に伸び、線の真ん中まで細くなった"""
    p0 = pressure if pressure_from is None else pressure_from
    dx, dy = b.x() - a.x(), b.y() - a.y()
    dist = math.hypot(dx, dy)
    p = QPainter(target)
    if erase:
        p.setCompositionMode(QPainter.CompositionMode_DestinationOut)
    widest = 0.0

    # 粗い紙の目の画材（木炭・パステル）は、ざらつきを紙の模様（apply_tooth）だけで出す。点ごとの乱数の抜けは、どの点も同じ
    # 抜け方なので、間隔ごとに同じ所が抜け、線の縁に点線の列が出た
    dab_grain = 0.0 if brush.coarse else brush.grain

    def put(x: float, y: float, pr: float) -> float:
        nonlocal widest
        psize = size * pressure_width(brush, pr)
        if brush.tip is not None:
            img, ox, oy = dabs.tip_dab(psize, brush.tip, color, dab_grain, x, y)
        else:
            img, ox, oy = dabs.tip(psize, brush.hardness, color, dab_grain, x, y, brush.crisp)
        if erase and brush.opacity_pressure:
            p.setOpacity(erase_opacity(brush, pr))
        else:
            p.setOpacity(max(0.0, min(1.0, brush.flow * (max(0.05, pr) if brush.opacity_pressure else 1.0))))
        p.drawImage(ox, oy, img)
        widest = max(widest, img.width())
        return max(0.5, psize * brush.spacing)

    t = carry
    if dist == 0:
        t = put(a.x(), a.y(), pressure * (gain(0.0) if gain else 1.0))
    while t <= dist:
        k = t / dist
        t += put(a.x() + dx * k, a.y() + dy * k, (p0 + (pressure - p0) * k) * (gain(t) if gain else 1.0))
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


def tooth_cap(x0: int, y0: int, w: int, h: int, grain: float, coarse: bool = False):
    """絵の (x0, y0) から幅 w・高さ h の所の、1 本の線の濃さの上限（0〜1、float32 の (h, w)）。
    紙の凸（高さ 1）は 1、凹（高さ 0）は 1 - 0.7·grain まで。coarse は粗い粒の模様（granule_map）を使う"""
    import numpy as np
    key = (bool(coarse), float(grain))
    tile = _TOOTH_CAPS.get(key)
    if tile is None:
        # 上限は画素ごとに紙の高さだけで決まるので、紙の模様 1 枚ぶんを grain ごとに 1 回だけ求め、場所の分を切り出す。
        # 道具の筆は点を置くたびにここを呼び、毎回同じ式を模様から計算し直していた（画素ごとの式と値は同じ）
        t = granule_map() if coarse else paper_tooth()
        depth = np.clip((0.8 - t) / 0.6, 0.0, 1.0)          # 凹の深さ（凸の上の方は 0）
        tile = np.clip(1.0 - 0.7 * float(grain) * depth, 0.0, 1.0).astype(np.float32)
        tile.flags.writeable = False
        if len(_TOOTH_CAPS) < 64:
            _TOOTH_CAPS[key] = tile
    ys = (np.arange(y0, y0 + h) % TOOTH_SIDE)[:, None]
    xs = (np.arange(x0, x0 + w) % TOOTH_SIDE)[None, :]
    return tile[ys, xs]


_TOOTH_CAPS: dict = {}   # (coarse, grain) → 紙の模様 1 枚ぶんの濃さの上限（tooth_cap）


def apply_tooth(target: QImage, rect: QRectF, grain: float, ceiling: float = 1.0, coarse: bool = False):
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
    if grain > 0:
        cap = tooth_cap(r.left(), r.top(), r.width(), r.height(), grain, coarse) * (255.0 * min(1.0, ceiling))
    else:
        cap = np.float32(255.0 * min(1.0, ceiling))   # 紙の目が無ければ上限は 1 つの数（模様を作らない分だけ速い）
    over = a > cap + 0.5
    if not over.any():
        return
    k = np.where(over, np.broadcast_to(cap, a.shape) / np.maximum(a, 1.0), 1.0)[..., None]
    view[...] = np.where(over[..., None], np.rint(view * k), view).astype(np.uint8)


_GRANULE = None


def granule_map():
    """水彩の粒の溜まる紙の凹凸（0〜1、TOOTH_SIDE の正方形）。粒の濃さの倍率は 1 + 1.2·g·(0.5 − 高さ)（凹ほど濃い。wash_merge）。紙の目の模様を 2 倍に広げてならした物。
    鉛筆の紙の目（1〜2 画素）のままでは、顔料の粒が細かな砂嵐に見え、鉛筆と見分けにくかった"""
    global _GRANULE
    if _GRANULE is None:
        import numpy as np
        t = paper_tooth()
        half = TOOTH_SIDE // 2
        big = np.kron(t[:half, :half], np.ones((2, 2), np.float32))
        sm = (big + np.roll(big, 1, 0) + np.roll(big, 1, 1) + np.roll(np.roll(big, 1, 0), 1, 1)) / 4
        lo, hi = float(sm.min()), float(sm.max())
        _GRANULE = ((sm - lo) / max(1e-6, hi - lo)).astype(np.float32)
    return _GRANULE


# ---- 1 本の線の中で濃さを足さない描き方（wash）と、画材の性質 ----
# 点を重ねて濃くする描き方では、筆圧や速さで点の重なりが変わるたびに 1 本の線の中に濃淡が出た。アルコールマーカーや
# 水彩の 1 回の塗りは、線の中が均一で、乾いた上に重ねた所だけ濃くなる。そこで区切りごとの点を別の下書きに描いて上限で抑え、
# 線の下書きへは「濃い方を取る」で重ねる（足さない）。上限を区切りごとに変えれば、水が減って薄くなる筆も前に塗った所を薄めない。

_TILED: dict = {}


def _tile(name: str, pattern, x0: int, y0: int, w: int, h: int):
    """敷き詰めた模様の (x0, y0) から幅 w・高さ h の所。TOOTH_SIDE より小さい四角は、2 倍に敷いた模様から切り出す
    （区切りごとに添字の表を作ると、短い区切りを何千回も描く wash のブラシで重かった）"""
    import numpy as np
    if w <= TOOTH_SIDE and h <= TOOTH_SIDE:
        big = _TILED.get(name)
        if big is None:
            big = _TILED[name] = np.tile(pattern, (2, 2))
        ox, oy = x0 % TOOTH_SIDE, y0 % TOOTH_SIDE
        return big[oy:oy + h, ox:ox + w]
    ys = (np.arange(y0, y0 + h) % TOOTH_SIDE)[:, None]
    xs = (np.arange(x0, x0 + w) % TOOTH_SIDE)[None, :]
    return pattern[ys, xs]


def wash_merge(target: QImage, src: QImage, rect: QRectF, ceiling: float, grain: float = 0.0, granulation: float = 0.0):
    """wash の 1 区切り: src（区切りの点だけの下書き）の rect の濃さを上限（ceiling・紙の目・粒）で抑え、
    target（線の下書き）より濃い所だけ写し、src の rect を消す。区切りごとに配列を 1 回だけ読む
    （上限で抑える処理と写す処理を分けると、短い区切りを何千回も描くので重かった）"""
    import numpy as np
    r = rect.toAlignedRect().intersected(target.rect()).intersected(src.rect())
    if r.isEmpty():
        return
    tb = np.frombuffer(target.bits(), np.uint8).reshape(target.height(), target.bytesPerLine() // 4, 4)
    sb = np.frombuffer(src.bits(), np.uint8).reshape(src.height(), src.bytesPerLine() // 4, 4)
    y0, y1, x0, x1 = r.top(), r.bottom() + 1, r.left(), r.right() + 1
    tv, sv = tb[y0:y1, x0:x1], sb[y0:y1, x0:x1]
    a = sv[..., 3].astype(np.float32)
    cap = np.float32(255.0 * min(1.0, ceiling))
    if grain > 0:
        t = _tile("tooth", paper_tooth(), x0, y0, x1 - x0, y1 - y0)
        cap = cap * np.clip(1.0 - 0.7 * float(grain) * np.clip((0.8 - t) / 0.6, 0.0, 1.0), 0.0, 1.0)
    if granulation > 0:
        t = _tile("granule", granule_map(), x0, y0, x1 - x0, y1 - y0)
        cap = np.minimum(255.0, cap * (1.0 + 1.2 * float(granulation) * (0.5 - t)))
    k = np.minimum(1.0, cap / np.maximum(a, 1.0))
    capped = np.rint(sv * k[..., None]).astype(np.uint8)
    take = capped[..., 3] > tv[..., 3]
    if take.any():
        tv[take] = capped[take]
    sv[...] = 0


def water_load(length: float, size: float, dry_out: float) -> float:
    """線の長さ length まで引いた筆に残る水の割合（1〜0.35）。dry_out は尽きるまでの長さ（太さの何倍か）、0 は尽きない。
    尽ききっても 0 にしない（水彩の筆は、乾ききる前に紙の凸だけに付くかすれになる）"""
    if dry_out <= 0:
        return 1.0
    k = max(0.0, min(1.0, length / max(1.0, dry_out * size)))
    return 1.0 - 0.65 * k * k * (3 - 2 * k)


def taper_gain(length: float, size: float, taper: float) -> float:
    """入り: 描き始めから length の所の太さの倍率（0〜1）。taper は太くなりきるまでの長さ（太さの何倍か）"""
    if taper <= 0:
        return 1.0
    k = max(0.0, min(1.0, length / max(1.0, taper * size)))
    return k * k * (3 - 2 * k)


def wet_edge(target: QImage, rect: QRectF, strength: float, radius: float):
    """乾くときに縁へ色が溜まる（wet-on-dry の edge darkening）。線の濃さを近くの平均と比べ、縁（平均より濃い所）を濃く、
    中を少し薄くする。target は 1 本の線の下書き（前乗算の ARGB32）。手を離したときに 1 回だけ掛ける"""
    import numpy as np
    from PIL import ImageFilter
    if strength <= 0:
        return
    pad = int(math.ceil(radius * 3)) + 2
    r = rect.toAlignedRect().adjusted(-pad, -pad, pad, pad).intersected(target.rect())
    if r.isEmpty():
        return
    buf = np.frombuffer(target.bits(), np.uint8).reshape(target.height(), target.bytesPerLine() // 4, 4)
    view = buf[r.top():r.bottom() + 1, r.left():r.right() + 1]
    a8 = view[..., 3]
    if not a8.any():
        return
    a = a8.astype(np.float32) / 255.0
    blur = np.asarray(Image.fromarray(a8.copy()).filter(ImageFilter.GaussianBlur(radius)), np.float32) / 255.0
    edge = np.clip(a - blur, 0.0, 1.0)
    s = float(strength)
    new = np.clip(a * (1.0 - 0.35 * s) + 2.2 * s * edge, 0.0, 1.0)
    new = np.where(a > 0, new, 0.0)
    k = (new / np.maximum(a, 1.0 / 255.0))[..., None]
    view[...] = np.clip(np.rint(view.astype(np.float32) * k), 0, 255).astype(np.uint8)
    # 前乗算の色が濃さを超えないように（丸めで 1 だけはみ出すのを防ぐ）
    view[..., :3] = np.minimum(view[..., :3], view[..., 3:4])


def picked_color(layer: QImage, x: float, y: float, radius: float):
    """塗り込みの筆が取り込む下の色: レイヤーの (x, y) の周り（半径 radius）の色の、濃さで重みを付けた平均と、
    その所の濃さの平均（0〜1）を返す。何も塗っていなければ (None, 0)"""
    import numpy as np
    rr = max(1, int(round(radius)))
    x0, y0 = max(0, int(x) - rr), max(0, int(y) - rr)
    x1, y1 = min(layer.width(), int(x) + rr + 1), min(layer.height(), int(y) + rr + 1)
    if x1 <= x0 or y1 <= y0:
        return None, 0.0
    if layer.format() != QImage.Format_ARGB32_Premultiplied:
        layer = layer.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    buf = np.frombuffer(layer.constBits(), np.uint8).reshape(layer.height(), layer.bytesPerLine() // 4, 4)
    v = buf[y0:y1, x0:x1].astype(np.float32)
    total = float(v[..., 3].sum())
    if total <= 0:
        return None, 0.0
    # 前乗算の色の合計を濃さの合計で割ると、濃さで重みを付けた元の色になる
    b, g, r_ = (float(v[..., i].sum()) / total for i in range(3))
    return QColor(int(min(255, round(r_ * 255))), int(min(255, round(g * 255))), int(min(255, round(b * 255)))), \
        total / (255.0 * v.shape[0] * v.shape[1])


# ---- 馴染ませ（色を置かずに、レイヤーの色を混ぜる） ----
# 点ごとに、点の中の各画素を「まわり（点の 1/6 の幅）でならした色」と「筆が運んできた色」を混ぜた色へ少し寄せる。
# 筆の色は点の中の平均を少しずつ取り込むので、なぞった道に沿って色が運ばれる。前乗算の RGBA のまま混ぜるので、透明な所との
# 境では濃さも混ざる。点の中の平均の 1 色だけへ寄せると、境目の両側が同じ 1 色の帯になり、色の移り変わり（グラデーション）に
# ならなかった。形ごと縮めて戻す（ぼかし）でも、絵を引きずる（指先）でもない

_MIX_MASKS: dict = {}


def mix_mask(diameter: float, hardness: float):
    """馴染ませの点の形（float32 の正方形、芯 1・縁で 0）"""
    import numpy as np
    d = max(2, int(round(diameter)))
    key = (d, round(hardness, 2))
    m = _MIX_MASKS.get(key)
    if m is None:
        r = d / 2
        at = np.arange(d) + 0.5 - r
        rho = np.hypot(at[None, :], at[:, None])
        h = max(0.0, min(1.0, hardness))
        m = np.clip((r - rho) / max(r * (1.0 - h), 1.0), 0.0, 1.0).astype(np.float32)
        if len(_MIX_MASKS) > 256:
            _MIX_MASKS.clear()
        _MIX_MASKS[key] = m
    return m


def mix_dab(image: QImage, x: float, y: float, diameter: float, hardness: float, strength: float, pick: float, carried):
    """image（前乗算の ARGB32）の (x, y) に馴染ませの点を 1 つ置く。carried は筆の色（前乗算の 0〜1 の 4 つ。None は初め）。
    pick は筆の色が点の中の平均を取り込む割合で、運んできた色を混ぜる割合にも使う。新しい筆の色と、変えた四角
    （x0, y0, w, h、無ければ None）を返す"""
    import numpy as np
    from PIL import ImageFilter
    m = mix_mask(diameter, hardness)
    d = m.shape[0]
    x0, y0 = int(math.floor(x - d / 2 + 0.5)), int(math.floor(y - d / 2 + 0.5))
    ax0, ay0 = max(0, x0), max(0, y0)
    ax1, ay1 = min(image.width(), x0 + d), min(image.height(), y0 + d)
    if ax1 <= ax0 or ay1 <= ay0:
        return carried, None
    sigma = max(1.0, d / 6.0)
    pad = int(math.ceil(sigma * 2))
    bx0, by0 = max(0, ax0 - pad), max(0, ay0 - pad)
    bx1, by1 = min(image.width(), ax1 + pad), min(image.height(), ay1 + pad)
    buf = np.frombuffer(image.bits(), np.uint8).reshape(image.height(), image.bytesPerLine() // 4, 4)
    around = buf[by0:by1, bx0:bx1]
    view = buf[ay0:ay1, ax0:ax1]
    mm = m[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0]
    total = float(mm.sum())
    if total <= 0:
        return carried, None
    px = view.astype(np.float32) / 255.0
    here = (px * mm[..., None]).sum(axis=(0, 1)) / total          # 点の中の、形で重みを付けた平均（前乗算）
    carried = here if carried is None else carried + (here - carried) * pick
    soft = np.asarray(Image.fromarray(np.ascontiguousarray(around), "RGBA").filter(ImageFilter.GaussianBlur(sigma)),
                      np.float32) / 255.0
    soft = soft[ay0 - by0:ay1 - by0, ax0 - bx0:ax1 - bx0]
    aim = soft + (carried[None, None, :] - soft) * pick
    k = (mm * max(0.0, min(1.0, strength)))[..., None]
    out = px + (aim - px) * k
    out[..., :3] = np.minimum(out[..., :3], out[..., 3:4])        # 前乗算の色が濃さを超えない
    view[...] = np.clip(np.rint(out * 255.0), 0, 255).astype(np.uint8)
    return carried, (ax0, ay0, ax1 - ax0, ay1 - ay0)


# ---- 足した画材の重ね方（docs/knowledge/tech/2026-12-15-more-media.md） ----

def cap_layer(layer: QImage, buffer: QImage, box, cap: float, opacity: float = 1.0):
    """硬い鉛筆の頭打ち: 線の下書き buffer（前乗算）の box の中を、レイヤー layer に普通の重ね方で重ねたとき濃さが cap を超えない
    ように薄める。重ねる前の濃さ la に、線の濃さ sa（opacity を掛けた物）を重ねた濃さは la + sa·(1 − la)。
    もう cap 以上の所には何も足さない。前に描いた所を薄めはしない（消すのではなく、足さないだけ）"""
    import numpy as np
    from PySide6.QtCore import QRect
    r = (box if box is not None else buffer.rect())
    r = QRect(r).intersected(buffer.rect()).intersected(layer.rect())
    if r.isEmpty() or cap <= 0:
        return
    if layer.format() != QImage.Format_ARGB32_Premultiplied:
        return
    lb = np.frombuffer(layer.constBits(), np.uint8).reshape(layer.height(), layer.bytesPerLine() // 4, 4)
    bb = np.frombuffer(buffer.bits(), np.uint8).reshape(buffer.height(), buffer.bytesPerLine() // 4, 4)
    y0, y1, x0, x1 = r.top(), r.bottom() + 1, r.left(), r.right() + 1
    la = lb[y0:y1, x0:x1, 3].astype(np.float32) / 255.0
    view = bb[y0:y1, x0:x1]
    sa = view[..., 3].astype(np.float32) / 255.0 * max(1e-6, float(opacity))
    if not (sa > 0).any():
        return
    allowed = np.clip((float(cap) - la) / np.maximum(1.0 - la, 1e-6), 0.0, 1.0)
    k = np.minimum(1.0, allowed / np.maximum(sa, 1e-6))
    k = np.where(sa > 0, k, 1.0)[..., None]
    view[...] = np.clip(np.floor(view.astype(np.float32) * k), 0, 255).astype(np.uint8)


def smear(image: QImage, a, b, diameter: float, strength: float):
    """木炭のこすれ: a の所の絵（前に描いた粉）を b へ引きずって重ねる。縁のやわらかい丸（mix_mask）× strength の割合で混ぜる。
    変えた四角（x, y, w, h）か None を返す。じかにレイヤーを変える"""
    import numpy as np
    d = max(2, int(round(diameter)))
    r = d // 2
    mask = mix_mask(d, 0.3) * max(0.0, min(1.0, float(strength)))
    buf = np.frombuffer(image.bits(), np.uint8).reshape(image.height(), image.bytesPerLine() // 4, 4)
    W, H = image.width(), image.height()
    sx, sy = int(round(a.x())) - r, int(round(a.y())) - r
    dx, dy = int(round(b.x())) - r, int(round(b.y())) - r
    lo_x, lo_y = max(0, -sx, -dx), max(0, -sy, -dy)
    hi_x, hi_y = min(d, W - sx, W - dx), min(d, H - sy, H - dy)
    if hi_x <= lo_x or hi_y <= lo_y or (sx == dx and sy == dy):
        return None
    src = buf[sy + lo_y:sy + hi_y, sx + lo_x:sx + hi_x].astype(np.float32)
    dst = buf[dy + lo_y:dy + hi_y, dx + lo_x:dx + hi_x]
    m = mask[lo_y:hi_y, lo_x:hi_x, None]
    # 引きずるのは粉のある所だけ（つまんだ所が空なら、置く所を消さない。消すと、なぞった線の前の所が白く抜けた）
    m = m * (src[..., 3:4] > dst[..., 3:4])
    dst[...] = np.clip(np.rint(dst + (src - dst) * m), 0, 255).astype(np.uint8)
    return (dx + lo_x, dy + lo_y, hi_x - lo_x, hi_y - lo_y)
