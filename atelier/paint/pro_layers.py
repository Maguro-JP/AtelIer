"""Pro モードの 1 枚を、人の描き方と同じレイヤー（紙・ラフ画・アタリ・線画・塗り）に分けるための計算。

窓（atelier/app/window/results_and_progress.py の show_phase_work）が、工程の絵を受け取るたびに使う。
前は作業用のレイヤー 1 枚の中身を、白い紙ごとの不透明な工程の絵で差し替えていた。線画の前にレイヤーが白で塗られ、
ラフ画・アタリ・線画が別々のレイヤーにならず、透明度で下の線を透かして見ることもできなかった。

- 線のレイヤー（ラフ画・アタリ・線画）は線だけを持つ。紙の白は透明にし、線の暗さを不透明度に移す
- 「塗り」は、下のレイヤーの見え方と違う所だけを持つ（同じ所は透明）。見えている絵は工程の絵と同じになる
- 不透明度の値は私の推測。どれも普通のレイヤーなので、利用者はレイヤーの欄で変えられる
"""
from __future__ import annotations

import numpy as np
from PIL import Image

PAPER = "紙"
KINDS = ("ラフ画", "アタリ", "線画", "塗り")   # 下から上の順
LINE_KINDS = KINDS[:3]
PENCIL_KINDS = KINDS[:2]   # 鉛筆の線のレイヤー（色を持たせない）
# 新しい種類のレイヤーを足すときに、下のレイヤーへ掛ける不透明度（私の推測の値）。
# アタリを置くときにラフ画を下げ、線画を置くときにアタリを下げてラフ画をもう一段下げる
FADE = {"アタリ": {"ラフ画": 0.4}, "線画": {"アタリ": 0.4, "ラフ画": 0.15}}
HIDE = {"塗り": ("ラフ画", "アタリ")}   # 色を置くときに隠す（消さない）レイヤー
SAME_MOST = 2   # 「塗り」で、下の見え方と同じとみる色の差の上限（0〜255 の各色。私の推測の値。見えている絵との差の平均は 1 未満に収まる）
FAINT = 3       # 線のレイヤーで、これより薄い不透明度は紙のむらとみて透明にする（私の推測の値）


def kind_of(tag: dict) -> str:
    """工程の絵の印から、描くレイヤーの種類（ラフ画・アタリ・線画・塗り）。印に layer が無い前の版の絵は工程の名前で決める"""
    got = (tag or {}).get("layer")
    if got in KINDS:
        return got
    from atelier.ai.phases import layer_of
    return layer_of((tag or {}).get("phase", ""))


def paper_color(rgb: np.ndarray, given: np.ndarray | None = None) -> np.ndarray:
    """線の絵の紙の色（四隅の色の中央）。紙が真っ白でない線の絵でも、紙を透明にするため。
    given（各画素の不透明度）を渡すと、絵のある所（不透明な所）を囲む四角の四隅を見る。
    キャンバスと大きさの違う工程の絵は fit が余白を透明な黒で埋めるので、キャンバスの四隅を読むと紙の色が黒になり、
    線がほとんど全部透明になった（前の絵がある 300x300 のキャンバスで、ラフ画とアタリのレイヤーが空になった）"""
    if given is not None:
        # 囲む四角は行と列の「どこかに絵がある」から取る（np.nonzero で全部の画素の番号を作ると、832x1216 で 0.2 秒かかった）
        rows, cols = np.flatnonzero((given > 0.5).any(axis=1)), np.flatnonzero((given > 0.5).any(axis=0))
        if len(rows):
            rgb = rgb[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
    h, w = rgb.shape[:2]
    k = max(2, min(w, h) // 20)
    ch = rgb.shape[2] if rgb.ndim == 3 else 1
    corners = np.concatenate([rgb[:k, :k].reshape(-1, ch), rgb[:k, -k:].reshape(-1, ch),
                              rgb[-k:, :k].reshape(-1, ch), rgb[-k:, -k:].reshape(-1, ch)])
    return np.median(corners, axis=0).astype(np.float32)


def line_layer(img: Image.Image, mono: bool = False) -> Image.Image:
    """紙の上の線の絵を、線だけのレイヤー（RGBA）にする。紙は透明、線の暗さは不透明度にする。
    白い紙の上に重ねると、元の線の絵とほぼ同じに見える（紙が白でない絵は、紙のむらの分だけ明るくなる）。
    mono は鉛筆の線（ラフ画・アタリ）で、色を捨てて明るさだけにする。下描きの描き重ねが色を少し持ち込んでも、
    線画より前に色の付いた絵を見せない（色の付いた土台は見せない決まり）"""
    rgba = np.asarray(img.convert("RGBA"), np.float32)
    rgb, given = rgba[..., :3], rgba[..., 3] / 255.0
    if mono:
        # 鉛筆の線は 3 色が同じ値になるので、明るさ 1 枚で計算して最後に 3 色へ広げる（前は 3 色ぶん同じ計算をして、
        # 832x1216 の絵 1 枚に 0.45 秒、裏で描いている間は 1.5 秒かかり、その間 UI の糸が止まって筆の始まりが遅れた）
        rgb = (rgb @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
    paper = np.maximum(paper_color(rgb, given), 1.0)
    alpha = np.clip(((paper - rgb) / paper).max(axis=2), 0.0, 1.0) * given   # 紙より暗いほど濃い
    alpha[alpha * 255.0 < FAINT] = 0.0
    a = np.maximum(alpha, 1e-6)[..., None]
    color = np.clip((rgb - 255.0 * (1.0 - a)) / a, 0.0, 255.0)   # 白の上に α で重ねて元の色になる色
    color = np.round(color).astype(np.uint8)
    out = np.empty(alpha.shape + (4,), np.uint8)
    out[..., :3] = color   # 鉛筆の線（1 色）はここで 3 色に広がる
    out[..., 3] = np.round(alpha * 255.0).astype(np.uint8)
    out[alpha <= 0] = 0
    return Image.fromarray(out, "RGBA")


def paint_layer(picture: Image.Image, below: Image.Image) -> Image.Image:
    """工程の色の絵のうち、下のレイヤーの見え方（below）と違う所だけを持つレイヤー（RGBA）。同じ所と、絵の外（透明）は透明にする"""
    p = np.asarray(picture.convert("RGBA"), np.int16)
    b = np.asarray(below.convert("RGB").resize(picture.size), np.int16)
    differ = (np.abs(p[..., :3] - b).max(axis=2) > SAME_MOST) & (p[..., 3] > 0)
    out = np.zeros(p.shape, np.uint8)
    out[differ, :3] = p[differ, :3]
    out[differ, 3] = 255
    return Image.fromarray(out, "RGBA")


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


def is_blank(img: Image.Image) -> bool:
    """白いだけ（か透明だけ）の絵か。前の絵が無いキャンバスでは紙を足さない"""
    img = img.convert("RGBA")
    ex = img.getextrema()
    if all(lo >= 254 for lo, _ in ex[:3]) or ex[3][1] == 0:
        return True   # 白いだけ・透明だけ（多くはこれ。画素ごとに調べない）
    a = np.asarray(img)
    return bool(((np.minimum(np.minimum(a[..., 0], a[..., 1]), a[..., 2]) >= 254) | (a[..., 3] == 0)).all())


def transparent_share(img: Image.Image) -> float:
    """透明な画素の割合（線のレイヤーが白で塗られていないかを数で見る）"""
    a = np.asarray(img.convert("RGBA"))[..., 3]
    return float((a == 0).mean())
