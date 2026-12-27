"""完成した絵 1 枚から、Pro の全工程（構図ラフ〜仕上げ）のレイヤーを一度に作る。画面も絵の模型も使わない。

前の作り方は、工程ごとに前の工程の絵から次の絵を作り、外れた所を描き直していた。工程が進むほど元の絵から離れ、直しが直しを呼んだ。
ここでは行き先（完成した絵）を先に決め、どの工程も同じ絵から分ける。戻る道と描き直しは無い。

- 線の工程は、Pro と同じ部品で元の絵の線を起こす。線画の影の斜線は、線を全部引いた最後に足す
- 下塗りは、元の絵の縁で分けた面の色。元の絵がなだらかに変わる所には面の段を作らず、面の縁は元の絵の縁の移り方に合わせる
- 影・明暗は明るさだけの黒と白の膜（色を持たない。#449）。ハイライトは下塗りより明るい所だけ
- 仕上げは、それまでを重ねた見え方と完成した絵の違う画素だけに、完成した絵の色を不透明で置く。だから重ねた絵は完成した絵と同じになる

下塗りの前の作り方（flat_shapes の面に、手と顔だけを後から塗り直す）では、塗り直した所の形がそのまま残った。
手のひらの赤い点と目の横の塊はその跡で、指の縁のざらつきは縁の画素を面の色でだけ塗ったため、棚と聖堂の光の塊は
なだらかな光を面の段で切ったため、点々に切れた線は線の一部だけを面から外したために出た。
値はどれも私の推測で、人物・室内・動物の 8 枚を見て決めた。"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

KEEP = 40.0           # 下塗りの面をまとめる組の上限（flat_shapes.KEEP と同じ測り方。小さいほど面が細かい）
KEEP_STEPS = (20.0, 6)   # 面をまとめる上限を、この値から KEEP まで何段で上げるか（似た組から先にまとめる）
NARROW = 9            # くっきりした縁とみる色の変わる幅の上限（画素。これより広い変わり方は、なだらかな光と陰）
EVEN = 100.0          # 隣の画素と色をそろえる強さ（面の色に留まる強さを 1 とする）
EDGE_LEAST = 1.0      # 縁とみない、鋭さの上限（Lab／画素。紙と塗りの粒）
EDGE_STOP = 0.8       # 鋭さが EDGE_LEAST をこれだけ超えるごとに、色が縁を越えにくくなる
ROUNDS, CLOSE = 200, 3e-3   # 色をそろえる計算の、回数の上限と、終わりにする残りの割合
RIM = 4               # 縁の移り方を写す幅（画素。線と縁のにじみと、ぼけた物の縁の幅）
RIM_NOISE = 60.0      # 縁とみない、色の揺れ（0〜255 の分散）
DARKER, SOFTER = 6.0, 3.0   # 影・明暗の膜にする、下塗りとの明るさの差（0〜255。まとまりの一番強い所）
FILM_MOST = 0.45      # 影・明暗の膜の濃さの上限。これより濃いと、膜の下の色（膜を逆に解いた絵）で小さな色の揺れが何倍にも強まり、
                      # 赤や紫の点になった。上限を超えて暗い分は、下塗りと細部の色が持つ
MASS_FROM = 1.0       # まとまりの縁とみる差（ここから濃さを 0 から上げる）
MASS_LEAST = 1 / 2200    # まとまりとみる広さの下限（絵の広さに対する割合。768×1152 で 400 画素。決まった画素の数にすると、小さい絵の影が全部消えた）
BRUSH_IN = 1 / 192       # まとまりに入る筆の丸の半径（絵の短い辺に対する割合。768 で 4 画素。これより細い物は線か折り目とみて、下塗りと細部が持つ）
FINE_WIDE = 4         # 細い物とみる幅: 半径がこの画素の丸の中の、真ん中の値で消える物
FINE = (2.5, 1.5)     # 細部が受け持つ所: 細い物を消した色との差（0〜255。まわり 3 画素の平均）がこれを超える所から、次の幅で全部を受け持つ
WHITE_MOST = 0.05     # 明暗の白い膜の濃さの上限。これを超えて明るい所はハイライト。白い膜は濃さの分だけ色を抜くので、明るさの差（14）で
                      # 決めると、元から明るい灯りの色が膜 1 枚で 3 割抜けて白くなった
LIGHT_SOFT = 6.0      # ハイライトの縁のなだらかさの上限（明るさ 0〜255。白い膜で上げた分より緩くはしない）
SHINE = 12.0          # 照りとみる、下塗りとの明るさの差（0〜255）
SHINE_REACH = 6.0     # 照りのまわりで、ハイライトを消していく広さ（画素）
SPARK, SPARK_SEEN = 24, 40.0   # ハイライトの点とみない、広さ（画素）と明るさの差の下限
SHADE_LEAST = 64      # 影の斜線を引く絵の短い辺の下限（画素。これより小さい絵には、斜線 1 本の長さも入らない）
SHARP = 2             # 線の工程の絵を描く紙の倍率。元の大きさの紙では、1 画素前後の線の縁がぎざぎざに見えた
READ_LEAST = 64       # 網で線を読む絵の短い辺の下限（画素）
CLOTH = (2, 4, 5, 6, 7, 17)   # 影の斜線を引く、部位分けの服の番号（ink_shadow.plan と同じ）
W8 = np.array([0.299, 0.587, 0.114], np.float32)


@dataclass
class Stage:
    name: str                 # 工程の名前（pro_design.PHASES）
    layer: str                # レイヤーの名前
    medium: str               # 画材
    image: Image.Image        # この工程が描いたレイヤー（RGBA。描いていない所は透明）
    seen: Image.Image         # この工程まで描いたときの見え方（RGB）。線の工程は、拡大しても縁がなめらかなように SHARP 倍の大きさ
    strokes: list = field(default_factory=list)   # 線の工程と細部のストローク（描く順）
    seconds: float = 0.0


def build(picture, *, points=None, labels=None, person=None, boxes=(), scene=None, stop=lambda: None, say=lambda _name: None,
          lacking=None) -> list:
    """完成した絵 picture から、全工程の Stage を描く順に返す。points（体の 17 点）・labels（部位分け）・boxes（手・足・顔の囲み）は
    先に測った物があれば渡す（read_parts）。person は人物の絵か（None なら、体の点があるか、顔の目が読めるかで決める）。
    say には作り始める工程の名前を渡す。lacking（表）には、網が無いために欠けた物の言葉を足す"""
    from atelier.ai import plus_pipeline, pro_design
    from atelier.paint import pro_layers
    base = picture.convert("RGB")
    if person is None:
        person = bool(points) or plus_pipeline.figure_seen(base)
    out: list[Stage] = []
    drawn: dict = {}
    lines = _lines(base, points or {}, labels, person, not person if scene is None else scene, boxes, stop, lacking)
    for phase in pro_design.LINES:
        stop()
        say(phase.name)
        t = time.perf_counter()
        strokes, mono = next(lines)
        drawn[phase.layer] = pro_layers.line_layer(_render(strokes, base.size), mono=mono)
        out.append(Stage(phase.name, phase.layer, phase.medium, _shrunk(drawn[phase.layer], base.size),
                         _seen_lines(drawn, phase.layer), strokes, time.perf_counter() - t))
    clean = np.asarray(out[-1].image)[..., 3] >= 128   # 線の芯
    colors = _colors(base, clean, _shrunk(out[-1].seen, base.size), boxes, stop)
    for phase in pro_design.COLORS:
        stop()
        say(phase.name)
        t = time.perf_counter()
        image, seen = next(colors)
        out.append(Stage(phase.name, phase.layer, phase.medium, image, seen, [], time.perf_counter() - t))
    return out


# ---- 線の工程 ----
def _render(strokes, size):
    """元の絵の画素で持つストロークを、SHARP 倍の紙に引いた絵"""
    from atelier.dev.pro_flow import read_lines
    from atelier.paint.stroke_render import render
    big = size[0] * SHARP, size[1] * SHARP
    return render([read_lines.scaled(s, SHARP) for s in strokes], big) if strokes else Image.new("RGB", big, "white")


def _shrunk(image, size):
    return image.resize(size, Image.Resampling.BOX)


def _lines(base, points, labels, person, scene, boxes, stop, lacking):
    """線の工程の (ストローク, 鉛筆か) を順に。描き込みラフ・線画・清書は、1 回だけ読んだ同じ線（read_lines）を引く。
    線を読む網が無いときは、元の大きさのまま計算で読む（_traced）"""
    from atelier.ai import atari_strokes, ink_order, rough_strokes, scene_strokes
    from atelier.ai.phases import ROUGH_DETAIL_ONLY
    from atelier.dev.pro_flow import pencil_tone, read_lines
    from atelier.person import body_frame
    size = base.size

    rough, _info = rough_strokes.pencil_plan(base, figure=person, tidy=False)
    composition = [x for x in rough if x.get("what") not in ROUGH_DETAIL_ONLY]
    detail = [x for x in rough if x.get("what") in ROUGH_DETAIL_ONLY] if composition else []
    composition = composition or rough
    if not composition:   # 輪郭の読めない絵は、色の塊の境目から起こす
        paths, _masses, ground = scene_strokes.composition(base)
        composition = scene_strokes.pencil(base, paths, ground)
    yield composition, True

    stop()
    atari = []
    if _body(points) or not person:   # 体の点の無い人物には引かない（点を見当で置くと、頭の丸が壁に、手足の線が体の外に出た）
        atari, _record = atari_strokes.strokes(base, body_frame.measure(base, points), labels=labels, person=_body(points))
    yield atari, False

    stop()
    read = read_lines.read(base, points, person, stop, labels) if min(size) >= READ_LEAST else None
    if read is None and lacking is not None:
        lacking.append("拡大して読んだ細かい線")
    if read is not None:
        detail = read.rough
    tones = pencil_tone.strokes(base, [p for p, _b in read.whole], read_lines.ZOOM) if read is not None else pencil_tone.strokes(base, [], 1)
    detail = [x for x in detail if x.get("what") != "調子"] + tones
    yield detail, True

    stop()
    if read is not None:
        paths = [(p, None) for p, _b in read.whole]
        zoom, pen, ink = read_lines.ZOOM, read.pen, read.clean
    else:
        zoom, paths, pen, ink = 1, *_calculated(base, points, labels, person, scene, boxes, stop)
    pen = ink_order.order(pen, size, labels)
    yield pen + _shadows(base, paths, zoom, points, labels, person), False   # 影の斜線は、線を全部引いた最後

    stop()
    yield ink_order.order(ink, size, labels), False


def _shadows(base, paths, zoom, points, labels, person):
    """影の斜線。人物の絵は、服の所だけに引く（色だけで面を分けると、壁と床にも引く）"""
    from atelier.dev.pro_flow import fine_lines, read_lines, shade_lines
    if min(base.size) < SHADE_LEAST:
        return []
    where = None
    if person and labels is not None:
        where = np.isin(np.asarray(Image.fromarray(np.asarray(labels).astype(np.uint8)).resize(base.size, 0)), CLOTH)
    elif person:
        where = fine_lines.clothed(base, points)
        if where is None:
            return []
    return [read_lines.scaled(s, 0.5) for s in shade_lines.shadow_lines(base, paths, zoom, where=where)]


def _calculated(base, points, labels, person, scene, boxes, stop):
    """線を読む網が無いときの、(道, 線画のストローク, 清書のストローク)"""
    from atelier.ai import border_lines, scene_strokes
    from atelier.dev.pro_flow import fine_lines, line_paths
    size = base.size
    limbs = [b for b in boxes or () if not _on_face(b, points)] if person else []   # 顔の線は trace_lines.closer が受け持つ
    paths, major, hair, eyes, close = _traced(base, points, labels, person, scene, limbs, stop)
    edges = fine_lines.limb_edges(base, limbs) if person and labels is None else None
    pen = scene_strokes.ink(base, paths, "pen", major_count=major, hair=hair, eyes=eyes, even=True, close=close)
    pen = scene_strokes.fit_close(border_lines.soften(base, pen, size, split=False, keep=edges), close, None)
    pen = fine_lines.with_pupils(fine_lines.fit_limbs(pen, limbs), eyes, base)
    stop()
    ink = scene_strokes.ink(base, paths, "gpen", major_count=major, hair=hair, eyes=eyes, close=close,
                            light=_light(base), reference=base)
    plain = _shrunk(_render(pen, size), size)
    ink = scene_strokes.fit_close(border_lines.soften(base, ink, size, split=True, keep=_near_ink(plain)), close, "gpen")
    ink = fine_lines.with_pupils(fine_lines.fit_limbs(ink, limbs, "gpen"), eyes, base)
    flat = [(line_paths.resample(np.array([q[:2] for q in p], float)[:, ::-1]), None) for p in paths if len(p) > 1]
    return [q for q in flat if len(q[0]) > 1], pen, ink


def _traced(base, points, labels, person, scene, limbs, stop):
    """線画と清書が同じ形で引く道。前髪・小さい目と口・道が落とした短い線まで、渡す前にそろえる"""
    from atelier.ai import trace_lines
    if not person:
        from atelier.dev.pro_flow import fine_lines
        paths, major = trace_lines.paths(base, figure=False, scene=scene)
        paths = list(paths) + trace_lines.missed(base, paths, scene=scene)
        stop()
        if fine_lines.crisp(base):
            paths, major = fine_lines.enlarged(base, scene, paths, major)
        return paths, major, None, None, None
    from atelier.ai import focus_lines
    from atelier.dev.pro_flow import fine_lines
    from atelier.person import bangs_lines, eye_fit, eye_strokes, hair_strokes
    paths, major = trace_lines.paths(base)
    stop()
    trace_lines.drawn_truth(base)   # 線の元は最後に測った 1 枚だけが残る。拡大した切り出しを測る前に、後で missed が使う物を測っておく
    # 体の点があれば、点の所の瞳に形を当てはめた物を先に使う（色だけで探すと、小さい顔の目の片方を細い影と読んで丸を落とした）
    eyes = fine_lines.whole_eyes(eye_fit.measure(base, points) or eye_strokes.find(base, labels=labels), base)
    stop()
    near = fine_lines.eye_boxes(trace_lines.closer_boxes(points, base.size), eyes)
    paths, major = trace_lines.closer(base, paths, major, near)
    if len(near) == 3:
        paths = fine_lines.thin_rings(paths, near[-1])
    paths = list(paths) + trace_lines.missed(base, paths)
    stop()
    paths, major = bangs_lines.place(base, paths, major, points, eyes, base.size)
    paths, major = focus_lines.sharp(base, paths, major, base.size)
    paths, major = fine_lines.without_nose_light(paths, major, base, points)
    stop()
    paths, major = fine_lines.limbs(paths, major, base, limbs)
    return paths, major, hair_strokes.mask(base, base.size, labels=labels), eyes, trace_lines.close_up(points, eyes, base.size, base.size)


def _body(points):
    """体の点が、目だけでなく胴まであるか"""
    return any(n in (points or {}) for n in ("left_shoulder", "right_shoulder"))


def _on_face(box, points):
    eyes = [points[n] for n in ("left_eye", "right_eye") if n in points]
    return any(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in (e[:2] for e in eyes))


def _light(base):
    from atelier.ai import phase_tools
    return phase_tools.light(base)


def _near_ink(plain):
    from scipy.ndimage import binary_dilation
    from atelier.ai import ink_source
    return binary_dilation(ink_source.ink(plain, plain.size), iterations=2)


def _seen_lines(drawn, layer):
    """線の工程の見え方。下の下描きは窓と同じ薄さで重ねる（pro_layers.FADE、HIDE）"""
    from atelier.paint import pro_layers
    see = Image.new("RGBA", drawn[layer].size, "white")
    fade = pro_layers.FADE.get(layer, {})
    for name, image in drawn.items():
        if name in pro_layers.HIDE.get(layer, ()):
            continue
        if name in fade:
            a = np.asarray(image).copy()
            a[..., 3] = np.round(a[..., 3] * fade[name]).astype(np.uint8)
            image = Image.fromarray(a, "RGBA")
        see.alpha_composite(image)
    return see.convert("RGB")


# ---- 色の工程 ----
def _u8(a):
    return np.clip(np.round(a), 0, 255).astype(np.uint8)


def over(below, layer):
    """below（RGB）に layer（RGBA）を重ねた見え方"""
    see = below.convert("RGBA")
    see.alpha_composite(layer)
    return see.convert("RGB")


def _colors(base, ink, see, boxes, stop):
    """色の工程の (レイヤー, 重ねた見え方) を順に。どの工程も受け持ちを描き切り、後の工程に残さない。
    先に影・明暗の膜とハイライトを、形に沿った大きなまとまりとして決める。下塗りと細部は「上の膜を重ねたら完成した絵になる色」
    （膜を逆に解いた絵）を分け合う。広く続く色と柔らかい変化は下塗り、線・毛束・折り目は細部が持つので、仕上げに残るのは丸めの差と、
    膜の下で 255 を超える色だけになる。前は粒をならした明るさに合わせるだけで、線と色みの残りの全部を仕上げが塗り直した"""
    from scipy import ndimage
    from atelier.paint import pro_layers
    rgb = np.asarray(base)
    even = undercoat(rgb, ink, boxes, stop)
    stop()
    shade, tone, light = _films(rgb, even)
    # 膜の下でこの色なら、膜を重ねて完成した絵になる。ハイライトは完成した絵の色で上に重なるので、その下はまわりの下塗りのまま
    inner = np.clip(_under(_under(rgb.astype(np.float32), tone), shade), 0, 255)
    inner += (even - inner) * (light[..., None] / np.float32(255))
    stop()
    # 線・毛束・折り目のような細い物は細部が、広く続く色と柔らかい変化は下塗りが、それぞれ全部を描き切る
    broad = np.dstack([ndimage.median_filter(inner[..., c], footprint=_disk(FINE_WIDE)) for c in range(3)])
    apart = ndimage.uniform_filter(np.abs(inner - broad).max(2), 3)
    share = ndimage.gaussian_filter(np.clip((apart - FINE[0]) / FINE[1], 0, 1), 1.0)
    under = _u8(inner + (broad - inner) * share[..., None])
    share = _u8(255 * np.clip(share * 2, 0, 1)) * (np.abs(inner - under).max(2) >= 1)
    detail = np.dstack([_u8(inner), share]) * (share > 0)[..., None]
    for layer in (np.dstack([under, np.full(ink.shape, 255, np.uint8)]), detail, shade, tone,
                  np.dstack([rgb, light]) * (light > 0)[..., None]):
        stop()
        layer = Image.fromarray(layer.astype(np.uint8), "RGBA")
        see = over(see, layer)
        yield layer, see
    layer = pro_layers.paint_layer(base, see, exact=True)
    yield layer, over(see, layer)


def _films(rgb, even):
    """影と明暗の膜（RGBA）と、ハイライトの濃さ（uint8）。even は面の色をならした絵。
    影ははっきり暗い所、明暗はその残り（白い膜で足りる明るい側まで）、ハイライトはそれより明るい所。どれも太い筆の入る広さのある
    まとまりだけを取る。前は画素ごとの明るさの差をそのまま膜にしたので、線の脇の筋と、まだらな染みと、離れた点が膜に出た。
    取らなかった細い物は、下塗りと細部が色で持つ"""
    want = _like_edges(rgb, rgb, 3, 49.0) @ W8
    flat = even @ W8
    room = WHITE_MOST * (255 - flat)
    dark = _mass(rgb, flat - want, DARKER)
    shade = _film(flat - dark, flat, rgb)
    now = _through(flat, shade)
    tone = _mass(rgb, np.minimum(want, flat + room) - now, SOFTER) - _mass(rgb, now - want, SOFTER)
    tone = _film(now + np.clip(tone, -now, np.maximum(room, 0)), now, _under(rgb, shade))
    light = np.clip((want - flat - room) / np.clip(room, 1.5, LIGHT_SOFT), 0, 1)
    return shade, tone, _u8(255 * light * _shine(want - flat))


def _disk(r):
    return np.hypot(*np.mgrid[-r:r + 1, -r:r + 1]) <= r + 0.3


def _mass(rgb, amount, least):
    """明るさの差 amount のうち、BRUSH_IN の丸が入る広さで続き、一番強い所が least を超えるまとまり。縁の移り方は元の絵に合わせる"""
    from scipy import ndimage
    r = max(1, round(BRUSH_IN * min(amount.shape)))
    broad = ndimage.grey_opening(ndimage.gaussian_filter(np.maximum(amount, 0), 1.0), footprint=_disk(r))
    lab, n = ndimage.label(broad > MASS_FROM)
    at = np.arange(n + 1)
    good = (ndimage.maximum(broad, lab, at) > least) & (np.bincount(lab.ravel(), minlength=n + 1) > MASS_LEAST * amount.size)
    good[0] = False
    # まとまりの境で切らず、濃さを 0 へ落とす
    got = np.maximum(broad - MASS_FROM, 0) * good[lab]
    return np.maximum(_like_edges(rgb, got[..., None], RIM, RIM_NOISE)[..., 0], 0)


def _shine(amount):
    """ハイライトの受け持ち（0〜1）。下塗りより SHINE を超えて明るい照りと、そのまわり。照りの無い、壁のなだらかな明るさは下塗りが持つ。
    目の光は小さくても残し、粒の点は置かない"""
    from scipy import ndimage
    lab, n = ndimage.label(amount > SHINE, np.ones((3, 3)))
    at = np.arange(n + 1)
    good = (np.bincount(lab.ravel(), minlength=n + 1) > SPARK) | (ndimage.maximum(amount, lab, at) > SPARK_SEEN)
    good[0] = False
    if not good.any():
        return np.zeros(amount.shape, np.float32)
    return np.clip(1.5 - ndimage.distance_transform_edt(~good[lab]) / SHINE_REACH, 0, 1).astype(np.float32)


def _film(goal, now, rgb):
    """明るさ now を goal にする、黒と白の膜（RGBA）。膜を重ねて rgb になる膜の下の色が 0〜255 に収まる濃さまでにする
    （明るい頬に黒を掛けると、下に 255 を超える赤が要り、切られた分の赤みが抜けて、仕上げが塗り直した）"""
    from scipy import ndimage
    share = np.where(goal < now, 1 - goal / np.maximum(now, 1), (goal - now) / np.maximum(255 - now, 1))
    ends = np.where(goal < now, 255 - rgb.max(2), rgb.min(2)) / 255
    share = np.minimum(share, ndimage.gaussian_filter(ndimage.minimum_filter(ends, 5), 1.0))
    alpha = _u8(np.clip(share, 0, FILM_MOST) * 255)
    return np.dstack([np.repeat(np.where(goal < now, 0, 255)[..., None], 3, 2), alpha]).astype(np.uint8) * (alpha > 0)[..., None]


def _through(now, film):
    """明るさ now に膜を重ねた明るさ"""
    a = film[..., 3] / np.float32(255)
    return now * (1 - a) + film[..., 0] * a


def _under(goal, film):
    """膜を重ねたあとの色が goal になる、膜の下の色"""
    a = film[..., 3:] / np.float32(255)
    return (goal - film[..., :3] * a) / np.maximum(1 - a, 1 / 255)


def undercoat(rgb, ink, boxes=(), stop=lambda: None):
    """面の色をならした絵（float32 の RGB）。ink は清書の線の画素（bool）"""
    from atelier.dev.pro_flow import part_shape
    lab3 = _lab(rgb)
    faces = _faces(lab3, ink, part_shape.hold((rgb.shape[1], rgb.shape[0]), boxes))
    stop()
    even = _even(_face_colors(rgb, faces), _sharp(lab3))
    stop()
    return np.clip(_like_edges(rgb, even, RIM, RIM_NOISE), 0, 255)


def _lab(rgb):
    from skimage.color import rgb2lab
    return rgb2lab(rgb / np.float32(255)).astype(np.float32)


def _faces(lab3, ink, finer):
    """画素ごとの面の番号。flat_shapes の面のまとめ方で、finer（part_shape.hold）の大きい所ほど細かく残す"""
    from scipy import ndimage
    from skimage.segmentation import watershed
    from atelier.ai import flat_shapes
    slope = np.sqrt(sum(ndimage.gaussian_gradient_magnitude(lab3[..., c], 0.7) ** 2 for c in range(3)))
    seeds, _n = ndimage.label(slope <= ndimage.minimum_filter(slope, 3))
    r = flat_shapes._Regions(lab3, watershed(slope, seeds) - 1, ndimage.binary_dilation(ink, iterations=2))
    r.sum = np.column_stack([r.sum, np.bincount(r.seg.ravel(), finer.ravel(), r.n)])   # 面の色と同じく、まとめるたびに平均が保たれる

    def loss(r):
        return flat_shapes._loss(r) * np.maximum(r.mean(r.pair[:, 0])[:, 3], r.mean(r.pair[:, 1])[:, 3])
    for limit in np.geomspace(KEEP_STEPS[0], KEEP, KEEP_STEPS[1]):
        r.merge(loss, limit)
    return r.labels()


def _face_colors(rgb, faces):
    """面ごとの色で塗った絵。広い面のなだらかな変わり方（壁の光、空）は残す。1 色にすると、面の段をならした後に雲の形のむらになった"""
    from atelier.ai import flat_shapes
    return flat_shapes._tones(rgb.astype(np.float32), faces, np.zeros(int(faces.max()) + 1, bool))


def _sharp(lab3):
    """縁の鋭さ。色の変わり方から、NARROW より広く続く変わり方（灯りの周り、頬の赤み、壁の明るさ）を引いた残り"""
    from scipy import ndimage
    slope = np.sqrt(sum((0.8 if c == 0 else 1.0) * ndimage.gaussian_gradient_magnitude(lab3[..., c], 0.7) ** 2 for c in range(3)))
    return np.maximum(slope - ndimage.grey_opening(slope, footprint=_disk(NARROW // 2)), 0)


def _even(paint, sharp):
    """面の段のうち、元の絵に鋭い縁の無い所をならす。隣との色の差と、面の色からの差の和が一番小さい絵を解く
    （縦横の順に掃いてならすと、灯りの周りに縦と横の筋と四角が出た）"""
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.linalg import cg
    h, w = sharp.shape
    at = np.arange(h * w).reshape(h, w)
    first, second, tie = [], [], []
    for a, b in ((np.s_[1:, :], np.s_[:-1, :]), (np.s_[:, 1:], np.s_[:, :-1])):
        over_edge = np.maximum(np.maximum(sharp[a], sharp[b]) - EDGE_LEAST, 0) / EDGE_STOP
        first.append(at[a].ravel())
        second.append(at[b].ravel())
        tie.append((EVEN * np.exp(-over_edge ** 2)).ravel())
    i, j, v = (np.concatenate(x) for x in (first, second, tie))
    links = coo_matrix((np.r_[-v, -v].astype(np.float32), (np.r_[i, j], np.r_[j, i])), (h * w, h * w)).tocsr()
    middle = 1 - np.asarray(links.sum(axis=1)).ravel()
    system, ease = links + diags(middle.astype(np.float32)), diags((1 / middle).astype(np.float32))
    out = np.empty_like(paint)
    for c in range(3):
        start = paint[..., c].ravel()
        out[..., c] = cg(system, start, x0=start, rtol=CLOSE, maxiter=ROUNDS, M=ease)[0].reshape(h, w)
    return out


def _like_edges(picture, paint, reach, noise):
    """paint の縁の移り方を、picture（元の絵）の同じ所の色の移り方に合わせる（色つきの guided filter）。
    picture が平らな所は paint の平均のまま。縁の画素は、両側の色が元の絵と同じ割合で混ざる"""
    from scipy.ndimage import uniform_filter
    guide, p = picture.astype(np.float32), paint.astype(np.float32)
    k = 2 * reach + 1

    def box(x):
        return uniform_filter(x, (k, k) + (0,) * (x.ndim - 2), mode="nearest")
    mean_g, mean_p = box(guide), box(p)
    spread = box(guide[..., :, None] * guide[..., None, :]) - mean_g[..., :, None] * mean_g[..., None, :]
    spread += noise * np.eye(3, dtype=np.float32)
    both = box(guide[..., :, None] * p[..., None, :]) - mean_g[..., :, None] * mean_p[..., None, :]
    share = np.linalg.solve(spread, both)
    rest = mean_p - np.einsum("...i,...ij->...j", mean_g, share)
    return np.einsum("...i,...ij->...j", guide, box(share)) + box(rest)
