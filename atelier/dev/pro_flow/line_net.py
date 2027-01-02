"""塗った絵から線を読む網（Informative Drawings の model.pth）と、先に絵を広げる網（realesr-animevideov3）。画面は使わない。

重みは初めて使うときに作者の置き場から 1 回だけ取り、sha256 が合う物だけを読む。版は URL に留めてある。
線を読む網: MIT、17MB、https://github.com/carolineec/informative-drawings（重みは作者の Hugging Face の置き場）。
広げる網は、アプリの拡大（atelier/ai/upscale.py）と同じ物。
"""
from __future__ import annotations

import hashlib
import importlib

import numpy as np

from atelier.files.paths import LLM_HOME, SHARED

FOLDER = LLM_HOME / "lines" if SHARED else LLM_HOME / "gen" / "lines"
WEIGHTS = FOLDER / "informative-drawings-1.pth"
URL = "https://huggingface.co/spaces/carolineec/informativedrawings/resolve/bd4b4299be505803e036203a39c02024b4cfee11/model.pth"
SHA = "c686ced2a666b4850b4bb6ccf0748031c3eda9f822de73a34b8979970d90f0c6"
WIDEN_SHA = "b8a8376811077954d82ca3fcf476f1ac3da3e8a68a4f4d71363008000a18b75d"
SIDE, OVER = 1024, 96   # 一度に読む大きさと、隣の升との重なり（大きい絵で記憶を使い切らない）


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def take(url, path, sha):
    """重みを path に置いて返す。手元の物も sha256 を確かめ、違えば取り直す。取った物が違えば残さずに例外を出す"""
    from atelier.files import pause_keep
    from atelier.files.fetch_file import FetchPaused, fetch_resumable
    if path.exists() and _digest(path) == sha:
        return path

    def check(part):
        if _digest(part) != sha:
            raise ValueError(f"取った物が、決めた版の {path.name} と違います")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        return fetch_resumable(url, path, retries=1, timeout=20, check=check)
    except FetchPaused as e:   # 頼まれた取得ではないので、「再開」の一覧に残さない。次に線を読むときに続きから取る
        if e.key:
            pause_keep.clear(e.key)
        raise


def widen(picture):
    """元の絵をはっきり 4 倍に広げる。元の絵の線は 1〜2 画素でにじんでいるが、広げると両脇より暗い 1 本の筋に戻る"""
    importlib.import_module("torch")   # 無い所では、重みを取りに行く前にやめる
    from atelier.ai import upscale
    take(upscale.COMPACT_URL, upscale.COMPACT, WIDEN_SHA)
    return upscale.x4(picture, net=upscale._compact())


def _net():
    import torch
    from torch import nn

    class Block(nn.Module):
        def __init__(self, n):
            super().__init__()
            self.conv_block = nn.Sequential(nn.ReflectionPad2d(1), nn.Conv2d(n, n, 3), nn.InstanceNorm2d(n), nn.ReLU(),
                                            nn.ReflectionPad2d(1), nn.Conv2d(n, n, 3), nn.InstanceNorm2d(n))

        def forward(self, x):
            return x + self.conv_block(x)

    class Generator(nn.Module):   # 作者の model.py の Generator と同じ並び（重みの名前で確かめる）
        def __init__(self):
            super().__init__()
            self.model0 = nn.Sequential(nn.ReflectionPad2d(3), nn.Conv2d(3, 64, 7), nn.InstanceNorm2d(64), nn.ReLU())
            self.model1 = nn.Sequential(nn.Conv2d(64, 128, 3, 2, 1), nn.InstanceNorm2d(128), nn.ReLU(),
                                        nn.Conv2d(128, 256, 3, 2, 1), nn.InstanceNorm2d(256), nn.ReLU())
            self.model2 = nn.Sequential(*(Block(256) for _ in range(3)))
            self.model3 = nn.Sequential(nn.ConvTranspose2d(256, 128, 3, 2, 1, 1), nn.InstanceNorm2d(128), nn.ReLU(),
                                        nn.ConvTranspose2d(128, 64, 3, 2, 1, 1), nn.InstanceNorm2d(64), nn.ReLU())
            self.model4 = nn.Sequential(nn.ReflectionPad2d(3), nn.Conv2d(64, 1, 7), nn.Sigmoid())

        def forward(self, x):
            return self.model4(self.model3(self.model2(self.model1(self.model0(x)))))
    net = Generator()
    net.load_state_dict(torch.load(take(URL, WEIGHTS, SHA), map_location="cpu", weights_only=True))
    return net.eval()


def look(picture, stop=lambda: None):
    """線と読んだ濃さの図（絵と同じ大きさ、0〜1）"""
    import torch
    net = _net()
    if torch.cuda.is_available():
        net = net.cuda()
    where = next(net.parameters()).device

    def run(x):
        stop()
        with torch.inference_mode():
            return net(torch.from_numpy(x).to(where)).float().cpu().numpy()
    return tiled(run, picture)


def tiled(run, picture):
    """絵を升に分けて run（1×3×高さ×幅 の 0〜1 から、線が 0 の 1×1×高さ×幅）に読ませ、継ぎ目の見えない 1 枚の濃さの図にする"""
    x = np.asarray(picture.convert("RGB"), np.float32).transpose(2, 0, 1) / 255
    _c, h, w = x.shape
    tall, wide = -(-h // 16) * 16, -(-w // 16) * 16
    x = np.pad(x, ((0, 0), (0, tall - h), (0, wide - w)), mode="reflect" if tall - h < h and wide - w < w else "edge")

    def starts(n):
        if n <= SIDE:
            return [0], n
        k = -(-(n - OVER) // (SIDE - OVER))
        return [round(i * (n - SIDE) / (k - 1) / 16) * 16 for i in range(k)], SIDE

    def ramp(n, first, last):   # 升の端の重みを下げる
        r, edge = np.ones(n, np.float32), np.linspace(0.02, 1, OVER // 2)
        a, b = OVER // 4, OVER // 4 + OVER // 2
        if not first:
            r[:a], r[a:b] = 0.001, edge
        if not last:
            r[-a:], r[-b:-a] = 0.001, edge[::-1]
        return r
    (ys, sh), (xs, sw) = starts(tall), starts(wide)
    total, weight = np.zeros((tall, wide), np.float32), np.zeros((tall, wide), np.float32)
    for y in ys:
        for q in xs:
            got = run(x[None, :, y:y + sh, q:q + sw])[0, 0]
            k = ramp(sh, y == ys[0], y == ys[-1])[:, None] * ramp(sw, q == xs[0], q == xs[-1])[None]
            total[y:y + sh, q:q + sw] += (1 - np.clip(got, 0, 1)) * k
            weight[y:y + sh, q:q + sw] += k
    return (total / weight)[:h, :w]
