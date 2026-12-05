"""Pro モードの 1 枚を、人の描き方と同じレイヤー（紙・ラフ画・アタリ・線画・清書・塗り）に分けるための計算。

窓（atelier/app/window/results_and_progress.py の show_phase_work）が、工程の絵を受け取るたびに使う。
前は作業用のレイヤー 1 枚の中身を、白い紙ごとの不透明な工程の絵で差し替えていた。線画の前にレイヤーが白で塗られ、
ラフ画・アタリ・線画が別々のレイヤーにならず、透明度で下の線を透かして見ることもできなかった。

- 線のレイヤー（ラフ画・アタリ・線画・清書）は線だけを持つ。紙の白は透明にし、線の暗さを不透明度に移す
- 色を捨てるのはラフ画（鉛筆）だけ。アタリは色鉛筆の線なので色を残す
- 工程ごとの画材（鉛筆・色鉛筆・細いペン・G ペン・筆）は、描く側が印の tool に入れて渡す。tool の無い前の版の印は種類から決める
- 「塗り」は、下のレイヤーの見え方と違う所だけを持つ（同じ所は透明）。見えている絵は工程の絵と同じになる
- 不透明度の値は私の推測。どれも普通のレイヤーなので、利用者はレイヤーの欄で変えられる
"""
from __future__ import annotations

import numpy as np
from PIL import Image

PAPER = "紙"
KINDS = ("ラフ画", "アタリ", "線画", "清書", "塗り")   # 下から上の順
LINE_KINDS = KINDS[:4]
PENCIL_KINDS = ("ラフ画",)   # 鉛筆の線のレイヤー（色を持たせない）。アタリは色鉛筆なので色を残す
# 新しい種類のレイヤーを足すときに、下のレイヤーへ掛ける不透明度（私の推測の値）。
# アタリを置くときにラフ画を下げ、線画を置くときにアタリを下げてラフ画をもう一段下げる。
# 清書（G ペン）を置くときは、なぞった元の線画も下げ、清書の線が上で読めるようにする
FADE = {"アタリ": {"ラフ画": 0.4}, "線画": {"アタリ": 0.4, "ラフ画": 0.15},
        "清書": {"線画": 0.3, "アタリ": 0.2, "ラフ画": 0.1}}
HIDE = {"塗り": ("ラフ画", "アタリ")}   # 色を置くときに隠す（消さない）レイヤー。清書があるときは hide_for が線画も足す
SAME_MOST = 2   # 「塗り」で、下の見え方と同じとみる色の差の上限（0〜255 の各色。私の推測の値。見えている絵との差の平均は 1 未満に収まる）
FAINT = 3       # 線のレイヤーで、これより薄い不透明度は紙のむらとみて透明にする（私の推測の値）
# 画材の指定の無い頼みで、工程（レイヤーの種類）ごとに使う画材。印の tool と同じ名前
TOOL_OF = {"ラフ画": "pencil", "アタリ": "color_pencil", "線画": "pen", "清書": "gpen", "塗り": "brush"}


def hide_for(kind: str, live) -> tuple:
    """kind のレイヤーを新しく置くときに隠す（消さない）レイヤー。色を置くときは、清書があれば清書の線を残し、
    清書の元になった線画・アタリ・ラフ画を隠す（同じ線が 2 重に見えないように）。清書が無ければ線画を残す"""
    got = HIDE.get(kind, ())
    if kind == "塗り" and "清書" in live:
        got = got + ("線画",)
    return got


def top_line(live) -> str:
    """線で終わる頼みの最後の線を置くレイヤー（清書があれば清書、無ければ線画）"""
    return "清書" if "清書" in live else "線画"


def tool_of(tag: dict) -> str:
    """工程の絵の印から、その工程を描く画材（筆の見せ方に使う）。tool の無い前の版の印は、レイヤーの種類から決める"""
    got = (tag or {}).get("tool")
    if isinstance(got, str) and got:
        return got
    return TOOL_OF[kind_of(tag)]


def kind_of(tag: dict) -> str:
    """工程の絵の印から、描くレイヤーの種類（ラフ画・アタリ・線画・清書・塗り）。印に layer が無い前の版の絵は工程の名前で決める"""
    got = (tag or {}).get("layer")
    if got in KINDS:
        return got
    phase = (tag or {}).get("phase", "")
    if phase in KINDS:   # 工程の名前がそのままレイヤーの種類の名前（清書など）
        return phase
    from atelier.ai.phases import layer_of
    got = layer_of(phase)
    return got if got in KINDS else "塗り"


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
    paper = np.maximum(paper_color(rgb, given), 1.0)
    alpha = np.clip(((paper - rgb) / paper).max(axis=2), 0.0, 1.0) * given   # 紙より暗いほど濃い
    alpha[alpha * 255.0 < FAINT] = 0.0
    a = np.maximum(alpha, 1e-6)[..., None]
    color = np.clip((rgb - 255.0 * (1.0 - a)) / a, 0.0, 255.0)   # 白の上に α で重ねて元の色になる色
    out = np.dstack([color, alpha * 255.0])
    out[alpha <= 0] = 0
    return Image.fromarray(np.round(out).astype(np.uint8), "RGBA")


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
