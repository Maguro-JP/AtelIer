"""塗った絵を、線を読む模型（ONNX）に読ませて、線の濃さの図（0 が紙、1 が線）にする。画面は使わない。

模型は `tools/line_models/convert.py` が作る物で、まだアプリは自分で取りに行かない（置き場は呼ぶ側が渡す）。
どの模型も 1 つでは欠けや点々が出るので、3 つの図をそろえて平均し、1 つだけに出た屑を弱くする（blend）。
"""
from __future__ import annotations

import os

import numpy as np

USE = ("informative-1", "anilines-detail", "anime2sketch-improved")   # 4 枚の見比べで、線がつながり屑の少なかった 3 つ
SIDE, OVER = 1024, 96   # 一度に読む大きさと、隣の升との重なり（大きい絵で記憶を使い切らない）


def _session(path, threads):
    import onnxruntime as ort
    o = ort.SessionOptions()
    o.intra_op_num_threads = threads
    o.enable_cpu_mem_arena = False   # 読み終えた後まで記憶をつかまない
    return ort.InferenceSession(path, o, providers=["CPUExecutionProvider"])


def _given(name, picture):
    """模型ごとの入力（学んだときの形に合わせる）"""
    from scipy import ndimage as nd
    a = np.asarray(picture.convert("RGB"), np.float32)
    gray = a @ np.array([0.299, 0.587, 0.114], np.float32)
    if name == "anilines-detail":   # 明るさと、明るさの変わり目の 2 枚
        g = np.round(gray)
        s = np.hypot(nd.sobel(g, 1, mode="mirror"), nd.sobel(g, 0, mode="mirror"))
        s = 255 - np.floor((s - s.min()) / max(float(s.max() - s.min()), 1e-6) * 255)
        return np.stack([g, s]) / 255
    if name == "manga-line":
        return gray[None]
    a = a.transpose(2, 0, 1)
    return a / 127.5 - 1 if name.startswith("anime2sketch") else a / 255


def read(name, path, picture, scale=1, threads=2):
    """模型 1 つに読ませる。返すのは絵の scale 倍の濃さの図"""
    from PIL import Image
    if scale != 1:
        picture = picture.resize((picture.width * scale, picture.height * scale), Image.Resampling.BICUBIC)
    x = _given(name, picture)
    unit = 256 if name.startswith("anime2sketch") else 16
    _c, h, w = x.shape
    tall, wide = -(-h // unit) * unit, -(-w // unit) * unit
    x = np.pad(x, ((0, 0), (0, tall - h), (0, wide - w)), mode="reflect" if tall - h < h and wide - w < w else "edge")

    def starts(n):
        if n <= SIDE:
            return [0], n
        k = -(-(n - OVER) // (SIDE - OVER))
        return [round(i * (n - SIDE) / (k - 1) / 16) * 16 for i in range(k)], SIDE

    def ramp(n, first, last):   # 升の継ぎ目が見えないよう、端の重みを下げる
        r, edge = np.ones(n, np.float32), np.linspace(0.02, 1, OVER // 2)
        a, b = OVER // 4, OVER // 4 + OVER // 2
        if not first:
            r[:a], r[a:b] = 0.001, edge
        if not last:
            r[-a:], r[-b:-a] = 0.001, edge[::-1]
        return r
    (ys, sh), (xs, sw) = starts(tall), starts(wide)
    total, weight = np.zeros((tall, wide), np.float32), np.zeros((tall, wide), np.float32)
    session = _session(os.fspath(path), threads)
    for y in ys:
        for q in xs:
            got = session.run(None, {"image": x[None, :, y:y + sh, q:q + sw].astype(np.float32)})[0][0, 0]
            got = got / 255 if name == "manga-line" else (got + 1) / 2 if name.startswith("anime2sketch") else got
            k = ramp(sh, y == ys[0], y == ys[-1])[:, None] * ramp(sw, q == xs[0], q == xs[-1])[None]
            total[y:y + sh, q:q + sw] += (1 - np.clip(got, 0, 1)) * k
            weight[y:y + sh, q:q + sw] += k
    return (total / weight)[:h, :w]


def blend(maps, size, scale=2):
    """[(図, 図が元の絵の何倍か)] を、濃さをそろえて元の絵の scale 倍の 1 枚に平均する。size は元の絵の (幅, 高さ)"""
    from scipy import ndimage as nd
    out = np.zeros((size[1] * scale, size[0] * scale), np.float32)
    for a, k in maps:
        a = np.asarray(a, np.float32)
        seen = a[a > 0.08]
        full = float(np.percentile(seen, 90)) if seen.size else 1.0
        a = np.clip((a - 0.04) / (max(0.2, full) - 0.04), 0, 1)
        if k != scale:
            a = np.clip(nd.zoom(a, scale / k, order=3 if k < scale else 1, grid_mode=True, mode="nearest"), 0, 1)
        out += nd.gaussian_filter(a, 0.6)
    return out / max(1, len(maps))


def draw(picture, folder, points=None, threads=2):
    """元の絵 1 枚から、2 倍の紙に引く清書のストローク。folder は模型（名前.onnx）の置き場、points は体の点（目のまわりを太い筆で引くのに使う）"""
    from atelier.dev.pro_flow import model_lines
    maps = [(read(n, os.path.join(folder, n + ".onnx"), picture, 1, threads), 1) for n in USE]
    paths = model_lines.trace(blend(maps, picture.size))
    ink, paths = model_lines.eye_ink(picture, points, paths, 2)
    return model_lines.strokes(paths, picture, 2) + ink
