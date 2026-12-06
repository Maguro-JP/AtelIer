"""頼んだ通りに描けているかを測る台。頼みの文 30 本（tests/test_words.py の SENTENCES）を本物の経路で描かせ、
描いた絵からタグを読んで、頼んだ語のうち描けた語の割合と、作画監督（手・足・顔の検品）の外れの数を数える。

    python -m atelier.bench.adherence_bench learnlog <模型> [頼み]                                              （学びの試しの記録を作業の置き場に書く）
    python -m atelier.bench.adherence_bench draw  <置き場> <模型> <組の番号> <組の数> [種] [描き方] [構図の模型] [頼み]   （今のリポジトリの描く経路で描く）
    python -m atelier.bench.adherence_bench score <置き場>...                                                      （描いた絵を読んで数える）
    python -m atelier.bench.adherence_bench table <前の数字.json> <後の数字.json>                                  （前と後を並べる）

描き方（WAYS）は、アプリで選べる描き方に合わせる。改悪しない決まり（描く言葉・打ち消し・既定・検品に触る変更は前の版と比べる）は
AI モードに限らないので、Pro モードの工程や 2 段の直しを変えた版も、同じ描き方で前と後を描いて比べる。
- ai: AI モードで模型を 1 つ選んで描く（engine.Studio._draw）。描く言葉は同じ順で組む: jaterms の表 → 学びの並べ替え
  （learning.adjust）→ vary_background → 構図の言葉（composition.add）→ Painter.paint。学びを使わない回（learning.EXPLORE）は、
  アプリは全体の乱数で選ぶが、台は頼みの番号と種で決めた乱数で選ぶ（前と後で同じ回になり、比べが回ごとに揺れない）
- pro: Pro モード（設定の draw_way。Studio.way = "phases"）。工程（atelier/ai/phases.py）を通る。細かい頼みのときの精度の流れ
  （omakase）は Studio.way が "auto" のときだけ入るので、Pro モードでは通らない（精度の流れを測るのは omakase）
- two: AI モードの「構図と仕上げを分けて描く」（Studio.way = "two"）。構図を文で頼む模型、仕上げを SDXL で描き、仕上げのあとに
  手の直し（two_stage.fix_hands）が入る。構図の模型を引数で渡す
- omakase: 絵の模型の「おまかせ」（Studio.image_auto）。手元の模型から段取りを組む（atelier/ai/omakase.py）
pro・two・omakase は、アプリの窓と同じく Studio の設定を変えて Studio.draw で描く（台の中で同じ順を書き写すと、描き方を変えた版を
比べても差が出なくなる）。tests/test_adherence_bench_path.py と tests/test_adherence_bench_ways.py が、アプリと同じ言葉と禁止ワードが
模型に渡ることを見る。学びの記録は作業の置き場（ATELIER_HOME）の draw_log.jsonl を読むので、記録の無い置き場では並べ替えは起きない。
学びの並べ替えを変えた版を比べるときは、learnlog で前の版と後の版の両方に同じ試しの記録を置いてから描く（Actions の起動の「学びの記録」）。
頼み（TEXTS）は、words が頼み 30 本、intent が意図の言葉（迫力、静か など）のある頼み 10 本（INTENT_SENTENCES）。頼み 30 本には意図の言葉が無く、
構図の言葉（composition.add）を変えた版を比べても差が出ないので、構図を変えた版は intent で比べる。
絵ごとの記録の negative と sent は、模型に渡った言葉。pro・omakase は模型を呼ぶ所が呼ぶ直前に書く記録（atelier/files/sent.py）を写し、
two は構図と仕上げを別の処理で描くので、その処理に渡した言葉を写す（別の処理の中で足す言葉は、この処理からは見えない）。
pro は、全部の工程が検品を通ったか（complete・passed）と、聞いて止まった途中の絵か（interim）も記録する。表は途中の絵を描けた絵の点に入れず、
前と後で模型に渡った言葉が変わった頼みを並べる。
数えるときの頼み（人数・手・足・顔の検品に渡す物）は、模型の頼み方によらずタグの形（記録の tags）で渡す。人数の検品は 1girl・solo の
タグを読むので、文で頼む模型の描く言葉（a woman）を渡すと、人数の違う絵を数えられない。
draw は前の版と後の版のリポジトリでそれぞれ流し（作業の置き場をその版にする）、score は同じ版の読み方で両方を数える。
重い（SDXL を CPU で 1 枚 10 分ほど、工程を重ねる描き方は 1 枚に数時間）ので、手元ではなく GitHub Actions（model-verify.yml を
「前の版」を書いて起動する）で流す。
"""
from __future__ import annotations

import contextlib
import json
import random
import shutil
import sys
import time
from pathlib import Path

SEED = 7
WAYS = ("ai", "pro", "two", "omakase")
TEXTS = ("words", "intent")
# 意図の言葉のある頼み。構図の表（atelier/ai/composition.py の TABLE）の意図を 1 つずつ通るよう、頼み 30 本の文に意図の言葉を 1 つ足した物。
# 人物と物は頼み 30 本と同じ言い方なので、描けた語の割合も同じ物差しで数えられる
INTENT_SENTENCES = [
    "迫力のある銀髪の騎士が剣を持って城の前に立っている", "躍動感のある忍者が月夜の屋根の上を走る", "静かな図書館で黒髪ロングの少女が本を読んでいる",
    "落ち着いた着物の女性が花を持って座っている", "荘厳な神社で狐耳の巫女が微笑む", "壮大な砂漠でロボットが夕日を見上げる",
    "親しみのある猫耳のメイドが紅茶を運んでいる", "緊張感のある侍が刀を構えて夕焼けの川辺に立つ", "孤独な吸血鬼の男性がマントを羽織っている",
    "無力な魔法使いの老人が杖を持って森を歩く",
]
# 試しの学びの記録で、1 つのタグが描かれなかった回数。学びの重みは 描かれなかった数 / (数えた数 + PRIOR) で、
# PRIOR が 8 なら 12 回で 0.6 になり、上限（MAX_WEIGHT）に届く。少ないと前に出す下限（MIN_WEIGHT）に届かず、並べ替えが起きない
TRIAL_MISSES = 12


def sentences(texts: str = "words") -> list[str]:
    """比べの頼み。words は試験の頼みの 30 本で、試験の組を読むと PySide6 が要るので、文の表だけを読む（Actions の描く機械には
    画面の部品を入れない）。intent は意図の言葉のある頼み（INTENT_SENTENCES）"""
    if texts not in TEXTS:
        raise ValueError(f"頼みは {'、'.join(TEXTS)} のどれかです（{texts}）")
    if texts == "intent":
        return list(INTENT_SENTENCES)
    import ast
    src = (Path(__file__).resolve().parents[2] / "tests" / "test_words.py").read_text(encoding="utf-8")
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "SENTENCES" for t in node.targets):
            return list(ast.literal_eval(node.value))
    raise LookupError("SENTENCES が test_words.py にありません")


def fetch(repo: str):
    """模型を模型の置き場（HUB）に取る。2 段とおまかせは、アプリと同じく手元にそろった模型から選ぶ（choose.installed_images）ので、
    描く前に置いておく。調べ方は Painter.ready と同じ（そろっていない物だけを取る）"""
    from huggingface_hub import snapshot_download
    from atelier.files.paths import HUB
    from atelier.models.catalog import SINGLE_BASE, image_model, single_base_files
    info = image_model(repo)
    snapshot_download(info.hub, cache_dir=str(HUB), **info.files)
    if info.file and info.family in SINGLE_BASE:   # 1 つのファイルの模型は、借りる部品の設定もそろって初めて読める
        snapshot_download(SINGLE_BASE[info.family], cache_dir=str(HUB), **single_base_files(info.family))


def learn_log(repo: str, texts: str = "words") -> Path:
    """比べで前の版と後の版の両方に置く、試しの学びの記録（作業の置き場の draw_log.jsonl）を書く。
    頼み 30 本のどれも、模型の頼み方で直した描く言葉の最後のタグが TRIAL_MISSES 回描かれなかった記録にする。学びの並べ替えは
    描かれにくいタグを前に出すので、最後のタグなら並べ替えが効いたかが言葉の並びに必ず出る。前と後の組は別のジョブで書くので、
    時刻を入れず、書くたびに同じ記録にする（足し重ねない）"""
    from atelier.ai.engine import Words
    from atelier.files.paths import data_home
    from atelier.models.catalog import family as fam, image_model
    from atelier.words import learning as wordlearn
    as_tags = fam(image_model(repo).family).tags
    words = Words(Path(""))   # 描くときと同じく、言葉の模型は使わない
    rows = []
    for i, text in enumerate(sentences(texts)):
        tags = wordlearn._tags(words.to_prompt(text, tags=as_tags))
        if not tags:
            continue
        rows += [{"path": f"trial/{i:02d}-{k:02d}.png", "time": "", "tags": tags, "model": repo, "flaws": 0,
                  "missing": [tags[-1]], "passed": True, "explored": False, "verdict": "", "style": "", "size": []}
                 for k in range(TRIAL_MISSES)]
    f = data_home() / "draw_log.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"学びの試しの記録: {len(rows)} 行（{f}）", flush=True)
    return f


def draw(out: Path, repo: str, shard: int, shards: int, seed: int = SEED, way: str = "ai", compose: str = "", texts: str = "words"):
    """組の番号 shard（0 から）に当たる頼みを描く。作業の置き場の版の言葉の直しと描く経路をそのまま使う"""
    if way not in WAYS:
        raise ValueError(f"描き方は {'、'.join(WAYS)} のどれかです（{way}）")
    if way == "two" and not compose:
        raise ValueError("構図と仕上げを分けて描くには、構図の模型を渡してください")
    asks = sentences(texts)
    out.mkdir(parents=True, exist_ok=True)
    if way != "ai":
        return _draw_app(out, repo, shard, shards, seed, way, compose, asks)
    from atelier.ai import composition
    from atelier.ai.engine import Painter, Words, vary_background
    from atelier.models.catalog import family as fam, image_model
    from atelier.words import learning as wordlearn
    m = image_model(repo)
    as_tags = fam(m.family).tags
    painter = Painter(repo, steps=m.steps, size=fam(m.family).size, guidance=m.guidance)
    words = Words(Path(""))   # 言葉の模型は使わない（表の直しを測る。模型の訳は機械ごとに揺れる）
    for i, text in enumerate(asks):
        if i % shards != shard:
            continue
        ask = words.to_prompt(text, tags=True)   # 数えるときの頼み（タグの形）。描く言葉の形は模型の頼み方で決まる
        prompt = words.to_prompt(text, tags=as_tags)
        # ここから先は Studio._draw（AI モード）と同じ順に通す。学びを使わない回は、種と頼みの番号で決めた乱数で選ぶ
        explored, learn_error, moved = True, "", []
        try:
            prompt, moved, explored = wordlearn.adjust(prompt, repo, rng=random.Random(seed * 1000 + i))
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
        (out / f"{name}.json").write_text(json.dumps({"index": i, "text": text, "prompt": prompt, "tags": ask, "negative": painter.avoid,
                                                      "seed": seed, "repo": repo, "way": way, "explored": explored,
                                                      "moved": list(moved), "learn_error": learn_error,
                                                      "seconds": round(time.time() - t, 1)},
                                                     ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{name}: {time.time() - t:.0f} 秒 {prompt}", flush=True)


def _draw_app(out: Path, repo: str, shard: int, shards: int, seed: int, way: str, compose: str, asks: list[str]):
    """pro・two・omakase は、アプリの窓と同じく Studio の設定を変えて Studio.draw で描く。描いた絵は Studio の保存先から写す"""
    from atelier.ai.engine import Painter, Studio, Words
    from atelier.models.catalog import family as fam, image_model
    if way in ("two", "omakase"):   # Pro モードは選んだ模型をそのまま読む（読むときに取る）ので、先に置かなくてよい
        for r in [repo] + ([compose] if way == "two" else []):
            fetch(r)
    m = image_model(repo)
    words = Words(Path(""))   # 言葉の模型は使わない（AI モードと同じ。模型の訳は機械ごとに揺れる）
    studio = Studio(words=words, painter=Painter(repo, steps=m.steps, size=fam(m.family).size, guidance=m.guidance),
                    out=out / "app")
    if way == "pro":
        studio.way = "phases"   # 設定の「Pro モード」（atelier/app/settings.py の studio_way）
    elif way == "two":
        studio.way = "two"   # AI モードの「構図と仕上げを分けて描く」。2 段の部品が無ければ取る（模型の窓で取るのと同じ物）
        studio.fetch_two_parts = True
    else:
        studio.image_auto = True   # 絵の模型の「おまかせ」
    say = lambda msg: print(f"  {msg}", flush=True)   # noqa: E731  工程の進みを Actions の記録に残す（数時間かかる回の様子を見る）
    for i, text in enumerate(asks):
        if i % shards != shard:
            continue
        ask = words.to_prompt(text, tags=True)   # 数えるときの頼み（タグの形）
        t = time.time()
        with _watch_sent() as sent:
            prompt, path = studio.draw(text, seed, on_status=say)
        name = f"{i:02d}-s{seed}"
        shutil.copy(path, out / f"{name}.png")
        # 禁止ワードは、頼みの禁止ワードではなく模型に渡った物を残す（おまかせは頼みの禁止ワードを模型に渡さないことがあり、
        # 頼みの側を書くと、渡っていない物を渡ったと記録した）。模型を呼ぶ所が 1 つも見えなかった回は None
        negative = None if sent is None or not sent else ", ".join(dict.fromkeys(
            w.strip() for x in sent for w in x["negative"].split(",") if w.strip()))
        rec = {"index": i, "text": text, "prompt": prompt, "tags": ask, "negative": negative, "sent": sent,
               "seed": seed, "repo": repo, "way": way, "compose": compose, "seconds": round(time.time() - t, 1)}
        if way == "pro":
            # 崩れが残ったまま最後の工程まで描いた絵と、聞いて止まった途中の絵を、全部の工程が検品を通った絵と分けて数える
            # （全部の工程が終わるまで完了と出さない）。記録の無い版は、分からないとして None にする
            left = getattr(studio, "last_left", None)
            rec.update(left=None if left is None else list(left), complete=None if left is None else not left,
                       passed=getattr(studio, "last_passed", None), interim=bool(getattr(studio, "last_asked", None)))
        (out / f"{name}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{name}: {time.time() - t:.0f} 秒 {prompt}", flush=True)


@contextlib.contextmanager
def _watch_sent():
    """この 1 枚で模型に渡った言葉を、渡した順に写す（{where, prompt, negative} の並び）。模型を呼ぶ所は呼ぶ直前に
    atelier/files/sent.py の record を呼ぶので、その記録を写す（record は最後の数件しか持たないので、呼ばれるたびに写す）。
    2 段の構図と仕上げは別の処理で描くので、その処理に渡した言葉を写す。記録の口が無い版では None を返す"""
    try:
        from atelier.files import sent
    except ImportError:
        yield None
        return
    seen: list[dict] = []
    record = sent.record

    def watched(where, prompt, negative=None, **extra):
        seen.append({"where": str(where), "prompt": str(prompt or ""), "negative": str(negative or "")})
        return record(where, prompt, negative, **extra)

    undo = [lambda: setattr(sent, "record", record)]
    sent.record = watched
    try:
        from atelier.ai import two_stage
        run = two_stage.run_stages

        def stages(sentence, tags, seed, compose_model, render_model, size, keep, variant, *a, **kw):
            negative = kw.get("negative", a[2] if len(a) > 2 else "")
            seen.append({"where": "構図（2 段の処理に渡した文）", "prompt": str(sentence or ""), "negative": ""})
            seen.append({"where": "仕上げ（2 段の処理に渡した言葉）", "prompt": str(tags or ""), "negative": str(negative or "")})
            return run(sentence, tags, seed, compose_model, render_model, size, keep, variant, *a, **kw)

        two_stage.run_stages = stages
        undo.append(lambda: setattr(two_stage, "run_stages", run))
    except (ImportError, AttributeError):
        pass
    try:
        yield seen
    finally:
        for u in reversed(undo):
            u()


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
    # 人数と手・足・顔の検品には、頼みのタグの形を渡す（tags の無い前の記録は、描く言葉で数える）
    ask = meta.get("tags") or meta["prompt"]
    try:
        hc = handcheck.check(png, fetch=True, asked=ask)
        bad = list(hc.get("bad", []))
        if not hc.get("readable"):
            bad.append("手が読めない（検品できない絵は崩れとして数える）")
    except Exception as e:
        bad = [f"検品できない（{e}）"]
    return {"index": meta["index"], "text": meta["text"], "prompt": meta["prompt"], "negative": meta.get("negative"),
            "asked": measurable, "missing": miss, "people": requestcheck.people(ask, got), "qc": bad,
            "complete": meta.get("complete"), "interim": bool(meta.get("interim"))}


def score(dirs: list[Path]) -> dict:
    from atelier.qc.request_check import _tagger
    tg = _tagger(fetch=True)
    rows = []
    for d in dirs:
        for meta_path in sorted(d.rglob("*-s*.json")):
            png = meta_path.with_suffix(".png")
            if png.exists():
                rows.append(score_one(png, json.loads(meta_path.read_text(encoding="utf-8")), tg))
    return summarize(rows)


def summarize(rows: list[dict]) -> dict:
    """絵ごとの数え（score_one）をまとめる。聞いて止まった途中の絵（Pro モードの interim）は最後の絵ではないので、
    描けた語・人数・作画監督の点に入れず、別に数える。Pro モードの絵は、全部の工程が検品を通った絵と、崩れが残ったまま
    最後の工程まで描いた絵も分けて数える（全部の工程が終わるまで完了と出さない）"""
    rows = sorted(rows, key=lambda r: r["index"])
    final = [r for r in rows if not r.get("interim")]
    n_asked = sum(len(r["asked"]) for r in final)
    n_miss = sum(len(r["missing"]) for r in final)
    lost: dict[str, int] = {}
    for r in final:
        for t in r["missing"]:
            lost[t] = lost.get(t, 0) + 1
    phased = [r for r in rows if r.get("complete") is not None or r.get("interim")]
    return {"images": len(rows), "asked": n_asked, "drawn": n_asked - n_miss,
            "rate": round((n_asked - n_miss) / n_asked, 3) if n_asked else 0.0,
            "people_wrong": sum(bool(r["people"]) for r in final), "qc_bad": sum(len(r["qc"]) for r in final),
            "qc_images": sum(bool(r["qc"]) for r in final),
            "complete": sum(r.get("complete") is True for r in final) if phased else None,
            "unfinished": sum(r.get("complete") is False for r in final) if phased else None,
            "interim": sum(bool(r.get("interim")) for r in rows) if phased else None,
            "lost": dict(sorted(lost.items(), key=lambda kv: -kv[1])), "rows": rows}


def changed_words(before: dict, after: dict) -> list[tuple]:
    """前と後で模型に渡った言葉（描く言葉か禁止ワード）が変わった頼み。(番号, 前の行, 後の行, 描く言葉が変わったか, 禁止ワードが変わったか)。
    禁止ワードを記録していない前の台の行は、描く言葉だけを比べる"""
    old = {r["index"]: r for r in before.get("rows", [])}
    out = []
    for r in after.get("rows", []):
        b = old.get(r["index"])
        if b is None:
            continue
        words = b.get("prompt") != r.get("prompt")
        neg = None not in (b.get("negative"), r.get("negative")) and b.get("negative") != r.get("negative")
        if words or neg:
            out.append((r["index"], b, r, words, neg))
    return out


def table(before: dict, after: dict) -> str:
    keys = [("images", "絵の数"), ("asked", "数えた語"), ("drawn", "描けた語"), ("rate", "描けた割合"),
            ("people_wrong", "人数の違う絵"), ("qc_bad", "作画監督の外れ"), ("qc_images", "外れのある絵")]
    if before.get("complete") is not None or after.get("complete") is not None:
        keys += [("complete", "全部の工程が検品を通った絵"), ("unfinished", "崩れが残ったまま最後の工程まで描いた絵"),
                 ("interim", "聞いて止まった途中の絵（点に入れない）")]
    cell = lambda d, k: "-" if d.get(k) is None else d.get(k)   # noqa: E731  その描き方では数えない項目
    lines = ["| 項目 | 前 | 後 |", "|---|---|---|"] + [f"| {j} | {cell(before, k)} | {cell(after, k)} |" for k, j in keys]
    lines += ["", "落ちた語（前）: " + "、".join(f"{t} {n}" for t, n in list(before["lost"].items())[:20]),
              "落ちた語（後）: " + "、".join(f"{t} {n}" for t, n in list(after["lost"].items())[:20])]
    diff = changed_words(before, after)
    lines += ["", (f"模型に渡った言葉が変わった頼み: {len(diff)} 本（描く言葉 {sum(d[3] for d in diff)} 本、"
                   f"禁止ワード {sum(bool(d[4]) for d in diff)} 本）")]
    for i, b, a, words, neg in diff:   # 内容は削らずに全部並べる
        if words:
            lines += [f"- {i:02d} 描く言葉 前: {b.get('prompt')}", f"  {i:02d} 描く言葉 後: {a.get('prompt')}"]
        if neg:
            lines += [f"- {i:02d} 禁止ワード 前: {b.get('negative') or '（なし）'}", f"  {i:02d} 禁止ワード 後: {a.get('negative') or '（なし）'}"]
    return "\n".join(lines)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "learnlog":
        learn_log(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] else "words")
    elif cmd == "draw":
        draw(Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6]) if len(sys.argv) > 6 else SEED,
             sys.argv[7] if len(sys.argv) > 7 and sys.argv[7] else "ai", sys.argv[8] if len(sys.argv) > 8 else "",
             sys.argv[9] if len(sys.argv) > 9 and sys.argv[9] else "words")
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
