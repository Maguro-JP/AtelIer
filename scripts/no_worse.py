#!/usr/bin/env python3
"""マージ先の版より絵が悪くなった所を、マージの前に見つけて止める。

    python3 scripts/no_worse.py                          origin/main と手元のファイルを、全部の絵で比べる
    python3 scripts/no_worse.py --base <commit> --new <commit> --pictures bedroom,knight
    python3 scripts/no_worse.py --shard 1/5              絵を 5 つの組に分けた 1 つ目だけを流す（Actions で並べる）

同じ固定の絵（tests/fixtures/no_worse/pictures.json）を元の絵として渡し、絵のモデルを使わずに Pro の工程を両方の版で最後まで流して、
工程ごとに比べる。直した人の試験は直した絵しか見ないので、別の絵で物の線が消える・布が隣の物の色になる崩れを見つけられなかった。
絵全体の平均では、良くなった所と悪くなった所が打ち消し合って見えない。落とすのは、悪くなった所のひとかたまり（塊）の大きさで決める。

塊が 1 つでもあれば、場所・工程と前後の拡大した絵を出して終了コード 1 で終わる。わざと変えた所は、その塊だけを
tests/fixtures/no_worse/accepted.json に理由と一緒に書いて認める。出力の「認めるときの記録」を写し、「理由」を書き足す。
記録は前の版と新しい版の色を持つので、マージのあとは同じ所の次の悪化には効かない。
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SET = ROOT / "tests" / "fixtures" / "no_worse"
OUT = ROOT / ".cache" / "no-worse"

LINES = ("線画", "清書")
FILLS = ("下塗り", "細部", "影", "明暗", "ハイライト", "仕上げ")
LAYERS = {"下塗り": "塗り"}      # 工程の名前と、窓のレイヤーの名前が違う物
BRUSH = "の筆の手本"             # 窓の筆が目指す絵（pro_layers.layer_target）。工程の絵が正しくても、こちらだけが崩れることがある
FLAT = ("下塗り" + BRUSH, "細部" + BRUSH, "影" + BRUSH)   # 固有色と、1 段の影だけの絵（濃淡は後の明暗の工程が元の絵に合わせる）

# しきい値（どれも私の推測。わざと悪くした版が落ち、同じ版どうしが 0 件になる所に置いた）。長さと広さは、短い辺が SIDE の絵での値
SIDE = 768
INK = 170            # 線とみる明るさの上限
NEAR = 3.0           # 線が同じ所にあるとみる距離（画素）
EDGE_STRONG = 9.0    # 強い縁とみる、1 画素あたりの色の変わり方（Lab）
EDGE_SOFT = {"線画": 2.5, "清書": 1.5}   # 消えた線の下に、物の縁があったとみる下限。戸棚の板の下の辺のような淡い縁は 1.5〜2。
                     # 線画には調子の斜線があり、下げると、淡いむらの上の斜線の長さの違いまで拾うので、淡い縁は清書で見る
EDGE_FAINT = 1.0     # 増えた線の下に、何かの縁があるとみる下限（陰の中の板の継ぎ目のような薄い縁に引いた線は、余計な線ではない）
LOST_LINE = 16       # 消えた線のひとつながりの長さ（画素）
STRAY_LINE = 24      # 元の絵に縁の無い所に増えた線の長さ（画素）
CROWD = 64           # まばらな変化を数える枡の辺（画素）
CROWD_LINE = 45      # 枡の中で、短く切れて消えた線の合計（画素）
OFF = 10.0           # 元の絵との色の差（ΔE）が、前の版よりこれだけ大きくなった画素を悪くなったとみる
OFF_LEAST = 14.0     # 新しい版の色の差がこれより小さい画素は、見て分からないので数えない
SHADE = 0.5          # FLAT の絵で、明るさの差に掛ける重み。2 つの明るさで描かれた 1 つの布をどちらの明るさの 1 色で塗るかは
                     # 工程の決まりで変わり、片方に合わせると必ずもう片方から離れる。明るさは明暗の工程が合わせるので、そこで元の重さで見る
PATCH = 170          # 色が離れた塊の広さ（画素）
DOT_AREA = 9         # 離れた点とみる広さの上限（画素）
DOT_OFF = 22.0       # 離れた点とみる、周りとの色の差（ΔE）
DOTS = 6             # ひとまとまりに増えた点の数
SAME_COLOR = 6.0     # 認めた記録と今の塊が同じ物とみる色の差（ΔE）
GROWN = 1.15         # 認めた塊が、これより大きくなったら認めない
REASON_LEAST = 10    # 理由の字数の下限


# ---- 工程を流す（比べる版のコードで動く側） ----

def run_stages(picture: str, prompt: str, out: str) -> None:
    """読み込んだ版の工程を、絵のモデルの代わりに元の絵を返す描き手で最後まで流し、工程ごとの最後の絵と筆の手本を out に置く"""
    import re
    import shutil
    from PIL import Image
    from atelier.ai import phases
    from atelier.paint import pro_layers
    base, place = Image.open(picture).convert("RGB"), Path(out)
    place.mkdir(parents=True, exist_ok=True)

    class Still:
        """どの頼みにも元の絵を返す描き手。差は工程のコードだけから出る"""
        model, abilities, steps = "fake", (True, True), 20

        def ready(self):
            return True

        def paint(self, prompt, seed, on_step=None, **kw):
            return base.copy()

        def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
            return image.convert("RGB").copy()

        def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
            return image.copy()

    class Clean:
        """検品のモデルは Actions に無いので、崩れを返さない検品にする。モデルの要らない測り（線・色・汚れ）は本物が動く"""
        request = staticmethod(lambda image, prompt: {"readable": True, "missing": [], "extra": [], "read": []})
        body = staticmethod(lambda image, prompt, tags=None: {"readable": True, "bad": []})
        points = staticmethod(lambda image: {"readable": True, "points": {}})
        pose = staticmethod(lambda image: {"readable": True, "bad": [], "map": image})
        hands = staticmethod(lambda image, prompt: {"readable": True, "bad": [], "hands": [], "feet": [], "faces": []})

    got = phases.draw(Still(), prompt, 7, base.size, place / "raw", checks=Clean, prefer_quality=True, say=lambda m: print(m[:200], flush=True))
    last = {}
    for f in sorted((place / "raw").glob("[0-9][0-9][0-9]-*.png")):
        m = re.match(r"\d+-\d+-([^-.]+)", f.name)
        last[m[1]] = f
    # 仕上げは、渡す絵で比べる。保存した絵には採らなかった直しの途中の絵が混ざり、直す所の無い仕上げは絵を保存しない
    last["仕上げ"] = place / "raw" / "last.png"
    got["image"].convert("RGB").save(last["仕上げ"])
    if "下塗り" in last and "清書" in last:
        read = lambda name: Image.open(last[name]).convert("RGB").resize(base.size)   # noqa: E731
        fill, below = read("下塗り"), read("清書")
        for name in [n for n in FILLS if n in last]:
            below = pro_layers.layer_target(LAYERS.get(name, name), read(name), below, fill).convert("RGB")
            below.save(place / f"{name}{BRUSH}.png")
    for name in (*LINES, *FILLS):
        if name in last:
            shutil.copy(last[name], place / f"{name}.png")
    shutil.rmtree(place / "raw")


def run_fill(picture: str, ink: str, out: str) -> None:
    """途中で実際に出来た下塗りと清書の絵から、窓の下塗りの筆の手本だけを作る。工程の版が変わっても、同じ下塗りを渡し続ける"""
    from PIL import Image
    from atelier.paint import pro_layers
    fill = Image.open(picture).convert("RGB")
    pro_layers.layer_target("塗り", fill, Image.open(ink).convert("RGB").resize(fill.size)).convert("RGB").save(Path(out) / f"下塗り{BRUSH}.png")


WAY = {f: inspect.getsource(f) for f in (run_stages, run_fill)}


# ---- 比べる ----

def _lab(image, size):
    import numpy as np
    from scipy import ndimage
    from skimage.color import rgb2lab
    a = np.asarray(image.convert("RGB").resize(size) if image.size != size else image.convert("RGB"))
    return ndimage.gaussian_filter(rgb2lab(a / 255.0), (1.0, 1.0, 0))


def edges(lab, least: float):
    """元の絵の色の変わり目のうち、least より強い所の芯の線"""
    import numpy as np
    from scipy import ndimage
    from skimage.morphology import skeletonize
    steep = np.sqrt(sum(ndimage.sobel(lab[..., c], axis) ** 2 for c in range(3) for axis in (0, 1))) / 8
    return skeletonize(steep > least)


def _blobs(mask, least: float, join: int = 1):
    """mask の塊（join 画素まで離れた所はつなぐ）のうち、画素の数が least 以上の物"""
    import numpy as np
    from scipy import ndimage
    wide = ndimage.binary_dilation(mask, np.ones((3, 3)), iterations=join) if join else mask
    lab, n = ndimage.label(wide, np.ones((3, 3)))
    size = np.bincount(lab[mask], minlength=n + 1)
    return [(lab == i) & mask for i in np.flatnonzero(size >= least) if i]


def _far(mask):
    from scipy import ndimage
    import numpy as np
    return ndimage.distance_transform_edt(~mask) if mask.any() else np.full(mask.shape, 1e6)


def dots(image):
    """1 つの色の面の中に、ぽつんと浮いた小さな点。面と面の境のぎざぎざは、周りが 1 つの色でないので数えない"""
    import numpy as np
    from PIL import ImageFilter
    from scipy import ndimage
    from skimage.color import rgb2lab
    lab, calm = (rgb2lab(np.asarray(x) / 255.0) for x in (image, image.filter(ImageFilter.MedianFilter(7))))
    spots, n = ndimage.label(np.sqrt(((lab - calm) ** 2).sum(2)) > DOT_OFF, np.ones((3, 3)))
    size, out = np.bincount(spots.ravel(), minlength=n + 1), np.zeros(spots.shape, bool)
    for i, place in enumerate(ndimage.find_objects(spots), 1):
        if size[i] > DOT_AREA:
            continue
        near = tuple(slice(max(0, s.start - 2), s.stop + 2) for s in place)
        own = spots[near] == i
        ring = lab[near][ndimage.binary_dilation(own, np.ones((3, 3)), iterations=2) & ~own]
        face = np.median(ring, axis=0)
        if np.sqrt(((ring - face) ** 2).sum(1)).max() <= DOT_OFF / 2:
            out[near] |= own
    return out


def _crowds(mask, least: float, box: int, gone=None):
    """まばらに散った画素が、box 四方に least 以上集まる所。いちばん多い所から順に取る。
    gone は前の版にだけあった画素で、同じ枡の中では打ち消す（点の場所が動いただけの所を、増えたと数えない）"""
    import numpy as np
    from scipy import ndimage
    left, out = mask.copy(), []
    while left.sum() >= least:
        count = ndimage.uniform_filter(left.astype(float) - (0 if gone is None else gone), box, mode="constant") * box * box
        y, x = np.unravel_index(count.argmax(), count.shape)
        if count[y, x] < least:
            break
        here = np.zeros_like(left)
        window = (slice(max(0, y - box // 2), y + box // 2 + 1), slice(max(0, x - box // 2), x + box // 2 + 1))
        here[window] = left[window]
        out.append(here)
        left &= ~here
    return out


def compare(source, old, new, stage: str) -> tuple[dict, list]:
    """1 つの工程の前の版の絵と新しい版の絵を、元の絵を物差しにして比べる。返り値は (数字, 悪くなった塊の一覧)"""
    import numpy as np
    from scipy import ndimage
    from skimage.morphology import skeletonize
    size = source.size
    scale = min(size) / SIDE
    truth = _lab(source, size)
    pics = [im.convert("RGB").resize(size) if im.size != size else im.convert("RGB") for im in (old, new)]
    numbers, found = {}, []
    if pics[0].tobytes() == pics[1].tobytes():
        return numbers, found

    def add(kind, mask, amount):
        ys, xs = np.nonzero(mask)
        color = [[round(float(v)) for v in np.asarray(p, float)[mask].mean(0)] for p in pics]
        found.append({"工程": stage, "種類": kind, "場所": [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1],
                      "大きさ": int(round(amount)), "前の色": color[0], "後の色": color[1], "続く工程": [], "_mask": mask})

    if stage in LINES:
        ink = [np.asarray(p.convert("L")) < INK for p in pics]
        core = [skeletonize(i) for i in ink]
        far = [_far(i) for i in ink]
        strong, soft, faint = edges(truth, EDGE_STRONG), _far(edges(truth, EDGE_SOFT[stage])), _far(edges(truth, EDGE_FAINT))
        numbers["強い縁に線がある割合"] = [round(float((f[strong] <= NEAR).mean()), 4) if strong.any() else None for f in far]
        lost = core[0] & (far[1] > NEAR) & (soft <= NEAR)
        runs = _blobs(lost, LOST_LINE * scale)
        for m in runs:
            add("線が消えた", m, m.sum())
        rest = lost.copy()
        for m in runs:
            rest &= ~m
        for m in _crowds(rest, CROWD_LINE * scale, int(CROWD * scale)):
            add("線がまばらに消えた", m, m.sum())
        stray = core[1] & (far[0] > NEAR) & (faint > NEAR)
        for m in _blobs(stray, STRAY_LINE * scale) if stage != "線画" else ():   # 線画には、縁の無い所に引く調子の斜線がある
            add("元の絵に無い線が増えた", m, m.sum())
        numbers["消えた線の画素"], numbers["元の絵に無い線の画素"] = int(lost.sum()), int(stray.sum())
    else:
        labs = [_lab(p, size) for p in pics]
        if stage in FLAT:
            truth, *labs = (x * (SHADE, 1, 1) for x in (truth, *labs))
        off = [np.sqrt(((x - truth) ** 2).sum(2)) for x in labs]
        numbers["元の絵との色の差の平均"] = [round(float(o.mean()), 3) for o in off]
        worse = (off[1] - off[0] > OFF) & (off[1] > OFF_LEAST)
        numbers["色が離れた画素"] = int(worse.sum())
        thick = max(2, round(4 * scale))   # 物の縁に沿った細い筋は、塗りの境の 1〜2 画素のずれなので塊に数えない
        for m in _blobs(ndimage.binary_opening(worse, np.ones((thick, thick))), PATCH * scale * scale, join=0):
            add("色が元の絵から離れた", m, m.sum())
    spots = [dots(p) for p in pics]
    numbers["離れた点"] = [int(ndimage.label(s, np.ones((3, 3)))[1]) for s in spots]
    own = dots(source.convert("RGB"))
    centers = []
    for here, there in ((spots[1], spots[0]), (spots[0], spots[1])):
        only = here & (_far(there) > NEAR) & (_far(own) > NEAR)
        at, (lab, n) = np.zeros_like(only), ndimage.label(only, np.ones((3, 3)))
        if n:
            ys, xs = np.round(ndimage.center_of_mass(only, lab, range(1, n + 1))).astype(int).T
            at[ys, xs] = True
        centers.append(at)
    for m in _crowds(centers[0], DOTS, int(CROWD * scale), gone=centers[1]):
        add("離れた点が増えた", m, m.sum())
    return numbers, found


# ---- わざと変えた所の記録 ----

KEYS = ("絵", "工程", "種類", "場所", "大きさ", "前の色", "後の色", "理由")


def _color_gap(a, b) -> float:
    import numpy as np
    from skimage.color import rgb2lab
    x, y = (rgb2lab(np.array([[c]], float) / 255.0)[0, 0] for c in (a, b))
    return float(np.sqrt(((x - y) ** 2).sum()))


def read_accepted(path: Path) -> list:
    """わざと変えた所の記録を読む。塊を名指ししていない記録と、理由の無い記録は受け取らない"""
    rows = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    for i, row in enumerate(rows, 1):
        lacks = [k for k in KEYS if not row.get(k)]
        if lacks:
            raise SystemExit(f"{path.name} の {i} 件目に {'・'.join(lacks)} がありません")
        if len(str(row["理由"]).strip()) < REASON_LEAST or "\n" in str(row["理由"]).strip():
            raise SystemExit(f"{path.name} の {i} 件目の理由は、なぜ絵を変えたかが分かる 1 行（{REASON_LEAST} 字以上）で書いてください")
    return rows


def accepts(row: dict, blob: dict) -> bool:
    """記録 row が名指しした塊が blob か。同じ絵・工程・種類・場所・色で、記録したときより大きくなっていない物だけ"""
    if any(row[k] != blob[k] for k in ("絵", "工程", "種類")) or blob["大きさ"] > row["大きさ"] * GROWN:
        return False
    if not set(blob["続く工程"]) <= set(row.get("続く工程", ())):   # 途中の工程だけで消える前提で認めた塊が、仕上げまで残った
        return False
    a, b = row["場所"], blob["場所"]
    both = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    whole = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both
    return both >= 0.5 * whole and all(_color_gap(row[k], blob[k]) <= SAME_COLOR for k in ("前の色", "後の色"))


def judge(blobs: list, rows: list) -> tuple[list, list, list]:
    """(認めていない塊, 認めた塊, 当たる塊の無かった記録)。1 件の記録で認めるのは 1 つの塊だけ"""
    left, bad, good = list(rows), [], []
    for blob in blobs:
        row = next((r for r in left if accepts(r, blob)), None)
        if row is None:
            bad.append(blob)
        else:
            left.remove(row)
            good.append({**blob, "理由": row["理由"]})
    return bad, good, left


# ---- 版をそろえて流す ----

def _git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def tree_of(commit: str) -> Path:
    """その版のファイルを、手元の作業を触らずに取り出す"""
    place = OUT / "trees" / commit
    if not (place / ".done").is_file():
        place.mkdir(parents=True, exist_ok=True)
        pack = subprocess.Popen(["git", "archive", commit, "atelier", "scripts", "tools", "styles", "config", "casts", "VERSION"],
                                cwd=ROOT, stdout=subprocess.PIPE)
        subprocess.run(["tar", "-x", "-C", str(place)], stdin=pack.stdout, check=True)
        if pack.wait():
            raise SystemExit(f"{commit} のファイルを取り出せません")
        (place / ".done").touch()
    return place


def fields_of(tree: Path) -> dict:
    """その版が決めた版の拡張の部品を読ませる環境変数。拡張の版を上げる変更も、絵が変わるので比べる"""
    pins = json.loads((tree / "atelier" / "assets" / "extensions.json").read_text(encoding="utf-8"))
    if pins == json.loads((ROOT / "atelier" / "assets" / "extensions.json").read_text(encoding="utf-8")):
        tree = ROOT   # 拡張の版が同じなら、手元の部品を両方の版で使う
    env = {k: v for k, v in os.environ.items() if k != "GITHUB_ENV"}   # 後の段が読む部品を、前の版の部品にすり替えない
    subprocess.run([sys.executable, str(tree / "scripts" / "extensions.py"), "fetch"], cwd=tree, env=env, check=True)
    place = tree / ".cache" / "extensions"
    return {f"ATELIER_{field.upper()}_DIR": str(place / field / pin["parts"]) for field, pin in pins.items() if "parts" in pin}


def stages_of(tree: Path, name: str, item: dict, out: Path, keep: bool) -> tuple[Path, float]:
    """tree の版で 1 枚を流した絵の置き場と秒。keep なら、同じ commit・同じ絵・同じ流し方の前の結果を使い回す"""
    if keep and (out / "done.json").is_file():
        return out, json.loads((out / "done.json").read_text(encoding="utf-8"))["seconds"]
    env = {k: v for k, v in os.environ.items() if not (k.startswith("ATELIER_") or k == "PYTHONPATH")}
    env |= fields_of(tree) | {"ATELIER_CHECK": "on", "ATELIER_HOME": str(out / "home"), "QT_QPA_PLATFORM": "offscreen", "OMP_NUM_THREADS": "1",
                              "PYTHONPATH": str(tree), "PYTHONDONTWRITEBYTECODE": "1", "HF_HUB_OFFLINE": "1", "PYTHONHASHSEED": "0"}
    out.mkdir(parents=True, exist_ok=True)
    for f in (*out.glob("*.png"), *out.glob("done.json")):
        f.unlink()
    source_of(item).save(out / "source.png")
    start = time.time()
    job = ["--fill", str(ROOT / item["fill"]), str(ROOT / item["ink"])] if "fill" in item else ["--stages", str(out / "source.png"), item["prompt"]]
    with open(out / "log.txt", "w", encoding="utf-8") as log:
        code = subprocess.run([sys.executable, str(Path(__file__).resolve()), *job, str(out)],
                              cwd=tree, env=env, stdout=log, stderr=subprocess.STDOUT).returncode
    if code:
        tail = (out / "log.txt").read_text(encoding="utf-8")[-1500:]
        raise RuntimeError(f"{name}: 工程が途中で落ちました（終了コード {code}）\n{tail}")
    seconds = round(time.time() - start, 1)
    (out / "done.json").write_text(json.dumps({"seconds": seconds}), encoding="utf-8")
    return out, seconds


def source_of(item: dict):
    """元の絵。size があれば、アプリの既定の大きさに合わせて白い余白で囲む（面の分け方は大きさで変わり、小さいままでは出ない崩れがある）"""
    from PIL import Image, ImageOps
    im = Image.open(ROOT / item["file"]).convert("RGB")
    return ImageOps.pad(im, tuple(item["size"]), Image.LANCZOS, color="white") if "size" in item else im


def way(item: dict) -> str:
    """絵と流し方の指紋。どちらかを変えたら、使い回していた前の版の結果を捨てる"""
    parts = [WAY[run_fill if "fill" in item else run_stages], str(LAYERS), item.get("prompt", ""), *map(str, item.get("size", ()))]
    files = b"".join((ROOT / item[k]).read_bytes() for k in ("file", "fill", "ink") if k in item)
    return hashlib.sha256("\n".join(parts).encode() + files).hexdigest()[:12]


def follow(blob: dict, before: list) -> bool:
    """blob が、前の工程で見つけた塊の続きなら、その塊に工程の名前を足して真を返す。同じ崩れを工程の数だけ数えない"""
    import numpy as np
    from scipy import ndimage
    for first in before:
        if first["種類"] == blob["種類"] and blob["大きさ"] <= first["大きさ"] * GROWN:
            wide = ndimage.binary_dilation(first["_mask"], np.ones((3, 3)), iterations=int(NEAR) + 1)
            if (blob["_mask"] & wide).sum() >= 0.7 * blob["_mask"].sum():
                if blob["工程"] not in first["続く工程"]:
                    first["続く工程"].append(blob["工程"])
                return True
    return False


def show(source, old, new, blob: dict, path: Path) -> None:
    """塊の周りを拡大し、元の絵・前の版・新しい版・新しい版に塊の印、の順に並べた絵を置く"""
    import numpy as np
    from PIL import Image
    x0, y0, x1, y1 = blob["場所"]
    side = max(96, int(max(x1 - x0, y1 - y0) * 1.5))
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    box = (cx - side // 2, cy - side // 2, cx - side // 2 + side, cy - side // 2 + side)
    marked = np.asarray(new.convert("RGB").resize(source.size)).copy()
    marked[blob["_mask"]] = (255, 0, 0)
    sheet = Image.new("RGB", (4 * 400 + 30, 400), "white")
    for i, im in enumerate((source, old, new, Image.fromarray(marked))):
        im = im.convert("RGB").resize(source.size) if im.size != source.size else im.convert("RGB")
        sheet.paste(im.crop(box).resize((400, 400), Image.NEAREST), (i * 410, 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path)


def check(name: str, item: dict, old: Path, new: Path, report: Path) -> tuple[dict, list]:
    """1 枚の全部の工程を比べる"""
    from PIL import Image
    source = source_of(item)
    numbers, blobs = {}, []
    names = [s for n in (*LINES, *FILLS) for s in ((n,) if n in LINES else (n, n + BRUSH))]
    for stage in names:
        a, b = old / f"{stage}.png", new / f"{stage}.png"
        if not a.is_file():
            if b.is_file():
                numbers[stage] = {"前の版に無い工程": True}
            continue
        if not b.is_file():
            blobs.append({"絵": name, "工程": stage, "種類": "工程の絵が無くなった", "場所": [0, 0, *source.size],
                          "大きさ": source.width * source.height, "前の色": [0, 0, 0], "後の色": [0, 0, 0], "続く工程": []})
            continue
        before, after = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
        numbers[stage], found = compare(source, before, after, stage)
        found = [b for b in found if not follow(b, [x for x in blobs if "_mask" in x])]
        for i, blob in enumerate(sorted(found, key=lambda x: -x["大きさ"]), 1):
            blob["絵"] = name
            blob["比べ"] = f"{name}-{stage}-{i:02}.png"
            show(source, before, after, blob, report / blob["比べ"])
            blobs.append(blob)
    for blob in blobs:
        blob.pop("_mask", None)
    return numbers, blobs


def tell(numbers: dict, bad: list, good: list, idle: list, failed: list, names: list) -> str:
    lines = []
    for name, stages in numbers.items():
        for stage, row in stages.items():
            moved = [f"{k} {v[0]} → {v[1]}" if isinstance(v, list) else f"{k} {v}" for k, v in row.items()
                     if (v[0] != v[1] if isinstance(v, list) else v)]
            if moved:
                lines.append(f"{name}／{stage}: " + "、".join(moved))
    lines = ["変わった数字（前の版 → 新しい版）", *lines] if lines else ["変わった数字はありません"]
    for row in good:
        lines.append(f"認めた変化: {row['絵']}／{row['工程']} {row['種類']} {row['場所']} 大きさ {row['大きさ']}（{row['理由']}）")
    for row in idle:
        if row["絵"] in names:
            lines.append(f"当たる塊の無い記録（消してよい）: {row['絵']}／{row['工程']} {row['種類']} {row['場所']}")
    for text in failed:
        lines.append(f"❌ {text}")
    for row in bad:
        lines.append(f"❌ {row['絵']}／{row['工程']}: {row['種類']}。場所 {row['場所']}、大きさ {row['大きさ']} 画素、続く工程 {'・'.join(row['続く工程']) or 'なし'}、比べの絵 {row.get('比べ', 'なし')}")
    if bad:
        lines.append(f"\nわざと変えた所なら、比べの絵を見たうえで、次の記録を {(SET / 'accepted.json').relative_to(ROOT)} に写し、理由を 1 行書きます")
        lines += [json.dumps({**{k: row[k] for k in (*KEYS[:-1], "続く工程")}, "理由": ""}, ensure_ascii=False) + "," for row in bad]
    lines.append(f"\n{len(names)} 枚を比べ、悪くなった塊は {len(bad)} 件、認めた塊は {len(good)} 件、流せなかった絵は {len(failed)} 枚です")
    return "\n".join(lines)


def main() -> int:
    job = {"--stages": run_stages, "--fill": run_fill}.get(sys.argv[1] if len(sys.argv) > 1 else "")
    if job:
        sys.path[0] = os.getcwd()   # 比べる版の部品だけを読む（この台本の置き場を先に見ない）
        job(*sys.argv[2:5])
        return 0
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="origin/main", help="前の版（マージ先）")
    ap.add_argument("--new", help="新しい版。無ければ手元のファイル")
    ap.add_argument("--pictures", help="流す絵の名前（, で区切る）")
    ap.add_argument("--shard", help="I/N の形。絵を N 組に分けた I 番目")
    ap.add_argument("--report", type=Path, default=OUT / "report", help="比べの絵と数字の置き場")
    args = ap.parse_args()
    items = json.loads((SET / "pictures.json").read_text(encoding="utf-8"))
    names = args.pictures.split(",") if args.pictures else list(items)
    if args.shard:
        i, n = map(int, args.shard.split("/"))
        packs = [[] for _ in range(n)]
        for name in sorted(names, key=lambda x: -items[x]["seconds"]):   # 掛かる秒の長い順に、いちばん空いている組へ配る
            min(packs, key=lambda p: sum(items[x]["seconds"] for x in p)).append(name)
        names = packs[i - 1]
    rows = read_accepted(SET / "accepted.json")
    base, new = _git("rev-parse", args.base + "^{commit}"), args.new and _git("rev-parse", args.new + "^{commit}")
    print(f"前の版 {base[:10]} と {new[:10] if new else '手元のファイル'} を、{'・'.join(names)} で比べます", flush=True)
    numbers, blobs, failed, fixed, seconds = {}, [], [], [], {}
    args.report.mkdir(parents=True, exist_ok=True)
    for name in names:
        try:
            old, s0 = stages_of(tree_of(base), name, items[name], OUT / "stages" / f"{base}-{name}-{way(items[name])}", True)
        except RuntimeError as e:
            old, s0, broken = None, None, e
        try:
            now, s1 = stages_of(tree_of(new) if new else ROOT, name, items[name],
                                OUT / "stages" / (f"{new}-{name}-{way(items[name])}" if new else f"here-{name}"), bool(new))
        except RuntimeError as e:
            failed.append(f"新しい版: {e}")
            continue
        if old is None:   # 前の版で落ちる絵が今の版で最後まで通るなら、落ちる不具合の直しなので止めない
            fixed.append(f"前の版では流せず、今の版では流せました。{broken}")
            continue
        numbers[name], found = check(name, items[name], old, now, args.report)
        blobs += found
        if all("前の版に無い工程" in row for row in numbers[name].values()):   # 工程の名前が変わるなどで 1 つも見ていない絵を、悪化 0 件と数えない
            failed.append(f"{name}: 比べた工程がありません")
        seconds[name] = [s0, s1]
        print(f"{name}: 前の版 {s0} 秒、新しい版 {s1} 秒、塊 {len(found)} 件", flush=True)
    bad, good, idle = judge(blobs, rows)
    text = tell(numbers, bad, good, idle, failed, names)
    text = "\n".join([*fixed, text])
    print(text)
    (args.report / "report.json").write_text(json.dumps({"numbers": numbers, "bad": bad, "accepted": good, "failed": failed, "seconds": seconds},
                                                        ensure_ascii=False, indent=1), encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"```\n{text}\n```\n")
    return 1 if bad or failed else 0


if __name__ == "__main__":
    sys.exit(main())
