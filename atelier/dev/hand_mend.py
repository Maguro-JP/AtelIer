"""広げた絵の上で、本当に崩れた手だけを描き直す。"""
from __future__ import annotations

from dataclasses import dataclass, field

WORDS = {
    "open": "correct hand, five fingers, anatomically correct fingers",
    "lowered": "arm at side, relaxed hand, hand hanging down, curled fingers, thumb, clean hand outline",
    "loose": "relaxed open hand, four fingers side by side, thumb, separate fingers, clean hand outline",
}


@dataclass
class Hand:
    box: list                 # 検品の枠（見た絵の座標）
    points: object            # 関節 21 点（同じ座標）
    measure: dict = field(default_factory=dict)
    bad: list = field(default_factory=list)
    score: float | None = None
    painted: bool = True      # 色が付いているか。途中の線画の手は、正しくても指が地に溶けて読まれる

    def grown(self, k: float) -> list:
        return [v * k for v in self.box]

    def told(self) -> dict:
        return {"box": [round(float(v)) for v in self.box], "bad": self.bad, "score": self.score, "fingers": self.measure.get("fingers")}


def look(image) -> list[Hand]:
    """絵の中の、関節まで読める手の全部（左から）"""
    from atelier.person import hand_check
    got = hand_check.check(image)
    spots = hand_check.finger_points(image.convert("RGB"))
    out = []
    for h in got["hands"]:
        x0, y0, x1, y1 = h["box"]
        mine = [p for p in spots if x0 <= p[[5, 9, 13, 17], 0].mean() <= x1 and y0 <= p[[5, 9, 13, 17], 1].mean() <= y1]
        if not mine:
            continue
        near = min(mine, key=lambda p: abs(p[:, 0].mean() - (x0 + x1) / 2) + abs(p[:, 1].mean() - (y0 + y1) / 2))
        out.append(Hand([x0, y0, x1, y1], near, h["measure"], list(h["bad"]), looks(image, h["box"]), painted(image, h["box"])))
    return sorted(out, key=lambda h: h.box[0])


def painted(image, box) -> bool:
    """手に色が付いているか。線だけの絵と白黒の絵は、紙と線の色しか無い"""
    import numpy as np
    a = np.asarray(image.convert("RGB").crop(tuple(int(v) for v in box)), np.float32)
    return bool(np.percentile(a.max(2) - a.min(2), 75) > 12)


_READER: dict = {}


def looks(image, box) -> float | None:
    """手の見た目の点（大きいほど良い手）。模型が無ければ None"""
    import importlib
    import json
    import numpy as np
    try:      # 後から増えた部品なので、名前で探して読む
        hand_judge = importlib.import_module("atelier.person.hand_judge")
    except ImportError:      # 拡張が無い、または見た目の点を持たない前の版
        return None
    if "session" not in _READER:
        try:
            import onnxruntime as ort
            if not hand_judge.ensure_model(True):
                return None
            _READER["session"] = ort.InferenceSession(str(hand_judge._model()), providers=["CPUExecutionProvider"])
            _READER["weights"] = np.asarray(json.loads(hand_judge.WEIGHTS.read_text(encoding="utf-8"))["weights"], np.float32)
        except (OSError, ValueError, ImportError):
            return None
    f = hand_judge._features(_READER["session"], image.convert("RGB"), box)
    return round(float((f / np.linalg.norm(f, axis=1, keepdims=True) @ _READER["weights"]).mean()), 2)


def labels_of(image):
    from atelier.ai import phase_tools
    return phase_tools.parts(image)


def gain(before, after, box):
    """同じ所の手の描き直しが、どれだけ良いか（1 より大きければはっきり良い）。比べられなければ None"""
    from atelier.ai import phases
    got = phases.Checks.hand_change(before, after, [box])
    return got["gains"][0] if got.get("readable") and got["gains"] else None


def held(base, hand: Hand) -> list:
    """手に掛かっている物の枠（人は除く）。読めなければ空"""
    from atelier.ai import phases
    try:
        got = phases.Checks.things(base).get("things") or []
    except Exception:   # noqa: BLE001  物を読む部品が無くても、手の形と部位分けだけで続ける
        return []
    x0, y0, x1, y1 = hand.box
    most = 6 * (x1 - x0) * (y1 - y0)      # 手に比べてずっと大きい物は、持っている物ではなく、後ろの家具や車
    return [b for name, b in got if name != "person" and min(b[2], x1) > max(b[0], x0) and min(b[3], y1) > max(b[1], y0)
            and (b[2] - b[0]) * (b[3] - b[1]) < most]


def area(base, hand: Hand, size, labels=None, things=()):
    """広げた絵の大きさ size に合わせた、手の囲み（0〜1）と、今の手の画素（真偽）"""
    import numpy as np
    from PIL import Image
    from atelier.dev import hand_shape
    m = Image.fromarray(hand_shape.soft_mask(base, hand.points, labels, things))
    mine = Image.fromarray(hand_shape.hand(base, hand.points, labels)[0])
    return np.clip(np.asarray(m.resize(size, Image.Resampling.BICUBIC)), 0, 1), np.asarray(mine.resize(size, Image.Resampling.NEAREST))


PALM_KEEP = 0.3   # 指だけが崩れた手の、手のひらに掛ける強さの割合。同じ強さで描くと、親指の付け根の線と陰が消えて平らになった（私の推測）


def spare_palm(grid, points, k: float):
    """囲みのうち、手のひらの強さを下げた物。points は元の絵の関節、k は広げた倍率"""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy import ndimage
    p = np.asarray(points, float)[:, :2] * k
    ring = [p[0] + (p[i] - p[0]) * v for i, v in ((0, 1), (1, 1), (2, 0.9), (5, 0.8), (9, 0.8), (13, 0.8), (17, 0.8))]
    m = Image.new("L", (grid.shape[1], grid.shape[0]))
    ImageDraw.Draw(m).polygon([tuple(v) for v in ring], fill=255)
    soft = 0.08 * float(np.linalg.norm(p[9] - p[0]))
    inner = ndimage.gaussian_filter((np.asarray(m) > 0).astype(np.float32), soft)
    return grid * (1 - (1 - PALM_KEEP) * inner)


def asked(words: str, prompt: str) -> str:
    """手だけを描く回に渡す言葉"""
    from atelier.dev import base_quality as bq
    name, _, only = words.partition("-")
    if only:      # 頼みの言葉は、人数と服だけを残す試し
        return WORDS[name]
    if name != "open":
        prompt = ", ".join(t for t in (t.strip() for t in prompt.split(",")) if t.lower() not in bq.RAISED_TAGS)
    return f"{WORDS[name]}, {prompt}"


SHIFTED = 45.0    # これより小さい違いは、地の色のずれとみる（私の推測）
CHANGED = 12.0    # 描き直しで、これより大きく変わった画素だけを使う（私の推測）


def only_hand(drawn, big, grid, mine):
    """描き直した絵のうち、手の変わった所だけを、広げた絵に載せた物。囲みの中の壁や地は、模型の読み書きで色がわずかに変わり、
    囲みの形の薄い跡になるので、広げた絵の画素のまま残す"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    s = max(1.0, min(big.size) / 768)
    ys, xs = np.nonzero(np.asarray(grid) > 0)
    if not len(ys):
        return big
    m = round(30 * s)      # 手の近くだけを計算する（絵全体のぼかしは遅い）
    cut = (slice(max(0, ys.min() - m), ys.max() + m), slice(max(0, xs.min() - m), xs.max() + m))
    whole = np.asarray(big.convert("RGB")).copy()
    a, b, mine = whole[cut].astype(np.float32), np.asarray(drawn.convert("RGB"), np.float32)[cut], mine[cut]
    k = np.clip(np.asarray(grid, np.float32)[cut] / 0.15, 0, 1)
    # 地の色のずれ。手の外で、違いの小さい所から測り、囲みの中へなだらかに広げて引く
    ground = ((k > 0) & (np.abs(b - a).max(2) < SHIFTED) & (ndimage.distance_transform_edt(~mine) > 6 * s)).astype(np.float32)
    if ground.sum() > 200 * s * s:
        weight = ndimage.gaussian_filter(ground, 14 * s) + 1e-4
        drift = np.stack([ndimage.gaussian_filter((b - a)[..., c] * ground, 14 * s) for c in range(3)], 2) / weight[..., None]
        b = b - drift * np.clip(ndimage.gaussian_filter(ground, 40 * s) * 1e3, 0, 1)[..., None]
    moved = (np.abs(ndimage.gaussian_filter(b, (0.7 * s, 0.7 * s, 0)) - ndimage.gaussian_filter(a, (0.7 * s, 0.7 * s, 0))).max(2) > CHANGED) & (k > 0)
    part, _n = ndimage.label(moved)
    size = np.bincount(part.ravel())
    size[0] = 0
    moved = (size > 40 * s * s)[part]
    moved |= mine      # 前の手があった所は、まるごと新しい絵にする（前の手の線を混ぜない）
    moved = ndimage.binary_fill_holes(ndimage.distance_transform_edt(~moved) <= 3 * s)
    k = k * np.clip(ndimage.gaussian_filter(moved.astype(np.float32), 1.2 * s) * 2 - 0.4, 0, 1)
    whole[cut] = np.clip(np.rint(a + (b - a) * k[..., None]), 0, 255)
    return Image.fromarray(whole)


# 直す手の選び方。正しい手を選ばないことを一番に置く。値は、学習に使っていない 98 手（目で見て答えを付けた）と印付きの手で決めた
POOR = 1.2        # 見た目の点がこれより低く、指にも読めない所がある手は、崩れ
SPREAD_POOR = 5.5 # 開いた手で、指が地の色に溶けている（下の値）なら、点がこれより低い所まで崩れとみる
SHAPELESS_POOR = 2.5  # 検品が手の形を読めない手は、点がこれより低ければ崩れとみる
MELTED = 0.7      # 指の画素のうち手の色の割合。これより低い指は、溶けたか、別の物に隠れている
GONE = 0.35       # これより低い指は、ほとんど地の色
SOUND = 3.0       # 描き直した手を使うのに要る見た目の点
CLEAN = 0.0       # 検品の指摘が 1 つも無い曲げた手は、点がこれより高ければ崩れとしない（曲げた手の点は、正しくても低い）。
                  # 指摘が無いのに潰れていた 2 つの手は -3.5 と -0.8。これより上に、崩れと分かった手は無い（私の推測。数が少ない）
TORN = 0.35       # 縁の食い違いの上限。目で見て良かった手は 0.24 と 0.30、切れた手は 0.39 より上（12 枚）
MELTED_WHY = "指が地の色に溶けている"      # 手のひらは読めている手
FINGERS = ("index", "middle", "ring", "pinky")


MISSING_WHY = "指が 1 本足りない"
STRAIGHT = 0.95   # 開いた手とみる、指の付け根から先までの直線と、関節をたどった長さの比（握った手と物を持つ手は、曲げた指でこれより低い）
SPREAD = 1.3      # 人差し指の先から小指の先まで。付け根どうしの幅に対する割合


def _open(points) -> bool:
    """5 本の指をまっすぐ伸ばして広げた手か。隠れた指が無いので、数えた本数をそのまま信じてよい"""
    import numpy as np
    p = np.asarray(points, float)[:, :2]
    far = lambda a, b: float(np.linalg.norm(p[a] - p[b]))
    return all(far(i, i + 3) >= STRAIGHT * sum(far(j, j + 1) for j in range(i, i + 3)) for i in (1, 5, 9, 13, 17)) and far(8, 20) >= SPREAD * far(5, 17)


def _colors(hand: Hand) -> list[float]:
    cover = hand.measure.get("cover") or {}
    return [float(cover.get(f, 1.0)) for f in FINGERS]


def broken(hand: Hand) -> str:
    """崩れているとみて直す手なら、その理由。そうでなければ空の文字。

    検品の指摘だけでは選ばない。握った手や物を持つ手は、正しくても指が隠れて指摘が出る。見た目の点だけでも選ばない。
    指が 4 本と数えられた手は触らない"""
    if LOST_WHY in hand.bad:
        return LOST_WHY
    fingers, colors = hand.measure.get("fingers") or {}, _colors(hand)
    if fingers.get("count") == 4 or hand.score is None or not hand.painted:
        return ""
    rows = sorted(fingers.get("rows") or [])
    # 見た目の点は、指の揃った手と同じくらい高く付く（9.2）。点では落とさない
    if fingers.get("count") == 3 and len(rows) >= 3 and rows[0] == rows[-1] == 3 and hand.points is not None and _open(hand.points):
        return MISSING_WHY
    melted = sum(c < MELTED for c in colors)
    # 検品が何も言わない手と、比率や色のわずかな外れだけの手は、点が低くても触らない（正しい握った手は、数えられず点も低い）
    unread = any(b.startswith("読めない") for b in hand.bad)
    odd = melted or any("数えられない" in b or b.startswith("指が") for b in hand.bad)
    if hand.score < POOR and hand.bad and odd and not unread:
        return "形が崩れている"
    # 検品が「手の形が読めない」と言う手は、握った手や物を持つ手の指摘（数えられない）とは別で、指がくっついた塊が多い
    if hand.score < SHAPELESS_POOR and any(b.startswith("手の形が読めない") for b in hand.bad):
        return "手の形が読めない"
    if len(rows) >= 3 and rows[0] >= 3 and rows[2] >= 4 and melted >= 2 and min(colors) < GONE and hand.score < SPREAD_POOR:
        return MELTED_WHY
    return ""


DOUBT_WHY = "正しい手と確かめられない"
COVERED = 0.12    # 手のまわりのうち、髪と顔の割合。これより多い手は、髪に触れているとみる（私の推測）


def doubtful(hand: Hand) -> str:
    """崩れとは言い切れないが、正しいとも確かめられない手なら、その理由。元の絵にあることは、正しい証しにしない。
    検品の指摘があって、見た目の点が、描き直した手に求める点（SOUND）に届かない手（印付きの手では、正しい 166 のうち 2、崩れた 116 のうち 9）"""
    fingers = hand.measure.get("fingers") or {}
    if broken(hand) or fingers.get("count") == 4 or hand.score is None or not hand.painted or hand.score >= (SOUND if hand.bad else CLEAN):
        return ""
    return "" if any(b.startswith("読めない") for b in hand.bad) else DOUBT_WHY


def covered(base, hand: Hand, hands: list[Hand], labels, things=()) -> str:
    """指が何かに隠れているなら、その物。隠れた指は、正しくても数えられず見た目の点も低いので、崩れと決めない"""
    import numpy as np
    from scipy import ndimage
    from atelier.dev import hand_shape
    if things:
        return "持っている物"
    x0, y0, x1, y1 = hand.box
    for h in hands:      # 重ねた手。枠の重なりだけでは、並んだ手も入るので、関節の点で見る
        if h is not hand and sum(x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for p in h.points) >= 5 and steady(hand, [hand, h]):
            return "もう片方の手"
    if labels is None:
        return ""
    mine = hand_shape.hand(base, hand.points, labels)[0]
    palm = float(np.linalg.norm(np.asarray(hand.points[9][:2], float) - np.asarray(hand.points[0][:2], float)))
    ring = ndimage.distance_transform_edt(~mine) <= 0.25 * palm
    ring &= ~mine
    return "髪か顔" if ring.any() and np.isin(np.asarray(labels)[ring], (2, 11)).mean() > COVERED else ""


def steady(hand: Hand, hands: list[Hand]) -> bool:
    """1 つの手を 1 通りに読めているか。離れて見た囲みと寄って見た囲みで別々に読まれた手は、関節も点も当てにならないので、崩れと決めない"""
    import math
    return not any(h is not hand and math.dist(h.points[9][:2], hand.points[9][:2]) < 0.3 * min(h.box[2] - h.box[0], hand.box[2] - hand.box[0]) for h in hands)


def same(hands: list[Hand], box) -> Hand | None:
    """box と同じ所の手"""
    cx, cy, w = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, max(box[2] - box[0], box[3] - box[1])
    near = [(abs((h.box[0] + h.box[2]) / 2 - cx) + abs((h.box[1] + h.box[3]) / 2 - cy), h) for h in hands]
    near = [t for t in near if t[0] < 0.6 * w]
    return min(near, key=lambda t: t[0])[1] if near else None


def torn(drawn, big, grid, palm: float) -> float:
    """囲みの縁で、描いた絵と元の絵が食い違う長さ（手のひらの長さに対する割合）。大きいと、指や袖がそこで切れて見える"""
    import numpy as np
    from scipy import ndimage
    inside = np.asarray(grid) > 0
    ys, xs = np.nonzero(inside)
    if not len(ys):
        return 0.0
    cut = (slice(max(0, ys.min() - 8), ys.max() + 9), slice(max(0, xs.min() - 8), xs.max() + 9))
    a, b = (ndimage.gaussian_filter(np.asarray(i.convert("RGB"))[cut].astype(np.float32), (1, 1, 0)) for i in (drawn, big))
    rim = inside[cut] & (ndimage.distance_transform_edt(inside[cut]) <= 4)
    return round(float((rim & (np.abs(a - b).max(2) > 40)).sum() / 4 / max(palm, 1.0)), 2)


def better(before: Hand, after: Hand | None, tear: float = 0.0) -> str:
    """描き直した手を使ってよければ空の文字。だめなら理由。大きい絵で測った物どうしと、縁の食い違い（torn）を渡す"""
    if after is None:
        return "手と読めない"
    if broken(after):
        return f"まだ{broken(after)}"
    count = (after.measure.get("fingers") or {}).get("count")
    if count is not None and count > 4:
        return f"指が多い（{count} 本）"
    short = broken(before) == MISSING_WHY
    if short and count != 4:
        return f"指が 4 本と数えられない（{count}）"
    if tear > TORN:
        return f"囲みの縁で手か袖が切れている（{tear}）"
    # 曲げて数えられない手の点は、正しくても低い。指を曲げた手と読め、指摘が 1 つも無ければ、点の代わりにそれを使う
    if after.score is not None and not after.bad and len(after.measure.get("bent") or []) >= 3 and after.score > CLEAN:
        return "" if before.score is None or after.score >= before.score - 0.5 else f"元の手より見た目の点が低い（{before.score} から {after.score}）"
    if after.score is None or after.score < SOUND:
        return f"見た目の点が足りない（{after.score}）"
    if before.score is not None and after.score < before.score - 0.5 and not short:      # 指の足りない手の点は、比べる相手にならない
        return f"元の手より見た目の点が低い（{before.score} から {after.score}）"
    if min(_colors(after)) < MELTED:
        return "指の色が欠けている"
    return ""


def words_for(hand: Hand) -> str:
    """手の向きに合う言葉。指が手首より上を向く手は開いた手、ほかは下ろした手"""
    p = hand.points
    return "open" if p[[8, 12, 16], 1].mean() < p[0, 1] - 0.3 * abs(p[9] - p[0]).max() else "lowered"


COVER = 0.85      # 描いた手の形の中が、肌の色である割合の下限（私の推測）

BARE = 12         # 袖口に残った肌か隙間の画素の数の下限（つながった袖口は 7 まで、ずれた袖口は 20 から）


def flaws_of(image, done, fan: bool) -> list[str]:
    """計算で描いた手（hand_rough.Rough か hand_fan.Fan）の、出来上がりの絵に残っている崩れ。無ければ空。
    曲げた手は、見た目の点と指の数えでは測れないので、形の分かっている所を直に見る"""
    import numpy as np
    from atelier.dev import hand_inspect, hand_rough
    if fan:
        p = done.points
        out = hand_inspect.flaws(image, done.whole, done.old, float(np.linalg.norm(p[9] - p[0])), done.ink, done.changed)
        count = hand_inspect.across(image, p, done.whole)
        return out + ([] if count == 4 else [f"指が 4 本に見えない（{count} 本）"])
    out = hand_inspect.flaws(image, done.whole, done.old, done.length, done.ink, done.cuff.down > 2, done.cuff.thick)
    skin = hand_inspect.bare(image, done.whole, done.cuff)
    if skin >= BARE:
        out.append(f"袖口に古い肌か隙間が残った（{skin} 画素）")
    shape = hand_rough.follows(image, done.put, done.length, done.whole)
    if shape["cover"] < COVER:
        out.append(f"手の形に肌が足りない（{shape['cover']}）")
    if sum(n == 3 for n in shape["gaps"]) < 2 or shape["lines"] > 4:
        out.append(f"指が 4 本に分かれていない（{shape['gaps']}、線 {shape['lines']}）")
    return out


def wiped(shape, fan: bool):
    """計算で描いた手のまわりに残った点や切れ端を、そこだけ消した物。手は正しく描けているのに、後ろの線の端が少し残っただけで、手ごと捨てない。
    消しても減らなくなるまで繰り返す"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    from atelier.dev import hand_ground, hand_inspect
    length = float(np.linalg.norm(shape.points[9] - shape.points[0])) if fan else shape.length
    hand = ndimage.binary_dilation(shape.whole, iterations=3)
    sleeve = np.zeros(hand.shape, bool) if fan else shape.cuff.down < 1
    first = hand_inspect.remains(shape.image, shape.whole, shape.old, length)
    if not first.any():
        return shape
    near = ndimage.binary_dilation(first, iterations=12)

    def found(image, old):      # 検品で見つかった所のまわりでは、検品より小さい点まで消す
        return hand_inspect.remains(image, shape.whole, old, length, 2) & near
    spots = found(shape.image, shape.old)
    while spots.any():
        hole = ndimage.binary_dilation(spots, iterations=6) & ~hand & ~sleeve
        old, made = shape.old | hole, []
        for way in (hand_ground.fill, hand_ground.smooth):
            image = Image.fromarray(np.uint8(np.rint(way(shape.image, hole, hand | sleeve))))
            made.append((int(found(image, old).sum()), image))
        rest, image = min(made, key=lambda t: t[0])
        if rest >= spots.sum():
            break
        shape.image, shape.old, spots = image, old, found(image, old)
        if fan:
            shape.changed = shape.changed | hole
    return shape


def arm_of(points: dict, hand: Hand):
    """その手の腕の、肘から手首への向き（長さ 1）と、手から見て体のある側（絵の右なら 1）。腕が読めなければ None"""
    import math
    import numpy as np
    best = None
    for side in ("left", "right"):
        wrist, elbow = points.get(f"{side}_wrist"), points.get(f"{side}_elbow")
        if wrist is None or elbow is None:
            continue
        gap = math.dist(wrist[:2], hand.points[0][:2])
        if gap < 1.5 * (hand.box[2] - hand.box[0]) and (best is None or gap < best[0]):
            best = gap, np.asarray(wrist[:2], float) - np.asarray(elbow[:2], float)
    body = [points[k][0] for k in ("left_shoulder", "right_shoulder") if points.get(k) is not None]
    if best is None or not body or not np.linalg.norm(best[1]):
        return None
    return best[1] / np.linalg.norm(best[1]), 1 if sum(body) / len(body) > hand.points[0][0] else -1


def rough_of(base, big, hand: Hand, hands: list[Hand], points: dict, labels):
    """下ろした手を正しい形で描いた物（hand_rough.Rough）。置けなければ None。大きさは、もう片方の手に合わせる（崩れた手の長さは当てにならない）"""
    import math
    import numpy as np
    from PIL import Image
    from atelier.dev import hand_cuff, hand_rough, hand_shape
    arm = arm_of(points, hand)
    if arm is None or arm[0][1] < 0.3:      # 下ろしていない腕
        return None
    own, *others = (math.dist(h.points[9][:2], h.points[0][:2]) for h in [hand] + [h for h in hands if h is not hand and not broken(h)])
    length = 0.95 * float(np.clip(others[0], 0.8 * own, 1.4 * own)) if others else own
    mine, bar = hand_shape.hand(base, hand.points, labels)
    mine = hand_shape.filled(base, mine, bar, own)
    if "skin" in hand.measure:      # 仮の関節から読んだ形は、手首が欠けて袖口の幅を測れないので、袖の先の肌をまるごと手とみる
        mine, bar = mine | hand.measure["skin"], bar & ~hand.measure["skin"]

    def grown(m):
        return np.asarray(Image.fromarray(m).resize(big.size, Image.Resampling.NEAREST))
    cloth = None if labels is None else grown(~np.isin(np.asarray(labels), (0, 14, 15)))
    whole = grown(mine)
    if cloth is not None:
        knit = hand_cuff.cloth_in(big, whole, arm[0])
        whole, cloth = whole & ~knit, cloth | knit
    return hand_rough.lay(big, whole, arm[0], length * big.width / base.width, arm[1], cloth, grown(hand_shape._left_out(base, mine, bar, hand_shape.ROOM * own)))


def unseen(points: dict, hands: list[Hand]) -> list[str]:
    """手首は読めるのに、手と読める形が無い側。崩れか、体や物に隠れているかは見分けられないので、直さずに知らせる"""
    import math
    out = []
    for side in ("left", "right"):
        wrist, elbow = points.get(f"{side}_wrist"), points.get(f"{side}_elbow")
        if wrist is None or elbow is None:
            continue
        reach = 0.7 * math.dist(wrist[:2], elbow[:2])
        if not any(math.dist(wrist[:2], h.points[0][:2]) < max(reach, h.box[2] - h.box[0]) for h in hands):
            out.append(side)
    return out


LOST_WHY = "肌は見えるのに、手と読めない"


def lost(base, points: dict, hands: list[Hand], labels) -> list[Hand]:
    """袖の先に肌が見えているのに、手の検品が 1 つも手と読まなかった手。指がくっついた塊は、検品の枠に入らず、崩れたまま残っていた。
    体や物に隠れた手には、袖の先の肌が無いので入らない。関節は肌の塊から決めた仮の点で、正しい形を描く手がかりにだけ使う"""
    import math
    import numpy as np
    from scipy import ndimage
    from atelier.dev import hand_shape
    if labels is None:
        return []
    out, yx = [], np.mgrid[0:base.height, 0:base.width]
    known = [math.dist(h.points[9][:2], h.points[0][:2]) for h in hands]
    for side in unseen(points, hands):
        wrist, elbow = (np.asarray(points[f"{side}_{v}"][:2], float) for v in ("wrist", "elbow"))
        long = float(np.linalg.norm(wrist - elbow))
        if not long:
            continue
        ahead = ((yx[1] - wrist[0]) * (wrist - elbow)[0] + (yx[0] - wrist[1]) * (wrist - elbow)[1]) / long
        near = (np.hypot(yx[1] - wrist[0], yx[0] - wrist[1]) < long) & (ahead > -0.25 * long)
        part, _n = ndimage.label(np.isin(np.asarray(labels), (14, 15)) & near)
        size = np.bincount(part.ravel())
        size[0] = 0
        if size.max() < (0.15 * long) ** 2:
            continue
        ys, xs = np.nonzero(part == size.argmax())
        spot = np.stack([xs, ys], 1).astype(float)
        middle = spot.mean(0)
        way = middle - wrist if np.linalg.norm(middle - wrist) > 0.1 * long else wrist - elbow
        way /= np.linalg.norm(way)
        along = (spot - middle) @ way
        first, last = np.percentile(along, (4, 96))
        root, reach = middle + way * first, float(last - first)
        aside = np.array([-way[1], way[0]]) * np.percentile(np.abs((spot - middle) @ (-way[1], way[0])), 60)
        p = np.zeros((21, 3))
        p[:, 2] = 1
        p[0, :2] = root
        for f, chain in enumerate(hand_shape.FINGERS):
            for j, i in enumerate(chain):
                p[i, :2] = root + way * reach * (0.5 + 0.12 * j if f else 0.25 + 0.1 * j) + aside * (f - 2) * 0.4
        # 手の長さは、読めた方の手から決める。塊の長さは当てにならない
        if known:
            p[9, :2] = root + way * min(known[0], 0.8 * reach)
        box = [float(v) for v in (*spot.min(0) - 0.15 * reach, *spot.max(0) + 0.15 * reach)]
        score = looks(base, box)
        if score is not None and score < POOR and painted(base, box):
            out.append(Hand(box, p, {"skin": ndimage.binary_fill_holes(part == size.argmax())}, [LOST_WHY], score))
    return out


SIDES = {"left": "左", "right": "右"}


def left(rows: list[dict]) -> list[str]:
    """直せずに残った崩れ。人が見て決められるように、手の番号と理由で返す"""
    return [f"{r['hand']} 番の手: {r['why']}" + "".join(f"。{v}" for v in r.get("flaws", ())) for r in rows if r["why"] and not r["fixed"]]


def unread(rows: list[dict], missing=()) -> list[str]:
    """正しいとも崩れとも確かめられなかった所。隠れた手は崩れではないが、正しい手とも数えない"""
    return [f"{r['hand']} 番の手: {r['unread']}" for r in rows if r.get("unread")] + [f"{SIDES[v]}腕の先に、手と読める形が見つからない（隠れているかもしれない）" for v in missing]


# 計算で描けない手（物に触れない、手首の曲がった手など）を、模型で描き直すときに試す順。良いと言えた所で止める。強さ・種の足し
# 0.75 より上は、元の手の向きと大きさを離れて崩れやすかった
TRIES = ((0.6, 0), (0.6, 1), (0.5, 2), (0.75, 3))


def paint(big, grid, mine, strength: float, words: str, seed: int, draw):
    """囲みの中を 1 回描いた絵と、手の変わった所だけを載せた絵"""
    from atelier.dev import base_quality as bq
    raw = bq.inside(draw(words, seed, big, grid * strength), big, grid * strength)
    return raw, only_hand(raw, big, grid * strength, mine)


def finish(made, big, hand: Hand, after: Hand | None, labels, k: float):
    """模型が描き直した手の色と縁の線を、元の手に合わせた絵。手と読めなければ、そのまま"""
    import numpy as np
    from PIL import Image
    from atelier.dev import hand_finish, hand_shape
    if after is None:
        return made
    if labels is not None:
        labels = np.asarray(Image.fromarray(np.asarray(labels)).resize(big.size, Image.Resampling.NEAREST))
    old = np.array(hand.points, float)
    old[:, :2] *= k
    return hand_finish.tidy(made, big, hand_shape.hand(made, after.points, labels)[0], hand_shape.hand(big, old, labels)[0], after.points)


def formed(base, big, hand: Hand, hands: list[Hand], points: dict, labels):
    """正しい形を計算で描いた手（hand_rough.Rough か hand_fan.Fan）。形の決められない向きの手なら None"""
    import numpy as np
    from PIL import Image
    from atelier.dev import hand_fan, hand_shape
    if words_for(hand) == "lowered":
        return rough_of(base, big, hand, hands, points, labels)
    if broken(hand) not in (MELTED_WHY, MISSING_WHY):      # 開いた手と読めた物だけ。曲げた手に扇の指を付けない
        return None
    mine, bar = (np.asarray(Image.fromarray(m).resize(big.size, Image.Resampling.NEAREST)) for m in hand_shape.hand(base, hand.points, labels))
    p = np.array(hand.points, float)[:, :2] * big.width / base.width
    return hand_fan.start(big, p, mine, bar)


def mend(base, big, prompt: str, seed: int, draw, note=print, limit: float = 5400.0):
    """崩れた手だけを描き直した大きい絵と、手ごとの記録。draw(言葉, 種, 絵, 囲み) は描いた絵を返す。
    note(番号, 回, 描いた絵, 記録, 変えた所) は、途中の絵を残す口。

    下ろした手と開いた手は、正しい形を計算で描く。ほかの向きの手だけを、模型で描き直す。
    どちらも、検品（hand_inspect・better）に通った絵だけを使い、通らなければ残った崩れとして返す"""
    import math
    import time
    from atelier.dev import hand_fan
    k, rows, began, hands = big.width / base.width, [], time.monotonic(), look(base)
    labels = points = None
    if hands:      # 手が 1 つも読めない絵は、人のいない絵かもしれないので、探さない
        points = body_of(base)
        if unseen(points, hands):
            labels = labels_of(base)
            hands = hands + lost(base, points, hands, labels)
    for number, hand in enumerate(hands):
        why = (broken(hand) or doubtful(hand)) if steady(hand, hands) else ""
        row = {"hand": number, **hand.told(), "why": why, "tries": [], "fixed": False, "unread": ""}
        rows.append(row)
        if not why:
            if not steady(hand, hands):
                row["unread"] = "2 通りに読まれて、正しいか確かめられない"
            elif any(b.startswith("読めない") for b in hand.bad):
                row["unread"] = "手と読めず、正しいか確かめられない"
            elif hand.bad and hand.score is None:
                row["unread"] = "見た目の点が測れず、正しいか確かめられない"
            elif hand.score is not None and hand.score < SOUND and hand.measure.get("fingers", {}).get("count") != 4:
                row["unread"] = "指を数えられず見た目の点も低く、正しいか確かめられない"
            continue
        if labels is None:
            labels = labels_of(base)
        things = held(base, hand)
        over = "" if why in (MELTED_WHY, MISSING_WHY) and not things else covered(base, hand, hands, labels, things)
        if over:
            row.update(why="", unread=f"{over}に重なって指が隠れ、正しいか確かめられない")
            continue
        shape = formed(base, big, hand, hands, points, labels)
        if shape:
            shape = wiped(shape, isinstance(shape, hand_fan.Fan))
            row["flaws"] = flaws_of(shape.image, shape, isinstance(shape, hand_fan.Fan))
            changed = shape.changed if isinstance(shape, hand_fan.Fan) else shape.changed()
            row["tries"].append({"way": "形", "no": "。".join(row["flaws"])})
            note(number, len(row["tries"]), shape.image, row, changed)
            if not row["flaws"]:
                big, row["fixed"] = shape.image, True
                continue
        grid, mine = area(base, hand, big.size, labels, things)
        if why in (MELTED_WHY, MISSING_WHY):
            grid = spare_palm(grid, hand.points, k)
        now, words = same(look(big), hand.grown(k)) or hand, words_for(hand)
        for strength, more in TRIES:
            if time.monotonic() - began > limit:
                break
            raw, made = paint(big, grid, mine, strength, asked(words, prompt), seed + more, draw)
            tear = torn(raw, big, grid, k * math.dist(hand.points[9][:2], hand.points[0][:2]))
            after = same(look(made), hand.grown(k))
            made = finish(made, big, hand, after, labels, k)
            no = better(now, after, tear)
            row["tries"].append({"way": "模型", "strength": strength, "seed": seed + more, "words": words, "no": no, "torn": tear, "after": after and after.told()})
            note(number, len(row["tries"]), made, row, grid > 0)
            if not no:
                big, row["fixed"] = made, True
                break
    return big, rows


def body_of(base) -> dict:
    """体の点。読めなければ空"""
    from atelier.ai import phases
    try:
        return phases.Checks.points(base).get("points") or {}
    except Exception:   # noqa: BLE001  体が読めなくても、手の描き直しは続ける（下ろした手の形だけ使わない）
        return {}
