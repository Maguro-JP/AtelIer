"""Pro モードの 1 枚を、人の描き方と同じレイヤー（紙・構図ラフ・アタリ・描き込みラフ・線画・清書・塗り（下塗り）・細部・影・明暗・ハイライト・仕上げ）に分けるための計算。

窓（atelier/app/window/results_and_progress.py の show_phase_work）が、工程の絵を受け取るたびに使う。
前は作業用のレイヤー 1 枚の中身を、白い紙ごとの不透明な工程の絵で差し替えていた。線画の前にレイヤーが白で塗られ、
ラフ画・アタリ・線画が別々のレイヤーにならず、透明度で下の線を透かして見ることもできなかった。

- 線のレイヤー（構図ラフ・アタリ・描き込みラフ・線画・清書）は線だけを持つ。紙の白は透明にし、線の暗さを不透明度に移す
- 色を捨てるのは鉛筆の構図ラフと描き込みラフだけ。アタリは色鉛筆の線なので色を残す
- 工程ごとの画材（鉛筆・色鉛筆・細いペン・G ペン・筆）は、描く側が印の tool に入れて渡す。tool の無い前の版の印は種類から決める
- 「塗り」は、下のレイヤーの見え方と違う所だけを持つ（同じ所は透明）。見えている絵は工程の絵と同じになる
- 「塗り」に置くのは、工程の絵そのものでなく、物ごとの固有色だけの絵（layer_target。light_steps.base_colors）。
  影・明暗・ハイライトを外しても塗りとして完成しているように、手本の陰影とハイライトの色を塗りに入れない。
  手本の陰影は、上の影・明暗・ハイライトのレイヤーが、重ねた見え方を手本に合わせる形で受け持つ
- 影・明暗・ハイライトは、塗りの上にそれぞれ別のレイヤーとして置き、その工程で変わった所だけを持つ。
  塗りや仕上げに混ぜると、利用者が影だけを薄くする・消すことができない。描き終わりの絵との違い（仕上げ）は、
  影の工程があれば一番上の「仕上げ」に置き、塗りへ戻さない（塗りへ戻すと、上の影のレイヤーの分まで塗りに入った）
- レイヤーの順は、下から 紙・構図ラフ・アタリ・描き込みラフ・線画・清書・塗り（・塗り（直し））・細部・影・落ち影・明暗・ハイライト・仕上げ・トーン・線の重ね
  （decisions.md 2026-12-05 の順に、あとから足した色の工程と直しと線の重ねと、工程の絵から分けたレイヤー（SPLITS）を足した物。rank）。線は下絵で、色で消えてよい。
  線を強調する画風だけ、一番上の線の重ねが線を受け持つ
- 不透明度の値は私の推測。どれも普通のレイヤーなので、利用者はレイヤーの欄で変えられる
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from atelier.ai import pro_design as _design  # noqa: E402  工程のレイヤーと画材は設計の表から読む（書き写さない）

PAPER = "紙"
# 工程の絵から分けて置く、工程の表に無いレイヤー（どの工程の絵から分けるか）。工程の順と画材は変えず、同じ工程で描いた物のうち、
# 利用者が別に隠す・薄くする物を別のレイヤーにする。影の工程の物の陰（立体の面の陰）と落ち影（光が遮られて別の面に落ちる影）、
# 仕上げの工程の絵と頼みのトーン（網点）。前は 1 枚に混ぜていて、落ち影だけ・トーンだけを隠せなかった
SPLITS = {"影": "落ち影", "仕上げ": "トーン"}
KINDS = tuple(k for p in _design.PHASES for k in (p.layer, SPLITS.get(p.layer)) if k)   # 下から上の順。工程ごとに別のレイヤー（色の工程も「塗り」1 つにまとめない）
FINAL = _design.PHASES[-1].layer   # 最後の色の工程（仕上げ）のレイヤー。KINDS の最後は分けたトーン
LINE_KINDS = tuple(p.layer for p in _design.LINES)   # 線の工程のレイヤー（構図ラフ〜清書）。設計の表の線の工程の数で決める
COLOR_KINDS = KINDS[len(LINE_KINDS):]   # 筆で塗るレイヤー。下の見え方と違う所だけを持つ
# 色の工程の塗り方（coats.COATS）: 覆う絵の具・黒と白の膜・色のある薄い膜・仕上げの膜
WAYS = {"塗り": "cover", "影": "light", "落ち影": "light", "明暗": "light", FINAL: "glaze"}
WAYS.update({k: "film" for k in COLOR_KINDS if k not in WAYS})
SHADE_KINDS = ("影", "落ち影", "明暗", "ハイライト")   # 塗りのあとに、それぞれ別のレイヤーに描く工程
PENCIL_KINDS = tuple(p.layer for p in _design.LINES if p.medium == "pencil")   # 鉛筆の線のレイヤー（構図ラフ・描き込みラフ。色を持たせない）。アタリは色鉛筆なので色を残す
SKETCH_KINDS = tuple(_design.layer_of(name) for name in _design.SKETCHES)   # 清書から後に残さない下描きのレイヤー（構図ラフ・アタリ・描き込みラフ）
# 新しい種類のレイヤーを足すときに、下のレイヤーへ掛ける不透明度（私の推測の値）。
# アタリを置くときに構図ラフを下げ、描き込みラフを置くときにアタリを下げる（構図ラフはもう一段）。線画を置くときは描き込みラフを下げる。
# 清書（G ペン）を置くときは、なぞった元の線画も下げ、清書の線が上で読めるようにする。
# 描き込みラフの値は、前のラフ画とアタリの間の値に合わせた私の推測
# 描き込みラフの線（細部と鉛筆の明暗）は、前の版ではラフ画のレイヤーの中にあった。線画と清書のときは前のラフ画と同じ薄さにする
# （濃く残すと、清書で下描きを隠すコマで消える線が増えた）
FADE = {"アタリ": {"構図ラフ": 0.4}, "描き込みラフ": {"アタリ": 0.4},
        "線画": {"描き込みラフ": 0.15, "アタリ": 0.4, "構図ラフ": 0.15},
        "清書": {"線画": 0.3, "描き込みラフ": 0.1, "アタリ": 0.2, "構図ラフ": 0.1}}   # 清書を置くときの値は decisions.md 2026-12-05 の決まり
HIDE = {"清書": SKETCH_KINDS, "塗り": SKETCH_KINDS}   # 色を置くときに隠す（消さない）レイヤー。清書があるときは hide_for が線画も足す
SAME_MOST = 2   # 「塗り」で、下の見え方と同じとみる色の差の上限（0〜255 の各色。私の推測の値。見えている絵との差の平均は 1 未満に収まる）
FAINT = 3       # 線のレイヤーで、これより薄い不透明度は紙のむらとみて透明にする（私の推測の値）
PAPER_NEAR = 48  # 紙の色の見積もりに使う画素: 四隅の紙の色との差がこれ以下（線ではない所。私の推測の値）
PAPER_SNAP = 2.5  # 近くの紙の色が四隅の紙の色とこれ以下しか違わなければ、四隅の色を使う（0〜255。私の推測の値）
GRAIN_K = 3.0    # 紙の粒（揺れ）の大きさの何倍までを紙とみて透明にするか（私の推測の値）
# 画材の指定の無い頼みで、工程（レイヤーの種類）ごとに使う画材。印の tool と同じ名前
PARENT = {sub: kind for kind, sub in SPLITS.items()}   # 分けたレイヤー → 描いた工程のレイヤー
TOOL_OF = {kind: _design.medium_of(PARENT.get(kind, kind)) for kind in KINDS}
# 線を強調する画風（漫画・アニメ・イラスト・線画の頼み。phases.wants_strong_lines）で、塗りの上に重ねる線のレイヤー。
# 清書の線を、周りの色を暗くした色の線（色トレス）にして一番上に置く。塗りや仕上げが線を埋めても、線が絵に残る。
# 工程の表（KINDS）には入れない（描く工程ではなく、清書の線から作る重ねのレイヤー）
OVERLAY = "線の重ね"
TRACE_DARK = 0.45    # 色トレスの線の明るさ（周りの色に掛ける割合。私の推測）
TRACE_SPREAD = 4     # 周りの色を読む幅（画素。線の上の色ではなく、線の両側の塗りの色を拾う。私の推測）


def rank(name: str) -> float | None:
    """工程のレイヤーの名前の、下からの順位（小さいほど下）。工程の表（KINDS）の順で、「塗り（直し）」「塗り（直し2）」は
    塗りのすぐ上、線の重ねは一番上。工程のレイヤーでない名前は None。
    新しいレイヤーをどこに差し込むかはこれだけで決める（前は清書だけを色の工程のたびに色のレイヤーの上へ動かし、
    影を立てると影が清書の上に乗り、次の工程で清書がまた上へ移って、順が工程ごとに入れ替わった）"""
    if name == OVERLAY:
        return float(len(KINDS))
    base, _sep, rest = name.partition("（直し")
    if base in KINDS:
        if not _sep:
            return float(KINDS.index(base))
        return KINDS.index(base) + 0.5 - 0.5 / (1 + mend_no(name))
    return None


def mend_no(name: str) -> int:
    """直しのレイヤーの名前の番号（「塗り（直し）」は 1、「塗り（直し2）」は 2）"""
    n = name.partition("（直し")[2].rstrip("）")
    return int(n) if n.isdecimal() else 1   # 利用者が付けた「①」や「²」は isdigit では真で、int にすると落ちる


def insert_at(layers, live, name: str) -> int:
    """name の新しいレイヤーを入れる位置（layers の番号）。live（名前 → レイヤー）の工程のレイヤーのうち、
    順位が name より上の物で一番下にある物のすぐ下。無ければ一番上（len(layers)）"""
    me = rank(name)
    higher = [v for k, v in live.items() if rank(k) is not None and me is not None and rank(k) > me]
    at = [i for i, x in enumerate(layers) if any(x is v for v in higher)]
    return min(at) if at else len(layers)


def insert_layer(canvas, at: int, layer):
    """layer を canvas の並びの at に入れる。選んでいるレイヤーより下に入れたら、選択の番号も 1 つ上げて同じレイヤーを選んだままにする。
    番号をそのままにすると選択が 1 つ下のレイヤーへずれ、見張り（pro_guard）がその回を止めた（B-611）"""
    held = bool(canvas.layers) and at <= canvas.current
    canvas.layers.insert(at, layer)
    if held:
        canvas.current += 1


def hide_for(kind: str, live, *, keep_ink: bool = True) -> tuple:
    """kind のレイヤーを新しく置くときに隠す（消さない）レイヤー。色を置くときは、清書があれば清書の線を残し、
    清書の元になった線画・構図ラフ・アタリ・描き込みラフを隠す（同じ線が 2 重に見えないように）。清書が無ければ線画を残す"""
    if kind == "塗り" and not keep_ink:
        return LINE_KINDS  # 写実などの塗りでは線画も清書も下絵として保管する
    got = HIDE.get(kind, ())
    if kind == "塗り" and "清書" in live:
        got = got + ("線画",)
    return got


def final_kind(live) -> str:
    """描き終わりの絵と、今の見え方との違いを置くレイヤー。影・明暗・ハイライトのレイヤーがあれば一番上の「仕上げ」、
    無ければ前のまま「塗り」。影のレイヤーの下の塗りに置くと、上のレイヤーの分まで塗りに入る"""
    return "仕上げ" if any(k in live for k in SHADE_KINDS + ("仕上げ",)) else "塗り"


def has_color(live) -> bool:
    """色のレイヤー（塗りから仕上げまで）が 1 枚でもあるか。無ければ線で終わる頼み"""
    return any(k in live for k in COLOR_KINDS)


def with_mends(names, live) -> list:
    """names の工程のレイヤーと、その直しのレイヤー（「アタリ（直し）」など）の、live にある名前。
    工程の名前だけを隠すと、筆を途中で切って残った直しのレイヤーの線が、清書の画面に残った"""
    return [k for name in names for k in live if k == name or k.startswith(f"{name}（直し")]


def retire_sketches(live) -> list:
    """清書の工程に入ったときに、構図ラフ・アタリ・描き込みラフのレイヤー（live の中の物）を隠す。返りは隠した名前。
    清書がなぞる元は線画と描き終わりの絵だけで、見えている下描きの線を清書の線と取り違えさせないため。
    隠すだけで消さず、出し直すのは利用者だけ（ここは出さない）"""
    hidden = []
    for name in with_mends(HIDE["清書"], live):
        layer = live.get(name)
        if layer is not None and layer.visible:
            layer.visible = False
            hidden.append(name)
    return hidden


def parent_of(kind: str) -> str:
    """分けたレイヤー（落ち影・トーン）なら描いた工程のレイヤー、ほかはそのまま"""
    return PARENT.get(kind, kind)


def split_off(picture: Image.Image, moved: np.ndarray, under: Image.Image) -> Image.Image:
    """picture のうち moved（真の所）を under の色に戻した絵。工程の絵から分けたレイヤーの分（落ち影・トーン）を外し、
    工程のレイヤーの手本にする。外した分は分けたレイヤーが、工程の絵そのものを手本にして受け持つ"""
    p = np.asarray(picture.convert("RGB")).copy()
    m = np.asarray(moved, bool)
    u = np.asarray(under.convert("RGB").resize(picture.size))
    if m.shape != p.shape[:2]:
        return picture
    p[m] = u[m]
    return Image.fromarray(p)


def ink_core(rgba: np.ndarray, keep: int):
    """線のレイヤー（RGBA）の線の芯（濃さ keep 以上）を上下左右に 1 画素広げた所（bool）と、そこの線の色（int16 の RGB）。
    芯が無ければ None。縁の半透明の画素の色は薄いので、隣の芯の色を上下左右のどの向きからも引き継ぐ。
    前は上下からだけ引き継ぎ、縦の線の左右の縁が透明の黒のまま残って、色の手本で線とみなされずに残った（#440）"""
    rgba = np.asarray(rgba)
    m = rgba[..., 3] >= keep
    if not m.any():
        return None
    grown = m.copy()
    grown[1:] |= m[:-1]
    grown[:-1] |= m[1:]
    grown[:, 1:] |= m[:, :-1]
    grown[:, :-1] |= m[:, 1:]
    rgb = rgba[..., :3].astype(np.int16).copy()
    done = m.copy()
    for to, frm in (((slice(1, None),), (slice(None, -1),)), ((slice(None, -1),), (slice(1, None),)),
                    ((slice(None), slice(1, None)), (slice(None), slice(None, -1))),
                    ((slice(None), slice(None, -1)), (slice(None), slice(1, None)))):
        fill = grown[to] & ~done[to] & m[frm]
        rgb[to][fill] = rgba[..., :3][frm][fill]
        done[to] |= fill
    return grown, rgb


def after_clean(kind) -> bool:
    """kind（レイヤーの種類）が清書か、清書から後の種類か"""
    return kind in KINDS and KINDS.index(kind) >= KINDS.index("清書")


def top_line(live) -> str:
    """線で終わる頼みの最後の線を置くレイヤー（清書があれば清書、無ければ線画）"""
    return "清書" if "清書" in live else "線画"


def tool_of(tag: dict) -> str:
    """工程の絵の印から、その工程を描く画材（筆の見せ方に使う）。tool の無い前の版の印は、レイヤーの種類から決める"""
    got = (tag or {}).get("tool")
    if isinstance(got, str) and got:
        return got
    return TOOL_OF[kind_of(tag)]


def tool_parts(tag: dict, size, canvas_size) -> list | None:
    """線の工程で道具を使い分けるときの、道具ごとの受け持ちの画素 [(道具, bool の配列), ...]（ToolJob の parts）。
    描く側が印の strokes の 1 本ずつに道具（tool）を入れて渡す（清書は外の輪郭と中の長い線を G ペン、細部と髪の流れを細いペン）。
    工程の画材（tool_of）の線を先に描き、その線の 1 画素のまわりは工程の画材が受け持つ。残りは、そのほかの道具の線の所を
    その道具が、どの線にも当たらない所は工程の画材が受け持つ。道具が 1 つだけの印は None（今までどおり工程の画材だけで描く）"""
    strokes = [s for s in (tag or {}).get("strokes") or () if s.get("points")]
    if kind_of(tag) not in LINE_KINDS:
        return None
    tools = list(dict.fromkeys(s.get("tool") for s in strokes if s.get("tool")))
    main = tool_of(tag)
    others = [t for t in tools if t != main]
    if not others:
        return None
    from atelier.paint.stroke_marks import dilate
    from atelier.paint.stroke_render import render

    def mask(tool):
        img = render([s for s in strokes if s.get("tool") == tool], size)
        a = np.asarray(fit(img, canvas_size))
        return dilate((a[..., 3] > 0) & (a[..., :3].min(axis=2) < 250), 1)

    taken = mask(main)
    given = np.zeros_like(taken)   # ほかの道具が受け持つ画素
    parts = []
    for t in others:
        mine = mask(t) & ~taken
        parts.append((t, mine))
        taken |= mine
        given |= mine
    return [(main, ~given)] + parts


PLAN_WIDE = 4.0   # 描く側のストロークの太さを、道具の実物の幅の何倍まで受けるか（鉛筆のラフ画 5 画素を受ける。私の推測）


def stroke_ops(tag: dict, size, canvas_size, tool: str, color=None) -> list | None:
    """線の工程の印に付いたストローク（描く側が人の描く順に並べた、形の流れに沿った長い線）を、そのままの順で道具の操作
    （tool_ops.Op）にする。座標は工程の絵（size）からキャンバス（canvas_size）へ、fit と同じく縦横比を保って真ん中に移す。
    道具はストロークの tool（工程の画材の中で持ち替える清書の細いペンなど）、無ければ工程の画材。color を渡せばその 1 色。
    ストロークの無い印は None（手本の絵からなぞり直す）。
    前は窓が工程の絵の画素を升の塊に分けてなぞり直し、ラフ画は 946 本（中央値 2.8 画素、8 画素未満が 682 本）の点のような
    切れ端を、清書は 1 本の線を 13 画素ほどの切れ端に分けて続けて引き、升ごとに印字するように見えた（2026-12-13、利用者の指摘
    「ブロックで描くな、プリンターみたいにするな」）"""
    from atelier.paint import tool_motion
    from atelier.paint.tool_ops import Op
    from atelier.paint.tool_player import PIXEL_CENTER
    strokes = [s for s in (tag or {}).get("strokes") or () if s.get("points")]
    if kind_of(tag) not in LINE_KINDS or not strokes:
        return None
    w, h = canvas_size
    k = min(w / size[0], h / size[1])
    ox, oy = (w - round(size[0] * k)) / 2.0, (h - round(size[1] * k)) / 2.0
    px_mm = tool_motion.px_per_mm(canvas_size)
    ops = []
    for s in strokes:
        t = s.get("tool") if s.get("tool") in tool_motion.TOOLS else tool
        lo, hi = tool_motion.size_range_px(t, px_mm)
        # ストロークの点は描く側の筆（stroke_render）の座標で、画素 i は i〜i+1 の連続の座標。操作の点は画素の番号で、
        # 道具が画素の真ん中（+PIXEL_CENTER）へ寄せて引く。寄せる分を引いておかないと、窓の線が手本の線から右下へ半画素ずれ、
        # 手本と比べた描き足しが、線の片側に沿って短い切れ端を何百本も重ね、線がガタガタになった（B-400）
        pts = np.asarray([(p[0] * k + ox - PIXEL_CENTER, p[1] * k + oy - PIXEL_CENTER) for p in s["points"]], np.float64)
        pr = np.asarray([p[2] if len(p) > 2 else 1.0 for p in s["points"]], np.float64)
        width = float(s.get("width") or hi) * k
        c = tuple(color) if color is not None else tuple(s.get("color") or (40, 40, 40))
        # 太さは描く側が決めた太さ（実物の寸法に、小さい絵で紙の目に割れない下限を足した物。scene_strokes の PENCIL_MM・PENCIL_FLOOR）を
        # そのまま使う。手本の絵はこの太さで描いてある。道具の実物の幅（hi）で細く切ると、窓の線が手本より細く（細いペン 1.6 → 1 画素、
        # 鉛筆 5 → 1.4 画素）なり、足りない縁を描き足しが短い切れ端で埋め、点で描いたガタガタの線になった。上は面を塗る太さで
        # 線を引かないよう、実物の幅の PLAN_WIDE 倍で抑える
        ops.append(Op(t, c, max(lo, min(hi * PLAN_WIDE, width)), pts, pr, "line"))
    return ops


def known_kind(tag: dict) -> str | None:
    """工程の絵の印から、描くレイヤーの種類（設計の表の工程のレイヤー）。印に layer が無い前の版の絵は工程の名前で決める。
    layer も工程の名前も設計の表に無ければ None"""
    got = (tag or {}).get("layer")
    if got in KINDS:
        return got
    phase = (tag or {}).get("phase", "")
    if phase in KINDS:   # 工程の名前がそのままレイヤーの種類の名前（清書など）
        return phase
    from atelier.ai.phases import LAYER_OF, phase_name   # phases.layer_of は知らない名前にも「塗り」を返すので、表をじかに引く
    got = LAYER_OF.get(phase_name(phase))
    return got if got in KINDS else None


def kind_of(tag: dict) -> str:
    """known_kind と同じ。種類の引けない印の絵も捨てずに「塗り」に置く（窓が知らせる。pro_tool_draw の _tell_unknown_phase）"""
    return known_kind(tag) or "塗り"


def paper_color(rgb: np.ndarray, given: np.ndarray | None = None) -> np.ndarray:
    """線の絵の紙の色（四隅の色の中央）。紙が真っ白でない線の絵でも、紙を透明にするため。
    given（各画素の不透明度）を渡すと、絵のある所（不透明な所）を囲む四角の四隅を見る。
    キャンバスと大きさの違う工程の絵は fit が余白を透明な黒で埋めるので、キャンバスの四隅を読むと紙の色が黒になり、
    線がほとんど全部透明になった（前の絵がある 300x300 のキャンバスで、ラフ画とアタリのレイヤーが空になった）"""
    if given is not None:
        ys, xs = np.nonzero(given > 0.5)
        if len(ys):
            rgb = rgb[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = rgb.shape[:2]
    k = max(2, min(w, h) // 20)
    corners = np.concatenate([rgb[:k, :k].reshape(-1, 3), rgb[:k, -k:].reshape(-1, 3),
                              rgb[-k:, :k].reshape(-1, 3), rgb[-k:, -k:].reshape(-1, 3)])
    return np.median(corners, axis=0).astype(np.float32)


def _box_mean(a: np.ndarray, r: int) -> np.ndarray:
    """(2r+1) 四方の箱の和（端は箱を縮める）。積分画像で絵の大きさに比例する時間で出す"""
    h, w = a.shape[:2]
    c = np.zeros((h + 1, w + 1) + a.shape[2:], np.float64)
    c[1:, 1:] = a.cumsum(0).cumsum(1)
    y0, y1 = np.clip(np.arange(h) - r, 0, h), np.clip(np.arange(h) + r + 1, 0, h)
    x0, x1 = np.clip(np.arange(w) - r, 0, w), np.clip(np.arange(w) + r + 1, 0, w)
    return c[y1][:, x1] - c[y0][:, x1] - c[y1][:, x0] + c[y0][:, x0]


def _shrink(a: np.ndarray, f: int) -> np.ndarray:
    """f 四方ずつの平均で縮める（端の余りは最後の升に入れずに捨てる）"""
    h, w = (a.shape[0] // f) * f, (a.shape[1] // f) * f
    a = a[:h, :w]
    return a.reshape(h // f, f, w // f, f, *a.shape[2:]).mean(axis=(1, 3))


def _grow(a: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """縮めた紙の色を、元の大きさへ滑らかに戻す（色ごとに双一次で）"""
    return np.dstack([np.asarray(Image.fromarray(a[..., c].astype(np.float32), "F").resize(size, Image.BILINEAR))
                      for c in range(a.shape[2])])


def _spread(rgb: np.ndarray, near: np.ndarray, base: np.ndarray) -> np.ndarray:
    """near の画素だけを近くで平均した色（画素ごと）。近くに near が無い所は、広く平均した色で埋める"""
    h, w = rgb.shape[:2]
    f = max(1, min(w, h) // 96)
    nf = near.astype(np.float32)
    small_n, small_v = _shrink(nf, f), _shrink(rgb * nf[..., None], f)
    sh, sw = small_n.shape
    r = max(2, min(sw, sh) // 16)
    paper = np.broadcast_to(base, small_v.shape).astype(np.float64)
    known = np.zeros((sh, sw), bool)
    for radius in (r, r * 4, max(sh, sw)):   # 近くに紙の見えない所（大きな黒い面など）は、広く平均した紙の色で埋める
        weight, total = _box_mean(small_n, radius), _box_mean(small_v, radius)
        fill = (weight > 0.25) & ~known
        paper = np.where(fill[..., None], total / np.maximum(weight, 1e-6)[..., None], paper)
        known |= fill
        if known.all():
            break
    return np.maximum(_grow(paper, (w, h)) if f > 1 else paper, 1.0).astype(np.float32)


def _lift(paper: np.ndarray, rgb: np.ndarray) -> np.ndarray:
    """紙より暗い量（0〜255）。線の不透明度と同じ物差し"""
    return ((paper - rgb) / paper).max(axis=-1) * 255.0


def _grain(lift: np.ndarray) -> float:
    """紙の粒の大きさ（揺れの中央値からの散らばり。外れに強い見積もり）"""
    if not lift.size:
        return 0.0
    return float(np.median(np.abs(lift - np.median(lift))) * 1.4826)


def local_paper(rgb: np.ndarray, given: np.ndarray) -> tuple[np.ndarray, float]:
    """画素ごとの紙の色と、紙の粒の大きさ（不透明度の 0〜255 の単位）。
    四隅の色 1 つを紙にすると、周辺減光や左右の傾きのある紙では、四隅より暗い所の紙全体が薄い灰色として残った
    （端 248・真ん中 236 の紙で、線の無い所の 8 割に不透明度が残った）。線ではない所（四隅の紙の色に近い所）だけを
    近くで平均して紙の色にし、線の所は周りの紙から埋める。1 度目の平均には線の縁のぼかし（紙より少し暗い所）が入って
    紙の色が暗くなるので、1 度目の紙の色より粒の揺れ以上に暗い所を外して、もう 1 度平均する。
    窓の糸で工程の絵ごとに呼ぶので、紙の色は縮めた絵で求めてから戻す（832x1216 で元の大きさのままだと 1.6 秒かかった）"""
    base = np.maximum(paper_color(rgb, given), 1.0)
    near = (np.abs(rgb - base).max(axis=2) <= PAPER_NEAR) & (given > 0.5)
    if near.sum() < 16:
        return np.broadcast_to(base, rgb.shape).astype(np.float32), 0.0
    ys, xs = np.nonzero(near)
    step = max(1, len(ys) // 20000)   # 粒の見積もりは間引いた紙の画素で足りる（中央値の並べ替えを軽くする）
    ys, xs = ys[::step], xs[::step]
    first = _spread(rgb, near, base)
    lift = _lift(first, rgb)
    grain = _grain(lift[ys, xs])
    near &= lift <= max(1.5, 2.5 * grain)
    if near.sum() < 16:
        return first, grain
    paper = _spread(rgb, near, base)
    # 四隅の紙の色との差が小さい所は四隅の色のままにする。白い紙の線の絵では、線の縁のぼかしで平均がわずかに暗くなり、
    # 薄い縁が透明に切られて、白い紙に重ねた見え方が元の線の絵とずれた
    paper = np.where((np.abs(paper - base).max(axis=2) <= PAPER_SNAP)[..., None], base.astype(np.float32), paper)
    keep = near[ys, xs]
    return paper, _grain(_lift(paper[ys, xs][keep], rgb[ys, xs][keep]))


def line_layer(img: Image.Image, mono: bool = False) -> Image.Image:
    """紙の上の線の絵を、線だけのレイヤー（RGBA）にする。紙は透明、線の暗さは不透明度にする。
    白い紙の上に重ねると、元の線の絵とほぼ同じに見える（紙が白でない絵は、紙のむらの分だけ明るくなる）。
    mono は鉛筆の線（ラフ画）で、色を捨てて明るさだけにする。下描きの描き重ねが色を少し持ち込んでも、
    鉛筆の線に色を付けない。アタリは色鉛筆の線なので mono にしない"""
    rgba = np.asarray(img.convert("RGBA"), np.float32)
    rgb, given = rgba[..., :3], rgba[..., 3] / 255.0
    if mono:
        gray = rgb @ np.array([0.299, 0.587, 0.114], np.float32)
        rgb = np.repeat(gray[..., None], 3, axis=2)
    paper, grain = local_paper(rgb, given)
    alpha = np.clip(((paper - rgb) / paper).max(axis=2), 0.0, 1.0) * given   # 紙より暗いほど濃い
    alpha[alpha * 255.0 < max(FAINT, GRAIN_K * grain)] = 0.0
    a = np.maximum(alpha, 1e-6)[..., None]
    color = np.clip((rgb - 255.0 * (1.0 - a)) / a, 0.0, 255.0)   # 白の上に α で重ねて元の色になる色
    out = np.dstack([color, alpha * 255.0])
    out[alpha <= 0] = 0
    return Image.fromarray(np.round(out).astype(np.uint8), "RGBA")


def line_overlay(line: Image.Image, colored: Image.Image, *, trace: bool = True) -> Image.Image:
    """清書の線のレイヤー（RGBA。紙は透明）と、塗ったあとの見え方（colored）から、塗りの上に重ねる線のレイヤー（RGBA）を作る。
    線の形と濃さ（不透明度）は清書の線のまま。trace なら線の色を、線の周りの塗りの色を暗くした色（色トレス）にする。
    trace でなければ清書の線の色のまま。線の無い所は透明"""
    from scipy import ndimage
    ln = np.asarray(line.convert("RGBA"), np.float32)
    alpha = ln[..., 3]
    out = np.zeros(ln.shape, np.uint8)
    on = alpha > 0
    if not on.any():
        return Image.fromarray(out, "RGBA")
    if trace:
        rgb = np.asarray(colored.convert("RGB").resize(line.size), np.float32)
        # 線の上の画素は線そのものの色なので外し、線の外の色だけを周りから平均する（線の両側の塗りの色）
        free = (alpha < 8).astype(np.float32)
        size = 2 * TRACE_SPREAD + 1
        weight = ndimage.uniform_filter(free, size)
        around = np.stack([ndimage.uniform_filter(rgb[..., c] * free, size) for c in range(3)], axis=2)
        around = np.where(weight[..., None] > 1e-3, around / np.maximum(weight[..., None], 1e-3), rgb)
        color = around * TRACE_DARK
    else:
        color = ln[..., :3]
    out[on, :3] = np.clip(np.round(color[on]), 0, 255).astype(np.uint8)
    out[on, 3] = np.round(alpha[on]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def paint_layer(picture: Image.Image, below: Image.Image, *, exact: bool = False) -> Image.Image:
    """工程の色の絵のうち、下のレイヤーの見え方（below）と違う所だけを持つレイヤー（RGBA）。同じ所と、絵の外（透明）は透明にする"""
    p = np.asarray(picture.convert("RGBA"), np.int16)
    b = np.asarray(below.convert("RGB").resize(picture.size), np.int16)
    differ = (np.abs(p[..., :3] - b).max(axis=2) > (0 if exact else SAME_MOST)) & (p[..., 3] > 0)
    out = np.zeros(p.shape, np.uint8)
    out[differ, :3] = p[differ, :3]
    out[differ, 3] = 255
    return Image.fromarray(out, "RGBA")


LIGHT_KINDS = ("影", "落ち影", "明暗")   # 明度の効果だけを持つレイヤー（#449。replay_job の light と同じ組）


def light_layer(picture: Image.Image, below: Image.Image) -> Image.Image:
    """picture の明るさに合わせる、明度の効果だけのレイヤー（RGBA）。暗くする所は黒、明るくする所は白の膜で、濃さだけを変える。
    色相の違いはこのレイヤーに持たない（影・明暗に色を書くと、隠しても色が残り、色は塗りの側で直せなかった。#449）"""
    w8 = np.array([0.299, 0.587, 0.114], np.float32)
    lp = np.asarray(picture.convert("RGB"), np.float32) @ w8
    lb = np.asarray(below.convert("RGB").resize(picture.size), np.float32) @ w8
    dark = lp < lb
    a = np.where(dark, 1.0 - lp / np.maximum(lb, 1.0), (lp - lb) / np.maximum(255.0 - lb, 1.0))
    a8 = np.clip(np.round(np.clip(a, 0.0, 1.0) * 255.0), 0, 255)
    if picture.mode == "RGBA":
        a8[np.asarray(picture)[..., 3] == 0] = 0
    out = np.zeros((*lp.shape, 4), np.uint8)
    out[..., :3] = np.where(dark[..., None], 0, 255).astype(np.uint8)
    out[..., 3] = a8.astype(np.uint8)
    out[a8 == 0] = 0
    return Image.fromarray(out, "RGBA")


def layer_target(kind: str, picture: Image.Image, below: Image.Image, fill_picture: Image.Image | None = None,
                 by_edges: bool = True, prior: Image.Image | None = None) -> Image.Image:
    """kind のレイヤーに描く手本（重ねたときにこう見えてほしい絵）。picture はその工程の絵、below はこのレイヤーの下の見え方、
    fill_picture は塗りの工程の絵（明暗で、塗りの工程の絵のハイライトを分けるのに使う）。どれも同じ大きさ。
    by_edges なら、工程の絵はもう受け持ちだけに分けてある（paint/undercoat.py）。塗り・仕上げは工程の絵そのもの、ほかは、前の工程の絵
    prior（無ければ below）から変わった分を below に重ねた物。前の工程の筆の小さなずれを、影や光の形と取り違えない
    by_edges でなければ（分けていない絵を、筆を使わずに分けて置く道）:
    - 塗り: 物ごとの固有色だけの絵（light_steps.base_split の flat）。塗りの工程の絵の陰影とハイライトは入れない
    - 細部: 工程の絵が塗りの工程の絵（fill_picture）と違う所だけ工程の絵、ほかは下の見え方のまま（描き足した所だけを持つ）
    - 影: 工程の絵のうち、下の見え方より暗い所だけ（粒をならした明るさで比べる。明るい所は下の見え方のまま。影のレイヤーに光を描かない）
    - 明暗: 工程の絵のうち、塗りの工程の絵でハイライトだった画素（固有色より SPLIT_SHADE より明るい画素）を除いた所。
      除いた所はハイライトのレイヤーが描く
    - ハイライト: 工程の絵のうち、下の見え方より明るい所だけ（暗い所は下の見え方のまま）
    - 仕上げ・ほか: 工程の絵そのもの（上に重ねて、見え方を工程の絵に合わせる）"""
    from atelier.ai import light_steps
    if by_edges:
        return _stage_target(kind, picture, below, fill_picture if prior is None and kind == "細部" else prior)
    if kind == "塗り":
        # 固有色は、粒を 3×3 の中央値でならした絵から求める。模型の絵の粒のまま求めると、陰のある暗い面（茶色の髪の影の側）の
        # 粒が細い暗い画素（線）とみなされて元の色のまま残り、塗りの手本が水玉のような点の集まりになった（256×384 の試しの絵）
        # 中央値と元の色の差が GRAIN_MOST を超える画素（形の角、細い線）は元の色のまま（角を丸めない）
        from PIL import ImageFilter
        rgb = picture.convert("RGB")
        a = np.asarray(rgb, np.int16)
        from atelier.ai.morphology import banded
        m = np.asarray(banded(rgb, ImageFilter.MedianFilter(3)), np.int16)
        calm = np.where((np.abs(m - a).max(axis=2) <= GRAIN_MOST)[..., None], m, a).astype(np.uint8)
        # 線は flat_shapes が面ごとに除く。ここで画素の太さだけを見て除くと、髪の細い房まで線とみて背景の色で埋めた
        # by_edges=False は Plus。塗りの段の絵は、もう固有色に分け終えている。元の絵の縁で分け直すと、物の縁のぼけに
        # 紙とも面とも違う色が残った
        out = np.asarray(light_steps.base_split(Image.fromarray(calm), ink=below if by_edges else None)["flat"].convert("RGB"))
        if not by_edges or np.asarray(below.convert("L")).min() >= light_steps.INK_CORE:
            # 清書の線がまだ無い絵では、線と髪の房を分ける手がかりが無い。塗りに線が出ないよう、細い暗い画素は外す
            out = without_lines(out)
            if by_edges:
                out = without_lines(out)   # 元の絵の縁で分けた面には、太い線の芯を外したあとに、線の縁だった細い面が残る
        k = max(2, min(a.shape[:2]) // 20)
        if np.median(np.concatenate([a[y, x].reshape(-1, 3) for y in (slice(k), slice(-k, None)) for x in (slice(k), slice(-k, None))]),
                     axis=0).min() < RIM_PAPER:
            # 四隅が紙でない絵（背景まで色のある場面）には、塗らずに残す紙が無い。下の紙と人物の外の縁の決まりは当てない。
            # 当てると、明るい窓を紙とみて清書の線をそのまま残し、下塗りの窓に黒い筋が並んだ（B-541）
            return Image.fromarray(out)
        # 手本が紙でない（線や線の縁のぼけの）画素を、固有色の絵が紙の色にまとめた所は塗らない（下の見え方のまま）。
        # 塗りは不透明なので、そこに紙の色を置くと、描いた外の線の上に白い筋が現れた（B-363）。
        # 下の見え方が紙の所（線が描かれていない所）は固有色のまま塗る。白に近い固有色の面（白い肩当て）まで下の見え方にすると、
        # 面の丸ごとが紙の白のまま残った（B-369）
        b = np.asarray(below.convert("RGB").resize(picture.size))
        bare = _paper_like(out) & ~_paper_like(a) & ~_paper_like(b)
        if bare.any():
            out = out.copy()
            out[bare] = b[bare]
        # 人物の外の縁（外の紙から RIM_REACH 画素まで）で、手本が紙でなく下も紙の所（清書の線が手本の外の線の外寄りの縁まで
        # 届いていない所）は、いちばん近い面の色で埋める。紙の色のままにすると、人物の外の縁の内側に紙の白が残った
        # （剣士 540×1000 の Plus の塗りの段で 4,912 画素）。手本の色（線の暗さ）を置くと、塗りのレイヤーに線が入る
        from scipy import ndimage
        sheet = a.min(axis=-1) >= RIM_PAPER
        lab, _ = ndimage.label(sheet)
        edge = np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]])
        outside = np.isin(lab, edge[edge > 0])
        rim = ~outside & (ndimage.distance_transform_edt(~outside) <= RIM_REACH)
        blank = _paper_like(out)
        gap = rim & blank & _paper_like(b)
        if gap.any() and (~blank).any():
            # 面から離れた所は埋めない（面との間に紙が残り、埋めた所が細い線のように浮いた）
            far, near = ndimage.distance_transform_edt(blank, return_indices=True)
            gap &= far <= RIM_REACH
            # 面の色が、紙のまま残すより手本の色から遠くなる画素は埋めない（_rim_closer）。暗い面（黒い髪・黒い袖）の外の縁の、
            # 手本では紙に近い明るい灰（線の縁のぼけ）の画素まで暗い面の色で埋め、紙の上に黒い点が並んだ（B-407）
            face = out[near[0], near[1]]
            gap &= _rim_closer(face, out, a)
            out = out.copy()
            out[gap] = face[gap]
            blank = _paper_like(out)
        # 人物の外（外の紙につながる紙の色の所）で、手本が紙でなく下に線のある所には、何も置かない（下の見え方のまま）。
        # 塗りは不透明なので、外の紙の色を置くと、清書の外の線の外寄りの半分が紙の白で消えた。手本が紙の所（清書の線が手本の
        # 線より外へはみ出した所）は紙の色を置く（残すと、人物の外に線の暗い画素が浮いた）
        lab, _ = ndimage.label(blank)
        edge = np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]])
        beyond = np.isin(lab, edge[edge > 0]) & ~_paper_like(b) & ~_paper_like(a)
        if beyond.any():
            out = out.copy()
            out[beyond] = b[beyond]
        return Image.fromarray(out)
    if kind == "細部" and fill_picture is not None:
        # 細部は、細部の工程が下塗りの絵に描き足した所だけ。下の「塗り」は固有色だけなので、細部の工程の絵そのものを手本にすると、
        # 下塗りの絵の陰影（肌のなめらかな明るさの変化）と線の縁まで細部のレイヤーが 1 色ずつの筆で塗り直し、面に段と斑が、
        # 境目に色の点が出た（細部の工程が 1 画素も変えていない回で 64×96 に 1,245〜1,355 画素、筆 244〜534 本）。
        # 下塗りの陰影は影・明暗・ハイライトのレイヤーが受け持つ（上の 塗り の説明）
        p = np.asarray(picture.convert("RGB"))
        b = np.asarray(below.convert("RGB").resize(picture.size))
        f = np.asarray(fill_picture.convert("RGB").resize(picture.size), np.int16)
        added = np.abs(p.astype(np.int16) - f).max(axis=2) > SAME_MOST
        return Image.fromarray(np.where(added[..., None], p, b).astype(np.uint8))
    if kind not in ("影", "落ち影", "明暗", "ハイライト"):
        return picture
    p = np.asarray(picture.convert("RGB"))
    b = np.asarray(below.convert("RGB").resize(picture.size))
    w8 = np.array([0.299, 0.587, 0.114], np.float32)
    lp, lb = p.astype(np.float32) @ w8, b.astype(np.float32) @ w8
    if kind in ("影", "落ち影"):
        # 暗い所は、粒をならした明るさで SHADE_MIN より暗い所。画素ごとに比べると、模型の絵の粒の違いで暗い画素と明るい画素が
        # まだらに混ざり、影のレイヤーが水玉のような点の集まりになった
        from atelier.paint.human_paint import _blur
        darker = _blur(lp, 1) < _blur(lb, 1) - SHADE_MIN
        # 1 画素で SHADE_EDGE より暗い所も影にする（粒の揺れはこれより小さい）。ならした明るさだけで見ると、下塗りの面の境が
        # 手本の面の縁より 1〜2 画素外へ出た所（暗い面の脇の白い面の階段）では、周りの下の暗い画素で下のならした明るさが下がり、
        # 手本が下より 60〜100 暗い画素を影にしなかった。白い面の色のまま残り、暗い面の縁に白い筋が出た（832×1216 の灰色の紙の手本で 17 画素）
        darker |= lp < lb - SHADE_EDGE
        # 影の所でも、粒で下より明るい色は下の色のまま（影のレイヤーは暗くするだけ。乗算と同じ向き）。
        # 明るさで画素ごとに選び、色は手本の色をそのまま使う。前は RGB の成分ごとに小さい方を選び、橙の下地に青い影を
        # 置くと (60,110,40) のような手本にも下塗りにも無い色になった（#438）
        return Image.fromarray(np.where((darker & (lp < lb))[..., None], p, b).astype(np.uint8))
    if kind == "ハイライト":
        # ハイライトは明るくする所だけ（スクリーンと同じ向き）。粒をならした明るさで下より SHADE_MIN 明るい所に、下より明るい色だけを置く。
        # 前は工程の絵そのものを手本にし、ハイライトのレイヤーが前の工程の色を暗い色や別の色で塗り替えていた
        from atelier.paint.human_paint import _blur
        lighter = _blur(lp, 1) > _blur(lb, 1) + SHADE_MIN
        # 色は成分ごとの大きい方ではなく、明るさで画素ごとに選んだ手本の色（影と同じ訳。#438）
        return Image.fromarray(np.where((lighter & (lp > lb))[..., None], p, b).astype(np.uint8))
    if fill_picture is None:
        return picture
    high = light_steps.base_split(fill_picture.convert("RGB").resize(picture.size))["high"]
    out = p.copy()
    out[high] = b[high]
    return Image.fromarray(out)


STAGE_FULL = 2.0   # _stage_target: 工程の絵の変わり方がこれ以上（0〜255）なら、その工程の受け持ちとして、前の筆のずれも残らず合わせる


def _stage_target(kind: str, picture: Image.Image, below: Image.Image, prior: Image.Image | None) -> Image.Image:
    """分けてある工程の絵から、kind のレイヤーに描く手本。影・明暗は明るさだけの膜（色みは変えない。#449）、細部とハイライトは
    色のある分も。前の工程の絵からの変わり方で決めるので、下の見え方のずれを、離れた点や縁の筋にして拾わない"""
    from atelier.paint import undercoat
    if kind == "塗り":   # 線は細部が描く。塗りの筆で線が現れないようにする
        from atelier.ai import light_steps
        inked = np.asarray(below.convert("L")).min() < light_steps.INK_CORE
        return Image.fromarray(undercoat.without_lines(np.asarray(picture.convert("RGB")), strands=inked))
    p = np.asarray(picture.convert("RGB"), np.float32)
    if kind not in ("細部", "影", "落ち影", "明暗", "ハイライト"):
        return Image.fromarray(p.astype(np.uint8))
    b = np.asarray(below.convert("RGB").resize(picture.size), np.float32)
    was = b if prior is None else np.asarray(prior.convert("RGB").resize(picture.size), np.float32)
    if kind == "細部" and prior is not None:
        # 塗りから除いた線も、細部の受け持ち。塗りが髪の房も除いた絵（清書の線の無い絵）かは、今の見え方に近い方で決める
        was = min((undercoat.without_lines(was.astype(np.uint8), strands=x).astype(np.float32) for x in (True, False)),
                  key=lambda x: float(np.abs(x - b).mean()))
    # 受け持ちの所では、前の工程の筆のずれも一緒に合わせる（受け持ちの薄い縁ほど弱く。境に段を作らない）
    there = np.clip(np.abs(p - was).max(axis=2, keepdims=True) / STAGE_FULL, 0, 1)
    if kind in ("細部", "ハイライト"):
        got = b + p - was + (was - b) * there
    else:
        w8 = np.array([0.299, 0.587, 0.114], np.float32)
        now, to, have = was @ w8, p @ w8, b @ w8
        want = np.where(to < now, have * to / np.maximum(now, 1), have + (255 - have) * (to - now) / np.maximum(255 - now, 1))
        want = np.where((p == was).all(axis=2), have, np.where(to < now, np.minimum(want, have), np.maximum(want, have)))
        if kind in ("影", "落ち影"):   # 影のレイヤーは暗くするだけ（光はほかの工程が描く）
            want = np.minimum(want, have)
        dark, light = want / np.maximum(have, 1), (want - have) / np.maximum(255 - have, 1)
        got = np.where((want < have)[..., None], b * dark[..., None], b + (255 - b) * light[..., None])
    return Image.fromarray(np.clip(np.round(got), 0, 255).astype(np.uint8))


def prior_of(kind: str, pictures: dict):
    """工程の絵の表 pictures（レイヤーの種類 → 絵）のうち、kind のすぐ前の色の工程の絵。無ければ None"""
    before = COLOR_KINDS[:COLOR_KINDS.index(kind)] if kind in COLOR_KINDS else ()
    return next((pictures[k] for k in reversed(before) if pictures.get(k) is not None), None)


GRAIN_MOST = 12   # layer_target の塗り: 模型の絵の粒とみる、3×3 の中央値との差の上限（0〜255。私の推測）
SHADE_MIN = 3.0   # layer_target の影: ならした明るさがこれより暗い所を影とみる（0〜255。模型の絵の粒の揺れより少し大きく。私の推測）
SHADE_EDGE = 32.0  # layer_target の影: 1 画素の明るさがこれより暗い所も影とみる（模型の絵の粒の揺れより十分大きく。私の推測）


LINE_DEPTH = 40    # without_lines: 周りの面より暗さがこれを超える細い画素を線とみる（明るさ 0〜255。私の推測）
LINE_DARK = 128    # without_lines: 線とみる画素の明るさの上限（0〜255。私の推測）
DARK_LUM = 70      # without_lines: 黒に近いとみる明るさの上限（light_steps.LINE_DARK と同じ）
DARK_FACE = 0.6    # without_lines: 線の太さの 9 倍の広さの中で、暗い画素がこの割合を超える所は暗い面とみる（私の推測）
LINE_EDGE = 20     # without_lines: 線とみた画素に接し、周りより暗さがこれを超える画素は線の縁のにじみとみる（私の推測）


def without_lines(rgb: np.ndarray) -> np.ndarray:
    """塗り（下塗り）の手本から、細い暗い線（線画・清書の線、模型の絵の主線と中の線）を除き、周りの面の色で埋めた絵。
    線は線画・清書の工程の物で、塗りの工程で線が現れないようにする。線の太さより広い暗い面（黒い髪、瞳）は残す。
    幅は絵の長い辺 600 画素ごとに 2 画素（832×1216 で 5 画素の窓。私の推測）。面の色は、明るさの閉じ（最大→最小）で
    線を消した明るさに一番近い、近くの線でない画素の色"""
    from PIL import ImageFilter
    from atelier.ai.morphology import banded, max_filter, min_filter
    a = np.asarray(rgb, np.uint8)
    h, w = a.shape[:2]
    k = 2 * max(2, round(max(h, w) / 600)) + 1
    luma = Image.fromarray(a).convert("L")
    closed = np.asarray(banded(banded(luma, ImageFilter.MaxFilter(k)), ImageFilter.MinFilter(k)), np.int16)
    lum = np.asarray(luma, np.int16)
    depth = closed - lum
    # 線は暗い色の細い画素だけ。明るい色の細い物（紙の上の淡い髪の毛先、薄い色の飾り）は物の色なので残す
    line = (depth > LINE_DEPTH) & (lum < LINE_DARK)
    # 黒に近い画素が周りの半分を超える所は、線でなく暗い面（光の筋の間の黒い髪）。茶色や赤の面の中の線は、今まで通り線とみる。線とみて埋めると、光の色が髪に広がった（B-541）
    # 暗い面には、線の太さの 5 倍より広い芯がある（1 画素の光の筋はふさいで見る）。割合だけで見ると、膝や靴の縁の太い線まで暗い面とみて残した
    dark = lum < DARK_LUM
    o = 5 * k | 1
    # 広い窓は morphology で掛ける。Pillow の順位のフィルターは窓の幅の 2 乗で遅く、計算の間は画面のスレッドも止まる（B-549）
    core = max_filter(min_filter(max_filter(dark.astype(np.uint8), 3), 3 + o - 1), o) > 0
    r = 4 * k
    line &= ~core | (_box_mean(dark.astype(np.float32), r) <= DARK_FACE * _box_mean(np.ones((h, w), np.float32), r))
    if not line.any():
        return a
    grown = line.copy()
    grown[1:] |= line[:-1]
    grown[:-1] |= line[1:]
    grown[:, 1:] |= line[:, :-1]
    grown[:, :-1] |= line[:, 1:]
    line = line | (grown & (depth > LINE_EDGE))
    return _fill_from_one_neighbour(a, line)


def _fill_from_one_neighbour(a: np.ndarray, todo: np.ndarray) -> np.ndarray:
    """todo の画素を、外側から 1 画素ずつ、隣の埋まった画素 1 つの色をそのまま写して埋める（色の面の固有色を 1 色ずつ置く。#453）。
    fill_under_lines のように周りの平均で埋めると、髪と肌の間の線の所に 2 つの面を混ぜた新しい色（tests/test_plus_fill_gaps の人物の絵で 603 色）が生まれ、
    面の色でも紙の色でもない筋が塗りに残った。紙の白より色のある隣を先に選ぶ（外の線の下を人物の側の色で埋める。fill_under_lines と同じ）"""
    todo = np.asarray(todo, bool)
    h, w = todo.shape
    # 見るのは、前の回に埋めた画素の隣だけにする（fill_under_lines と同じ）。前は毎回、絵全体の紙の色と 8 方向の隣を計算し直し、
    # 線だけの絵（清書）では 1 画素ずつ何百回も回って、832×1216 で 58 秒の計算になった（B-552）
    W = w + 2   # 絵の外に 1 画素の余白を付けた、平らな並び。余白は埋まった画素として数えない
    steps = [dy * W + dx for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1))]
    flat = np.pad(a, ((1, 1), (1, 1), (0, 0))).reshape(-1, a.shape[2])
    known, left = np.pad(~todo, 1).ravel(), np.pad(todo, 1).ravel()
    colored = known & ~_paper_like(flat)
    waiting = np.zeros(len(left), bool)   # 紙の側だけに隣がある画素（色のある側から届かないと分かるまで埋めない）
    at = np.nonzero(left)[0]

    def source(at, pool):
        """at の画素ごとに、pool の画素である隣（steps の順で初めの 1 つ）の番号。無ければ -1"""
        got = np.full(len(at), -1, np.int64)
        for step in steps:
            q = at + step
            take = (got < 0) & pool[q]
            got[take] = q[take]
        return got

    while True:
        # 色のある隣から埋められる画素が 1 つでもあるうちは、紙の側から埋めない。前は同じ回に紙の側からも埋め、外の線の
        # 外寄りの半分が紙と線の境目のぼけ（(236,234,227) のような白に近い色）で埋まり、塗りが外の線の上に白い筋を置いた
        src = source(at, colored)
        hit = src >= 0
        rest = at[~hit]
        waiting[rest[source(rest, known) >= 0]] = True
        if not hit.any():   # 色のある隣があればその色、無ければ紙の色
            at = np.nonzero(waiting)[0]
            if not len(at):
                break
            src = source(at, known)
            hit = src >= 0
        new, src = at[hit], src[hit]
        flat[new] = flat[src]
        known[new], left[new], waiting[new] = True, False, False
        colored[new] = colored[src]   # 写した色なので、紙の色かどうかも写す元と同じ
        at = np.unique(np.concatenate([new + step for step in steps]))
        at = at[left[at]]
    return flat.reshape(h + 2, W, -1)[1:-1, 1:-1].copy()


RIM_PAPER = 235    # 塗り: 人物の外の縁で、各色の最小がこれより暗い手本の画素は色のある所とみる（紙は 235 以上）
RIM_REACH = 3      # 塗り: 外の紙からこの画素数までを人物の外の縁とみる（私の推測）
RIM_FACE = 50      # reach_rim: 外の縁を埋める色に選ぶ面の、同じ色の画素の数の下限（私の推測）
PAPER_LIGHT = 225   # _paper_like: 明るさがこれ以上で
PAPER_GRAY = 24     # 色味（各色の差の最大）がこれ以下の画素は、紙か、紙と線の境目のぼけとみる（線の下を埋める色に選ばない。私の推測）


def rim_band(fill, source) -> np.ndarray:
    """rim_plan が埋めるかを決める画素（bool）。元の絵の人物の外の縁（外の紙から RIM_REACH 画素まで）で、塗りの段の絵が紙の色の所。
    _rim_closer で埋めずに紙のまま残した画素も入る。ほかの色の段は、この画素を塗りの段と同じ色にそろえる（plus_pipeline）。
    そろえないと、紙のまま残した画素に段ごとの粒の違いが残り、影・明暗の筆が外の縁の離れた 1 画素へ筆を上げずに跳んだ"""
    from scipy import ndimage
    f = np.asarray(fill.convert("RGB"))
    a = np.asarray(source.convert("RGB").resize(fill.size))
    sheet = a.min(axis=-1) >= RIM_PAPER
    lab, _ = ndimage.label(sheet)
    edge = np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    outside = np.isin(lab, edge[edge > 0])
    blank = f.min(axis=-1) >= RIM_PAPER
    return ~outside & (ndimage.distance_transform_edt(~outside) <= RIM_REACH) & blank


def rim_plan(fill, source) -> list:
    """reach_rim の埋め方（(埋める行, 埋める列, 写す元の行, 写す元の列) を埋める順に並べた物）。
    元の絵の人物の外の縁（外の紙から RIM_REACH 画素まで）で、元の絵が紙でないのに塗りの段の絵が紙の色になった画素を、
    広い面から埋める所だけを通って 1 画素ずつ広げて埋める。埋める画素は、どれも同じ色になる隣の画素から写す"""
    from scipy import ndimage
    f = np.asarray(fill.convert("RGB"))
    a = np.asarray(source.convert("RGB").resize(fill.size))
    blank = f.min(axis=-1) >= RIM_PAPER
    back = rim_band(fill, source)
    if not back.any() or blank.all():
        return []
    # 写す元は広い面の色だけ。小さな色の粒を元にすると、粒が外の縁に沿って広がり、塗りの筆が細い筆で何度も通った
    key = (f[..., 0].astype(np.int64) << 16) | (f[..., 1].astype(np.int64) << 8) | f[..., 2]
    _, inv, count = np.unique(key, return_inverse=True, return_counts=True)
    done = ~blank & (count[inv.reshape(key.shape)] >= RIM_FACE)
    h, w = blank.shape
    plan = []
    cur = f.copy()   # 埋めたあとの色（写す元の色を、埋めた順にたどる）
    for _ in range(h + w):
        grow = back & ~done & ndimage.binary_dilation(done, structure=np.ones((3, 3), bool))
        if not grow.any():
            break
        got = np.zeros_like(grow)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                src = np.zeros_like(done)
                src[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)] = done[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
                take = grow & ~got & src
                if take.any():
                    ys, xs = np.nonzero(take)
                    # 面の色が紙のままより元の絵の色から遠くなる画素は埋めない（_rim_closer。暗い面の外の明るいぼけに黒い点を置かない。B-407）
                    ok = _rim_closer(cur[ys - dy, xs - dx], f[ys, xs], a[ys, xs])
                    ys, xs = ys[ok], xs[ok]
                    if len(ys):
                        plan.append((ys, xs, ys - dy, xs - dx))
                        cur[ys, xs] = cur[ys - dy, xs - dx]
                        got[ys, xs] = True
        done |= got
        back &= ~grow   # 埋めなかった画素は紙のまま（次の回に試し直さない。そこから先へも広げない）
    return plan


RIM_DARKER = 60   # _rim_closer: 手本よりこれ以上暗い面の色は、紙の方が手本に近い画素には置かない（明るさ 0〜255。私の推測）


def _rim_closer(face, paper, picture) -> np.ndarray:
    """外の縁を埋めるとき、面の色 face を置いてよい画素か（bool）。外の縁の画素は、外の線（暗い）か、面と紙の間のぼけ。
    手本より RIM_DARKER 以上暗い面の色を、紙の色 paper のままの方が手本 picture に近い画素（暗い面の外の明るいぼけ）に置くと、
    紙の上の黒い点になるので置かない。明るい面の色を外の線の上に置くのは今までどおり（線は色で消えてよい。B-370 の白い縁を残さない）"""
    p = np.asarray(picture, np.int16)[..., :3]
    f = np.asarray(face, np.int16)[..., :3]
    to_face = np.abs(f - p).max(axis=-1)
    to_paper = np.abs(np.asarray(paper, np.int16)[..., :3] - p).max(axis=-1)
    w8 = np.array([0.299, 0.587, 0.114], np.float32)
    darker = (p.astype(np.float32) @ w8) - (f.astype(np.float32) @ w8) > RIM_DARKER
    return ~(darker & (to_face >= to_paper))


def reach_rim(fill, source):
    """塗りの段の絵（固有色の絵）の人物の外の縁を、rim_plan の順で埋めた絵。固有色の絵は外の線を隣の紙にまとめるので、
    人物の外の縁が紙になり、塗りが人物の形の縁まで届かなかった。元の絵の色（線の暗さ）は置かない（塗りの段に線が入る）。
    いちばん近い面の色を間を飛び越えて置くと、面から離れた所に 1 画素の色の点ができ、塗りの筆がその点へ筆を上げずに跳んだ"""
    f = np.asarray(fill.convert("RGB")).copy()
    for ys, xs, sy, sx in rim_plan(fill, source):
        f[ys, xs] = f[sy, sx]
    return Image.fromarray(f)


def _paper_like(a: np.ndarray) -> np.ndarray:
    """紙の色か、紙と線の境目のぼけ（紙の白に線の暗さが少し混ざった、色味の無い明るい画素）か（bool）。
    紙の白（PAPER_MIN）だけを紙とみると、境目のぼけの画素が「色のある隣」に選ばれ、線の下が白に近い色で埋まった"""
    a = np.asarray(a)
    rgb = a[..., :3].astype(np.int16)
    lum = rgb @ np.array([299, 587, 114]) // 1000
    return ((lum >= PAPER_LIGHT) & ((rgb.max(axis=-1) - rgb.min(axis=-1)) <= PAPER_GRAY)) | (rgb.min(axis=-1) >= PAPER_MIN)


def fill_under_lines(picture: Image.Image, ink: np.ndarray, ink_rgb: np.ndarray | None = None,
                     under: np.ndarray | None = None) -> Image.Image:
    """ink（線の芯の bool の配列）の画素のうち、手本が線の色（ink_rgb。清書のレイヤーの色）で描かれている画素を、
    周りの線でない画素の色で埋めた絵。色のレイヤーの手本に使う。
    色のレイヤーは線の下も面として塗り（線の形の穴を開けない）、色の筆が線をなぞらない。線は上の清書のレイヤーが受け持つ。
    under（(h, w, 3) の下の見え方）を渡すと、線の芯の画素を、下の見え方が同じ面の色（UNDER_SAME の内）の隣からだけ埋め、
    そういう隣の無い画素は下の見え方のまま（膜を置かない）にする。影から後の明度の膜（影・明暗）とハイライトに使う。
    下の塗りは外の線の下を人物の面の色で塗っているので、線の芯の膜は、その面の膜と同じでなければならない。
    隣を選ばずに埋めると、工程の絵が人物の外の紙や線の縁のぼけを灰色（明るさ 200 前後。紙ほど明るくない）にした所が
    「色のある隣」に選ばれ、外の線の下を面より明るい灰色で埋めた。明度の膜はそこを白い膜で明るくし、外の線の所に白い線が出た（B-457）"""
    a = np.asarray(picture.convert("RGB"), np.float32).copy()
    todo = np.asarray(ink, bool).copy()
    if todo.shape != a.shape[:2] or not todo.any():
        return picture.convert("RGB")
    orig = a.copy()
    if ink_rgb is None:
        ink_rgb = np.zeros_like(orig)
    to_ink = np.abs(orig - np.asarray(ink_rgb, np.float32)).max(axis=2)
    # 線の芯に重なっていても、手本の色が近くの線でない画素の色に線の色より近ければ、そこに描かれているのは面の色（埋めない）。
    # 線の色に近い暗い面（LINE_NEAR の内）は線とみなされ、紙の隣では紙の白で、面の境目では両側の平均の色で埋まり、
    # 仕上げの筆が暗い面に白や混ざった色を置いた（docs/knowledge/accuracy.md「線の芯に重なった面の色」）
    face = todo & (_near_face(orig, todo) < to_ink)
    todo &= ~face
    known = ~todo
    h, w = known.shape
    dirs = ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1))
    u = np.asarray(under, np.int16)[..., :3] if under is not None else None
    if u is not None and u.shape[:2] != (h, w):
        u = None
    # 埋めるのは、埋まっている画素の隣から 1 画素ずつ。計算するのは、前の回に埋めた画素の隣だけにする。前は毎回、絵の全部を
    # 計算し直した。同じ面の色の隣だけをたどるので、長い線では何百回も回り、画面の処理と取り合うと 100 秒を超えて筆が止まった（B-504）
    W = w + 2   # 絵の外に 1 画素の余白を付けた、平らな並び。余白は線でない画素として数えない
    steps = [dy * W + dx for dy, dx in dirs]
    fa = np.pad(a, ((1, 1), (1, 1), (0, 0))).reshape(-1, 3)
    fknown, ftodo = np.pad(known, 1).ravel(), np.pad(todo, 1).ravel()
    paper = _paper_like(fa)
    fu = np.pad(u, ((1, 1), (1, 1), (0, 0)), constant_values=-999).reshape(-1, 3) if u is not None else None
    waiting = np.zeros(len(ftodo), bool)   # 紙の側だけに隣がある画素（色のある側から届かないと分かるまで埋めない）
    at = np.nonzero(ftodo)[0]

    def around(at):
        """at の画素の、埋まっている隣の色の重み付きの和・重みの和・色のある隣が在るか"""
        acc, cnt = np.zeros((len(at), 3), np.float32), np.zeros(len(at), np.float32)
        near = np.zeros(len(at), bool)
        for step in steps:
            q = at + step
            ok = fknown[q]
            if fu is not None:
                # 隣の下の見え方が、この画素の下の見え方と同じ面の色か
                ok = ok & (np.abs(fu[q] - fu[at]).max(axis=1) <= UNDER_SAME)
            # 紙の白の画素の重みは小さくする。外の線の下は人物の側の色で埋める（人の塗り方と同じく、面の色を線の下まで塗る）。
            # 同じ重みで平均すると、外の線の外寄りの画素が紙の色になり、清書を隠すと人物の縁に白い穴が開いた
            wt = ok * np.where(paper[q], PAPER_WEIGHT, 1.0).astype(np.float32)
            acc += fa[q] * wt[:, None]
            cnt += wt
            near |= ok & ~paper[q]
        return acc, cnt, near

    while True:
        # 色のある隣を持つ画素から埋め、紙の側（紙と境目のぼけ）からは、色のある側から届かない画素だけを埋める。
        # 同じ回に両側から埋めると、外の線の外寄りの半分が紙と境目のぼけの色になり、塗りが外の線の上に白い筋を置いた
        acc, cnt, grow = around(at)
        waiting[at[~grow & (cnt > 0)]] = True
        if not grow.any():
            at = np.nonzero(waiting)[0]
            acc, cnt, _near = around(at)
            grow = cnt > 0
            if not grow.any():
                break
        new = at[grow]
        fa[new] = acc[grow] / cnt[grow][:, None]
        fknown[new], ftodo[new], waiting[new] = True, False, False
        paper[new] = _paper_like(fa[new])
        at = np.unique(np.concatenate([new + step for step in steps]))
        at = at[ftodo[at]]
    a = fa.reshape(h + 2, W, 3)[1:-1, 1:-1].copy()
    todo = ftodo.reshape(h + 2, W)[1:-1, 1:-1]
    if u is not None and todo.any():
        a[todo] = u[todo]   # 同じ面の隣が無い線の芯は、下の見え方のまま（膜を置かない）
    # 埋めるのは、手本がそこで線の色で描かれている画素だけ（手本が線の下も面の色で描いていれば、その色のまま）。
    # 明るさだけで線とみると、紙の隣の青い服や肌の縁まで紙の色で埋めて、塗りのレイヤーに穴が開いた
    line = to_ink <= LINE_NEAR
    out = np.where((np.asarray(ink, bool) & line & ~face)[..., None], a, orig)
    return Image.fromarray(np.clip(np.round(out), 0, 255).astype(np.uint8))


def _near_face(orig: np.ndarray, ink: np.ndarray) -> np.ndarray:
    """線の芯の各画素の色と、FACE_REACH 画素の内にある線の芯でない画素の色との差（各色の差の最大）の一番小さい値。
    線の芯でない画素と、近くに線でない画素が無い画素は無限大。線の芯の画素だけを測る（絵全体を測ると 768×1152 で 2 秒かかった）"""
    h, w = ink.shape
    r = FACE_REACH
    best = np.full((h, w), np.inf, np.float32)
    ys, xs = np.nonzero(ink)
    if not len(ys):
        return best
    here = orig[ys, xs]
    near = np.full(len(ys), np.inf, np.float32)
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if not (dy or dx):
                continue
            y, x = ys + dy, xs + dx
            ok = (y >= 0) & (y < h) & (x >= 0) & (x < w)
            y, x = np.clip(y, 0, h - 1), np.clip(x, 0, w - 1)
            ok &= ~ink[y, x]
            d = np.abs(orig[y, x] - here).max(axis=1)
            near = np.where(ok & (d < near), d, near)
    best[ys, xs] = near
    return best


PAPER_MIN = 250    # fill_under_lines: 紙の白とみる画素（各色の最小。refine の紙の見方と同じ）
PAPER_WEIGHT = 0.01   # fill_under_lines: 紙の白の画素の重み（色のある画素が隣に 1 つでもあれば、その色で埋める。私の推測）
FACE_REACH = 3     # fill_under_lines: 線の芯の画素が面の色かを、この画素数の内の線でない画素の色と比べて決める（私の推測）
LINE_NEAR = 48     # fill_under_lines: 清書の線の色とこれ以内の手本の画素を、線が描かれた画素とみる（各色の差の最大。私の推測）
UNDER_SAME = 24    # fill_under_lines の under: 下の見え方の差（各色の差の最大）がこれ以内の隣を、同じ面とみる（私の推測）


def fit(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """絵をキャンバスの大きさに、縦横比を保って真ん中に収める（はみ出さない。余りは透明）。同じ大きさならそのまま"""
    img = img.convert("RGBA")
    if img.size == tuple(size):
        return img
    w, h = size
    k = min(w / img.width, h / img.height)
    sw, sh = max(1, round(img.width * k)), max(1, round(img.height * k))
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(img.resize((sw, sh), Image.LANCZOS), ((w - sw) // 2, (h - sh) // 2))
    return out


COLOR_SHARE = 0.005   # 線の絵とみるのは、線だけの見え方と違う所がこの割合より少ない絵（私の推測の値）


def is_line_picture(img: Image.Image) -> bool:
    """線だけの絵（白い紙の上の線）か。線だけにした見え方（line_layer を白に重ねた物）と違う所が少なければ線の絵。
    線で終わる頼みの描き終わりの絵は、塗りの筆ではなく一番上の線のレイヤーに線の道具で描く"""
    rgb = img.convert("RGB")
    lines = line_layer(rgb)
    paper = Image.new("RGBA", rgb.size, (255, 255, 255, 255))
    paper.alpha_composite(lines)
    differ = np.asarray(paint_layer(rgb, paper.convert("RGB")))[..., 3] > 0
    return float(differ.mean()) < COLOR_SHARE


def is_blank(img: Image.Image) -> bool:
    """白いだけ（か透明だけ）の絵か。前の絵が無いキャンバスでは紙を足さない"""
    a = np.asarray(img.convert("RGBA"))
    return bool(((a[..., :3].min(axis=2) >= 254) | (a[..., 3] == 0)).all())


def transparent_share(img: Image.Image) -> float:
    """透明な画素の割合（線のレイヤーが白で塗られていないかを数で見る）"""
    a = np.asarray(img.convert("RGBA"))[..., 3]
    return float((a == 0).mean())


class LocalCorrectionReplay:
    """Reveal accepted changes on the existing transparent layer, never on paper."""

    def __init__(self, current, target, *, settle_unchanged=False):
        self._current = current
        self._settle_unchanged = settle_unchanged
        self._target = target.copy()
        self._work = None
        self._tiles = []
        self._cursor = 0

    def _prepare(self):
        from atelier.app.window.image_convert import qimage_to_pil_rgba

        self._work = np.array(qimage_to_pil_rgba(self._current()), copy=True)
        self._new = np.asarray(qimage_to_pil_rgba(self._target))
        changed = np.any(self._work != self._new, axis=-1)
        h,w = changed.shape
        tile = max(8, round(min(w,h)/18))
        ny,nx = (h+tile-1)//tile,(w+tile-1)//tile
        block = np.pad(changed,((0,ny*tile-h),(0,nx*tile-w)))
        self._tiles = list(map(tuple, np.argwhere(block.reshape(ny,tile,nx,tile).any(axis=(1,3)))))
        self._tile_size = tile
        self._batch = max(1,(len(self._tiles)+15)//16)

    def frame(self):
        from atelier.app.window.image_convert import qimage_from_pil

        if self._work is None:
            self._prepare()
        if self._cursor >= len(self._tiles):
            if self._settle_unchanged and not self._tiles:
                self._settle_unchanged = False
                return self._target.copy(),None
            raise StopIteration
        end = min(len(self._tiles), self._cursor+self._batch)
        if end == len(self._tiles):
            self._cursor = end
            return self._target.copy(),None
        t = self._tile_size
        for y,x in self._tiles[self._cursor:end]:
            py,px = slice(y*t,(y+1)*t),slice(x*t,(x+1)*t)
            self._work[py,px] = self._new[py,px]
        self._cursor = end
        return qimage_from_pil(Image.fromarray(self._work)),None
