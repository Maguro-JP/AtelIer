"""仕上げの前の高画質の描き込みを、本物の回の原画に 1 回描き、採否に使う読みを全部残す（確かめ用。main には入れない）。"""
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


def share(take, box):
    x0, y0, x1, y1 = (int(v) for v in box)
    part = take[max(0, y0):y1, max(0, x0):x1]
    return round(float(part.mean()), 3) if part.size else 0.0


def say(name, value):
    print(name, json.dumps(value, ensure_ascii=False, default=float), flush=True)


def main(out: Path) -> None:
    from atelier.ai import phase_dirt, phases, source_polish, upscale
    from atelier.ai import phase_tools as pt
    from atelier.ai.engine import Painter
    from atelier.person import hand_check
    out.mkdir(parents=True, exist_ok=True)
    hand_check.ensure_models(True)
    upscale.fetch()
    prompt, checks = os.environ["BENCH_PROMPT"], phases.Checks
    old = Image.open(Path(__file__).resolve().parents[2] / "library" / "handtries" / "source-p03.png").convert("RGB")
    painter = Painter(os.environ["BENCH_MODEL"], steps=int(os.environ["TRY_STEPS"]))
    t = time.perf_counter()
    drawn = painter.redraw(prompt, 7 + 389, old, Image.new("L", old.size, 255), strength=phases.POLISH, clean=True,
                           sharp=True).convert("RGB")
    drawn.save(out / "drawn.png")
    say("DRAWN", [round(time.perf_counter() - t), drawn.size])
    new = phases.keep_base_color(old, drawn.resize(old.size) if drawn.size != old.size else drawn)
    new.save(out / "new.png")
    was_request = checks.request(old, prompt)
    tags = was_request.get("read")
    say("TAGS", sorted(tags or []))
    was, was_points = checks.hands(old, prompt, tags=tags), checks.points(old)["points"]
    face = pt.face_box(was_points)
    say("WAS", [was.get("readable"), brief(was), was.get("bad")])
    say("POINTS", {k: [round(float(v), 1) for v in was_points[k][:2]] for k in ("left_eye", "right_eye", "nose") if k in was_points})
    say("FACE", face)
    take, coarser = source_polish.finer_area(old, new, pt.parts(old))
    say("TAKE", [round(float(take.mean()), 3), coarser])
    left, bad = [], []
    for i in range(10):
        pic = source_polish.compose(old, new, take)
        pic.save(out / f"pic{i + 1}.png")
        now, now_points = checks.hands(pic, prompt, tags=tags), checks.points(pic)["points"]
        say(f"NOW{i + 1}", [now.get("readable"), brief(now), now.get("bad")])
        bad = phases.broken_parts(was, now, None)
        say("BROKEN", [(b, k, share(take, b)) for b, k in bad])
        gains = []
        for h in was.get("hands") or []:
            if h.get("box") and h.get("seen", True):
                got = checks.hand_change(old, pic, [tuple(h["box"])])
                gains.append([tuple(int(v) for v in h["box"]), got.get("gains") if got.get("readable") else got.get("reason")])
                if got.get("readable") and any(g is not None and g < -1 for g in got["gains"]) and (tuple(h["box"]), "hand") not in bad:
                    bad.append((tuple(h["box"]), "hand"))
        same = phases._same_face(was_points, now_points)
        say("GAINS", gains)
        say("SAME_FACE", [same, {k: [round(float(v), 1) for v in now_points[k][:2]] for k in ("left_eye", "right_eye", "nose")
                                if k in now_points}])
        if face is not None and not same and not any(k == "face" for _b, k in bad):
            bad.append((tuple(face), "face"))
        fresh = [b for b in bad if b not in left]
        say("BAD", [bad, fresh])
        if not bad or not fresh or not take.any():
            break
        left += fresh
        take = source_polish.apart(take & (np.asarray(phases._mask(old.size, fresh)) == 0))
        say("RESTORED", [(b, k, share(take, b)) for b, k in fresh])
    Image.fromarray(take.astype(np.uint8) * 255).save(out / "take.png")
    now_request = checks.request(pic, prompt)
    say("REQUEST", [was_request.get("readable"), was_request.get("missing"), now_request.get("readable"), now_request.get("missing")])
    say("SPOTS", phase_dirt.loose_spots_added(old, pic))
    say("END", {"bad": bad, "left": left, "take": round(float(take.mean()), 3)})


if __name__ == "__main__":
    main(Path(sys.argv[1]))
