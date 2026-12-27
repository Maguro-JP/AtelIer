"""元の絵を広げ、崩れた手と目だけを直す形（hand_mend.py）を、本物の模型で確かめる台。

  python -m atelier.dev.mend_bench 出力の置き場
  環境変数: BENCH_SUBJECT・BENCH_SEED・BENCH_SIZE・BENCH_STEPS は base_bench と同じ。
            BENCH_BASE（前の回が描いた元の絵。あれば描き直さない）、
            BENCH_TRIES（手の番号:強さ:種の足し:言葉 を ; でつなぐ。あれば、直す手を選ばずにその描き直しだけをする。
            無ければ、直す手を選び、良くなった手だけを使って最後まで通す）
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path


def tries(kit, base, big, prompt, seed, asked: str, out: Path) -> int:
    """頼まれた描き直しを 1 つずつ描いて残す。強さや言葉の効き方を見るための物で、良い物を選ぶ形ではない"""
    from PIL import Image
    from atelier.dev import base_bench, hand_mend
    hands, points = hand_mend.look(base), hand_mend.body_of(base)
    print("HANDS", json.dumps([h.told() for h in hands], ensure_ascii=False), flush=True)
    print("POINTS", json.dumps({a: [round(float(v), 1) for v in p[:2]] for a, p in points.items() if p is not None}), hand_mend.unseen(points, hands), flush=True)
    labels, failed, rows = hand_mend.labels_of(base), 0, []
    if labels is not None:
        Image.fromarray(labels).save(out / "labels.png")
    for one in asked.split(";"):
        try:
            number, strength, more, words = one.strip().split(":")
            hand, name = hands[int(number)], one.strip().replace(":", "_")
            grid, mine = hand_mend.area(base, hand, big.size, labels)
            with base_bench.Peak() as took:
                raw, made = hand_mend.paint(big, grid, mine, float(strength), hand_mend.asked(words, prompt), seed + int(more), kit.large)
            raw.save(out / f"raw-{name}.png")
            made.save(out / f"try-{name}.png")
            rows.append({"name": name, "seconds": took.seconds, "peak_gb": round(took.top, 2), "after": [h.told() for h in hand_mend.look(made)]})
            print("TRY", json.dumps(rows[-1], ensure_ascii=False), flush=True)
        except Exception:   # noqa: BLE001  1 つが落ちても、残りを描く
            traceback.print_exc()
            failed += 1
        (out / "tries.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if failed else 0


def eyes(base, big):
    """左右の瞳の色が大きく違うときだけ、片方の色合いへそろえた絵と、比べた数"""
    from atelier.ai import phases
    from atelier.dev import iris_color
    points, k = phases.Checks.points(base)["points"], big.width / base.width
    if not (points.get("left_eye") is not None and points.get("right_eye") is not None):
        return big, None
    left, right = ([float(v) * k for v in points[s][:2]] for s in ("left_eye", "right_eye"))
    got = iris_color.compare(big, left, right)
    if not got or not got["bad"]:
        return big, got and {"diff": got["diff"], "evened": 0}
    done, changed = iris_color.even(big, got["irises"])
    after = iris_color.compare(done, left, right)
    if not changed or not after or after["diff"] >= got["diff"]:
        return big, {"diff": got["diff"], "evened": 0}
    return done, {"diff": got["diff"], "after": after["diff"], "evened": changed}


def iris_area(base, big, got):
    """瞳の色をそろえるときに、変えてよい所（両目の瞳の楕円）。そろえていなければ空"""
    import numpy as np
    from atelier.ai import phases
    from atelier.dev import iris_shape
    out = np.zeros((big.height, big.width), bool)
    if got and got["evened"]:
        points, k = phases.Checks.points(base)["points"], big.width / base.width
        for iris in iris_shape.irises(big, *([float(v) * k for v in points[s][:2]] for s in ("left_eye", "right_eye"))):
            weight, (x0, y0, x1, y1) = iris_shape.cover(big, iris)
            out[y0:y1, x0:x1] |= weight > 0
    return out


def whole(kit, base, big, prompt, seed, out: Path) -> int:
    """最後まで通す形。崩れた手だけを描き直し、瞳の色をそろえる。直さなかった所は 1 画素も変えない"""
    import numpy as np
    from PIL import Image
    from atelier.dev import base_bench, hand_mend
    marks, changed = {}, np.zeros((big.height, big.width), bool)

    def note(number, turn, made, row, where):
        made.save(out / f"hand{number}-try{turn}.png")
        Image.fromarray(where).save(out / f"hand{number}-mask{turn}.png")
        if not row["tries"][-1]["no"]:      # 使った描き直しの囲みだけを、変えてよい所に足す
            changed[where] = True
        print("TRY", json.dumps(row["tries"][-1], ensure_ascii=False, default=float), flush=True)

    if "no humans" in prompt:      # 猫の足を手と、模様を目と読むので、人のいない頼みでは見ない
        big.save(out / "mended.png")
        (out / "mend.json").write_text(json.dumps({"hands": [], "eyes": None, "left": [], "unread": []}), encoding="utf-8")
        return 0
    with base_bench.Peak() as took:
        done, marks["hands"] = hand_mend.mend(base, big, prompt, seed, kit.large, note)
    try:
        mended = done
        done, marks["eyes"] = eyes(base, done)
        changed |= iris_area(base, mended, marks["eyes"])
    except Exception:   # noqa: BLE001  瞳が読めなくても、直した手は残す
        traceback.print_exc()
        marks["eyes"] = "読めない"
    missing = []
    if marks["hands"]:
        seen, points = hand_mend.look(base), hand_mend.body_of(base)
        missing = hand_mend.unseen(points, seen + hand_mend.lost(base, points, seen, hand_mend.labels_of(base)))
    done.save(out / "mended.png")
    Image.fromarray(changed).save(out / "mask.png")
    moved = (np.asarray(done.convert("RGB")) != np.asarray(big.convert("RGB"))).any(2)
    marks.update(changed=int(moved.sum()), outside=int((moved & ~changed).sum()), unread=hand_mend.unread(marks["hands"], missing))
    marks.update(seconds=took.seconds, peak_gb=round(took.top, 2), left=hand_mend.left(marks["hands"]))
    (out / "mend.json").write_text(json.dumps(marks, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print("MEND", json.dumps(marks, ensure_ascii=False, default=float), flush=True)
    return 0


def run(out: Path, maker=None) -> int:
    from PIL import Image
    from atelier.dev import base_bench, clean_enlarge
    out.mkdir(parents=True, exist_ok=True)
    size, prompt = base_bench.SUBJECTS[os.environ.get("BENCH_SUBJECT") or "wave"]
    if os.environ.get("BENCH_SIZE"):
        size = tuple(int(v) for v in os.environ["BENCH_SIZE"].split("x"))
    seed, steps = int(os.environ.get("BENCH_SEED") or 7), int(os.environ.get("BENCH_STEPS") or 40)
    kit = (maker or (base_bench.Fake if os.environ.get("BENCH_FAKE") == "1" else base_bench.Real))(steps)
    given = os.environ.get("BENCH_BASE")
    with base_bench.Peak() as took:
        base = Image.open(given).convert("RGB") if given else kit.base(prompt, seed, size)
    base.save(out / "base.png")
    print("BASE", json.dumps({"given": bool(given), "seconds": took.seconds, "peak_gb": round(took.top, 2)}), flush=True)
    big = clean_enlarge.enlarge(base)
    big.save(out / "plain.png")
    if os.environ.get("BENCH_TRIES"):
        return tries(kit, base, big, prompt, seed, os.environ["BENCH_TRIES"], out)
    return whole(kit, base, big, prompt, seed, out)


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1])))
