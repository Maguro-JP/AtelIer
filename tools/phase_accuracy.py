"""工程ごとの精度を同じ物差しで測る台（ラフ画・アタリ・線画・清書・塗り）。

精度優先（Pro、atelier/ai/phases.py）と Plus（atelier/ai/plus_pipeline.py）を、偽の模型で最後まで流す。
偽の模型は手本の絵（実寸 832×1216 前後の人物の絵）をそのまま返すので、各工程のレイヤーは「手本をどれだけ正しく写せたか」で測れる。
模型の出来に左右されず、工程の仕組み（線の拾い方、なぞり方、塗り方）だけの精度を、前の版と同じ条件で比べるための台。

使い方:
    QT_QPA_PLATFORM=offscreen python3 tools/phase_accuracy.py                  # 測って .cache/phase-accuracy/ に JSON と表を出す
    QT_QPA_PLATFORM=offscreen python3 tools/phase_accuracy.py --save           # docs/knowledge/phase-accuracy.json と .md を今の数字にする
    QT_QPA_PLATFORM=offscreen python3 tools/phase_accuracy.py --modes pro --samples 1

前回の数字（--previous、既定は docs/knowledge/phase-accuracy.json）と比べ、点の下がった工程と、悪くなった物差しを表に出す。

物差し（d は絵の短い辺の 2%。手本の人物の形は、縁の色と違う画素の一番大きな塊）:
- ラフ画: 人物の輪郭のうち d の内側に線がある割合（cover、高いほど良い）、線のうち人物から d より離れた画素の割合（extra）
- アタリ: 線のうち人物の上（d の余白を含む）にある割合（hit）、人物の輪郭のうち 2d の内側に線がある割合（cover）、
  点の半分より多くが人物の外にあるストロークの数（stray。無い物の線）
- 線画: 線の芯（細線化）から手本の縁までの距離の平均（core_px）、手本の縁から d より離れた墨の割合（off）、
  ほかのストロークと並んで走るストロークの割合（doubled）、人物の輪郭のうち線が届いていない割合（gap。切れ）、
  ストロークの揺れ（折れ線の長さ ÷ ならした長さ − 1 の中央値、wobble）、短い切れ端の割合（fragments）
- 清書: 線の芯から線画の墨までの距離の平均（drift_px）、線画の墨をなぞった割合（covered）、
  太さのばらつき（芯の上の太さの変動係数、weight_cv）と太さの段の数（levels）、入り抜きのあるストロークの割合（taper）、
  影や斜線のストロークの墨の画素（shade_px。0 が正しい）
- 塗り: 人物の中で手本と色の違う画素の数と割合（ΔE76 > 20、diff_px・diff）、手本は色があるのに紙のままの割合（unpainted）、
  人物の外で手本と色の違う割合（overflow。はみ出し）、手本に無い色の境目の割合（seam。境目の筋）、塗りのレイヤーを描き直した回数（repaint）

点は、物差しごとに 0〜1 の良さへ直した値の平均を 100 倍した物（直し方は GOODNESS。境目の値は私の推測）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

PHASES = ("ラフ画", "アタリ", "線画", "清書", "塗り")
MODES = ("pro", "plus")
BASELINE = ROOT / "docs" / "knowledge" / "phase-accuracy.json"
TABLE = ROOT / "docs" / "knowledge" / "phase-accuracy.md"
sys.path.insert(0, str(ROOT / "tools" / "gen"))
from cdhome import HOME  # noqa: E402

OUT = HOME / "phase-accuracy"

# 手本: 実寸（832×1216）の、服を着た人物の全身の絵。背景が単色かなだらかな物を選んだ（人物の形を縁の色から取れるように）
SAMPLES = (
    ("knight", "library/feedback/baseline/2026-10-18/knight/knight-stand-s5.jpg",
     "a knight in full plate armor standing with a sword, full body"),
    ("trench", "library/daily/2026-10-15/women-trench-20261015080.png",
     "a woman in a green trench coat and jeans standing, full body"),
    ("armsup", "library/feedback/bench/2026-10-18/ani40/ani40-armsup-s11.jpg",
     "a girl in a white t-shirt and jeans raising both arms, full body"),
)
SEED = 7

# 物差しの値を 0〜1 の良さに直す決まり（値, 絵の短い辺）→ 良さ。境目の値は私の推測
GOODNESS = {
    "cover": lambda v, u: v,
    "extra": lambda v, u: 1 - v,
    "hit": lambda v, u: v,
    "stray": lambda v, u: 1 / (1 + v),
    "core_px": lambda v, u: max(0.0, 1 - v / (0.02 * u)),
    "off": lambda v, u: 1 - v,
    "doubled": lambda v, u: 1 - v,
    "gap": lambda v, u: 1 - v,
    "wobble": lambda v, u: max(0.0, 1 - v / 0.10),
    "fragments": lambda v, u: 1 - v,
    "drift_px": lambda v, u: max(0.0, 1 - v / (0.02 * u)),
    "covered": lambda v, u: v,
    "weight_cv": lambda v, u: min(1.0, v / 0.3),
    "levels": lambda v, u: min(1.0, v / 3),
    "taper": lambda v, u: v,
    "shade_px": lambda v, u: 1.0 if v == 0 else max(0.0, 1 - v / (0.002 * u * u)),
    "diff": lambda v, u: 1 - v,
    "unpainted": lambda v, u: 1 - v,
    "overflow": lambda v, u: 1 - v,
    "seam": lambda v, u: 1 - v,
    "repaint": lambda v, u: 1 / (1 + v),
}
HIGHER_IS_BETTER = {"cover", "hit", "covered", "weight_cv", "levels", "taper"}
SHADE_WORDS = ("影", "斜線", "ハッチ", "hatch", "shade", "shadow")


# ---- 手本の形 -------------------------------------------------------------

def figure_mask(ref: Image.Image) -> np.ndarray:
    """人物の画素。各行の左右の縁の色を背景とみて（なだらかな背景にも合うよう、行ごとに左右の間を線形に補う）、
    Lab で 12 より離れた画素の一番大きな塊（と、その 1% 以上の塊）を穴埋めした物"""
    from scipy import ndimage
    from skimage.color import rgb2lab

    lab = rgb2lab(np.asarray(ref.convert("RGB"), np.float32) / 255.0)
    h, w, _ = lab.shape
    b = max(4, w // 50)
    left = np.median(lab[:, :b], axis=1)
    right = np.median(lab[:, -b:], axis=1)
    t = np.linspace(0, 1, w)[None, :, None]
    bg = left[:, None, :] * (1 - t) + right[:, None, :] * t
    fg = np.linalg.norm(lab - bg, axis=2) > 12
    fg = ndimage.binary_opening(fg, iterations=2)
    fg = ndimage.binary_closing(fg, iterations=3)
    lab_, n = ndimage.label(fg)
    if not n:
        return fg
    area = np.bincount(lab_.ravel())[1:]
    keep = np.flatnonzero(area >= max(area.max() * 0.01, 1)) + 1
    return ndimage.binary_fill_holes(np.isin(lab_, keep))


def boundary(mask: np.ndarray) -> np.ndarray:
    from scipy import ndimage
    return mask & ~ndimage.binary_erosion(mask)


def edges(img: Image.Image) -> np.ndarray:
    from skimage.feature import canny
    a = np.asarray(img.convert("RGB"), np.float32) / 255.0
    return np.logical_or.reduce([canny(a[..., c], sigma=1.5, low_threshold=0.03, high_threshold=0.08) for c in range(3)])


def marks(img: Image.Image) -> np.ndarray:
    """紙でない画素（暗い線と、色鉛筆の青い線の両方）"""
    a = np.asarray(img.convert("RGB"), np.int16)
    light = a.mean(axis=2)
    chroma = a.max(axis=2) - a.min(axis=2)
    return (light < 235) | (chroma > 40)


def ink(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("L")) < 200


def dist_to(mask: np.ndarray) -> np.ndarray:
    from scipy.ndimage import distance_transform_edt
    if not mask.any():
        return np.full(mask.shape, float(max(mask.shape)))
    return distance_transform_edt(~mask)


def skeleton(mask: np.ndarray) -> np.ndarray:
    from skimage.morphology import skeletonize
    return skeletonize(mask)


def _points(stroke):
    return [(float(p[0]), float(p[1])) for p in stroke.get("points") or ()]


def wobble(strokes) -> float:
    """折れ線の長さ ÷ 5 点の移動平均でならした折れ線の長さ − 1 の中央値（手の揺れ・ギザギザ）"""
    vals = []
    for s in strokes or ():
        pts = np.asarray(_points(s))
        if len(pts) < 7:
            continue
        k = np.ones(5) / 5
        sm = np.stack([np.convolve(pts[:, i], k, mode="valid") for i in (0, 1)], axis=1)
        raw = np.linalg.norm(np.diff(pts[2:-2], axis=0), axis=1).sum()
        smooth = np.linalg.norm(np.diff(sm, axis=0), axis=1).sum()
        if smooth > 1:
            vals.append(raw / smooth - 1)
    return float(np.median(vals)) if vals else 0.0


def taper(strokes) -> float | None:
    """入り抜きのあるストロークの割合: 始めと終わりの 15% の筆圧が、中ほどの一番強い所の 8 割より弱い物"""
    n = got = 0
    for s in strokes or ():
        p = [float(q[2]) for q in s.get("points") or () if len(q) > 2]
        if len(p) < 7:
            continue
        n += 1
        k = max(1, len(p) * 15 // 100)
        mid = max(p[k:-k] or p)
        got += max(p[:k]) < 0.8 * mid and max(p[-k:]) < 0.8 * mid
    return round(got / n, 4) if n else None


# ---- 工程ごとの物差し -----------------------------------------------------

def measure_rough(img, ref, fig, u):
    m = marks(img.resize(ref.size))
    d = 0.02 * u
    near = dist_to(m) <= d
    b = boundary(fig)
    out = dist_to(fig) > d
    return {"cover": round(float((near & b).sum() / max(1, b.sum())), 4),
            "extra": round(float((m & out).sum() / max(1, m.sum())), 4)}


def measure_atari(img, strokes, ref, fig, u):
    m = marks(img.resize(ref.size))
    d = 0.02 * u
    near_fig = dist_to(fig) <= d
    b = boundary(fig)
    stray = 0
    h, w = fig.shape
    for s in strokes or ():
        pts = _points(s)
        if not pts:
            continue
        outside = sum(not near_fig[min(h - 1, max(0, round(y))), min(w - 1, max(0, round(x)))] for x, y in pts)
        stray += outside * 2 > len(pts)
    return {"hit": round(float((m & near_fig).sum() / max(1, m.sum())), 4),
            "cover": round(float(((dist_to(m) <= 2 * d) & b).sum() / max(1, b.sum())), 4),
            "stray": int(stray)}


def measure_line(img, strokes, ref, fig, ref_edges, u):
    from tests import line_layer_measure as lm
    img = img.resize(ref.size)
    m = ink(img)
    sk = skeleton(m)
    core = float(dist_to(ref_edges)[sk].mean()) if sk.any() else float(u)
    b = boundary(fig)
    gap = float(((dist_to(m) > 0.01 * u) & b).sum() / max(1, b.sum()))
    p = lm.pieces(img)
    n = len(strokes or ())
    return {"core_px": round(core, 2), "off": round(lm.off_contour(img, ref), 4),
            "doubled": round(lm.doubled(strokes, img.size) / n, 4) if n else 0.0,
            "gap": round(gap, 4), "wobble": round(wobble(strokes), 4),
            "fragments": round(p["fragments"] / p["pieces"], 4) if p["pieces"] else 0.0}


def measure_clean(img, strokes, line_img, ref, u):
    from scipy.ndimage import distance_transform_edt
    from tests import line_layer_measure as lm
    from atelier.paint.stroke_render import render

    img = img.resize(ref.size)
    m = ink(img)
    sk = skeleton(m)
    line = ink(line_img.resize(ref.size)) if line_img is not None else np.zeros_like(m)
    drift = float(dist_to(line)[sk].mean()) if sk.any() and line.any() else float(u)
    width = (distance_transform_edt(m) * 2)[sk]
    cv = float(width.std() / width.mean()) if width.size and width.mean() > 0 else 0.0
    levels = 0
    if width.size:
        counts = np.bincount(np.clip(np.round(width).astype(int), 0, 64))
        levels = int((counts >= 0.05 * width.size).sum())
    shade = [s for s in strokes or () if any(k in str(s.get("what") or "") for k in SHADE_WORDS)]
    shade_px = int((ink(render(shade, ref.size)) & m).sum()) if shade else 0
    t = taper(strokes)
    return {"drift_px": round(drift, 2),
            "covered": round(lm.covered(line_img.resize(ref.size), img), 4) if line_img is not None else 0.0,
            "weight_cv": round(cv, 4), "levels": levels, "taper": t if t is not None else 0.0,
            "shade_px": shade_px}


def measure_paint(img, ref, fig, ref_edges, repaint):
    from skimage.color import deltaE_cie76, rgb2lab
    from scipy import ndimage

    a = rgb2lab(np.asarray(img.convert("RGB").resize(ref.size), np.float32) / 255.0)
    r = rgb2lab(np.asarray(ref.convert("RGB"), np.float32) / 255.0)
    de = deltaE_cie76(a, r)
    wrong = de > 20
    inside = fig
    outside = ~ndimage.binary_dilation(fig, iterations=3)
    paper_a = (a[..., 0] > 95) & (np.hypot(a[..., 1], a[..., 2]) < 5)
    paper_r = (r[..., 0] > 95) & (np.hypot(r[..., 1], r[..., 2]) < 5)
    paint_edges = edges(img.resize(ref.size)) & inside
    stray_edges = paint_edges & (dist_to(ref_edges) > 3)
    return {"diff_px": int((wrong & inside).sum()),
            "diff": round(float((wrong & inside).sum() / max(1, inside.sum())), 4),
            "unpainted": round(float((paper_a & ~paper_r & inside).sum() / max(1, (inside & ~paper_r).sum())), 4),
            "overflow": round(float((wrong & outside).sum() / max(1, outside.sum())), 4),
            "seam": round(float(stray_edges.sum() / max(1, paint_edges.sum())), 4),
            "repaint": int(repaint)}


def score(metrics: dict, u: int) -> float:
    vals = [max(0.0, min(1.0, GOODNESS[k](v, u))) for k, v in metrics.items() if k in GOODNESS and v is not None]
    return round(100 * sum(vals) / len(vals), 1) if vals else 0.0


# ---- 偽の模型で流す -------------------------------------------------------

class FakePainter:
    """手本をそのまま返す偽の模型（言葉も種も見ない。工程の仕組みだけを測るため）"""
    model = "fake"

    def __init__(self, ref):
        self.ref = ref

    def paint(self, *_a, **_k):
        return self.ref.copy()


def run_pro(ref, prompt) -> dict:
    """{レイヤー: {"image", "strokes", "frames"}}。窓へ渡る工程の絵（on_preview）をレイヤーごとに最後の 1 枚まで取る"""
    from atelier.ai import phases
    from tests.test_phase_tools import Clean

    layers: dict = {}

    def preview(img):
        tag = img.info.get(phases.PHASE_TAG) or {}
        lay = tag.get("layer")
        row = layers.setdefault(lay, {"frames": 0})
        row.update(image=img.copy(), strokes=list(tag.get("strokes") or []), phase=tag.get("phase"))
        row["frames"] += 1

    with TemporaryDirectory() as folder:
        got = phases.draw(FakePainter(ref), prompt, SEED, ref.size, Path(folder), checks=Clean, only_draw=True,
                          prefer_quality=True, original_request=prompt, on_preview=preview)
    backs = got.get("backs") or 0
    if "塗り" in layers:
        layers["塗り"]["repaint"] = layers["塗り"]["frames"] - 1 + (backs if isinstance(backs, int) else 0)
    return layers


def run_plus(ref, prompt) -> dict:
    from atelier.ai import plus_pipeline as pp

    layers: dict = {}

    def stage(img, row):
        lay = (row.get("numbers") or {}).get("display_layer")
        if not lay:
            return
        r = layers.setdefault(lay, {"frames": 0})
        r.update(image=img.copy(), strokes=list(row.get("drawing_strokes") or []), phase=row.get("phase"))
        r["frames"] += 1

    with TemporaryDirectory() as folder:
        pp.run(FakePainter(ref), prompt, SEED, ref.size, Path(folder), be_inspected=lambda *_a: pp.Inspection(), on_stage=stage)
    if "塗り" in layers:
        layers["塗り"]["repaint"] = layers["塗り"]["frames"] - 1
    return layers


def measure(layers: dict, ref, fig, ref_edges) -> dict:
    u = min(ref.size)
    out = {}
    for phase in PHASES:
        row = layers.get(phase)
        if row is None or row.get("image") is None:
            out[phase] = None   # この形では描かない工程（Plus のラフ画・アタリ）
            continue
        img, strokes = row["image"], row.get("strokes")
        if phase == "ラフ画":
            m = measure_rough(img, ref, fig, u)
        elif phase == "アタリ":
            m = measure_atari(img, strokes, ref, fig, u)
        elif phase == "線画":
            m = measure_line(img, strokes, ref, fig, ref_edges, u)
        elif phase == "清書":
            line = layers.get("線画", {}).get("image")
            m = measure_clean(img, strokes, line, ref, u)
        else:
            m = measure_paint(img, ref, fig, ref_edges, row.get("repaint", 0))
        out[phase] = {"metrics": m, "score": score(m, u), "strokes": len(strokes or ())}
    return out


def run(modes, samples, out: Path, keep_images: bool) -> dict:
    result = {"when": time.strftime("%Y-%m-%d %H:%M JST", time.gmtime(time.time() + 9 * 3600)),
              "version": (ROOT / "VERSION").read_text(encoding="utf-8").strip() if (ROOT / "VERSION").exists() else "",
              "seed": SEED, "runs": {}}
    for name, path, prompt in samples:
        ref = Image.open(ROOT / path).convert("RGB")
        fig, ref_edges = figure_mask(ref), edges(ref)
        for mode in modes:
            began = time.perf_counter()
            layers = (run_pro if mode == "pro" else run_plus)(ref, prompt)
            got = measure(layers, ref, fig, ref_edges)
            result["runs"].setdefault(mode, {})[name] = {"size": list(ref.size), "seconds": round(time.perf_counter() - began, 1),
                                                         "phases": got}
            if keep_images:
                folder = out / "images" / mode / name
                folder.mkdir(parents=True, exist_ok=True)
                for lay, row in layers.items():
                    if lay and row.get("image") is not None:
                        row["image"].save(folder / f"{lay}.png")
            print(f"{mode} {name}: " + "  ".join(f"{p} {g['score'] if g else '-'}" for p, g in got.items()), flush=True)
    result["summary"] = summarize(result)
    return result


def summarize(result) -> dict:
    """形ごと・工程ごとの点（手本の平均）と、物差しごとの平均"""
    out = {}
    for mode, runs in result["runs"].items():
        for phase in PHASES:
            rows = [r["phases"][phase] for r in runs.values() if r["phases"].get(phase)]
            if not rows:
                out.setdefault(mode, {})[phase] = None
                continue
            keys = rows[0]["metrics"].keys()
            out.setdefault(mode, {})[phase] = {
                "score": round(sum(r["score"] for r in rows) / len(rows), 1),
                "metrics": {k: round(sum(r["metrics"][k] for r in rows) / len(rows), 4) for k in keys}}
    return out


def compare(now: dict, before: dict | None) -> list:
    """下がった所: 工程の点が 0.5 より下がった物と、物差しが悪い向きへ 2% より動いた物"""
    if not before:
        return []
    # 前回の数字は、今回流した形と手本だけで平均し直す（手本の数を絞った回を、3 枚の平均と比べない）
    same = {"runs": {m: {n: r for n, r in (before.get("runs") or {}).get(m, {}).items() if n in runs}
                     for m, runs in now["runs"].items()}}
    then = summarize(same)
    drops = []
    for mode, phases_ in now["summary"].items():
        for phase, row in phases_.items():
            old = (then.get(mode) or {}).get(phase)
            if not row or not old:
                continue
            if row["score"] < old["score"] - 0.5:
                drops.append({"mode": mode, "phase": phase, "what": "点", "before": old["score"], "now": row["score"]})
            for k, v in row["metrics"].items():
                o = old["metrics"].get(k)
                if o is None:
                    continue
                worse = (v < o) if k in HIGHER_IS_BETTER else (v > o)
                if worse and abs(v - o) > max(0.02 * abs(o), 1e-3):
                    drops.append({"mode": mode, "phase": phase, "what": k, "before": o, "now": v})
    return drops


def table(result: dict, drops: list) -> str:
    lines = [f"測った日時: {result['when']}　版: {result['version']}　種: {result['seed']}", "",
             "| 形 | 工程 | 点 | 物差し（手本の平均） |", "|---|---|---|---|"]
    for mode, phases_ in result["summary"].items():
        for phase, row in phases_.items():
            if not row:
                lines.append(f"| {mode} | {phase} | - | この形では描かない |")
                continue
            m = "、".join(f"{k} {v}" for k, v in row["metrics"].items())
            lines.append(f"| {mode} | {phase} | {row['score']} | {m} |")
    lowest = [(row["score"], mode, phase) for mode, p in result["summary"].items() for phase, row in p.items() if row]
    if lowest:
        s, mode, phase = min(lowest)
        lines += ["", f"一番低い工程: {mode} の {phase}（{s} 点）"]
    lines += ["", "前回から下がった所:"]
    lines += [f"- {d['mode']} の {d['phase']}: {d['what']} {d['before']} → {d['now']}" for d in drops] or ["- ありません"]
    lines += ["", "| 形 | 手本 | " + " | ".join(PHASES) + " | 秒 |", "|---|---|" + "---|" * (len(PHASES) + 1)]
    for mode, runs in result["runs"].items():
        for name, r in runs.items():
            cells = [str(r["phases"][p]["score"]) if r["phases"].get(p) else "-" for p in PHASES]
            lines.append(f"| {mode} | {name} | " + " | ".join(cells) + f" | {r['seconds']} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--modes", default="pro,plus")
    ap.add_argument("--samples", type=int, default=len(SAMPLES))
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--previous", type=Path, default=BASELINE)
    ap.add_argument("--save", action="store_true", help="docs/knowledge/phase-accuracy.json と .md を今の数字で書き直す")
    ap.add_argument("--images", action="store_true", help="工程ごとのレイヤーの絵を --out/images に残す")
    a = ap.parse_args(argv)
    modes = [m for m in a.modes.split(",") if m in MODES]
    result = run(modes, SAMPLES[:a.samples], a.out, a.images)
    before = json.loads(a.previous.read_text(encoding="utf-8")) if a.previous.exists() else None
    drops = compare(result, before)
    result["drops"] = drops
    text = table(result, drops)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "phase-accuracy.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    (a.out / "phase-accuracy.md").write_text(text, encoding="utf-8")
    if a.save:
        saved = dict(result, drops=[])
        BASELINE.write_text(json.dumps(saved, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(text)
    return 1 if drops else 0


if __name__ == "__main__":
    sys.exit(main())
