"""塗った絵から線を読む模型を、作者の配っている重みから ONNX に変える。GitHub Actions（.github/workflows/line-models.yml）で動かす。

手元には torch を入れない。変えた模型は onnxruntime だけで動く。版は下の表で留め、取った重みと変えた物の sha256 を manifest.json に残す。
重みは半分の細かさ（fp16）でしまい、読むときに fp32 へ戻す（計算の細かさは変えず、ファイルだけを半分にする）。
線を読む模型はコード・重みとも MIT、絵を広げる網（realesr-animevideov3）は BSD-3-Clause（どちらもライセンスの文を一緒に残す）。lllyasviel/Annotators の写しはライセンスが「other」なので使わない。

使い方: python convert.py 名前 出す先
"""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import onnx
import onnxruntime
import torch
from onnx import TensorProto, helper, numpy_helper

GIT = "https://raw.githubusercontent.com/"
ANILINES = GIT + "zhenglinpan/AniLines-Anime-Lineart-Extractor/5d188fb68f40/"
ANILINES_SPACE = "https://huggingface.co/spaces/aidenpan/AniLines-Anime-Lineart-Extractor/resolve/f1c990b1177c85455b6165c5229585e66993418c/weights/"
MANGA = GIT + "ljsabc/MangaLineExtraction_PyTorch/6ec136d53321/"
MANGA_WEIGHT = "https://github.com/ljsabc/MangaLineExtraction_PyTorch/releases/download/v1/erika.pth"
A2S = GIT + "Mukosame/Anime2Sketch/47b520e02f47/"
INFORMATIVE = GIT + "carolineec/informative-drawings/2349aee4daf7/"
INFORMATIVE_SPACE = "https://huggingface.co/spaces/carolineec/informativedrawings/resolve/bd4b4299be505803e036203a39c02024b4cfee11/"
ESRGAN = GIT + "xinntao/Real-ESRGAN/v0.2.5.0/"
ESRGAN_WEIGHT = "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesr-animevideov3.pth"


def fetch(url, to):
    to.parent.mkdir(parents=True, exist_ok=True)
    for wait in (5, 20, 60, None):   # 置き場が混んで 503 を返すことがある。少し待って取り直す
        try:
            urllib.request.urlretrieve(url, to)   # noqa: S310  上の表の https だけ
            return to
        except urllib.error.URLError as e:
            if wait is None or getattr(e, "code", 503) < 500:
                raise
            print(f"取り直します（{wait} 秒後）: {e}", flush=True)
            time.sleep(wait)


def module(url, work):
    path = fetch(url, work / Path(url).name)
    spec = importlib.util.spec_from_file_location(path.stem, path)
    got = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(work))
    spec.loader.exec_module(got)
    return got


def drive(key, work):
    """Google ドライブの作者の置き場から取る"""
    to = work / "drive_file"
    subprocess.run([sys.executable, "-m", "gdown", key, "-O", str(to)], check=True)
    print("取った大きさ:", to.stat().st_size)
    return to


def weights(path):
    return torch.load(path, map_location="cpu", weights_only=True)


def anilines(mode, work):
    net = module(ANILINES + "network/line_extractor.py", work).LineExtractor(3 if mode == "basic" else 2, 1, True)
    path = fetch(ANILINES_SPACE + f"{mode}.pth", work / f"{mode}.pth")
    net.load_state_dict(weights(path))
    return net, path, torch.rand(1, 3 if mode == "basic" else 2, 256, 320), ANILINES + "LICENSE"


def manga(work):
    sys.modules.setdefault("cv2", type(sys)("cv2"))
    net = module(MANGA + "model_torch.py", work).res_skip()
    path = fetch(MANGA_WEIGHT, work / "erika.pth")
    net.load_state_dict(weights(path))
    return net, path, torch.rand(1, 1, 256, 320) * 255, MANGA + "LICENSE"


def anime2sketch(work):
    got = module(A2S + "model.py", work)
    (work / "weights").mkdir(parents=True, exist_ok=True)
    path = drive("1cf90_fPW-elGOKu5mTXT5N1dum-XY_46", work).rename(work / "weights" / "improved.bin")
    here = Path.cwd()
    os.chdir(work)
    try:
        net = got.create_model("improved")
    finally:
        os.chdir(here)
    return net, path, torch.rand(1, 3, 512, 512) * 2 - 1, A2S + "LICENSE"


def informative(name, work):
    import torch.nn as nn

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
    path = fetch(INFORMATIVE_SPACE + name, work / name)
    net.load_state_dict(weights(path))
    return net, path, torch.rand(1, 3, 256, 320), INFORMATIVE + "LICENSE"


def esrgan(work):
    """元の絵を 4 倍に広げる軽い網（作者の srvgg_arch.py の SRVGGNetCompact と同じ並び。重みの名前で確かめる）"""
    import torch.nn as nn

    class Compact(nn.Module):
        def __init__(self, n=64, deep=16, times=4):
            super().__init__()
            parts = [nn.Conv2d(3, n, 3, 1, 1), nn.PReLU(n)]
            for _ in range(deep):
                parts += [nn.Conv2d(n, n, 3, 1, 1), nn.PReLU(n)]
            self.body = nn.ModuleList(parts + [nn.Conv2d(n, 3 * times * times, 3, 1, 1)])
            self.times = times

        def forward(self, x):
            y = x
            for part in self.body:
                y = part(y)
            return nn.functional.pixel_shuffle(y, self.times) + nn.functional.interpolate(x, scale_factor=self.times, mode="nearest")
    net = Compact()
    path = fetch(ESRGAN_WEIGHT, work / "realesr-animevideov3.pth")
    net.load_state_dict(weights(path)["params"])
    return net, path, torch.rand(1, 3, 128, 160), ESRGAN + "LICENSE"


MODELS = {
    "anilines-detail": lambda w: anilines("detail", w), "anilines-basic": lambda w: anilines("basic", w),
    "manga-line": manga,   # anime2sketch の既定の重みは古い形式で、中のプログラムを動かさずには読めないので外す
    "anime2sketch-improved": anime2sketch,
    "informative-1": lambda w: informative("model.pth", w), "informative-2": lambda w: informative("model2.pth", w),
    "realesr-animevideov3": esrgan,
}


def halved(graph):
    """重みだけを fp16 でしまい、使う前に fp32 へ戻す"""
    nodes = []
    for t in list(graph.initializer):
        a = numpy_helper.to_array(t)
        if t.data_type == TensorProto.FLOAT and a.size > 256 and np.abs(a).max() < 6e4:
            graph.initializer.remove(t)
            graph.initializer.append(numpy_helper.from_array(a.astype(np.float16), t.name + "_half"))
            nodes.append(helper.make_node("Cast", [t.name + "_half"], [t.name], to=TensorProto.FLOAT))
    rest = list(graph.node)
    del graph.node[:]
    graph.node.extend(nodes + rest)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(name, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    net, source, sample, license_url = MODELS[name](Path("line-model-work") / name)
    net.eval()
    path = out / f"{name}.onnx"
    axes = {"image": {2: "h", 3: "w"}, "line": {2: "h", 3: "w"}}
    fixed = name.startswith("anime2sketch")   # 8 段下げる網で、辺は 256 の倍数だけ。形は動かせるように出す
    with torch.no_grad():
        torch.onnx.export(net, sample, str(path), input_names=["image"], output_names=["line"], dynamic_axes=axes,
                          opset_version=17, dynamo=False)
    model = onnx.load(str(path))
    halved(model.graph)
    onnx.checker.check_model(model)
    onnx.save(model, str(path))
    session = onnxruntime.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    other = torch.nn.functional.interpolate(sample, scale_factor=2 if fixed else 1.25)   # 書き出したときと違う大きさでも同じか
    gaps = []
    for x in (sample, other):
        with torch.no_grad():
            want = net(x).numpy()
        got = session.run(None, {"image": x.numpy()})[0]
        gaps.append([float(np.abs(want - got).max()), float(np.abs(want).max())])
    fetch(license_url, out / f"{name}.LICENSE.txt")
    note = {"name": name, "license": "BSD-3-Clause" if name.startswith("realesr") else "MIT", "license_url": license_url, "source_sha256": digest(source), "source_bytes": source.stat().st_size,
            "onnx_sha256": digest(path), "onnx_bytes": path.stat().st_size, "torch": torch.__version__,
            "gap_to_torch_max": gaps, "parameters": sum(p.numel() for p in net.parameters())}
    (out / f"{name}.json").write_text(json.dumps(note, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(note, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
