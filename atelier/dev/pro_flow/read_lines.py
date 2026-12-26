"""塗った絵を、線を読む模型（ONNX）に読ませて、清書のストロークを作る入口。画面は使わない。

元の絵の線は 1〜2 画素しか無くにじんでいるので、先に網で 4 倍に広げ、半分に縮めた物を 3 つの模型に読ませる。
模型は `tools/line_models/convert.py` が作る物で、まだアプリは自分で取りに行かない（置き場は呼ぶ側が渡す）。
どの模型も 1 つでは欠けや点々が出るので、3 つの図をそろえて平均し、1 つだけに出た屑を弱くする（blend）。
"""
from __future__ import annotations

import os

import numpy as np

USE = ("informative-1", "anilines-detail", "anime2sketch-improved")   # 4 枚の見比べで、線がつながり屑の少なかった 3 つ
BIGGER = "realesr-animevideov3"
GATE = (0.03, 0.28)    # 模型の図が前より薄ければ線にせず、後ろより濃ければ筋の濃さのまま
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
    if name == "anilines-detail":   # 明るさと、明るさの変わり目の 2 枚
        g = np.round(a @ np.array([0.299, 0.587, 0.114], np.float32))
        s = np.hypot(nd.sobel(g, 1, mode="mirror"), nd.sobel(g, 0, mode="mirror"))
        s = 255 - np.floor((s - s.min()) / max(float(s.max() - s.min()), 1e-6) * 255)
        return np.stack([g, s]) / 255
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
            got = (got + 1) / 2 if name.startswith("anime2sketch") else got
            k = ramp(sh, y == ys[0], y == ys[-1])[:, None] * ramp(sw, q == xs[0], q == xs[-1])[None]
            total[y:y + sh, q:q + sw] += (1 - np.clip(got, 0, 1)) * k
            weight[y:y + sh, q:q + sw] += k
    return (total / weight)[:h, :w]


def enlarge(path, picture, threads=2):
    """元の絵をはっきり 4 倍に広げる（Real-ESRGAN の realesr-animevideov3。アプリの拡大と同じ重み）。
    元の絵の線は 1〜2 画素しか無く、にじんでいる。広げた絵では、線が両脇より暗い 1 本の筋に戻る"""
    from PIL import Image
    x = np.asarray(picture.convert("RGB"), np.float32).transpose(2, 0, 1)[None] / 255
    session = _session(os.fspath(path), threads)
    got = session.run(None, {session.get_inputs()[0].name: x})[0][0]
    return Image.fromarray(np.uint8(np.clip(got, 0, 1).transpose(1, 2, 0) * 255 + 0.5))


def blend(maps, fat=3):
    """模型の図（同じ大きさ）の濃さをそろえて平均する。線の芯は模型ごとに 1〜2 画素ずれるので、少し（fat）太らせてから重ねる"""
    from scipy import ndimage as nd
    out = 0
    for a in maps:
        a = np.asarray(a, np.float32)
        seen = a[a > 0.08]
        full = float(np.percentile(seen, 90)) if seen.size else 1.0
        out = out + nd.gaussian_filter(nd.grey_dilation(np.clip((a - 0.04) / (max(0.2, full) - 0.04), 0, 1), fat), 1.0)
    return out / max(1, len(maps))


def wide(a, size):
    from PIL import Image
    return np.asarray(Image.fromarray(np.asarray(a, np.float32)).resize(size, Image.Resampling.BILINEAR))


def gate(maps, size):
    """模型の図から、線と読んだ度合い（0〜1）。size は返す図の (幅, 高さ)"""
    return wide(np.clip((blend(maps) - GATE[0]) / (GATE[1] - GATE[0]), 0, 1), size)


def draw(picture, folder, points=None, threads=2):
    """元の絵 1 枚から、2 倍の紙に引く清書のストローク。folder は模型（名前.onnx）の置き場、points は体の点（目を濃い形で塗るのに使う）"""
    from PIL import Image
    big = enlarge(os.path.join(folder, BIGGER + ".onnx"), picture, threads)
    two = big.resize((big.width // 2, big.height // 2), Image.Resampling.BOX)
    return from_maps(picture, big, [read(n, os.path.join(folder, n + ".onnx"), two, 1, threads) for n in USE], points)


def from_maps(picture, big, maps, points=None):
    """4 倍に広げた絵と、その半分の大きさで読んだ模型の図から、清書のストローク"""
    from atelier.dev.pro_flow import model_lines
    paths = model_lines.trace_furrows(big, gate(maps, big.size), wide(blend(maps, 1), big.size))
    dark = model_lines.eye_shapes(big, 4, points) if points else model_lines.black_dots(big, 4)
    shapes, paths = model_lines.ink_shapes(dark, 4, paths, 4)
    return model_lines.strokes(paths, picture, 4) + shapes
