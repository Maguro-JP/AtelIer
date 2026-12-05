"""頼んだ通りに描けているかを測る台。頼みの文 30 本（tests/test_words.py の SENTENCES）を本物の経路で描かせ、
描いた絵からタグを読んで、頼んだ語のうち描けた語の割合と、作画監督（手・足・顔の検品）の外れの数を数える。

    python -m atelier.bench.adherence_bench draw  <置き場> <模型> <組の番号> <組の数> [種]   （今のリポジトリの描く経路で描く）
    python -m atelier.bench.adherence_bench score <置き場>...                               （描いた絵を読んで数える）
    python -m atelier.bench.adherence_bench table <前の数字.json> <後の数字.json>           （前と後を並べる）

描く言葉は、言葉の模型の無いアプリの AI モード（模型を 1 つ選んで描く。engine.Studio._draw）と同じ順で組む:
jaterms の表 → 学びの並べ替え（learning.adjust）→ vary_background → 構図の言葉（composition.add）→ Painter.paint。
台がこの順を外れると、描く言葉を変える変更を前の版と比べても差が出ないので、tests/test_adherence_bench_path.py が
アプリと同じ言葉と禁止ワードが模型に渡ることを見る。学びを使わない回（learning.EXPLORE）は、アプリは全体の乱数で選ぶが、
台は頼みの番号と種で決めた乱数で選ぶ（前と後で同じ回になり、比べが回ごとに揺れない）。学びの記録は作業の置き場
（ATELIER_HOME）の draw_log.jsonl を読むので、記録の無い置き場では並べ替えは起きない。
測らない物: 精度優先の流れ（omakase、phases の工程と直しの言葉）と、検品のあとの直し（two_stage.fix_hands）。
draw は前の版と後の版のリポジトリでそれぞれ流し（作業の置き場をその版にする）、score は同じ版の読み方で両方を数える。
重い（SDXL を CPU で 1 枚 10 分ほど）ので、手元ではなく GitHub Actions で流す。前と後を並べて流すワークフローは今は無い。
"""
from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

SEED = 7


def sentences() -> list[str]:
    """試験の頼みの 30 本。試験の組を読むと PySide6 が要るので、文の表だけを読む（Actions の描く機械には画面の部品を入れない）"""
    import ast
    src = (Path(__file__).resolve().parents[2] / "tests" / "test_words.py").read_text(encoding="utf-8")
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "SENTENCES" for t in node.targets):
            return list(ast.literal_eval(node.value))
    raise LookupError("SENTENCES が test_words.py にありません")


def draw(out: Path, repo: str, shard: int, shards: int, seed: int = SEED):
    """組の番号 shard（0 から）に当たる頼みを描く。作業の置き場の版の言葉の直しと描く経路をそのまま使う"""
    out.mkdir(parents=True, exist_ok=True)
    from atelier.ai import composition
    from atelier.ai.engine import Painter, Words, vary_background
    from atelier.models.catalog import family as fam, image_model
    from atelier.words import learning as wordlearn
    m = image_model(repo)
    as_tags = fam(m.family).tags
    painter = Painter(repo, steps=m.steps, size=fam(m.family).size, guidance=m.guidance)
    words = Words(Path(""))   # 言葉の模型は使わない（表の直しを測る。模型の訳は機械ごとに揺れる）
    for i, text in enumerate(sentences()):
        if i % shards != shard:
            continue
        prompt = words.to_prompt(text, tags=as_tags)
        # ここから先は Studio._draw（AI モード）と同じ順に通す。学びを使わない回は、種と頼みの番号で決めた乱数で選ぶ
        explored, learn_error = True, ""
        try:
            prompt, _moved, explored = wordlearn.adjust(prompt, repo, rng=random.Random(seed * 1000 + i))
        except Exception as e:   # アプリと同じく、記録が読めなくても描く（読めなかったことは絵の記録に残す）
            learn_error = str(e)
        try:
            prompt = vary_background(prompt, seed, tags=as_tags, text=text)
        except TypeError:   # 0.5.17 より前の版は text を受けない（前の版と比べるときに落ちないように）
            prompt = vary_background(prompt, seed, tags=as_tags)
        prompt, _note = composition.add(text, prompt, tags=as_tags)
        painter.avoid = ", ".join(words.negative)
        t = time.time()
        im = painter.paint(prompt, seed)
        name = f"{i:02d}-s{seed}"
        im.save(out / f"{name}.png")
        (out / f"{name}.json").write_text(json.dumps({"index": i, "text": text, "prompt": prompt, "negative": painter.avoid,
                                                      "seed": seed, "repo": repo, "explored": explored, "learn_error": learn_error,
                                                      "seconds": round(time.time() - t, 1)},
                                                     ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{name}: {time.time() - t:.0f} 秒 {prompt}", flush=True)


def asked(text: str) -> list[str]:
    """数える語。頼みの文から読んだ語で、女性の基準の体の言葉（頼みではない）は除く。前と後で同じ物差しにするため、
    score を流す版の読み方で前の絵も数える"""
    from atelier.words import japanese_terms as jaterms
    body = set(getattr(jaterms, "_BODY", ()))
    return [t for t in jaterms.tags_from(text) if t not in body]


def score_one(png: Path, meta: dict, tg) -> dict:
    got = tg.read(str(png), threshold=0.05)
    want = asked(meta["text"])
    measurable = [t for t in want if tg.missing(t, {})]   # 読めない語（タグの一覧に無い・構図の言い方）は数えない
    miss = tg.missing(", ".join(measurable), got)
    from atelier.qc import hand_check as handcheck
    from atelier.qc import request_check as requestcheck
    try:
        hc = handcheck.check(png, fetch=True, asked=meta["prompt"])
        bad = list(hc.get("bad", []))
        if not hc.get("readable"):
            bad.append("手が読めない（検品できない絵は崩れとして数える）")
    except Exception as e:
        bad = [f"検品できない（{e}）"]
    return {"index": meta["index"], "text": meta["text"], "prompt": meta["prompt"], "asked": measurable, "missing": miss,
            "people": requestcheck.people(meta["prompt"], got), "qc": bad}


def score(dirs: list[Path]) -> dict:
    from atelier.qc.request_check import _tagger
    tg = _tagger(fetch=True)
    rows = []
    for d in dirs:
        for meta_path in sorted(d.rglob("*-s*.json")):
            png = meta_path.with_suffix(".png")
            if png.exists():
                rows.append(score_one(png, json.loads(meta_path.read_text(encoding="utf-8")), tg))
    rows.sort(key=lambda r: r["index"])
    n_asked = sum(len(r["asked"]) for r in rows)
    n_miss = sum(len(r["missing"]) for r in rows)
    lost: dict[str, int] = {}
    for r in rows:
        for t in r["missing"]:
            lost[t] = lost.get(t, 0) + 1
    return {"images": len(rows), "asked": n_asked, "drawn": n_asked - n_miss,
            "rate": round((n_asked - n_miss) / n_asked, 3) if n_asked else 0.0,
            "people_wrong": sum(bool(r["people"]) for r in rows), "qc_bad": sum(len(r["qc"]) for r in rows),
            "qc_images": sum(bool(r["qc"]) for r in rows), "lost": dict(sorted(lost.items(), key=lambda kv: -kv[1])), "rows": rows}


def table(before: dict, after: dict) -> str:
    keys = [("images", "絵の数"), ("asked", "数えた語"), ("drawn", "描けた語"), ("rate", "描けた割合"),
            ("people_wrong", "人数の違う絵"), ("qc_bad", "作画監督の外れ"), ("qc_images", "外れのある絵")]
    lines = ["| 項目 | 前 | 後 |", "|---|---|---|"] + [f"| {j} | {before.get(k)} | {after.get(k)} |" for k, j in keys]
    lines += ["", "落ちた語（前）: " + "、".join(f"{t} {n}" for t, n in list(before["lost"].items())[:20]),
              "落ちた語（後）: " + "、".join(f"{t} {n}" for t, n in list(after["lost"].items())[:20])]
    return "\n".join(lines)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "draw":
        draw(Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6]) if len(sys.argv) > 6 else SEED)
    elif cmd == "score":
        res = score([Path(a) for a in sys.argv[2:]])
        print(json.dumps({k: v for k, v in res.items() if k != "rows"}, ensure_ascii=False, indent=1))
        Path("score.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    elif cmd == "table":
        load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))   # noqa: E731
        print(table(load(sys.argv[2]), load(sys.argv[3])))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
