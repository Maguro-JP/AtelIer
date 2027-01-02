"""Pro の「トーン」レイヤー（頼みの網点。atelier/paint/pro_layers.py の SPLITS）の模様と配置量を、あとから別々に変えるための計算。

Pro の仕上げの工程は、頼みに網点・トーンがあれば影の側に網点を入れ、窓はそれを仕上げとは別の「トーン」レイヤーに置く
（atelier/ai/phases.py の tone_onto）。前は模様（網点）と置く量（影の側の全部）が決め打ちで、利用者は隠すか薄くする
（濃さはレイヤーの不透明度）ことしかできなかった（#406）。

- 置く場所（region）は、初めて変えるときにトーンのレイヤーの点の並びを点の間隔で閉じて読み、以後はレイヤーが持つ。
  配置量を下げてから上げ直しても、元の場所まで戻るようにするため（今の点から読み直すと、下げるたびに場所が縮んだ）
- 配置量は、置く場所のうち下の絵の暗い所から何割に置くか。影の濃い所からトーンが残るのが、手で貼るトーンの削り方と同じ
- 模様は道具の柄（draw_tools.pattern_fill）をそのまま使い、線と暗い所は仕上げの工程と同じ見張り（phase_tools.keep_clean）で
  下の絵のままにする。レイヤーが持つのは、下の絵から変わった画素だけ（ほかは透明）
- 面ごとに濃さを決めて貼ったトーン（清書のあとのトーン。atelier/app/window/pro_line_tone.py）は、その濃さ（shade）をレイヤーが持つ。下の絵は白い紙なので、
  下の絵の暗さから置く所を選ばず、配置量はその濃さに掛ける割合にする（screen）
- 下の絵（under）はトーンより下の見えているレイヤーを重ねた絵。トーンより上と、ほかのレイヤーの画素には触らない
"""
from __future__ import annotations

import base64
import io

import numpy as np
from PIL import Image

NAME = "トーン"
UNDER_LINES = "線の下のトーン"   # 清書のあとに貼るトーン（atelier/app/window/pro_line_tone.py）の、窓の覚えの鍵と絵の印。レイヤーの名前は NAME
# 模様の内部の名前と、画面に出す名前。並びは選ぶ欄の並び（Pro が入れるのは網点なので先頭）
PATTERNS = (("halftone", "網点"), ("dots", "水玉"), ("stripes", "横の縞"), ("diagonal", "斜めの縞"), ("check", "チェック"))
FG = (40, 40, 40)   # tone_onto と同じ色と間隔（Pro が入れたトーンと同じ見え方から変え始める）
SCALE = 10


def is_tone(layer) -> bool:
    return getattr(layer, "name", None) == NAME


def region_of(alpha: np.ndarray) -> np.ndarray:
    """トーンのレイヤーの不透明な画素（点の並び）を、点の間隔で閉じた置く場所"""
    from atelier.ai.morphology import max_filter, min_filter
    on = np.asarray(alpha) > 0
    if not on.any():
        return on
    size = SCALE + 1
    return min_filter(max_filter(on.astype(np.uint8), size), size).astype(bool) | on


def pick(under: np.ndarray, region: np.ndarray, amount: int) -> np.ndarray:
    """置く場所のうち、下の絵の暗い所から amount 割（0〜100）の画素。
    線と暗い所（見張りの keep_clean が下の絵のまま残す所）は数えない。数えると、配置量を下げたときに選ぶのが
    暗くて置けない所ばかりになり、量を半分にしても見えるトーンは細い帯だけになった"""
    from atelier.ai import phase_tools as pt
    amount = max(0, min(100, int(amount)))
    lum = under[..., :3].astype(float) @ np.array([0.299, 0.587, 0.114])
    region = region & ~pt._dilate(lum < 80, 1)
    if amount <= 0 or not region.any():
        return np.zeros(region.shape, bool)
    if amount >= 100:
        return region
    t = np.percentile(lum[region], amount)
    return region & (lum <= t)


def render(under: np.ndarray, region: np.ndarray, pattern: str, amount: int) -> np.ndarray:
    """下の絵（H×W×3 の uint8）に、置く場所の amount 割へ pattern の模様を置いたときのトーンのレイヤー（H×W×4 の uint8）"""
    from atelier.ai import draw_tools as dt
    from atelier.ai import phase_tools as pt
    under = np.ascontiguousarray(under[..., :3], np.uint8)
    out = np.zeros(under.shape[:2] + (4,), np.uint8)
    sel = pick(under, region, amount)
    if not sel.any():
        return out
    base = Image.fromarray(under)
    filled = dt.pattern_fill(base, Image.fromarray(sel.astype(np.uint8) * 255), kind=pattern, fg=FG, scale=SCALE)
    kept = np.asarray(pt.keep_clean(base, filled, None).convert("RGB"))
    moved = (kept != under).any(axis=2)
    out[moved, :3] = kept[moved]
    out[moved, 3] = 255
    return out


def screen_step(size) -> int:
    """網点の並びの刻み（画素）。点はこの刻みの市松の升に並ぶので、隣の点との間は斜めにこの 1.4 倍になる。
    画素の数にそろえるので、どの点も同じ形になり、面の境で並びがずれたり縞（モアレ）が出たりしない"""
    return max(3, round(min(size) / 200))


def _screen_table(step: int, pattern: str = "halftone"):
    """升の中の画素と濃さ（0〜255）から、柄が画素を覆う割合（0〜255）を引く表 (2*step, 2*step, 256)"""
    fine = 8
    at = (np.arange(2 * step * fine) + 0.5) / (step * fine) * np.pi
    x, y = np.meshgrid(at, at)
    height = {"dots": lambda: np.cos(x) + np.cos(y), "stripes": lambda: np.cos(y), "diagonal": lambda: np.cos(x + y),
              "check": lambda: -np.maximum(np.abs(np.sin(x / 2)), np.abs(np.sin(y / 2)))}.get(
        pattern, lambda: np.cos(x) * np.cos(y))().ravel()   # 網点は市松の升の真ん中が山。濃さ 50% までは丸い点、それより濃いと丸い抜けになる
    order = np.empty(len(height))
    order[np.argsort(-height, kind="stable")] = (np.arange(len(height)) + 0.5) / len(height)
    order = order.reshape(2 * step, fine, 2 * step, fine).transpose(0, 2, 1, 3).reshape(2 * step, 2 * step, -1)
    dense = np.arange(256) / 255.0
    return np.round((order[..., None, :] < dense[:, None]).mean(-1) * 255).astype(np.uint8)


def screen(shade: np.ndarray, pattern: str = "halftone", amount: int = 100) -> np.ndarray:
    """濃さの絵（uint8。0 は紙、255 はベタ）を、絵全体で 1 つの並び（斜め 45 度）の網点にしたトーンのレイヤー（H×W×4 の uint8）。
    柄の道具（draw_tools.pattern_fill の halftone）は下の絵の明るさから点を作り、点の縁が画素の段になるので、
    濃さを面ごとに決めて貼る所（漫画のトーン）ではこちらを使う。pattern はほかの柄、amount（0〜100）は濃さに掛ける割合"""
    shade = np.uint8(np.round(np.asarray(shade, np.float32) * (max(0, min(100, int(amount))) / 100)))
    h, w = shade.shape
    step = screen_step((w, h))
    y, x = np.ogrid[:h, :w]
    out = np.zeros((h, w, 4), np.uint8)
    out[..., 3] = _screen_table(step, pattern)[y % (2 * step), x % (2 * step), shade]
    out[out[..., 3] > 0, :3] = FG
    return out


def settings(tone: dict | None) -> tuple[str, int]:
    """レイヤーの持つ設定の（模様, 配置量）。持っていなければ Pro が入れたときの値"""
    tone = tone or {}
    pattern = tone.get("pattern")
    return (pattern if pattern in dict(PATTERNS) else PATTERNS[0][0]), int(tone.get("amount", 100))


def to_row(tone: dict | None) -> dict | None:
    """作業ファイルの並び（JSON）に書く形。置く場所は 1 ビットの PNG を base64 にして持つ（絵 1 枚分より小さい）"""
    if not tone:
        return None
    pattern, amount = settings(tone)
    row = {"pattern": pattern, "amount": amount}
    region = tone.get("region")
    if region is not None:
        buf = io.BytesIO()
        Image.fromarray(np.asarray(region, bool)).save(buf, "PNG")
        row["region"] = base64.b64encode(buf.getvalue()).decode("ascii")
    shade = tone.get("shade")
    if shade is not None:
        buf = io.BytesIO()
        Image.fromarray(np.asarray(shade, np.uint8)).save(buf, "PNG")
        row["shade"] = base64.b64encode(buf.getvalue()).decode("ascii")
    return row


def from_row(row) -> dict | None:
    """to_row の逆。読めない置く場所は持たない（初めて変えるときに、レイヤーの点の並びから読み直す）"""
    if not isinstance(row, dict):
        return None
    pattern, amount = settings(row)
    tone = {"pattern": pattern, "amount": max(0, min(100, amount))}
    for key, mode, kind in (("region", "1", bool), ("shade", "L", np.uint8)):
        data = row.get(key)
        if isinstance(data, str):
            try:
                tone[key] = np.asarray(Image.open(io.BytesIO(base64.b64decode(data))).convert(mode), kind)
            except (ValueError, OSError):
                pass
    return tone
