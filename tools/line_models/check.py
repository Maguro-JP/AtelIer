"""新しい Pro（Dev）の線の読みを、本物の重みと本物の入口で通す。GitHub Actions（.github/workflows/line-models.yml）で動かす。

開発の手元には描く部品（torch）が無いので、重みを取る所・sha256 の照合・網・線・全工程を、ここで通して確かめる。
網を使えなかったとき、線がほとんど出なかったとき、重ねた絵が元の絵と違うときは落とす。

使い方: python check.py 出す先 絵…
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

from atelier.dev.pro_flow import read_lines, read_parts, stages


def main(out, *pictures):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    spent = []

    def timed(*a, **k):
        t = time.perf_counter()
        got = real(*a, **k)
        spent.append(round(time.perf_counter() - t, 1))
        return got
    real, read_lines.read = read_lines.read, timed
    for path in map(Path, pictures):
        base = Image.open(path).convert("RGB")
        base.thumbnail((1024, 1024))
        parts = read_parts.read(base)
        lacking = []
        t = time.perf_counter()
        got = stages.build(base, points=parts.points, labels=parts.labels, boxes=parts.boxes, person=bool(parts.person), lacking=lacking)
        note = {"絵": path.name, "大きさ": base.size, "線を読む秒": spent[-1], "全工程の秒": round(time.perf_counter() - t, 1),
                "線画と清書の本数": [len(got[3].strokes), len(got[4].strokes)], "欠けた物": lacking}
        print(json.dumps(note, ensure_ascii=False), flush=True)
        for k in (2, 3, 4):
            got[k].seen.save(out / f"{path.stem}-{k + 1}-{got[k].name}.png")
        base.save(out / f"{path.stem}-0.png")
        gap = int(np.abs(np.asarray(got[-1].seen).astype(int) - np.asarray(base)).max())
        if lacking or len(got[4].strokes) < 30 or gap:
            raise SystemExit(f"{path.name}: 欠けた物 {lacking}、清書 {len(got[4].strokes)} 本、元の絵との差 {gap}")


if __name__ == "__main__":
    main(*sys.argv[1:])
