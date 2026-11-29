"""数え間違いが目か頭かを分け、1 本ずつ数える形で直ったかを測る。Actions の count-check で動かす。

A. 合成の絵（点・線・棒・単純な手）を、大きさ・拡大・ぼかしを変えて一度に数えさせる。単純な絵でも間違えるなら目の問題、
   単純な絵は数えられて手だけ間違えるなら頭の問題
B. 単純な手を、1 本ずつ確かめる形（候補に番号を振って 1 本ずつ）で数えさせる
C. 本物の手の見本（library/handqc/labels.json の fingers）を、前（一度に数える）と後（1 本ずつ＋画素の数えと比べ、
   食い違えば拡大して数え直し、それでも食い違えば判らない）で数える
表は TABLE の行と count.json に出す。

  python -m atelier.bench.count_bench 出力の置き場
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

CONDS = (("小さい絵 96", 96, False, 0.0), ("小さい絵を拡大", 96, True, 0.0), ("大きい絵 448", 448, False, 0.0), ("ぼかし", 448, False, 3.0))
WHAT = {"dots": "dots", "lines": "lines", "bars": "bars", "hand": "fingers (including the thumb)"}


def cond_image(kind, n, size, zoom, blur):
    from PIL import Image
    from atelier.bench.count_probes import probe
    im = probe(kind, n, size=size, blur=blur)
    return im.resize((448, 448), Image.LANCZOS) if zoom else im


def run(out: Path):
    from PIL import Image
    from atelier.ai import finger_count as fc, thinker
    from atelier.bench.count_probes import KINDS, COUNTS
    out.mkdir(parents=True, exist_ok=True)
    v = thinker.Vision()
    if not v.ready():
        raise SystemExit(f"画像を読む模型が揃いません: {v.model} {v.mmproj} {v.cli}")
    res = {"A": {}, "B": {}, "C": []}
    t0 = time.perf_counter()
    for name, size, zoom, blur in CONDS:
        for kind in KINDS:
            ok = 0
            for n in COUNTS:
                im = cond_image(kind, n, size, zoom, blur)
                got = fc.direct_count(v, im, WHAT[kind])
                ok += got == n
                print("A " + json.dumps({"cond": name, "kind": kind, "n": n, "got": got}, ensure_ascii=False), flush=True)
            res["A"][f"{name}|{kind}"] = [ok, len(COUNTS)]
            print(f"TABLE A 一度に数える {name} {kind} {ok}/{len(COUNTS)}", flush=True)
        ok = 0
        for n in COUNTS:
            im = cond_image("hand", n, size, zoom, blur)
            got = fc.stepwise_count(v, im)
            ok += got == n
            print("B " + json.dumps({"cond": name, "n": n, "got": got, "tips": len(fc.tips(im))}, ensure_ascii=False), flush=True)
        res["B"][name] = [ok, len(COUNTS)]
        print(f"TABLE B 1 本ずつ {name} hand {ok}/{len(COUNTS)}", flush=True)
        (out / "count.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    root = Path(__file__).resolve().parents[2] / "library" / "handqc"
    labels = json.loads((root / "labels.json").read_text(encoding="utf-8"))["hands"]
    from atelier.qc import parts
    print("PARTS 取れなかった部品", parts.fetch(only={"parts", "pose", "hands"}), flush=True)
    from atelier.qc import hand_check
    for k, hands in labels.items():
        f = next((p for p in (root / f"{k}.png", root / f"{k}.jpg") if p.exists()), None)
        if f is None:
            continue
        im = Image.open(f).convert("RGB")
        arms = fc.arm_seg(im)   # 部位分けは 1 枚につき 1 回
        kp = hand_check._keypoints(im)
        wrists = [(kp[f"{s}_wrist"], kp.get(f"{s}_elbow")) for s in ("left", "right") if f"{s}_wrist" in kp]
        for i, h in enumerate(hands):
            if "fingers" not in h:
                continue
            crop = thinker.zoom(im, h["box"])
            seg = None if arms is None else fc.crop_mask(fc.cut_at_wrist(arms, h["box"], wrists), h["box"], crop.size, thinker.MARGIN)
            lm = fc.landmark_tips(crop)
            before = fc.direct_count(v, crop, WHAT["hand"])
            after = fc.count_fingers(v, crop, seg, lm)
            row = {"id": f"{k}#{i}", "truth": h["fingers"], "judge": h["judge"], "before": before, "color": fc.pixel_count(crop),
                   "seg": None if seg is None else fc.pixel_count(crop, seg), "landmarks": lm is not None, **after}
            res["C"].append(row)
            print("C " + json.dumps(row, ensure_ascii=False), flush=True)
            (out / "count.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    c = res["C"]
    n = len(c)
    b_ok = sum(r["before"] == r["truth"] for r in c)
    a_ok = sum(r["count"] == r["truth"] for r in c)
    a_unk = sum(r["count"] == "unknown" for r in c)
    a_bad = n - a_ok - a_unk
    px_ok = sum(r["pixel"] == r["truth"] for r in c)
    color_ok = sum(r["color"] == r["truth"] for r in c)
    seg_ok = sum(r["seg"] == r["truth"] for r in c)
    seg_n = sum(r["seg"] is not None for r in c)
    print(f"TABLE C 画素の数え: 色で取る 正しい {color_ok}/{n}、部位分けで取る 正しい {seg_ok}/{n}（部位分けが読めた {seg_n}）、"
          f"手の点の模型で番号 {sum(r['landmarks'] for r in c)}/{n}", flush=True)
    th_ok = sum(r["thinker"] == r["truth"] for r in c)
    print(f"TABLE C 本物の手 {n} 本: 前（一度に数える）正しい {b_ok}、後（2 つで比べる）正しい {a_ok}・判らない {a_unk}・"
          f"間違い {a_bad}、画素だけ正しい {px_ok}、1 本ずつだけ正しい {th_ok}、{round(time.perf_counter() - t0)} 秒", flush=True)
    return res


if __name__ == "__main__":
    run(Path(sys.argv[1] if len(sys.argv) > 1 else "count-out"))
