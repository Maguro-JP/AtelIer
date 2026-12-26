"""元の絵を広げ、崩れた手と目だけを直す形（hand_mend.py）を、本物の模型で確かめる台。

  python -m atelier.dev.mend_bench 出力の置き場
  環境変数: BENCH_SUBJECT・BENCH_SEED・BENCH_SIZE・BENCH_STEPS は base_bench と同じ。
            BENCH_BASE（前の回が描いた元の絵。あれば描き直さない）、
            BENCH_TRIES（手の番号:強さ:種の足し:言葉 を ; でつなぐ。あれば、直す手を選ばずにその描き直しだけをする）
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
    from atelier.dev import base_bench, base_quality as bq, hand_mend
    hands = hand_mend.look(base)
    print("HANDS", json.dumps([h.told() for h in hands], ensure_ascii=False), flush=True)
    labels, k, failed, rows = hand_mend.labels_of(base), big.width / base.width, 0, []
    if labels is not None:
        Image.fromarray(labels).save(out / "labels.png")
    for one in asked.split(";"):
        try:
            number, strength, more, words = one.strip().split(":")
            hand = hands[int(number)]
            grid, mine = hand_mend.area(base, hand, big.size, labels)
            grid = grid * float(strength)
            with base_bench.Peak() as took:
                drawn = bq.inside(kit.large(hand_mend.asked(words, prompt), seed + int(more), big, grid), big, grid)
            name = one.strip().replace(":", "_")
            drawn.save(out / f"raw-{name}.png")
            drawn = hand_mend.only_hand(drawn, big, grid, mine)
            drawn.save(out / f"try-{name}.png")
            rows.append({"name": name, "seconds": took.seconds, "peak_gb": round(took.top, 2),
                         "gain": hand_mend.gain(big, drawn, hand.grown(k)), "after": [h.told() for h in hand_mend.look(drawn)]})
            print("TRY", json.dumps(rows[-1], ensure_ascii=False), flush=True)
        except Exception:   # noqa: BLE001  1 つが落ちても、残りを描く
            traceback.print_exc()
            failed += 1
        (out / "tries.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if failed else 0


def run(out: Path, maker=None) -> int:
    from PIL import Image
    from atelier.dev import base_bench, base_quality as bq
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
    big = bq.enlarge(base)
    big.save(out / "plain.png")
    if os.environ.get("BENCH_TRIES"):
        return tries(kit, base, big, prompt, seed, os.environ["BENCH_TRIES"], out)
    raise SystemExit("BENCH_TRIES がありません")


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1])))
