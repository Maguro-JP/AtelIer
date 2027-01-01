"""仕上げの前の高画質の描き込みを、本物の回の原画に 1 回描き、採否に使う読みを全部残す（確かめ用。main には入れない）。
TRY_SCALE は広げる倍率の上限（auto は描き手に任せる）。TRY_LOAD=1 は、本物の回と同じに検品の模型を先に載せてから描く。"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image


def brief(res):
    return {k: [(tuple(int(v) for v in p["box"]), p.get("seen", True), p.get("bad")) for p in res.get(k) or [] if p.get("box")]
            for k in ("hands", "feet", "faces")}


def say(name, value):
    print(name, json.dumps(value, ensure_ascii=False, default=float), flush=True)


def main(out: Path) -> None:
    from huggingface_hub import snapshot_download
    from atelier.ai import memory_budget as mb
    from atelier.ai import phase_dirt, phases, source_polish, two_stage
    from atelier.ai import phase_tools as pt
    from atelier.ai.engine import Painter
    from atelier.files.paths import HUB
    from atelier.person import hand_check
    from atelier.qc import parts as qcparts
    from atelier.qc import request_check
    out.mkdir(parents=True, exist_ok=True)
    for fetch in (lambda: snapshot_download(two_stage.POSE, cache_dir=str(HUB), allow_patterns=dict(two_stage.PARTS)[two_stage.POSE]),
                  lambda: request_check._tagger(True), lambda: hand_check.ensure_models(True), lambda: hand_check.ensure_feet_model(True),
                  lambda: qcparts.fetch(only=["person", "parts"])):
        try:
            fetch()
        except Exception as e:   # noqa: BLE001
            say("FETCH_FAILED", repr(e))
    prompt, checks = os.environ["BENCH_PROMPT"], phases.Checks
    scale, load_first = os.environ.get("TRY_SCALE", "auto"), os.environ.get("TRY_LOAD", "0") == "1"
    old = Image.open(Path(__file__).resolve().parents[2] / "library" / "handtries" / "source-p03.png").convert("RGB")

    def read(img):
        req = checks.request(img, prompt)
        return req, req.get("read"), checks.hands(img, prompt, tags=req.get("read")), checks.points(img)["points"]

    def memory():
        return {"free": round(mb.budget().free_ram, 2), "rss": round(mb.rss_gb(), 2)}

    say("MEM_START", memory())
    if load_first:   # 本物の回は、線画までの検品で、検品の模型を全部載せたあとに描き込みを始める
        was_request, tags, was, was_points = read(old)
        parts = pt.parts(old)
        try:
            say("BODY", checks.body(old, prompt, tags=tags).get("bad"))
        except Exception as e:   # noqa: BLE001
            say("BODY_FAILED", repr(e))
        say("MEM_CHECKS", memory())
    painter = Painter(os.environ["BENCH_MODEL"], steps=int(os.environ["TRY_STEPS"]))
    painter.on_note = lambda msg: say("NOTE", msg)
    t = time.perf_counter()
    raw = painter.redraw(prompt, 7 + 389, old, Image.new("L", old.size, 255), strength=phases.POLISH, clean=True, sharp=True,
                         **({} if scale == "auto" else {"max_scale": float(scale)}))
    plan = getattr(painter, "redraw_plan", None)
    say("USED", {"seconds": round(time.perf_counter() - t), "scale": getattr(raw, "scale", None), "widened": getattr(raw, "widened", None),
                 "plan": None if plan is None else {"size": list(plan.size), "slicing": plan.slicing, "tiling": plan.tiling,
                                                   "preview": plan.preview, "ok": plan.ok}, **memory()})
    drawn = raw.convert("RGB")
    drawn.save(out / "drawn.png")
    new = phases.keep_base_color(old, drawn.resize(old.size) if drawn.size != old.size else drawn)
    if not load_first:
        was_request, tags, was, was_points = read(old)
        parts = pt.parts(old)
    say("TAGS", sorted(tags or []))
    face = pt.face_box(was_points)
    say("WAS", [was.get("readable"), brief(was), was.get("bad"), face])
    take, coarser = source_polish.finer_area(old, new, parts)
    say("TAKE", [round(float(take.mean()), 3), coarser])

    def worse_parts(pic, i):
        """製品の polish_take の worse_parts と同じ読み"""
        now = checks.hands(pic, prompt, tags=tags)
        say(f"NOW{i}", [now.get("readable"), brief(now), now.get("bad")])
        if was.get("readable") and not now.get("readable"):
            return None

        def told(box, kind):
            same = [n for n in now.get({"hand": "hands", "foot": "feet", "face": "faces"}[kind]) or []
                    if n.get("box") and phases._same_place(box, tuple(n["box"]))]
            return "、".join(dict.fromkeys(str(f) for n in same for f in n.get("bad") or [])) or "見つからなくなった"

        bad = [(box, kind, told(box, kind)) for box, kind in phases.broken_parts(was, now, None)]
        for h in was.get("hands") or []:
            box = tuple(h["box"]) if h.get("box") else None
            if box is None or not h.get("seen", True) or any(b == box and k == "hand" for b, k, _w in bad):
                continue
            got = checks.hand_change(old, pic, [box])
            gains = got.get("gains") if got.get("readable") else None
            say("GAINS", [[int(v) for v in box], gains if gains is not None else got.get("reason")])
            low = [g for g in gains or [] if g is not None and g < -1]
            if low:
                bad.append((box, "hand", f"元の手と見比べて、はっきり悪い（{min(low):.2f}）"))
        now_points = checks.points(pic)["points"]
        same = phases._same_face(was_points, now_points)
        moved = source_polish.moved(old, pic, face) if face is not None else None
        say("FACE_NOW", [same, moved, {k: [round(float(v), 1) for v in now_points[k][:2]] for k in ("left_eye", "right_eye", "nose")
                                       if k in now_points}])
        if face is not None and not any(k == "face" for _b, k, _w in bad) and not same and moved:
            bad.append((tuple(face), "face", "目と鼻の位置が動いた"))
        return bad

    reach, put_back, bad, pic = {}, [], [], old
    seen = 1 + sum(len(was.get(key) or []) for key in ("hands", "feet", "faces"))
    for again in range(seen * len(phases.POLISH_REACH) + 1):
        pic = source_polish.compose(old, new, take)
        bad = worse_parts(pic, again + 1)
        say("BAD", bad)
        if not bad or not take.any():
            break
        wider = [b for b in bad if reach.get(b[:2], -1) + 1 < len(phases.POLISH_REACH)]
        if not wider:
            break
        keep = np.zeros(take.shape, bool)
        for box, kind, told in wider:
            reach[(box, kind)] = reach.get((box, kind), -1) + 1
            put_back.append([kind, [int(v) for v in box], told, phases.POLISH_REACH[reach[(box, kind)]]])
            keep |= np.asarray(phases._mask(old.size, [(box, kind)], phases.POLISH_REACH[reach[(box, kind)]])) > 0
        take = source_polish.without(take, keep)
    pic.save(out / "pic.png")
    Image.fromarray(take.astype(np.uint8) * 255).save(out / "take.png")
    why = ("手・足・顔を読めない" if bad is None else "手・足・顔が崩れた" if bad else "" if take.any() else "細かくならない")
    now_request = checks.request(pic, prompt)
    _kept, gate, _numbers = phase_dirt.admit(old, pic, skip=("thin",))
    say("END", {"why": why, "put_back": put_back, "broken": bad, "take": round(float(take.mean()), 3),
                "spots": phase_dirt.loose_spots_added(old, pic), "thin": phase_dirt.thin_added(old, pic), "gate": list(gate),
                "request": [was_request.get("readable"), was_request.get("missing"), now_request.get("readable"), now_request.get("missing")],
                "diff": round(float(np.abs(np.asarray(old, np.float32) - np.asarray(pic, np.float32)).mean()), 2)})


if __name__ == "__main__":
    main(Path(sys.argv[1]))
