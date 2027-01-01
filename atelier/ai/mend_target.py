"""赤ペンの囲みから、直す対象（手、目、線 1 本、服のひだ、ゴミなど）の形を選ぶ。

囲みは「どれを直すか」の目印で、直す所そのものではない。囲みの中を全部描き直すと、対象の隣の物や背景まで描き替わり、囲みの縁で絵が切れた。
ここで選んだ対象の輪郭だけを直す所にし、対象でない所は、囲みの中でも変えない。

選び方の順（新しい模型は足さない）:
1. ゴミ・汚れの指示なら、検品のゴミの読み（phase_tools.dust_mask）のうち囲みに掛かる物
2. 線の指示か、線だけの絵なら、囲みの中の線そのもの（途中で切れていれば、切れ口の間も）
3. 自動選択の模型（auto_select）で囲みの中を何か所も押し、出た候補から、囲みに一番合う 1 つ。囲みの外へ続く物は続きまで選ぶ
4. 模型が無ければ、部位分けの部位と、色の続きのまとまりから同じ基準で選ぶ
5. まとまった物が無ければ、広い物（服の布など）の一部を囲んだとみて、真ん中にある物の、囲みの中の分だけ
6. それも無ければ、囲みの中をそのまま直す所にし、対象を選べなかったことを知らせる（how は "ring"）。前は直さずに終えたので、
   囲みが 1 画素ずれただけで、赤ペンの直しが何も描かないことがあった
囲みがほとんど空のときだけ None を返す。

描き直すと形が変わる（曲がった指を伸ばすなど）ので、模型には対象の少し外まで描かせ、描けた絵から、対象につながって新しく出来た形だけを足す（shape）。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# 数字は、作った絵と描いた絵 6 枚の囲みで決めた（私の推測を含む）
LOW = 256          # 候補を比べる大きさ（SAM 2 の出力の大きさ）
INSIDE = 0.4       # 対象とみる物の、囲みの中に入っている割合の下限。これより外へ広がる物は、囲みが少し掛かっただけの別の物
CLIPPED = 0.2      # 囲みの外へ長く続く物の、囲みの中の分だけを選ぶときの重さ。囲みに収まる物を先に選ぶ
FILL = 0.06        # 対象とみる物の、囲みの中を占める割合の下限
PROMPTS = 7        # 囲みの縦と横を、いくつに分けて押すか
EDGE = 3           # 対象の輪郭の線まで含める太らせ（長い辺 1024 の絵で。絵の大きさに合わせる）
ROOM = 0.25        # 形が変わるときに、対象の外へ描いてよい幅。対象の大きさ（面積の平方根）の何倍か
ROOM_MOST = 60     # その上限（画素）
PLACE = 1.0        # 色の似方に、離れ 1 画素を色の差いくつ分として足すか
CUT_EDGE = 22      # 対象の内と外の色の差がこれより小さい縁は、物の輪郭でなく、物の途中（髪の束の続き、手首の先）
SLIP = 10          # 模型が地をずらして描く幅の上限（画素）
FAINT = 10         # 近い色の地の上に出来た形を拾う、色の差の下限
CHANGED = 36       # 新しく出来た形とみる、直す前の絵との色の差
LINE_WORDS = re.compile("線|段差|途切|とぎれ|輪郭|りんかく|よれ|ヨレ|ひだ|しわ|シワ|皺")
DUST_WORDS = re.compile("ゴミ|ごみ|汚れ|よごれ|斑点|ブツブツ|シミ|しみ|余分な点|黒い点")
ADD_WORDS = re.compile("足して|足す|追加|加えて|描き足|書き足|持たせ|つけて|付けて|かぶせ|被せ|かけさせ|生やし|入れて|置いて")
SMALL_WORDS = re.compile("手|指|足|靴|目|瞳|口|鼻|眉|耳")     # 囲みの外へ長く続かない物。続く候補は、後ろの壁や服
BOTH_WORDS = re.compile("両手|両足|両目|両方|全部|すべて|みんな|2 ?つとも|二つとも")
# 指示の語と、部位分け（part_labels）の部位の名前
PARTS = [("手|指|腕|ひじ|肘|手首", ("left_arm", "right_arm")), ("足|脚|膝|ひざ|くるぶし", ("left_leg", "right_leg", "left_shoe", "right_shoe")),
         ("靴|くつ|ブーツ", ("left_shoe", "right_shoe")), ("髪|前髪|毛", ("hair",)), ("顔|目|瞳|口|鼻|眉|頬|耳", ("face", "sunglasses")),
         ("帽子", ("hat",)), ("スカート", ("skirt", "dress")), ("ズボン|パンツ", ("pants",)), ("服|袖|シャツ|上着|ワンピース|襟", ("upper", "dress", "skirt")),
         ("ベルト", ("belt",)), ("鞄|かばん|バッグ", ("bag",)), ("マフラー|スカーフ", ("scarf",))]


@dataclass
class Target:
    mask: object        # 直す所（L の絵、白が対象）
    how: str            # "dust"・"line"・"sam"・"parts"・"color"・"surface"・"add"・"ring"（選べなかった）
    why: str = ""       # 模型を使えなかった理由

    @property
    def plain(self) -> bool:
        """物の輪郭を持たない、面の一部か。物の形への切り抜き（fit）をせず、縁に色の境が残っても直しを捨てない"""
        return self.how in ("surface", "ring")

    @property
    def told(self) -> str:
        if self.how == "ring":
            return "直す物の形を選びきれなかったので、囲みの中を直し、外の線とつなぎます" + (f"。{self.why}" if self.why else "")
        name = {"dust": "ゴミ", "line": "線", "add": "描き足す所"}.get(self.how, "対象")
        return f"囲みの中から{name}を選びました（{self.mask.histogram()[255]:,} 画素）" + (f"。{self.why}" if self.why else "")


def choose(image, circle, note: str = "", lines: bool | None = None, use_model: bool = True):
    """囲み circle（白が囲みの中）と指示・崩れの言葉 note から、対象の形を選ぶ。選べなければ None。
    lines は、線だけの絵か（渡さなければ絵を見て決める）"""
    import numpy as np
    from PIL import Image
    image = image.convert("RGB")
    ring = np.asarray(circle.convert("L").resize(image.size, Image.Resampling.NEAREST)) > 127
    if ring.sum() < 16:
        return None
    from atelier.ai import phase_tools as pt
    lines = pt.line_like(image) if lines is None else lines
    part = any(re.search(words, note) for words, _names in PARTS)
    got = None
    if DUST_WORDS.search(note):
        got = _dust(image, ring)
        if got is not None:
            return Target(_white(got), "dust")
    if ADD_WORDS.search(note) and not LINE_WORDS.search(note):
        return Target(_white(ring), "add")     # まだ無い物は選べない。描けた物の形だけを、あとで shape が残す
    if LINE_WORDS.search(note) or (lines and not part):
        got = strokes(image, ring)
        if got is not None:
            return Target(_white(got), "line")
    how, why = "sam", ""
    if use_model:
        got, why = _by_model(image, ring, note)
    if got is None:
        how, got = _by_parts(image, ring, note)
    if got is None:     # まとまった物が無い。広い物（服の布、壁）の一部を囲んでいるので、その物の、囲みの中の分だけを直す
        got = _surface(image, ring)
        return Target(_white(ring), "ring", why) if got is None else Target(_white(got), "surface", why)
    return Target(_white(_with_edge(got, image.size)), how, why)


def array(mask):
    """白黒の絵を、真偽の配列にする"""
    import numpy as np
    return np.asarray(mask.convert("L")) > 127


def _white(m):
    import numpy as np
    from PIL import Image
    return Image.fromarray((np.asarray(m, bool) * 255).astype(np.uint8), "L")


def _surface(image, ring):
    """囲みの真ん中にある、囲みより広い物の、囲みの中の分"""
    import numpy as np
    from scipy import ndimage
    from atelier.ai import auto_select
    y, x = np.unravel_index(int(np.argmax(ndimage.distance_transform_edt(ring))), ring.shape)
    m = ndimage.binary_closing(auto_select.color_mask(image, (int(x), int(y))), iterations=2) & ring
    return m if m.sum() >= max(16, FILL * ring.sum()) else None


def _with_edge(m, size):
    """輪郭の線と、中の小さい穴を対象に含める"""
    from scipy import ndimage
    wide = max(2, round(EDGE * max(size) / 1024))
    m = ndimage.gaussian_filter(ndimage.binary_dilation(m, iterations=wide).astype("float32"), wide * .7) > .45     # 縁の細かいぎざぎざをならす
    holes = ndimage.binary_fill_holes(m) & ~m
    lab, n = ndimage.label(holes)
    if n:
        import numpy as np
        size_of = np.bincount(lab.ravel())
        m = m | (holes & (size_of[lab] < m.sum() * .02))
    return m


def _weight(ring):
    """囲みの真ん中ほど重い重さ。囲みは対象を真ん中に置いて描くので、同じ広さなら真ん中の物を選ぶ"""
    from scipy import ndimage
    d = ndimage.distance_transform_edt(ring)
    return ring * (.35 + d / max(d.max(), 1e-6))


def _score(m, ring, weight):
    """候補 m が囲みの対象らしい度合い。(点, 囲みの中に入っている割合)。対象とみなせなければ点は 0"""
    size, inside = float(m.sum()), float((m & ring).sum())
    if not size or inside / ring.sum() < FILL:
        return 0.0, 0.0
    share = inside / size
    if share < INSIDE:
        return 0.0, share
    middle = weight > .75 * weight.max()     # 囲みの真ん中にある物を選ぶ。真ん中を外した隣の物は、広くても選びにくくする
    return share ** 1.5 * float(weight[m].sum() / weight.sum()) * (.3 + .7 * float(m[middle].mean())) ** 2, share


def _label_share(image, note, shape):
    """指示の語の部位の範囲（shape の大きさの真偽の配列）。語が無いか、部位分けが無ければ None"""
    import numpy as np
    from PIL import Image
    names = [n for words, group in PARTS if re.search(words, note) for n in group]
    if not names:
        return None
    from atelier.ai import part_labels
    small = part_labels.seg_small(image)
    if small is None:
        return None
    try:
        from atelier.ai.finishers import _gen
        labels = _gen("edit").LABELS
    except Exception:   # noqa: BLE001  部位の名前の表が無い
        return None
    lab = np.asarray(small.resize((shape[1], shape[0]), Image.Resampling.NEAREST))
    return np.isin(lab, [labels[n] for n in names if n in labels])


def _prompts(ring):
    """押す所。囲みの中のます目と、囲みの外枠"""
    import numpy as np
    ys, xs = np.nonzero(ring)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    out = [[(float(x0), float(y0), 2), (float(x1), float(y1), 3)]]
    for i in range(PROMPTS):
        for j in range(PROMPTS):
            x, y = x0 + (x1 - x0) * (i + .5) / PROMPTS, y0 + (y1 - y0) * (j + .5) / PROMPTS
            if ring[int(y), int(x)]:
                out.append([(float(x), float(y), 1)])
    return out


def _by_model(image, ring, note):
    """自動選択の模型で選ぶ。(選んだ形か None, 使えなかった理由)"""
    import numpy as np
    from PIL import Image
    from atelier.ai import auto_select
    d, why = auto_select.fetch()
    if not d:
        return None, why
    try:
        soft, sure = auto_select.candidates(image, _prompts(ring), d)
    except Exception as e:   # noqa: BLE001  メモリが足りない・読めない
        return None, (str(e) or type(e).__name__).splitlines()[0]
    h, w = soft.shape[-2:]
    small = np.asarray(Image.fromarray(ring).resize((w, h), Image.Resampling.BOX).convert("L")) > 127
    if not small.any():
        return None, "囲みが小さすぎて、模型では選べません"
    weight, want = _weight(small), _label_share(image, note, (h, w))
    # 囲みの外との色の違いで切り出した形とも比べる。布と髪が並ぶ所では、模型の自信だけだと隣の布を選んだ
    _how, tone = _by_parts(image, ring, note)
    tone = None if tone is None else np.asarray(Image.fromarray(tone).resize((w, h), Image.Resampling.BOX).convert("L")) > 127
    found = []
    for i in range(soft.shape[0]):
        for k in range(soft.shape[1]):
            m = soft[i, k] > 0
            point, share = _score(m, small, weight)
            if not point and 0 < share < INSIDE and not SMALL_WORDS.search(note):     # 囲みの外へ長く続く物（髪、マフラー、服）は、囲みの中の分だけを候補にする
                m = m & small
                if m.sum() > .7 * small.sum():       # 囲みをほとんど埋める物は、地か人物の全体で、囲みの中から 1 つを選んだことにならない
                    continue
                point = CLIPPED * _score(m, small, weight)[0]
            if not point:
                continue
            if want is not None:
                point *= .2 + float((m & want).sum() / m.sum())
            if tone is not None:
                point *= (.25 + float((m & tone).sum()) / max(float((m | tone).sum()), 1.0)) ** 2
            # 縁のはっきりしない候補（物と地のまざった塊）は、広く覆っていても選ばない
            firm = float((soft[i, k] > 1).sum()) / max(float((soft[i, k] > -1).sum()), 1.0)
            found.append((point ** .5 * float(np.clip(sure[i, k], 0, 1)) ** 3 * firm ** 2, i, k, share < INSIDE))
    if not found:
        return None, ""
    found.sort(reverse=True)
    picked = np.where(small, soft[found[0][1], found[0][2]], -1) if found[0][3] else soft[found[0][1], found[0][2]]
    if BOTH_WORDS.search(note):   # 「両手」のように 2 つを言われたときは、重ならない次の物も足す
        for point, i, k, _long in found[1:]:
            m = soft[i, k]
            if point > found[0][0] * .4 and ((m > 0) & (picked > 0)).sum() < .1 * (m > 0).sum():
                picked = np.maximum(picked, m)
                break
    full = np.asarray(Image.fromarray(picked.astype(np.float32), "F").resize(image.size, Image.Resampling.BILINEAR)) > 0
    # 囲みに触れない飛び地は、別の物を一緒に拾っている
    from scipy import ndimage
    lab, _n = ndimage.label(full)
    keep = np.unique(lab[ring & full])
    return np.isin(lab, keep[keep > 0]), ""


def _by_parts(image, ring, note):
    """模型が無いとき。色の近いまとまりのうち、囲みの中に収まる物を合わせる。指示の部位が部位分けにあれば、その部位の中だけで選ぶ"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    ys, xs = np.nonzero(ring)
    pad = int(max(np.ptp(xs), np.ptp(ys)) * .6) + 8
    x0, y0, x1, y1 = max(0, xs.min() - pad), max(0, ys.min() - pad), min(image.width, xs.max() + pad), min(image.height, ys.max() + pad)
    want = _label_share(image, note, (image.height, image.width))
    if want is not None:
        lab, _n = ndimage.label(want)
        found = [(_score(lab == k, ring, _weight(ring))[0], k) for k in np.unique(lab[ring & want]) if k]
        if found and max(found)[0]:
            return "parts", lab == max(found)[1]
        want = want if (want & ring).sum() > FILL * ring.sum() else None
    crop = image.crop((int(x0), int(y0), int(x1), int(y1)))
    f = min(1.0, 200 / max(crop.size))
    small = crop.resize((max(1, round(crop.width * f)), max(1, round(crop.height * f))), Image.Resampling.LANCZOS)

    def shrink(m):
        return np.asarray(Image.fromarray(m[y0:y1, x0:x1]).resize(small.size, Image.Resampling.BOX).convert("L")) > 127
    inside = shrink(ring)
    m = _stand_out(np.asarray(small, np.float32), inside, None if want is None else shrink(want))
    if m is None or (m & inside).sum() < FILL * inside.sum():
        return "color", None
    full = np.zeros(ring.shape, bool)
    full[y0:y1, x0:x1] = np.asarray(_white(m).resize(crop.size, Image.Resampling.BICUBIC)) > 127
    return ("parts" if want is not None else "color"), full


def _stand_out(a, inside, want):
    """囲みの外の色と、真ん中の色の違いから、囲みの中の物を切り出す（色の表と最小の切り口）。色の境目に沿って切る。
    外へ少し続く物は続きまで採る"""
    import numpy as np
    from scipy import ndimage
    depth = ndimage.distance_transform_edt(inside)
    away = ndimage.distance_transform_edt(~inside)
    r = max(depth.max(), 1.0)
    edge = _edges(a)
    bins = np.clip((a / 32).astype(int), 0, 7)
    ids = bins[..., 0] * 64 + bins[..., 1] * 8 + bins[..., 2]
    # 真ん中に一番近い、輪郭でない所を対象の種にする
    fore = np.where(inside, np.clip(depth / r, 0, 1) ** 2, 0) if want is None else (want & inside).astype(float)
    back = ((away > 0) & (away < .6 * r)).astype(float)
    got = None
    for _turn in range(4):
        table = []
        for w in (fore, back):
            t = np.bincount(ids.ravel(), w.ravel(), minlength=512).reshape(8, 8, 8)
            t = ndimage.gaussian_filter(t, .5, mode="constant") + 1e-3 * w.sum() / 512
            table.append(np.log(t / t.sum()).ravel()[ids])
        lean = np.clip(table[0] - table[1], -4, 4)
        # 囲みの外ほど、地に寄せる。真ん中ほど、対象に寄せる
        lean = lean + np.where(inside, 1.2 * (depth / r) - .3, -1.0 - 4 * away / r)
        now = _mincut(lean, edge)
        lab, n = ndimage.label(now)
        if not n:
            return got
        heavy = ndimage.sum(np.where(inside, .1 + (depth / r) ** 2, 0), lab, range(1, n + 1))
        now = np.isin(lab, 1 + np.flatnonzero(heavy >= .4 * heavy.max()))
        if got is not None and (now ^ got).sum() < .01 * inside.sum():
            break
        got = now
        fore, back = now.astype(float), (~now & (away < .6 * r)).astype(float)
    return got


def _edges(a):
    """隣の画素との間の、切りやすさ（色の境目ほど小さい）。(横の並び, 縦の並び)"""
    import numpy as np
    dx, dy = ((np.diff(a, axis=k) ** 2).sum(2) for k in (1, 0))
    soft = 2 * max(float(dx.mean() + dy.mean()) / 2, 1.0)
    return .6 + 6 * np.exp(-dx / soft), .6 + 6 * np.exp(-dy / soft)


def _mincut(lean, edge):
    """対象らしさ lean（正が対象）と、切りやすさ edge から、対象の範囲を選ぶ"""
    import numpy as np
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import breadth_first_order, maximum_flow
    h, w = lean.shape
    n = h * w
    ids = np.arange(n).reshape(h, w)
    scale = 64
    u = [ids[:, :-1].ravel(), ids[:, 1:].ravel(), ids[:-1].ravel(), ids[1:].ravel()]
    v = [ids[:, 1:].ravel(), ids[:, :-1].ravel(), ids[1:].ravel(), ids[:-1].ravel()]
    c = [edge[0].ravel(), edge[0].ravel(), edge[1].ravel(), edge[1].ravel()]
    pos, neg = np.flatnonzero(lean.ravel() > 0), np.flatnonzero(lean.ravel() < 0)
    u += [np.full(len(pos), n), neg]
    v += [pos, np.full(len(neg), n + 1)]
    c += [lean.ravel()[pos], -lean.ravel()[neg]]
    graph = csr_matrix((np.maximum(np.rint(np.concatenate(c) * scale), 1).astype(np.int32), (np.concatenate(u), np.concatenate(v))), shape=(n + 2, n + 2))
    left = graph - maximum_flow(graph, n, n + 1).flow
    left.data = np.maximum(left.data, 0)
    left.eliminate_zeros()
    side = np.zeros(n + 2, bool)
    side[breadth_first_order(left, n, directed=True, return_predecessors=False)] = True
    return side[:n].reshape(h, w)


def _dust(image, ring):
    """囲みに掛かるゴミの形"""
    import numpy as np
    from scipy import ndimage
    from atelier.ai import phase_tools as pt
    got = pt.dust_mask(image)
    if got is None:
        return None
    m = np.asarray(got.convert("L").resize(image.size)) > 127
    lab, _n = ndimage.label(m, np.ones((3, 3)))
    keep = np.unique(lab[ring & m])
    keep = keep[keep > 0]
    return np.isin(lab, keep) if len(keep) else None


def strokes(image, ring):
    """囲みの中の線の形（真偽の配列）。線を分かれ目で切り、向きの続く所はつないで 1 本と数える。
    
    囲みの真ん中を通る線のうち、切れ口か段差のある線、無ければ囲みを通り抜ける 1 本（囲みの中の分）、無ければ囲みに収まる線の全部"""
    import math

    import numpy as np
    from scipy import ndimage
    from skimage.morphology import skeletonize
    ys, xs = np.nonzero(ring)
    pad = max(60, int(max(np.ptp(xs), np.ptp(ys)) * .75))
    y0, y1, x0, x1 = max(0, ys.min() - pad), ys.max() + pad, max(0, xs.min() - pad), xs.max() + pad
    lum = np.asarray(image.convert("L"), np.float32)[y0:y1, x0:x1]
    if np.median(lum) < 100:
        lum = 255 - lum
    inside = ring[y0:y1, x0:x1]
    ink = (ndimage.grey_closing(lum, (9, 9)) - lum > 40) & (lum < 200)
    bone = skeletonize(ink)
    count = ndimage.convolve(bone.astype(int), np.ones((3, 3), int), mode="constant") - 1
    forks = ndimage.binary_dilation(bone & (count >= 3), np.ones((3, 3)))
    lab, n = ndimage.label(bone & ~forks, np.ones((3, 3)))
    if not n:
        return None
    pieces, ends = {}, []
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        py, px = np.nonzero(lab[sl] == k)
        py, px = py + sl[0].start, px + sl[1].start
        if len(py) < 6:
            continue
        pieces[k] = (py, px)
        axis = np.array([px - px.mean(), py - py.mean()])
        near = np.array([((np.abs(py - y) <= 1) & (np.abs(px - x) <= 1)).sum() for y, x in zip(py, px)])
        tips = np.flatnonzero(near <= 2)
        if len(tips) < 2:
            continue
        a = tips[0]
        b = tips[np.argmax(np.hypot(py[tips] - py[a], px[tips] - px[a]))]
        for t in {int(a), int(b)}:
            d = np.hypot(py - py[t], px - px[t])
            back = (d > 3) & (d < 14)
            if back.any() and axis.any():
                v = np.array([px[t] - px[back].mean(), py[t] - py[back].mean()])
                ends.append((k, float(px[t]), float(py[t]), v / max(np.hypot(*v), 1e-6), bool(forks[max(0, py[t] - 2):py[t] + 3, max(0, px[t] - 2):px[t] + 3].any())))
    if not pieces:
        return None
    root = {k: k for k in pieces}

    def top(k):
        while root[k] != k:
            k = root[k]
        return k
    links, bridges, used = [], [], set()
    for i, (k, x, y, v, fork) in enumerate(ends):
        for j in range(i + 1, len(ends)):
            q, u, w, z, fork2 = ends[j]
            gap = math.hypot(u - x, w - y)
            most = 12 if fork and fork2 else 40      # 分かれ目をまたぐか、切れ口の間をまたぐ
            if k == q or gap > most or float(v @ z) > -.8:
                continue
            to = np.array([u - x, w - y]) / max(gap, 1e-6)
            side = abs(float((u - x) * v[1] - (w - y) * v[0]))
            ahead = abs(float((u - x) * v[0] + (w - y) * v[1]))
            # 切れ口の間（ほぼまっすぐ先）か、段差（すぐ横）。となりに並ぶ斜線の端どうしは、先へも横へも離れている
            if side > 16 or (ahead > 6 and side > .35 * ahead) or (gap > 6 and side < 3 and float(to @ v) < .5):
                continue
            links.append((gap + 2 * side, i, j, side, fork and fork2))
    for _cost, i, j, side, fork in sorted(links, key=lambda v: v[0]):
        if i in used or j in used:
            continue
        used |= {i, j}
        root[top(ends[j][0])] = top(ends[i][0])
        if not fork or side > 2:
            bridges.append((top(ends[i][0]), ends[i][1:3], ends[j][1:3]))
    weight = _weight(inside)
    chains = {}
    for k, (py, px) in pieces.items():
        c = chains.setdefault(top(k), [0, 0, 0.0, 0])
        c[0] += len(py)
        c[1] += int(inside[py, px].sum())
        c[2] += float(weight[py, px].sum())
    broken = {top(k) for k, a, b in bridges if all(inside[int(y), int(x)] for x, y in (a, b))}
    whole = [k for k, c in chains.items() if c[1] >= .8 * c[0]]
    crossing = [k for k, c in chains.items() if k not in whole and c[1] >= 6]
    peak = {}
    for k, (py, px) in pieces.items():
        peak[top(k)] = max(peak.get(top(k), 0), float(weight[py, px].max()))
    # 囲みの真ん中を通る線を一番に見る。囲みに少し掛かる斜線の束の端は、切れ口に見えても対象にしない
    middle = [k for k in peak if peak[k] >= .75 * float(weight.max())]
    torn = [k for k in chains if k in broken and k in middle]
    if torn:
        picked = sorted(torn, key=lambda k: -chains[k][2])[:2]
    elif [k for k in middle if k in crossing]:
        picked = [max((k for k in middle if k in crossing), key=lambda k: chains[k][2])]
    elif whole:
        picked = whole
    elif crossing:
        picked = [max(crossing, key=lambda k: chains[k][2])]
    else:
        return None
    m = np.zeros(bone.shape, bool)
    for k, (py, px) in pieces.items():
        if top(k) in picked:
            m[py, px] = True
    from PIL import Image, ImageDraw
    span = Image.fromarray(m)
    draw = ImageDraw.Draw(span)
    for k, a, b in bridges:
        if top(k) in picked:
            draw.line([a, b], fill=1, width=1)
    m = np.asarray(span)
    share = {k: chains[k][1] / chains[k][0] for k in picked}
    if all(v < INSIDE for v in share.values()):    # 囲みを通り抜ける長い線は、囲みの中の分だけ。外の続きは、つなぐ側（edge_joins）がたどる
        m = m & ndimage.binary_dilation(inside, iterations=4)
    # 線の太さの分まで太らせる。別の線へは広げない
    near = ndimage.binary_dilation(m, iterations=6)
    body = ndimage.binary_propagation(m, mask=ink & near) if m.any() else m
    full = np.zeros(ring.shape, bool)
    full[y0:y1, x0:x1] = ndimage.binary_dilation(body | m, iterations=2)
    return full if m.any() else None


def room(target, circle=None):
    """描き直しで形が変わるときに、模型に描かせてよい所（対象と、そのまわり）"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    m = np.asarray(target.convert("L")) > 127
    if not m.any():
        return target
    far = min(ROOM_MOST, max(8.0, ROOM * float(m.sum()) ** .5))
    d = ndimage.distance_transform_edt(~m)
    wide = d <= far
    if circle is not None:   # 囲みの中なら、もう少し先まで描いてよい（伸ばした指など）
        c = np.asarray(circle.convert("L").resize(target.size, Image.Resampling.NEAREST)) > 127
        wide |= c & (d <= 2 * far)
    return _white(wide)


def _nearer(image, mine, other, ground, where):
    """where の画素のうち、近くの ground（絵 other の、対象でない所）の色より、mine（絵 image の、対象の所）の色に似た所。
    離れた所に同じ色があっても比べない（肌と、離れた壁のベージュなど）"""
    import numpy as np
    from scipy.spatial import cKDTree
    gy, gx = np.mgrid[:where.shape[0], :where.shape[1]].astype(np.float32)

    def table(img, m):
        v = np.column_stack([img[m], gx[m] * PLACE, gy[m] * PLACE])
        return v[::max(1, len(v) // 8000)]
    out = np.zeros(where.shape, bool)
    if where.any():
        px = np.column_stack([image[where], gx[where] * PLACE, gy[where] * PLACE])
        out[where] = cKDTree(table(image, mine)).query(px)[0] < cKDTree(table(other, ground)).query(px)[0]
    return out


def _like_thing(a, b, old, ground, where):
    """where の画素のうち、地よりも、描けた対象の色に似た所。
    対象が動いたあとの元の場所には地が描かれている。それを対象の色に数えると、似た色の地まで新しい形に入る。
    描けた地は直す前の地と色が少しずれるので、描けた地の色も地とみる。対象のどの色からも遠い色（袖口に描かれた上着の切れ端）は入れない"""
    import numpy as np
    from scipy import ndimage
    from scipy.spatial import cKDTree
    gy, gx = np.mgrid[:where.shape[0], :where.shape[1]].astype(np.float32)

    def near(m, img, place=PLACE):
        v = np.column_stack([img[m], gx[m] * place, gy[m] * place])
        tree = cKDTree(v[::max(1, len(v) // 8000)])
        return lambda at: tree.query(np.column_stack([b[at], gx[at] * place, gy[at] * place]))[0]
    out = np.zeros(where.shape, bool)
    if not where.any():
        return out
    far = ground & ~ndimage.binary_dilation(old, iterations=2 * SLIP)
    # 描けた地は対象から離れた所だけで読み、伸びた指先は手のひらから離れているので、描けた絵どうしでは離れていることを差に数えすぎない
    grounds = [near(ground, a)] + ([near(far, b, PLACE / 4)] if far.sum() >= 200 else [])

    def to_ground(m):
        return np.min([g(m) for g in grounds], 0)
    mine = ndimage.binary_erosion(old, iterations=2)
    mine = mine if mine.sum() >= 16 else old
    left = np.zeros(old.shape, bool)
    left[mine] = to_ground(mine) > FAINT
    mine = left if left.sum() >= .3 * mine.sum() else mine
    to_mine = near(mine, b, PLACE / 2)(where)
    out[where] = (to_mine < to_ground(where)) & (to_mine < CHANGED)
    return out


def fit(before, drawn, target, allowed, add: bool = False):
    """描けた絵から、(直す所, 地を直す前の絵に置き替えた描けた絵) を決める。edge_joins.settle に渡す。
    模型は対象だけでなく、後ろの柱や隣の服も数画素ずらして描く。その地まで使うと、縁で柱が段になり、つなごうとして柱の全部が動いた。
    地は直す前の絵のままにし、対象が動いて新しく見えた地だけを、描けた絵から、まわりの地とずれを合わせて埋める"""
    where = shape(before, drawn, target, allowed, add)
    drawn = drawn if drawn.size == before.size else drawn.resize(before.size)
    if add:
        return where, drawn
    return where, _ground(before, drawn, target, where)


def _ground(before, drawn, target, where):
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    from atelier.ai import phase_tools as pt
    lines = pt.line_like(before)
    old, sel = array(target), array(where)
    ys, xs = np.nonzero(sel | old)
    x0, y0, x1, y1 = max(0, xs.min() - 60), max(0, ys.min() - 60), min(old.shape[1], xs.max() + 61), min(old.shape[0], ys.max() + 61)
    cut = np.s_[y0:y1, x0:x1]
    a, b = (np.asarray(im.convert("RGB"), np.float32)[cut] for im in (before, drawn))
    old, sel = old[cut], sel[cut]
    deep = ndimage.distance_transform_edt(old)
    core = deep >= min(5.0, .5 * float(deep.max()))
    away = ~ndimage.binary_dilation(old, iterations=2)
    if core.sum() < 16 or away.sum() < 200:
        return drawn
    if lines:       # 線の絵は、対象と地の色が同じ。ほかの線は直す前のまま残し、対象の中は描けた線をそのまま使う
        got = np.asarray(drawn.convert("RGB")).copy()
        keep = np.ones(got.shape[:2], bool)
        keep[cut] = ~sel & ~_line_goes_on(a, old)
        got[keep] = np.asarray(before.convert("RGB"))[keep]
        return Image.fromarray(got, "RGB")
    goes_on = _goes_on(a, old, core, away)
    ground = (sel | old) & ~_nearer(b, core, a, away, sel | old)
    ground = (ndimage.gaussian_filter(ground.astype(np.float32), 1.2) > .5) & (sel | old)
    lab, _n = ndimage.label((sel | old) & ~ground)       # 対象とつながらない小さい点は、新しい形ではない
    ground |= (sel | old) & ~np.isin(lab, np.unique(lab[core & (lab > 0)]))
    ground &= ~_outline(b, ground, sel | old)
    outside = ~old & (~sel | ground) & ~goes_on
    lab, n = ndimage.label(ground | outside)     # 対象の外の地とつながっている所だけ（手のひらの影や、爪の光は地ではない）
    touch = np.unique(lab[outside & ndimage.binary_dilation(old, iterations=2)])
    seen = ground & old & np.isin(lab, touch[touch > 0]) & ~goes_on     # 対象が動いて、新しく見えた地
    out = np.where(outside[..., None], a, b)
    if seen.any():
        known = outside & away & (ndimage.distance_transform_edt(~seen) < 3 * SLIP)
        filled = _follow(a, b, seen, known, ndimage.binary_dilation(sel & ~seen))
        out = np.where(seen[..., None], filled, out)
    got = np.asarray(drawn.convert("RGB")).copy()
    got[cut] = np.clip(np.round(out), 0, 255).astype(np.uint8)
    # 描けた絵の、切り抜きより遠い所は使わないので、直す前の絵にそろえる
    far = np.ones(got.shape[:2], bool)
    far[cut] = False
    got[far] = np.asarray(before.convert("RGB"))[far]
    return Image.fromarray(got, "RGB")


def _outline(b, ground, where):
    """対象の形に沿った、暗い輪郭の線（色は対象とも地とも違うので、色の近さでは地と読んで落とす）。横から対象に突き当たる後ろの線は、対象に沿って短いので入れない"""
    import numpy as np
    from scipy import ndimage
    light, kept = b.mean(2), where & ~ground
    near = ground & ndimage.binary_dilation(kept, iterations=4)

    def mean(of):
        n = ndimage.gaussian_filter(of.astype(np.float32), 5)
        return np.where(n > .02, ndimage.gaussian_filter(light * of, 5) / np.maximum(n, .02), 255.0)

    line = near & (light < np.minimum(mean(kept), mean(~kept)) - 14)
    lab, n = ndimage.label(line, np.ones((3, 3)))
    out = np.zeros_like(line)
    for k, box in enumerate(ndimage.find_objects(lab), 1):
        if max(v.stop - v.start for v in box) >= 12:
            out |= lab == k
    return out


def _nearer_line(a, old):
    """線の絵の、対象の線の近く（ほかの線よりも近い所）"""
    from scipy import ndimage
    ink = a.min(2) < 160
    mine, rest = ink & old, ink & ~ndimage.binary_dilation(old, iterations=1)
    if not mine.any():
        return old
    if not rest.any():
        return ~old
    return ndimage.distance_transform_edt(~mine) < ndimage.distance_transform_edt(~rest)


def _line_goes_on(a, old):
    """線の絵で、対象の線が縁をまたいで外へ続いている所の、外側"""
    import numpy as np
    from scipy import ndimage
    rim = ndimage.binary_dilation(old) & ~old
    cross = rim & (a.min(2) < 160)
    if not cross.any():
        return np.zeros(old.shape, bool)
    near = ndimage.distance_transform_edt(~rim, return_distances=False, return_indices=True)
    return ndimage.binary_dilation(cross, iterations=5)[near[0], near[1]] & ~old


def _goes_on(a, old, core, away):
    """対象の縁のうち、物の輪郭でなく物の途中で切れている所の、外側（すぐ外も対象と同じ色で、間に線も無い所）"""
    import numpy as np
    from scipy import ndimage

    def mean(m):
        w = ndimage.gaussian_filter(m.astype(np.float32), 4) + 1e-5
        return np.stack([ndimage.gaussian_filter(a[..., c] * m, 4) / w for c in range(3)], 2)
    inner, outer = mean(core), mean(away)
    rim = ndimage.binary_dilation(old) & ~old
    if not rim.any():
        return np.zeros(old.shape, bool)
    light = a.mean(2)
    line = np.minimum(inner.mean(2), outer.mean(2)) - ndimage.minimum_filter(light, 9) > 1.5 * CUT_EDGE
    same = (np.abs(inner - outer).max(2) < CUT_EDGE) & ~line
    share = ndimage.uniform_filter((same & rim).astype(np.float32), 13) / (ndimage.uniform_filter(rim.astype(np.float32), 13) + 1e-6)
    near = ndimage.distance_transform_edt(~rim, return_distances=False, return_indices=True)
    return (share > .5)[near[0], near[1]] & ~old


def _follow(a, b, seen, known, thing):
    """新しく見えた地 seen を、描けた絵 b から埋める。まわりの地 known で b が a からどれだけずれたかを読み、そのずれと色の差を戻して写す"""
    import numpy as np
    from scipy import ndimage
    ys, xs = np.nonzero(seen | known)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    cut = np.s_[y0:y1, x0:x1]
    ca, k = a[cut], known[cut].astype(np.float32)
    share = ndimage.uniform_filter(k, 2 * SLIP + 1) + 1e-6
    best, still, at = np.full(k.shape, np.inf, np.float32), None, np.zeros((*k.shape, 2), np.float32)
    pad = np.pad(b, ((SLIP, SLIP), (SLIP, SLIP), (0, 0)), mode="edge")
    for dy in range(-SLIP, SLIP + 1):
        for dx in range(-SLIP, SLIP + 1):
            cb = pad[y0 + SLIP + dy:y1 + SLIP + dy, x0 + SLIP + dx:x1 + SLIP + dx]
            miss = np.minimum(np.abs(cb - ca).mean(2), 60) * k
            miss = ndimage.uniform_filter(miss, 2 * SLIP + 1) / share + .05 * (abs(dx) + abs(dy))
            still = miss if dx == dy == 0 else still
            less = miss < best
            best[less] = miss[less]
            at[less] = dy, dx
    # 平らな壁ではずれが読めない。線や模様のある所で読めたずれを重く見て、なめらかにつなぐ
    sure = np.clip(still - best, 0, None) * (share > .05) + 1e-4
    weight = ndimage.gaussian_filter(sure, SLIP)
    at = np.stack([ndimage.gaussian_filter(at[..., c] * sure, SLIP) / weight for c in (0, 1)], 2)
    gy, gx = np.mgrid[y0:y1, x0:x1].astype(np.float32)

    def read(img):
        return np.stack([ndimage.map_coordinates(img[..., c], [gy + at[..., 0], gx + at[..., 1]], order=1, mode="nearest") for c in range(3)], 2)
    got = read(b)
    rim = known[cut] & (np.abs(ca - got).max(2) < 40)
    weight = ndimage.gaussian_filter(rim.astype(np.float32), 6) + 1e-4
    tone = np.stack([ndimage.gaussian_filter((ca - got)[..., c] * rim, 6) / weight for c in range(3)], 2)
    out = b.copy()
    got = np.clip(got + np.clip(tone, -40, 40), 0, 255)
    # 写す元が、地でなく描けた対象の上だった所は、すぐ隣の地で埋める
    hit = ndimage.map_coordinates(thing.astype(np.float32), [gy + at[..., 0], gx + at[..., 1]], order=1, mode="nearest") > .1
    good = (seen[cut] & ~hit) | known[cut]
    got = np.where(known[cut][..., None], ca, got)
    if hit.any() and good.any():
        near = ndimage.distance_transform_edt(~good, return_distances=False, return_indices=True)
        got = np.where((hit & seen[cut])[..., None], np.stack([ndimage.gaussian_filter(got[near[0], near[1], c], 1) for c in range(3)], 2), got)
    out[cut] = got
    return out


def shape(before, drawn, target, allowed, add: bool = False):
    """描けた絵から決める、直す所。対象の形（消した跡の地を含む）に、対象につながって新しく出来た形だけを足す。
    allowed（描かせた所）の中でも、対象につながらない背景の描き替わりは入れない。add なら対象はまだ無いので、描けた物の形だけを返す"""
    import numpy as np
    from scipy import ndimage
    from atelier.ai import phase_tools as pt
    a, b = (np.asarray(im.convert("RGB"), np.float32) for im in (before, drawn.resize(before.size) if drawn.size != before.size else drawn))
    old = np.zeros(a.shape[:2], bool) if add else np.asarray(target.convert("L")) > 127
    may = np.asarray(allowed.convert("L")) > 127
    # 模型は、囲みの中の何も無い所の色も少し変える。描けた物の無い所の変わりを地の揺れとみて、それを大きく超えた所だけを新しい形とみる
    diff = np.abs(ndimage.gaussian_filter(b - a, (.8, .8, 0))).max(2)
    new = may & ~old & (diff > (CHANGED if add else FAINT))     # 肌とベージュの壁のように近い色の所も、このあと色の似方で見分ける
    if add:
        new = ndimage.binary_closing(new, iterations=3) & may
        lab, n = ndimage.label(new)
        size = np.bincount(lab.ravel(), minlength=n + 1)
        size[0] = 0
        if n == 0 or size.max() < 30:
            return target
        got = np.isin(lab, np.flatnonzero(size >= .15 * size.max()))
        return _white(ndimage.binary_dilation(ndimage.binary_fill_holes(got), iterations=2) & may)
    new = ndimage.binary_opening(new, iterations=1)
    # 背景の線（柱、窓枠）も模型は少し動かす。対象に触れているだけで入れると、柱が途中で段になった。
    # 描けた色が、直す前の地より、描けた対象の色に近い所だけを、対象の新しい形とみる
    ground = may & ~ndimage.binary_dilation(old, iterations=2)
    if new.any() and ground.any():
        new &= _nearer_line(a, old) if pt.line_like(before) else _like_thing(a, b, old, ground, new)
    lab, n = ndimage.label(new | old)
    keep = np.unique(lab[old])
    got = np.isin(lab, keep[keep > 0]) & new
    if not (got & (diff > CHANGED)).any():
        return target
    grown = old | (ndimage.binary_dilation(ndimage.binary_closing(got, iterations=2) | got, iterations=2) & may)
    return _white(old | (ndimage.gaussian_filter(grown.astype(np.float32), 2) > .45))     # 縁をなめらかにする
