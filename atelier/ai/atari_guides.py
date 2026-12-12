"""アタリ（構図のガイド）を、土台の絵（完成形の一発の絵）そのものから起こす。

前のアタリは、土台とは別の絵を模型に描かせ直す所があり、最初から構図がずれていた。
候補を何枚描いて一番良い物を選んでも、全候補に共通するずれは直せない（利用者の指摘、2026-11-27）。
完成形は土台として最初から中にあるのだから、アタリはその絵から機械的に取り出す:
主役の形・等身の区切り・部位の場所を土台から測り、部位ごとに色分けしたガイド線にする。
土台から取る以上、ガイドが土台とずれることはない。

部位の取り方は 2 通り。部位分けの模型（segformer）が使えればその部位をそのまま色分けし、
使えなければ主役の形と色の塊から部位を分ける（精度は落ちるが、土台から取る点は同じ）。
頭・胴・腕・脚・服・持ち物の色分けは、作画のアタリで部位を色で分ける描き方に合わせた。
"""
from __future__ import annotations

# 部位ごとのガイドの色。部位同士で見分けが付くよう、互いに離れた色にする
GUIDE_COLORS = {
    "face": (230, 40, 40),      # 顔・頭: 赤
    "hair": (160, 50, 190),     # 髪: 紫
    "hat": (240, 110, 170),     # 帽子: 桃
    "upper": (40, 90, 230),     # 上着: 青
    "torso": (245, 140, 30),    # 胴（肌の胴）: 橙
    "arms": (30, 175, 85),      # 腕: 緑
    "skirt": (0, 185, 205),     # スカート: 水色
    "pants": (45, 60, 160),     # ズボン: 紺
    "dress": (215, 45, 140),    # ワンピース: 紅紫
    "legs": (150, 95, 45),      # 脚: 茶
    "shoes": (70, 70, 70),      # 靴: 灰
    "props": (235, 200, 25),    # 持ち物: 黄
    "scarf": (140, 200, 40),    # マフラー: 黄緑
    "axis": (120, 120, 120),    # 中心線などの組み立て線: 灰
}
# パースの線の色（色鉛筆）。部位の色と見分けが付くよう離れた色にする（私の推測）
PERSPECTIVE_COLORS = {
    "eye_level": (255, 60, 0),   # 目の高さの線: 朱
    "ground": (90, 140, 0),      # 足元の地面の線: 深緑
    "vanish": (110, 0, 200),     # 消失点へ向かう線: 青紫
}
PERSPECTIVE_JA = {"eye_level": "目の高さの線", "ground": "足元の地面の線", "vanish": "消失点へ向かう線"}
FOOT_ELEMENTS = ("shoes", "legs", "pants", "skirt", "dress")   # 足元の高さを測る部位（下から順に近い物）
EDGE_MARGIN = 2   # 主役の下の端が絵の下の縁からこの画素数以内なら、足元は絵の外にある（足元の線を引かない。私の推測）

ELEMENTS_JA = {"face": "顔", "hair": "髪", "hat": "帽子", "upper": "上着", "torso": "胴",
               "arms": "腕", "skirt": "スカート", "pants": "ズボン", "dress": "ワンピース",
               "legs": "脚", "shoes": "靴", "props": "持ち物", "scarf": "マフラー", "axis": "中心線"}

# 部位分けの模型の番号（tools/gen/edit.py の LABELS）→ ガイドの部位名
_LABEL_TO_ELEMENT = {1: "hat", 2: "hair", 3: "props", 4: "upper", 5: "skirt", 6: "pants",
                     7: "dress", 8: "upper", 9: "shoes", 10: "shoes", 11: "face",
                     12: "legs", 13: "legs", 14: "arms", 15: "arms", 16: "props", 17: "scarf"}


def _box(mask):
    import numpy as np
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)


def _outline(mask, width):
    """領域の輪郭（太さ width に広げた真偽の配列）"""
    import numpy as np
    from scipy import ndimage
    inner = ndimage.binary_erosion(mask, structure=np.ones((3, 3), int))
    edge = mask & ~inner
    if width > 1:
        edge = ndimage.binary_dilation(edge, iterations=width - 1)
    return edge


def _skin_like(rgb) -> bool:
    r, g, b = (float(rgb[0]), float(rgb[1]), float(rgb[2]))
    return r > 110 and r >= g >= b and r - b >= 25 and r - g >= 10


def _two_legged(m, box) -> bool:
    """塊の下の方が左右 2 本に分かれているか。ズボンは足首の方が 2 本に分かれ、
    スカートは下まで 1 枚の広がりで、その下に脚が別に見える。塊の広がりの最大幅が、
    下の 2 本を合わせた幅よりずっと広い物は、脚の上に広がるスカートとして扱う
    （スカートと脚が同じ色の塊になっている場合に、ズボンと取り違えないため）"""
    import numpy as np
    _bx0, by0, _bx1, by1 = box
    hh = by1 - by0
    if hh < 8:
        return False
    rows = list(range(by1 - max(2, int(hh * 0.25)), by1))
    split, span = 0, 0
    for y in rows:
        xs = np.nonzero(m[y])[0]
        if len(xs) < 2:
            continue
        span = max(span, int(xs.max()) - int(xs.min()) + 1)
        if (np.diff(xs) > 4).any():
            split += 1
    if span == 0 or split * 2 < len(rows):
        return False
    upper = m[by0:by0 + max(2, int(hh * 0.6))]
    widest = int(upper.sum(axis=1).max())
    return widest <= span * 1.45


def _regions_from_labels(labels):
    """部位分けの番号の配列 → 部位名ごとの領域（真偽の配列）の辞書"""
    import numpy as np
    regions: dict[str, object] = {}
    for num, name in _LABEL_TO_ELEMENT.items():
        m = labels == num
        if m.any():
            regions[name] = m if name not in regions else (regions[name] | m)
    return regions


def _brim_split(m, face):
    """帽子と髪が同色で 1 つの塊に溶けているとき、つばの段差で上下に分ける。

    つばは頭頂より幅が広く、その下では顔の横の髪だけが残って幅が急に細くなる。
    頭の形そのもの（髪）は一番上が一番広く、上に細い部分が無いので、「上に細い
    頭頂があり、顔より広い帯があり、その下で急に細くなって髪が続く」形だけを
    帽子とする。決め手が無ければ分けず、塊のまま返す（帽子とは言わない）"""
    import numpy as np
    fx0, fy0, fx1, fy1 = face
    box = _box(m)
    if box is None:
        return None
    _bx0, by0, _bx1, _by1 = box
    widths = m[by0:_by1].sum(axis=1)
    if len(widths) < 5:
        return None
    wmax = int(widths.max())
    if wmax < (fx1 - fx0) * 1.15:
        return None   # つばは顔より幅が広い
    band = np.nonzero(widths >= 0.92 * wmax)[0]
    top, bottom = int(band.min()), int(band.max())
    if top < 3 or int(widths[:top].max()) > 0.8 * wmax:
        return None   # 上に細い頭頂が無ければ、頭の形そのもの（髪）
    if by0 + bottom >= (fy0 + fy1) / 2:
        return None   # つばは顔の真ん中より上にある
    below = widths[bottom + 1:]
    if len(below) < max(2, int((fy1 - fy0) * 0.15)):
        return None   # 下に髪が続いていなければ分けない
    # 帯のすぐ下の 1 行は、つば自体の下端が顔の上端に隠れて細くなった行のことが
    # ある（帯の検出から漏れる）。その行は除いて、その下が細い髪だけかを見る。
    # 実測では、この 1 行（幅 46、最大幅 52）だけで分割が棄却されていた
    if int(below[1:].max()) > 0.7 * wmax:
        return None   # 下に細い髪が続いていなければ分けない
    hat = m.copy()
    hat[by0 + bottom + 1:, :] = False
    hair = m.copy()
    hair[:by0 + bottom + 1, :] = False
    if hat.sum() < 10 or hair.sum() < 10:
        return None
    return hat, hair


def _merged_hat_unreadable(m, face) -> bool:
    """つばの段差では分けられないが、つばの無い帽子が同色で溶けた形と
    見分けの付かない頭の塊かどうか。

    幅のプロファイルを実測すると、ドーム状の帽子（ニット帽など）と髪が
    同色で溶けた塊と、髪その物の塊は、広い塊が顔の前で終わり横の髪だけが
    続く点では同じ形になる。推測で帽子とは言わず塊は髪のままにする。
    ただし「帽子は無い」とも断定できない形なので、帽子が読めないもの
    として True を返す。
    判定の物差しは _brim_split と同じで、違うのは「帯の上に細い頭頂が
    あるか」の条件が逆なことだけ（細い頭頂があればつばとして分けられる。
    無くドーム状に広がる形が、帽子と髪の見分けの付かない形）。
    もう 1 つの決め手は帯の下端の段差: 帽子の縁は真っ直ぐな作り物なので、
    幅は 1〜2 行で細い髪だけの幅へ落ちる。髪その物の丸い塊は、幅が
    何行もかけてゆっくり細くなる（実測: 帽子 40→20、髪 36→30→26→24）。
    ゆっくり細くなる形には帽子の縁が隠れようが無いので、対象にしない。
    真っ直ぐに切った前髪の下端は、帽子の縁と同じ段差になるので、
    前髪も「読めない」に入る（形だけでは本当に見分けが付かない）"""
    import numpy as np
    fx0, fy0, fx1, fy1 = face
    box = _box(m)
    if box is None:
        return False
    _bx0, by0, _bx1, _by1 = box
    widths = m[by0:_by1].sum(axis=1)
    if len(widths) < 5:
        return False
    wmax = int(widths.max())
    if wmax < (fx1 - fx0) * 1.15:
        return False   # つばと同じく、顔より幅の広い塊でなければ帽子の乗りようが無い
    band = np.nonzero(widths >= 0.92 * wmax)[0]
    top, bottom = int(band.min()), int(band.max())
    if top >= 3 and int(widths[:top].max()) <= 0.8 * wmax:
        return False   # 上に細い頭頂がある形は、つばとして分けられる側（ここではない）
    if by0 + bottom >= (fy0 + fy1) / 2:
        return False   # 広い帯の下端は顔の真ん中より上にある
    below = widths[bottom + 1:]
    if len(below) < max(2, int((fy1 - fy0) * 0.15)):
        return False   # 下に髪が続いていなければ、溶けた形ではない
    drop = None
    for i, w in enumerate(below[:2]):
        if int(w) <= 0.7 * wmax:
            drop = i
            break
    if drop is None:
        return False   # ゆっくり細くなる形は、帽子の縁の段差ではない
    if int(below[drop:].max()) > 0.7 * wmax:
        return False   # 落ちた先でまた広がるなら、横の髪だけが続く形ではない
    return True


def _head_assignments(blobs, y0):
    """頭の帯の塊を、顔（肌の塊）を錨に顔・髪・帽子へ分ける。

    顔の真ん中より下まで、顔の横に沿って下りている肌でない塊は髪で、その上に
    乗っている別の塊（頭の真ん中を覆い、髪の幅ほど広い物）は帽子とする。
    帽子と髪が同色で 1 つの塊に溶けているときは、つばの段差で上下に割る（_brim_split）。
    つばの段差で割れず、つばの無い帽子が溶けた形と見分けの付かない塊は、
    髪のままにするが「帽子は読めない」と返す（_merged_hat_unreadable）。
    髪が見えないときは、下端が広く平らで顔より幅の広い塊（つば）だけを帽子とし、
    頭に沿う丸い塊は髪とする。決め手の無い物を帽子とは言わない。
    顔が錨にできないときは今までどおりで、一番上の濃い塊だけを髪とする。
    返すのは (割り当て, 読めなかった部位名のリスト)"""
    import numpy as np
    out = []
    unread = []
    skin = [b for b in blobs if _skin_like(b[1])]
    for m, _rgb, _bb in skin:   # 枠の変数名で _box 関数を隠さない（隠すと、つば分割が成功したときに _box(hair_m) で落ちる）
        out.append(("face", m))
    others = [b for b in blobs if not _skin_like(b[1])]
    if not skin:
        for m, rgb, box in others:
            lum = float(rgb @ np.array([0.299, 0.587, 0.114]))
            out.append(("hair" if box[1] <= y0 + 2 and lum < 170 else "face", m))
        return out, unread
    fx0 = min(b[2][0] for b in skin)
    fy0 = min(b[2][1] for b in skin)
    fx1 = max(b[2][2] for b in skin)
    fy1 = max(b[2][3] for b in skin)
    fcy, fcx = (fy0 + fy1) / 2, (fx0 + fx1) / 2
    hair = []
    for m, rgb, box in others:
        if box[3] <= fcy:
            continue
        split = _brim_split(m, (fx0, fy0, fx1, fy1))   # 同色で溶けた塊は、つばの段差で割る
        if split is not None:
            hat_m, hair_m = split
            out.append(("hat", hat_m))
            hair.append((hair_m, rgb, _box(hair_m)))
        else:
            if "hat" not in unread and _merged_hat_unreadable(m, (fx0, fy0, fx1, fy1)):
                unread.append("hat")   # つばの無い帽子が溶けていても見分けが付かない形
            hair.append((m, rgb, box))
    for m, _rgb, _bb in hair:
        out.append(("hair", m))   # 顔の横に沿って下りている塊は髪
    hair_span = (max(b[2][2] for b in hair) - min(b[2][0] for b in hair)) if hair else 0
    for m, _rgb, box in others:
        bx0, by0, bx1, by1 = box
        if by1 > fcy:
            continue   # 髪として分けた
        if hair and bx0 <= fcx <= bx1 and (bx1 - bx0) >= 0.9 * hair_span:
            out.append(("hat", m))   # 髪の上に乗っている塊は帽子
            continue
        widths = m[by0:by1].sum(axis=1)
        wmax = int(widths.max()) if len(widths) else 0
        tail = widths[int(len(widths) * 0.8):] if len(widths) else widths
        if wmax and len(tail) and int(tail.min()) >= 0.85 * wmax and wmax >= (fx1 - fx0) * 1.15:
            out.append(("hat", m))   # 下端が広く平らな塊は、つばのある帽子
        else:
            out.append(("hair", m))   # 頭に沿う塊は髪
    return out, unread


def _regions_from_mask(base):
    """部位分けが無いとき: 主役の形と色の塊から部位を分ける。

    頭の区切りは形の幅の profile（首で細くなる所）、腰の区切りは主役の高さの割合で決め、
    各帯の中で色の塊ごとに部位を割り当てる。体から離れた小さな塊は持ち物とする。
    分けきれない小さな欠片はガイドにしない（無い部位をあることにしない）。
    返すのは (部位ごとの領域, 主役の形, 読めなかった部位名のリスト)"""
    import numpy as np
    from scipy import ndimage
    from atelier.ai import phase_tools as pt
    a = np.asarray(base.convert("RGB"), dtype=np.float32)
    mask = pt.subject_mask(base)
    total = int(mask.sum())
    if total < 30:
        return {}, mask, []
    ys, xs = np.nonzero(mask)
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())
    sh = y1 - y0 + 1
    # 首の位置: 頭の下の方で、形の幅が一番細くなる行。頭と胴の間に紙がある絵では幅 0 の行になる
    widths = mask.sum(axis=1)
    lo, hi = y0 + max(2, int(sh * 0.10)), y0 + int(sh * 0.40)
    head_bottom = int(np.argmin(widths[lo:hi])) + lo if hi > lo else y0 + int(sh * 0.22)
    if widths[head_bottom] > 0.6 * widths[y0:y0 + max(2, int(sh * 0.1))].max():
        head_bottom = y0 + int(sh * 0.22)   # 細くなる所が無ければ、割合で区切る
    hip_y = y0 + int(sh * 0.58)
    # 色の塊: 色を粗く量子化し、塊（連結成分）ごとに部位を割り当てる
    bins = (a // 48).astype(np.int32)
    key = bins[..., 0] * 36 + bins[..., 1] * 6 + bins[..., 2]
    min_blob = max(15, int(total * 0.0015))
    blobs = []   # (塊の真偽の配列, 平均色, 枠)
    for k in np.unique(key[mask]):
        sub = mask & (key == k)
        if sub.sum() < min_blob:
            continue
        lab, n = ndimage.label(sub, structure=np.ones((3, 3), int))
        for j in range(1, n + 1):
            m = lab == j
            if m.sum() >= min_blob:
                blobs.append((m, a[m].mean(axis=0), _box(m)))
    if not blobs:
        return {}, mask, []
    big_i = max(range(len(blobs)), key=lambda i: int(blobs[i][0].sum()))
    big = blobs[big_i]
    # 塊同士のつながり: 少し広げて重なる塊は同じ体の一部とする（首や関節の細い所で
    # 色が分かれても、体は 1 つ）。一番大きい塊を含む集まりが体で、そこから離れた
    # 小さな集まりだけを持ち物とする。脚や靴は胴から色の塊としては離れるので、
    # 「一番大きい塊に触れているか」で分けると脚まで持ち物になった
    parent = list(range(len(blobs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    # 広げた塊は、塊の枠を 3 画素広げた所の中だけで作って比べる（絵全体の大きさの配列を塊ごとに作ると、768x1152 で
    # 広げるのと比べるのに 0.5 秒かかった。3 回広げた形は枠の 3 画素の外へ出ないので、結果は絵全体で比べたときと同じ）
    hh, ww = mask.shape
    wide = []
    for m, _rgb, (bx0, by0, bx1, by1) in blobs:
        x0_, y0_, x1_, y1_ = max(0, bx0 - 3), max(0, by0 - 3), min(ww, bx1 + 3), min(hh, by1 + 3)
        wide.append(((x0_, y0_, x1_, y1_), ndimage.binary_dilation(m[y0_:y1_, x0_:x1_], iterations=3)))
    for i in range(len(blobs)):
        (ax0, ay0, ax1, ay1), wi = wide[i]
        for j in range(i + 1, len(blobs)):
            bx0, by0, bx1, by1 = blobs[j][2]
            x0_, y0_, x1_, y1_ = max(ax0, bx0), max(ay0, by0), min(ax1, bx1), min(ay1, by1)
            if x0_ >= x1_ or y0_ >= y1_:
                continue
            if (wi[y0_ - ay0:y1_ - ay0, x0_ - ax0:x1_ - ax0] & blobs[j][0][y0_:y1_, x0_:x1_]).any():
                parent[find(i)] = find(j)
    body_root = find(big_i)
    regions: dict[str, object] = {}

    def put(name, m):
        regions[name] = m if name not in regions else (regions[name] | m)

    rest = []
    for i, (m, rgb, box) in enumerate(blobs):
        if find(i) != body_root and m.sum() < 0.35 * big[0].sum():
            put("props", m)   # 体から離れた小さな塊は持ち物
        else:
            rest.append((m, rgb, box))
    # 頭の帯の塊はまとめて取り出し、顔を錨に帽子・髪・顔へ分ける
    head_band = [b for b in rest if (b[2][1] + b[2][3]) / 2 < head_bottom]
    rest = [b for b in rest if (b[2][1] + b[2][3]) / 2 >= head_bottom]
    head_assigned, unread = _head_assignments(head_band, y0)
    for name, m in head_assigned:
        put(name, m)
    legs_band = []
    for m, rgb, box in rest:
        bx0, by0, bx1, by1 = box
        cy = (by0 + by1) / 2
        if cy < hip_y:
            center = (x0 + x1) / 2
            if bx0 <= center <= bx1:
                if _skin_like(rgb):
                    put("torso", m)
                elif by1 > hip_y + int(sh * 0.10):
                    # 腰よりずっと下まで続く 1 枚の服はワンピース。全部を上着にすると、
                    # 腰から下の部分が部位の色分けから消える
                    put("dress", m)
                else:
                    put("upper", m)
            else:
                put("arms", m)   # 中心をまたがない横の塊は腕
        else:
            legs_band.append((m, rgb, box))
    if legs_band:
        # 腰から足首まで 1 つの塊で、下の方が左右 2 本に分かれた肌でない塊はズボン。
        # スカートの見分け（脚の帯の一番上の広い塊）より先に抜く: ズボンの塊は脚の帯の
        # 一番上に来て、下の靴よりずっと広いので、そのままではスカートになっていた
        rest_band = []
        for m, rgb, box in legs_band:
            if not _skin_like(rgb) and _two_legged(m, box):
                put("pants", m)
            else:
                rest_band.append((m, rgb, box))
        legs_band = rest_band
    if legs_band:
        legs_band.sort(key=lambda b: b[2][1])
        top = legs_band[0]
        below = legs_band[1:]
        if below and (top[2][2] - top[2][0]) >= 1.6 * max(b[2][2] - b[2][0] for b in below):
            put("skirt", top[0])   # 脚の帯の一番上で、下の脚よりずっと広い塊はスカート
            legs_band = below
        for m, rgb, box in legs_band:
            if (box[1] + box[3]) / 2 > y1 - sh * 0.10 and not _skin_like(rgb):
                put("shoes", m)   # 一番下の帯の、肌でない塊は靴
            else:
                put("legs", m)
    return regions, mask, unread


def _draw(size, regions, subject):
    """部位の輪郭を色分けして白い紙に引く。組み立て線（中心線・肩・腰・目の線、頭の円）も足す"""
    import numpy as np
    from PIL import Image, ImageDraw
    img = Image.new("RGB", size, "white")
    a = np.asarray(img).copy()
    lw = max(2, min(size) // 220)
    for name, m in regions.items():
        edge = _outline(m, lw)
        a[edge] = GUIDE_COLORS[name]
    img = Image.fromarray(a)
    d = ImageDraw.Draw(img)
    sbox = _box(subject)
    if sbox is None:
        return img
    x0, y0, x1, y1 = sbox
    med_x = None
    ys, xs = np.nonzero(subject)
    if len(xs):
        med_x = int(np.median(xs))
    if med_x is not None:   # 中心線（破線）: 主役の真ん中を縦に通す
        for y in range(y0, y1, 14):
            d.line([med_x, y, med_x, min(y + 8, y1)], fill=GUIDE_COLORS["axis"], width=1)
    head = None
    for name in ("face", "hair"):
        if name in regions:
            b = _box(regions[name])
            if b is not None:
                head = b if head is None else (min(head[0], b[0]), min(head[1], b[1]), max(head[2], b[2]), max(head[3], b[3]))
    if head is not None:   # 頭の円と目の線
        d.ellipse([head[0], head[1], head[2] - 1, head[3] - 1], outline=GUIDE_COLORS["face"], width=lw)
        if "face" in regions:
            fb = _box(regions["face"])
            ey = fb[1] + int((fb[3] - fb[1]) * 0.45)
            d.line([fb[0], ey, fb[2] - 1, ey], fill=GUIDE_COLORS["face"], width=1)
        shoulder_y = head[3]
        row = subject[min(shoulder_y, subject.shape[0] - 1)]
        cols = np.nonzero(row)[0]
        if len(cols):   # 肩の線: 頭の下で、主役の幅いっぱいに引く
            d.line([int(cols.min()), shoulder_y, int(cols.max()), shoulder_y], fill=GUIDE_COLORS.get("upper", GUIDE_COLORS["axis"]), width=1)
    low = None
    for name in ("skirt", "pants", "legs"):
        if name in regions:
            b = _box(regions[name])
            if b is not None:
                low = b[1] if low is None else min(low, b[1])
    if low is not None:   # 腰の線: 脚・スカートの始まりの高さ
        row = subject[min(low, subject.shape[0] - 1)]
        cols = np.nonzero(row)[0]
        if len(cols):
            d.line([int(cols.min()), low, int(cols.max()), low], fill=GUIDE_COLORS["legs"], width=1)
    return img


def regions_of(base, labels=None):
    """土台の絵の部位分け。返すのは (部位名ごとの領域, 主役の形, "parts"|"mask", 読めなかった部位名)。
    labels（部位分けの番号の配列）を渡せばそれを使い、渡さなければ部位分けの模型を引き（同じ絵は face_features が覚えていて
    2 度目は模型を呼ばない）、模型が無ければ形と色から分ける。derived_atari とアタリ・ラフ画のストロークが同じ部位分けを読む"""
    from atelier.ai import phase_tools as pt
    base = base.convert("RGB")
    if labels is None:
        labels = pt.parts(base)
    if labels is not None:
        import numpy as np
        labels = np.asarray(labels)
        if labels.shape != (base.height, base.width):
            from PIL import Image
            labels = np.asarray(Image.fromarray(labels.astype("uint8")).resize(base.size, Image.NEAREST))
        return _regions_from_labels(labels), labels > 0, "parts", []
    regions, subject, unread = _regions_from_mask(base)
    return regions, subject, "mask", unread


def derived_atari(base, labels=None, regions=None):
    """土台の絵から、アタリのガイド（部位ごとに色分けした線の絵）と、その内訳を返す。

    labels（部位分けの番号の配列）を渡せばそれを使い、渡さなければ部位分けの模型を引き、
    模型が無ければ形と色から分ける。regions に regions_of の結果を渡せば、部位分けをやり直さない。
    返す内訳: {"source": "parts"|"mask",
    "elements": {部位名: {"color", "box", "pixels"}}, "subject": 主役の枠,
    "unread": [読めなかった部位名]}。unread は形と色からの経路でのみ入り、
    つばの無い帽子が髪と同色で溶けた形のように、あるとも無いとも言えない
    部位を正直に残す（無いことにしない代わり、あることにもしない）。
    この絵（部位の輪郭の色分け）はアタリのレイヤーには出さない（F97）。内訳は工程の記録と、パースの線を測る手がかりに使う"""
    base = base.convert("RGB")
    regions = regions if regions is not None else regions_of(base, labels)
    return _draw(base.size, regions[0], regions[1]), atari_info(base, regions=regions)


def atari_info(base, labels=None, regions=None):
    """derived_atari の内訳だけ（部位の輪郭の色分けの絵は描かない）。アタリの工程はこの絵をレイヤーに出さず内訳だけを
    記録に残すので、絵を描く分の時間（768x1152 で約 0.3 秒）をかけない"""
    regions, subject, source, unread = regions if regions is not None else regions_of(base.convert("RGB"), labels)
    elements = {}
    for name, m in regions.items():
        elements[name] = {"color": GUIDE_COLORS[name], "box": _box(m), "pixels": int(m.sum())}
    return {"source": source, "elements": elements, "subject": _box(subject), "unread": list(unread)}


def corroborated_draft(rough, guides, reference):
    """Reinforce rough boundaries where construction and reference agree."""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import distance_transform_edt

    from atelier.ai import phase_tools as pt

    paper = np.asarray(rough.convert("L"), dtype=np.float32)
    guide = np.asarray(guides.convert("L").resize(rough.size), dtype=np.float32)
    edges = np.asarray(pt.rough_from(reference).convert("L").resize(rough.size), dtype=np.float32)
    # An anatomy axis or perspective ray is useful while drawing but may
    # only enter the pen reference where an actual rough edge supports it.
    near_rough = distance_transform_edt(paper >= 220) <= max(1.5, 0.004 * min(rough.size))
    supported = near_rough & (edges < 200) & (guide < 225)
    out = paper.copy()
    out[supported] = np.minimum(paper[supported], 255 - 0.65 * (255 - guide[supported]))
    return Image.fromarray(out.round().astype(np.uint8)).convert(rough.mode)


def guide_pixels(image):
    """絵の中のガイドの線（紙でない所）の真偽の配列"""
    from atelier.ai import phase_tools as pt
    return pt.silhouette(image)


def alignment(image, base) -> float:
    """絵の線が、土台の主役の形の上にどれだけ乗っているか（0〜1）。
    土台から起こしたガイドは 1 に近く、土台と別の構図で描いた絵は下がる"""
    import numpy as np
    from scipy import ndimage
    ink = guide_pixels(image)
    total = int(ink.sum())
    if total == 0:
        return 0.0
    from atelier.ai import phase_tools as pt
    mask = pt.subject_mask(base)
    if mask.shape != ink.shape:
        from PIL import Image
        mask = np.asarray(Image.fromarray((mask * 255).astype("uint8")).resize((ink.shape[1], ink.shape[0]), Image.NEAREST)) > 0
    near = ndimage.binary_dilation(mask, iterations=2)
    return float((ink & near).sum() / total)


def mask_overlap(a_img, b_img, b_mask=None) -> float:
    """2 枚の絵の主役の形の重なり（IoU）。候補の絵が土台とどれだけ同じ構図かを見る。
    b_mask（b_img の主役マスク）を渡すと、b_img 側は作り直さない（同じ土台を何枚も比べるとき用）"""
    import numpy as np
    from PIL import Image
    from atelier.ai import phase_tools as pt
    ma = pt.subject_mask(a_img)
    mb = pt.subject_mask(b_img) if b_mask is None else b_mask
    if ma.shape != mb.shape:
        mb = np.asarray(Image.fromarray((mb * 255).astype("uint8")).resize((ma.shape[1], ma.shape[0]), Image.NEAREST)) > 0
    union = int((ma | mb).sum())
    return float((ma & mb).sum() / union) if union else 0.0


def _tilted_row(d, w, row, tilt, color, lw):
    """絵の横の真ん中で高さ row を通り、傾き tilt（度）の線を、絵の幅いっぱいに引く"""
    import math
    dy = math.tan(math.radians(tilt or 0.0)) * (w / 2)
    d.line([0, row - dy, w - 1, row + dy], fill=color, width=lw)


def _clip_to_point(t, rho, point, w, h):
    """法線の角度 t（度）・距離 rho の直線のうち、絵の中に入る所から消失点の側の端までの線分。絵に入らなければ None"""
    import math
    a = math.radians(t)
    c, s_ = math.cos(a), math.sin(a)
    pts = []
    if abs(s_) > 1e-6:
        for x in (0, w - 1):
            y = (rho - x * c) / s_
            if 0 <= y <= h - 1:
                pts.append((x, y))
    if abs(c) > 1e-6:
        for y in (0, h - 1):
            x = (rho - y * s_) / c
            if 0 <= x <= w - 1:
                pts.append((x, y))
    if len(pts) < 2:
        return None
    px, py = point
    # 消失点から遠い方の端から、消失点（絵の外なら絵の縁の近い方の端）までを引く
    pts.sort(key=lambda q: (q[0] - px) ** 2 + (q[1] - py) ** 2)
    far = pts[-1]
    near = (px, py) if (0 <= px <= w - 1 and 0 <= py <= h - 1) else pts[0]
    return [far[0], far[1], near[0], near[1]]


HORIZON_SIDE = 384   # 地平線は長い辺をこの画素数まで縮めた絵で測る（768x1152 の土台で 2.7 秒かかっていた。地平線は絵の幅を渡る横の段なので、縮めても読める）


def _horizon_small(base):
    """phase_tools.horizon を、長い辺を HORIZON_SIDE まで縮めた絵で測り、高さを元の絵の画素に戻す。
    縮めるのは縦横同じ倍率なので、傾き（度）はそのまま使える。段を拾い損ねないよう、縮めは近い画素を取る（ぼかさない）"""
    from PIL import Image
    from atelier.ai import phase_tools as pt
    w, h = base.size
    k = HORIZON_SIDE / max(w, h)
    if k >= 1:
        return pt.horizon(base)
    small = base.resize((max(6, round(w * k)), max(3, round(h * k))), Image.NEAREST)
    hz = pt.horizon(small)
    if hz.get("readable"):
        hz = {**hz, "row": int(round((hz["row"] + 0.5) * h / small.size[1] - 0.5))}
    return hz


def measure_perspective(base, info, size=None):
    """パースの線を土台の絵から測る（引かない）。線は測った結果からだけ決め、測れなかった線は訳を残す（想像で作らない）。
    - 目の高さの線: 地平線（phase_tools.horizon）が読めればその高さと傾き。読めなければ顔の部位の目の高さ（derived_atari の目の線と同じ割合）。
      どちらも無ければ決めない
    - 足元の地面の線: 足元の部位（靴・脚・ズボン・スカート・ワンピース）の下の端の高さ。部位が無ければ主役の下の端。
      下の端が絵の下の縁に付いていれば、足元は絵の外なので決めない。傾きは地平線が読めればそれに合わせる
    - 消失点へ向かう線: 主役の枠を紙の色で埋めた土台（背景だけ）の斜めの直線 2 本（phase_tools.vanishing）が、
      VANISH_ANGLE_LEAST 以上の角度で交わるときだけ、2 本の消失点までの線分（segments）を決める
    返すのは {"drawn": [線の名前], "unread": {線の名前: 決められなかった訳}, "eye_level": {...}, "ground": {...}, "vanish": {...}}"""
    import numpy as np
    from PIL import Image
    from atelier.ai import phase_tools as pt
    base = base.convert("RGB")
    if size is not None and base.size != tuple(size):
        base = base.resize(tuple(size))
    w, h = base.size
    rec = {"drawn": [], "unread": {}}
    elements = (info or {}).get("elements") or {}
    try:
        hz = _horizon_small(base)
    except Exception as e:   # noqa: BLE001  地平線が測れない絵は、測れないとして残す
        hz = {"readable": False, "reason": f"{type(e).__name__}: {e}"}
    tilt = hz.get("tilt") if hz.get("readable") else None
    face = (elements.get("face") or {}).get("box")
    if hz.get("readable"):
        rec["drawn"].append("eye_level")
        rec["eye_level"] = {"source": "horizon", "row": int(hz["row"]), "tilt": tilt}
    elif face:
        ey = face[1] + int((face[3] - face[1]) * 0.45)   # derived_atari の目の線と同じ高さ
        rec["drawn"].append("eye_level")
        rec["eye_level"] = {"source": "face", "row": int(ey), "tilt": 0.0}
        if hz.get("reason"):
            rec["eye_level"]["horizon_error"] = hz["reason"]   # 地平線を測る処理が落ちた訳（線が無いのか、測れなかったのかを見分ける）
    else:
        rec["unread"]["eye_level"] = "地平線も顔の目の高さも読めません" + (f"（地平線を測れませんでした: {hz['reason']}）" if hz.get("reason") else "")
    feet = [elements[n]["box"][3] for n in FOOT_ELEMENTS if (elements.get(n) or {}).get("box")]
    subject = (info or {}).get("subject")
    low = max(feet) if feet else (subject[3] if subject else None)
    if low is None:
        rec["unread"]["ground"] = "主役の形が読めません"
    elif low >= h - EDGE_MARGIN:
        rec["unread"]["ground"] = "足元が絵の外にあります（主役の下の端が絵の下の縁に付いている）"
    else:
        row = int(low) - 1
        rec["drawn"].append("ground")
        rec["ground"] = {"source": "feet" if feet else "subject", "row": row, "tilt": tilt or 0.0}
    try:
        back = np.asarray(base).copy()
        if subject:   # 主役の枠を紙の色で埋め、背景の直線だけを測る（人物の腕や服の縁を遠近の線と取り違えない）
            x0, y0, x1, y1 = subject
            back[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = pt.paper_color(base)
        vn = pt.vanishing(Image.fromarray(back))
    except Exception as e:   # noqa: BLE001
        vn = {"readable": False, "reason": f"{type(e).__name__}: {e}"}
    if not vn.get("readable"):
        rec["unread"]["vanish"] = (f"消失点を測れませんでした（{vn['reason']}）" if vn.get("reason")
                                   else "背景に測れる斜めの直線が 2 本ありません")
    elif vn.get("point") is None or vn["angle"] < pt.VANISH_ANGLE_LEAST:
        rec["unread"]["vanish"] = f"背景の斜めの直線が平行で、消失点がありません（角度の差 {vn['angle']} 度）"
    else:
        segs = [_clip_to_point(t, r, vn["point"], w, h) for t, r in vn.get("lines") or []]
        segs = [sg for sg in segs if sg is not None]
        if len(segs) == 2:
            rec["drawn"].append("vanish")
            rec["vanish"] = {"point": list(vn["point"]), "angle": vn["angle"], "segments": [[float(v) for v in sg] for sg in segs]}
        else:
            rec["unread"]["vanish"] = "斜めの直線が絵の中に入りません"
    return rec


def with_perspective(guides, base, info):
    """部位ごとの色の線（derived_atari の絵）に、measure_perspective で測ったパースの線を足した絵と、引いた線・引けなかった訳を返す。
    返すのは (絵, {"drawn": [線の名前], "unread": {線の名前: 引けなかった訳}, "eye_level": {...}, ...})"""
    from PIL import ImageDraw
    img = guides.convert("RGB").copy()
    w, h = img.size
    rec = measure_perspective(base, info, size=img.size)
    d = ImageDraw.Draw(img)
    lw = max(1, min(w, h) // 220)
    for name in ("eye_level", "ground"):
        if name in rec["drawn"]:
            _tilted_row(d, w, rec[name]["row"], rec[name]["tilt"] or 0.0, PERSPECTIVE_COLORS[name], lw)
    if "vanish" in rec["drawn"]:
        for sg in rec["vanish"]["segments"]:
            d.line(sg, fill=PERSPECTIVE_COLORS["vanish"], width=lw)
    return img, rec
