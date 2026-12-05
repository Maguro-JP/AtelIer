"""1 回で描く形と工程に分けて描く形（atelier/ai/phases.py）を、本物の模型・同じ頼み・同じ種で比べる。Actions の phase-bench で動かす。

どちらの絵も、最後に同じ検品（手・足・顔、体、頼んだ物）に通して崩れの数を数え、かかった秒を残す。
工程に分けた回は、工程ごとの絵（phases/s<種>/01-サムネイル.png 〜 仕上げ.png）と、工程ごとの見る物・判定の数字・
秒・常駐のメモリ（MB）・戻った回数を bench.json と phases.json に残す（Actions の artifact で見る）。

  python -m atelier.bench.phase_bench 出力の置き場
  環境変数: BENCH_MODEL、BENCH_PROMPT、BENCH_SEED、BENCH_STEPS、BENCH_SIZE（幅x高さ）、BENCH_WAYS（one,phases）

BENCH_WAYS=draws は速い確かめ（Actions の precise-fast）。Pro モードの描く工程だけを、検品と直しの繰り返し無しで 1 回ずつ流し、
工程ごとの絵と数字（線の途切れ、彩度、紙の明るさ）を draws/ と bench.json とログに出す。同じ頼み・同じ種の 1 回描き
（AI モードの初めの 1 枚と同じ呼び方）も並べる。描く工程が絵を壊していないかを、数時間の precise-real を待たずに見る。
BENCH_WAYS=pixels は、それに画素を数える検品とその直し（線、ゴミ、色、影など）を足した確かめ。模型を使う検品は崩れ無しで通す。
BENCH_THINKER=1 のときは、利用者の初めての起動と同じ関数・同じ既定（目録の推奨で点の一番高い言葉の模型）で言葉の模型を入れ、
検品の「頼みの一部か」の判断（thinker.judge_belong など）を思考の模型にさせる（ATELIER_FETCH=1 のときだけ取る）。
思考の模型が使えたか、判断できた回数と判断できなかった回数、かかった秒を bench.json の thinker と THINKER の行に出す。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path


class Words:
    """頼みは英語のタグで渡すので、訳さずにそのまま描く言葉にする（言葉の模型の差を比べに混ぜない）"""
    untranslated, negative = [], []

    def ready(self):
        return True

    def to_prompt(self, text, tags=True):
        return text


THINKER_JUDGES = ("judge_belong", "judge_inventory")   # 数える判断（検品の「頼みの一部か」と「場所に当たり前か」）


def use_thinker(settings=None, env=None) -> dict | None:
    """BENCH_THINKER=1 のとき、言葉の模型を利用者の機械と同じ形で入れる。無いときは何もしない（None）。
    台に言葉の模型が無いと thinker._default_model() が None を返し、検品の「頼んでいない物」の判断が毎回できず、
    利用者の機械では出ない崩れ（頼んでいない: skirt）で Pro モードが直しを繰り返して、台が利用者の道を測れていなかった。
    取る物と取り方は初めての起動（first_setup の FirstRun.chosen・Fetcher.run・FirstRun.apply）と同じにし、
    thinker を差し替えない（差し替えると、アプリの選び方が壊れても台が気づかない）"""
    env = os.environ if env is None else env
    if env.get("BENCH_THINKER") != "1":
        return None
    from atelier.files.paths import OWN_LLM
    from atelier.models import first_setup
    from atelier.models.catalog import offered_words
    info = {"wanted": True, "ready": False, "model": None, "file": None, "gb": None, "path": None,
            "fetch_seconds": None, "load_seconds": None, "error": None, "calls": {}}
    best = offered_words()
    if not best:
        info["error"] = "目録に推奨の言葉の模型がありません"
        return info
    m = best[0]   # 初めての起動の FirstRun.chosen と同じ（点の一番高い推奨）
    info.update(model=m.name, file=m.file, gb=m.gb)
    if not (first_setup.has_words(m) and first_setup.llm_lib_ready()):
        if env.get("ATELIER_FETCH") == "1":
            t = time.perf_counter()
            fetcher = first_setup.Fetcher()
            ends = []
            fetcher.finished.connect(ends.append)
            seen = set()   # 取得の進みは 25% ごとに 1 行だけ出す（毎回出すと、同じ行がログに数十行並んだ）

            def say(msg, pct):
                step = "note" + msg if pct < 0 else pct // 25
                if step not in seen:
                    seen.add(step)
                    print(f"[thinker] {msg}", flush=True)
            fetcher.progress.connect(say)
            fetcher.run(None, m, qc=False)
            info["fetch_seconds"] = round(time.perf_counter() - t, 1)
            if ends and ends[-1]:
                info["error"] = ends[-1]
        else:
            info["error"] = "ATELIER_FETCH が 1 でないので、言葉の模型を取っていません"
    lib = OWN_LLM / "lib"   # アプリの起動（atelier/app/main_window.py）と同じく、部品の置き場を読み込みの道に足す
    if lib.exists() and str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    if settings is None:
        from atelier.app.settings import Settings
        settings = Settings()
    if first_setup.has_words(m) and not int(settings.store.value("words_chosen", 0) or 0):
        settings.set("words_model", str(first_setup.words_path(m)))   # FirstRun.apply と同じ書き方
    from atelier.ai import thinker
    w = thinker._default_model()
    if w is None:
        info["error"] = info["error"] or "thinker._default_model() が None を返しました"
    else:
        info["path"] = str(w.path)
        t = time.perf_counter()
        try:   # 読み込みをここで済ませる（落ちるならここで分かる。最初の検品の秒に読み込みを混ぜない）
            w.ask("Reply with one word: OK", "ping", max_tokens=8)
            info["ready"] = True
        except Exception as e:   # noqa: BLE001  読めなかった訳を残して描くのは続ける（判断できない回は None として数える）
            info["error"] = f"読み込めませんでした: {type(e).__name__}: {e}"
        info["load_seconds"] = round(time.perf_counter() - t, 1)
    print("THINKER_SETUP " + json.dumps({k: v for k, v in info.items() if k != "calls"}, ensure_ascii=False), flush=True)
    return info


def count_thinker(calls: dict):
    """思考の模型の判断を、動いている間だけ包んで数える（製品のコードは変えない）。判断できた（集まりを返した）回、
    判断できなかった（None）回、候補が無く模型を呼ばなかった回、かかった秒を、判断の名前ごとに calls に足す"""
    from atelier.ai import thinker
    for name in THINKER_JUDGES:
        orig = getattr(thinker, name)
        if getattr(orig, "_bench_counted", False):
            continue

        def wrap(prompt, candidates, *a, _orig=orig, _name=name, **k):
            row = calls.setdefault(_name, {"calls": 0, "judged": 0, "none": 0, "empty": 0, "errors": 0, "seconds": 0.0})
            cands = [str(c) for c in candidates]
            t = time.perf_counter()
            try:
                got = _orig(prompt, cands, *a, **k)
            except BaseException:
                row["errors"] += 1
                raise
            finally:
                row["calls"] += 1
                row["seconds"] = round(row["seconds"] + time.perf_counter() - t, 2)
            if not cands:
                row["empty"] += 1
            elif got is None:
                row["none"] += 1
            else:
                row["judged"] += 1
            print("THINKER " + json.dumps({"judge": _name, "items": cands, "belong": None if got is None else sorted(got),
                                           "seconds": round(time.perf_counter() - t, 2)}, ensure_ascii=False), flush=True)
            return got
        wrap._bench_counted = True
        wrap._bench_original = orig
        setattr(thinker, name, wrap)


def final_check(path: Path, prompt: str) -> dict:
    from atelier.qc import hand_check as handcheck
    from atelier.qc import request_check as requestcheck
    from atelier.qc import sanity
    from PIL import Image
    req = requestcheck.check(path, prompt, fetch=True)
    # 手と足の検品に、頼んだ物の検品が読んだタグ（靴を履いているか）を渡す。渡さないと、ローファーの先を足の指と数えて
    # 「指を数えられない」と崩れにした（precise-real run 46222795049 の最後の検品）
    hands = handcheck.check(path, asked=prompt, tags=req.get("read") if req.get("readable") else None)
    body = sanity.check(path, prompt, tags=req.get("read") if req.get("readable") else None)
    bad = list(hands.get("bad", [])) + list(body.get("bad", []))
    unread = []
    if req.get("readable"):
        # 動きの言葉は、タグの模型では読めない。体の点で測れる物は測り、測れない物は「読めていない」に分ける（Pro モードと同じ扱い）
        from atelier.ai import phases as _ph
        try:
            pts = handcheck._keypoints(Image.open(path).convert("RGB"))
        except Exception:   # noqa: BLE001
            pts = {}
        miss = []
        for m in req["missing"]:
            if str(m).strip().lower().replace("_", " ") in _ph.MOTION_WORDS:
                ok = _ph.motion_check(m, pts)
                if ok is False:
                    miss.append(m)
                elif ok is None:
                    unread.append(f"動きの言葉: {m}")
            else:
                miss.append(m)
        bad += [f"描かれていない: {m}" for m in miss] + [f"人数が違う: {p}" for p in req.get("people", [])]
    eye_colors = None
    try:   # 左右の目の色の違い（Pro モードの最終チェックと同じ物差し）
        from atelier.ai import phase_tools as _pt2
        ec = _pt2.eye_colors(Image.open(path).convert("RGB"), handcheck._keypoints(Image.open(path).convert("RGB")))
        eye_colors = ec   # 崩れとしてはまだ出さない（体の点の目が目に乗らない絵で読み違えた。Pro モードの最終チェックと同じ）
    except Exception as e:   # noqa: BLE001  測れなかった訳を残す（握りつぶさない）
        eye_colors = {"readable": False, "reason": f"{type(e).__name__}: {e}"}
    return {"bad": bad, "count": len(bad), "readable": {"hands": hands.get("readable"), "request": req.get("readable"),
                                                        "body": body.get("readable")},
            "body_reason": body.get("reason"), "unread": unread, "eye_colors": eye_colors}   # 体の検品が読めなかった訳（precise-real で理由が残らず、原因を追えなかった）


class NoChecks:
    """検品をしない（速い確かめ用）。どの検品も「読めない」を返し、描く工程は候補を比べずに 1 回ずつ描く"""

    @staticmethod
    def request(image, prompt):
        return {"readable": False}

    @staticmethod
    def body(image, prompt, tags=None):
        return {"readable": False}

    @staticmethod
    def points(image):
        return {"readable": False}

    @staticmethod
    def pose(image):
        return {"readable": False}

    @staticmethod
    def hands(image, prompt):
        return {"readable": False}


class CleanChecks(NoChecks):
    """重い検品（頼んだ物・体・手足顔）を「崩れ無し」で通す（BENCH_WAYS=pixels 用）。体の点（骨組み）だけは本物で読む
    （目の光・顔の反転・影の顔よけが体の点を使う）。画素を数える検品（線、ゴミ、色、影、縮めて見るなど）と、
    その直しが本物として働く。画素の検品と直しが、描いた絵を壊していないかを、重い検品と直しを待たずに見る"""

    @staticmethod
    def request(image, prompt):
        return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

    @staticmethod
    def body(image, prompt, tags=None):
        return {"readable": True, "bad": [], "avoid": []}

    @staticmethod
    def points(image):
        from atelier.ai import phases
        return phases.Checks.points(image)

    @staticmethod
    def pose(image):
        from atelier.ai import phases
        return phases.Checks.pose(image)

    @staticmethod
    def hands(image, prompt):
        return {"readable": True, "bad": [], "hands": [], "feet": [], "faces": []}


def picture_numbers(image) -> dict:
    """1 枚の絵の数字。sat は彩度の平均、paper は明るい側 90% の位置の明るさ（紙の明るさ）、gap は外の輪郭のうち線の無い割合、
    max_gap は線の無い所が続く一番長い区間、pieces は暗い画素（明るさ 128 未満）の塊の数、piece_len は塊 1 つの画素の数の平均
    （線が破線に崩れると pieces が増えて piece_len が小さくなる）"""
    import numpy as np
    from scipy import ndimage
    from atelier.ai import phase_tools as pt
    lum = pt.luminance(image)
    t = pt.tone(image)
    ln = pt.lines(image)
    dark = lum < 128
    _lab, n = ndimage.label(dark, structure=np.ones((3, 3), bool))
    return {"sat": t["sat"], "lum": t["lum"], "paper": round(float(np.percentile(lum, 90)), 1), "gap": ln.get("gap"),
            "max_gap": ln.get("max_gap"), "pieces": int(n), "piece_len": round(float(dark.sum()) / max(int(n), 1), 1)}


def run_draws(out: Path, painter, prompt: str, seed: int, size, way: str = "draws") -> dict:
    """速い確かめ。描く工程だけを 1 回ずつ流し（draws）、工程ごとの絵と数字を残す。1 回描きの絵も同じ数字で並べる。
    pixels は、画素を数える検品とその直しも流す（模型を使う検品は崩れ無しで通す）"""
    from PIL import Image
    from atelier.ai import phases, thinker
    each = out / way
    keep = each / "work"
    each.mkdir(parents=True, exist_ok=True)
    based = []
    t = time.perf_counter()
    with thinker.one_run():   # アプリの Studio._draw_phases と同じく、思考の模型の判断の覚えはこの 1 回の描画の間だけ
        got = phases.draw(painter, prompt, seed, size, keep, say=lambda m: print(f"[{way}] {m}", flush=True),
                          checks=NoChecks if way == "draws" else CleanChecks, only_draw=(way == "draws"), on_base=based.append)
    secs = round(time.perf_counter() - t, 1)
    rows = []
    for r in got["phases"]:
        if not r.get("image"):
            continue
        img = Image.open(r["image"]).convert("RGB")
        shutil.copy(r["image"], each / Path(r["image"]).name)
        made = {k: v for k, v in (r.get("numbers") or {}).items() if isinstance(v, (int, float, str))}   # 描く工程が残した数字（線の埋もれ・太りなど）
        rows.append({"phase": r["phase"], "seconds": r["seconds"], "file": Path(r["image"]).name, **picture_numbers(img), "made": made})
    got["image"].save(each / "final.png")
    rows.append({"phase": "最後の絵", "seconds": secs, "file": "final.png", **picture_numbers(got["image"])})
    t = time.perf_counter()
    one = based[0] if based else painter.paint(prompt, seed, size=size)   # 土台は 1 回描きと同じ呼び方（同じ言葉・種・大きさ）で描いた絵
    one.save(each / "one.png")
    rows.append({"phase": "1 回描き（AI モードの初めの 1 枚）", "seconds": round(time.perf_counter() - t, 1), "file": "one.png",
                 "same_as_base": bool(based), **picture_numbers(one)})
    for r in rows:
        print("DRAWS " + json.dumps(r, ensure_ascii=False), flush=True)
    mends = [{"phase": r["phase"], "item": m.get("item"), "mend": m.get("mend"), "changed": m.get("changed")}
             for r in got["history"] for m in r.get("mends", [])]
    for m in mends:
        print("MEND " + json.dumps(m, ensure_ascii=False, default=str), flush=True)
    return {"way": way, "seconds": secs, "rows": rows, "words": [w for r in got["phases"] for w in r.get("words", [])],
            "mends": mends, "left": list(got.get("left") or [])}


def run_mends(out: Path, painter, prompt: str, seed: int, size) -> dict:
    """Pro モードの囲みの直し（clean=True、強さ FIXES[0]）を、本物の模型で頭・手・足の囲みに掛け、描き直されたかと、
    囲みの中の色（明るさ・彩度）がどれだけ変わったかを測る。手・足の囲みは手の検品の枠を使う"""
    import numpy as np
    from PIL import Image, ImageDraw
    from atelier.ai import phase_tools as pt
    from atelier.ai import phases
    from atelier.qc import hand_check as handcheck
    d = out / "mends"
    d.mkdir(parents=True, exist_ok=True)
    w, h = size
    one = painter.paint(prompt, seed, size=(w, h))
    one.save(d / "one.png")
    m = pt.silhouette(one)
    ys, xs = np.nonzero(m)
    boxes = []
    if len(xs) >= 50:
        y0, y1 = int(ys.min()), int(ys.max())
        hh = int((y1 - y0) * 0.18)
        cx = int(xs[ys < y0 + hh].mean()) if (ys < y0 + hh).any() else int(xs.mean())
        boxes.append(("head", (max(0, cx - hh // 2 - 8), y0, min(w, cx + hh // 2 + 8), y0 + hh)))
    try:
        res = handcheck.check(one, asked=prompt)
        boxes += [(f"hand{i}", tuple(x["box"])) for i, x in enumerate(res.get("hands", []), 1)]
        boxes += [(f"foot{i}", tuple(x["box"])) for i, x in enumerate(res.get("feet", []), 1)]
    except Exception as e:   # noqa: BLE001
        print("手の検品を使えませんでした:", e, flush=True)
    rows = {}
    for name, box in boxes:
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rectangle(box, fill=255)
        out_img = painter.redraw(prompt, seed, one, mask, strength=phases.FIXES[0], clean=True)
        out_img.save(d / f"{name}.png")
        x0, y0, x1, y1 = (int(v) for v in box)
        a = np.asarray(one.crop(box)).astype(float)
        b = np.asarray(out_img.crop(box)).astype(float)
        sat = lambda arr: float((arr.max(2) - arr.min(2)).mean())   # noqa: E731
        rows[name] = {"box": [x0, y0, x1, y1], "changed": round(float(np.abs(a - b).mean()), 2),
                      "lum_shift": round(float(b.mean() - a.mean()), 2), "sat_shift": round(sat(b) - sat(a), 2),
                      "outside_changed": int(((np.asarray(one) != np.asarray(out_img)).any(2) & ~(np.asarray(mask) > 0)).sum())}
        print(f"MEND {name} " + json.dumps(rows[name], ensure_ascii=False), flush=True)
    return {"way": "mends", "rows": rows}


def iou(a, b) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    un = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return ix / un if un > 0 else 0.0


def score_hands(items, found, least: float = 0.5) -> dict:
    """見本の判定（items: {"box", "judge"} の並び）と、検品が出した枠（found: (枠, 崩れがあるか) の並び）を突き合わせて数える。
    見本の手ごとに 1 回だけ数える。崩れた手は、重なる枠（IoU が least 以上）のどれかが崩れと言えば「捕まえた」、
    重なる枠が無い（検品が外した・見つけなかった）か、どれも崩れと言わなければ「見逃した」。
    前は、検品の枠がほかの見本の手と重なっただけで「見えている」と数え、外した崩れた手を見逃しに数えなかった"""
    t = {"caught": 0, "missed": 0, "false": 0, "clean": 0, "unjudged": 0}
    used = set()
    for it in items:
        hits = [k for k, (box, _bad) in enumerate(found) if iou(box, it["box"]) >= least]
        used.update(hits)
        bad = any(found[k][1] for k in hits)
        if it["judge"] == "broken":
            t["caught" if bad else "missed"] += 1
        elif hits:
            t["false" if bad else "clean"] += 1
    t["unjudged"] = sum(1 for k in range(len(found)) if k not in used)
    return t


FIXED_HANDS = Path(__file__).resolve().parents[2] / "library" / "handqc"
def is_check_sample(stem: str) -> bool:
    """確かめにだけ使う見本か（決めるときに見ない物）。25 歩の見本の b 組（種 14〜16）と、集めた絵の奇数番。
    境を見本に合わせすぎないよう、決める用と分け、確かめ用で見逃しが増えた直しは入れない"""
    import re
    if re.match(r"g-.*-s1[456]$", stem):
        return True
    m = re.match(r"x(\d+)$", stem)
    return bool(m and int(m.group(1)) % 2 == 1)


HANDQC_BEFORE = ("v3", "shade")   # 比べる前の決まり（今の main）。直すたびに、ひとつ前の決まりにする
HANDQC_AFTER = ("v4", "shade")    # 比べる後の決まり   # 手の検品の固定の見本（絵と、目で見た判定）


def run_handqc(out: Path, painter, prompt: str, seeds, size) -> dict:
    """手の検品の前（v1）と後（v2）を、固定の見本の同じ絵の上で比べる（描き直さない。同じ種でも run ごとに絵が変わり、
    手の枠も目で見た判定もぶれて、差が直しのせいか絵のせいか分からなかった）。見本の判定（labels.json）を手の枠の
    重なりで引き、崩れを捕まえた・見逃した・正しい手を崩れと読んだ、を数えて表にする。見本が無い種だけ、描いて残す"""
    from PIL import Image
    from atelier.qc import hand_check as handcheck
    d = out / "handqc"
    d.mkdir(parents=True, exist_ok=True)
    hands = handcheck._hands()
    labels = {}
    lab_file = FIXED_HANDS / "labels.json"
    if lab_file.exists():
        labels = json.loads(lab_file.read_text(encoding="utf-8")).get("hands", {})

    def judge_of(seed, box):
        best, got = 0.0, None
        for item in labels.get(str(seed), []):
            b = item["box"]
            ix = max(0, min(box[2], b[2]) - max(box[0], b[0])) * max(0, min(box[3], b[3]) - max(box[1], b[1]))
            un = (box[2] - box[0]) * (box[3] - box[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
            if un and ix / un > best:
                best, got = ix / un, item["judge"]
        return got if best >= 0.5 else None

    rows = []
    table = {f"{v}-{part}": {"caught": 0, "missed": 0, "false": 0, "clean": 0, "unjudged": 0}
             for v in ("before", "after") for part in ("tune", "check")}
    # 見本は、種の絵（s<種>.png）と、これまでの run から集めた絵（x<番号>.jpg）の全部
    stems = [f"s{seed}" for seed in seeds] + sorted(p.stem for p in FIXED_HANDS.glob("*.jpg"))
    for seed in stems:
        fixed = next((p for p in (FIXED_HANDS / f"{seed}.png", FIXED_HANDS / f"{seed}.jpg") if p.exists()), None)
        if fixed is None:
            continue
        one = Image.open(fixed).convert("RGB")
        one.save(d / f"{seed}.png")
        for ver, rule in (("before", HANDQC_BEFORE), ("after", HANDQC_AFTER)):
            hands.RULES, hands.COLOR_RULE = rule
            res = handcheck.check(one, asked=prompt)
            got = score_hands(labels.get(str(seed), []), [(list(x["box"]), bool(x.get("bad"))) for x in res.get("hands", [])])
            for k_, v_ in got.items():
                table[f"{ver}-{'check' if is_check_sample(str(seed)) else 'tune'}"][k_] += v_
            for x in res.get("hands", []):
                box = list(x["box"])
                j = judge_of(seed, box)
                rows.append({"seed": seed, "ver": ver, "box": box, "judge": j, "bad": list(x.get("bad", []))})
                if ver == "before":   # 目で判定するための切り出し（前の決まりは手を外さないので、枠が一番多い）
                    one.crop(box).save(d / f"{seed}-{box[0]}_{box[1]}_{box[2]}_{box[3]}.png")
        hands.RULES, hands.COLOR_RULE = HANDQC_AFTER
        try:   # 顔の枠を外す条件の確かめ用に、体の点（目・鼻・手首）を出す
            kp = handcheck._keypoints(one)
            print(f"KP {seed} " + json.dumps({k: [round(float(v[0])), round(float(v[1]))] for k, v in kp.items()
                                               if k in ("left_eye", "right_eye", "nose", "left_wrist", "right_wrist")}), flush=True)
            from atelier.ai import phase_tools as _pt
            print(f"EYES {seed} " + json.dumps(_pt.eye_colors(one, kp)), flush=True)
        except Exception as e:   # noqa: BLE001
            print(f"KP {seed} 例外 {type(e).__name__}: {e}", flush=True)
        try:   # 体の検品が読めるか、読めない訳は何か（precise-real の仕上げで「検品できませんでした」の原因を見る）
            from atelier.qc import sanity
            bd = sanity.check(one, prompt)
            print(f"BODY {seed} " + json.dumps({"readable": bd.get("readable"), "reason": bd.get("reason"), "bad": bd.get("bad")},
                                                ensure_ascii=False), flush=True)
        except Exception as e:   # noqa: BLE001
            print(f"BODY {seed} 例外 {type(e).__name__}: {e}", flush=True)
    for r in rows:
        print("HANDQC " + json.dumps(r, ensure_ascii=False), flush=True)
    print("HANDQC_TABLE " + json.dumps(table, ensure_ascii=False), flush=True)
    return {"way": "handqc", "rows": rows, "table": table}


HAND_PROMPTS = {   # 手の検品の見本を増やす頼み。手の形が違う絵を集める
    "open": "1girl, solo, upper body, open hand, palm, spread fingers, school uniform, looking at viewer",
    "fist": "1girl, solo, upper body, clenched fist, raised fist, school uniform, looking at viewer",
    "peace": "1girl, solo, upper body, peace sign, v, school uniform, looking at viewer, smile",
    "holding": "1girl, solo, upper body, holding cup, holding, school uniform, looking at viewer",
    "face": "1girl, solo, upper body, hand on own cheek, hand on own face, school uniform, looking at viewer",
}


def run_handgen(out: Path, painter, kind: str, seeds, size) -> dict:
    """手の検品の固定の見本を増やす。頼み（HAND_PROMPTS の kind）と種ごとに 1 回描きを描き、絵と手の切り出しを残す。
    目で見た判定は、残った切り出しを見て一度だけ付け、library/handqc に足す"""
    from atelier.qc import hand_check as handcheck
    d = out / "handgen"
    d.mkdir(parents=True, exist_ok=True)
    prompt = HAND_PROMPTS[kind]
    rows = []
    for seed in seeds:
        one = painter.paint(prompt, seed, size=size)
        name = f"{kind}-s{seed}"
        one.save(d / f"{name}.png")
        res = handcheck.check(one, asked=prompt)
        for n, x in enumerate(res.get("hands", []), 1):
            box = list(x["box"])
            one.crop(box).save(d / f"{name}-hand{n}.png")
            rows.append({"image": name, "hand": n, "box": box, "bad": list(x.get("bad", []))})
            print("HANDGEN " + json.dumps(rows[-1], ensure_ascii=False), flush=True)
    return {"way": "handgen", "prompt": prompt, "rows": rows}


def shown_log(t0: float):
    """窓（atelier/app/window/results_and_progress.py の show_preview）へ渡る絵を、届いた時刻と工程の名前で残す。
    土台の絵（BASE_TAG）と、線画より前の工程の絵（NO_PREVIEW）は窓が出さないので、出た物とは数えない"""
    from atelier.ai.phases import BASE_TAG, NO_PREVIEW, PHASE_TAG
    rows = []

    def on_preview(img):
        info = getattr(img, "info", {}) or {}
        tag = info.get(PHASE_TAG)
        row = {"s": round(time.perf_counter() - t0, 1), "phase": (tag or {}).get("phase") if tag is not None else None,
               "seen": BASE_TAG not in info and (tag is None or (tag or {}).get("phase") not in NO_PREVIEW)}
        rows.append(row)
        if tag is not None:
            print("SHOWN " + json.dumps(row, ensure_ascii=False), flush=True)
    return on_preview, rows


def shown_summary(rows: list) -> dict:
    """窓に出た工程の絵の並び、途中の絵の数、初めて窓に何かが出るまでの分"""
    seen = [r for r in rows if r["seen"]]
    return {"phases": [r["phase"] for r in seen if r["phase"] is not None],
            "previews": sum(1 for r in seen if r["phase"] is None),
            "first_minutes": round(seen[0]["s"] / 60, 1) if seen else None}


def run(out: Path):
    from atelier.ai.engine import Painter, Studio
    from atelier.qc import hand_check as handcheck
    from atelier.qc import request_check as requestcheck
    from atelier.qc import parts as qcparts
    out.mkdir(parents=True, exist_ok=True)
    model = os.environ.get("BENCH_MODEL", "cagliostrolab/animagine-xl-4.0")
    prompt = os.environ.get("BENCH_PROMPT", "1girl, solo, standing, full body, waving, red scarf, school uniform, looking at viewer")
    seed = int(os.environ.get("BENCH_SEED", "7"))
    steps = int(os.environ.get("BENCH_STEPS", "20"))
    w, h = (int(x) for x in os.environ.get("BENCH_SIZE", "832x1216").split("x"))
    ways = os.environ.get("BENCH_WAYS", "one,phases").split(",")
    from huggingface_hub import snapshot_download
    from atelier.ai import two_stage as twostage
    from atelier.files.paths import HUB
    pose_files = dict(twostage.PARTS)[twostage.POSE]
    fetches = (lambda: snapshot_download(twostage.POSE, cache_dir=str(HUB), allow_patterns=pose_files),
               lambda: requestcheck._tagger(True), lambda: handcheck.ensure_models(True), lambda: handcheck.ensure_feet_model(True),
               # 体の検品（sanity）が使う人の枠と部位分け。取っていなかったので、precise-real の体の検品がいつも
               # 「人の数: Can't load image processor」で読めず、仕上げが「検品できませんでした」で落ちた（run 46198115578）
               lambda: qcparts.fetch(only=["person", "parts"]))
    if set(ways) <= {"draws", "pixels"}:   # 速い確かめは重い検品をしない。体の点の部品だけを、画素の検品の組のときに取る
        fetches = fetches[:1] if "pixels" in ways else ()
    elif all(w_.startswith("handgen-") for w_ in ways):   # 見本を増やす組は、体の点と手・足の模型だけを取る
        fetches = (fetches[0], fetches[2], fetches[3])
    elif set(ways) <= {"handqc"}:   # 手の検品の組は、体の点・タグ・手と足の模型を取る（体の検品も掛けるのでタグも要る）
        fetches = (fetches[0], fetches[1], fetches[2], fetches[3], fetches[4])
    elif set(ways) <= {"mends"}:   # 直しの組は、手・足の囲みを取る検品の部品だけを取る
        fetches = (fetches[0], fetches[2], fetches[3])
    for fetch in fetches:
        try:
            fetch()   # 検品の部品を先に取る（取らないと検品できず、崩れ 0 と読み違える）
        except Exception as e:   # noqa: BLE001
            print("検品の部品を取れませんでした:", e, flush=True)
    result = {"model": model, "prompt": prompt, "seed": seed, "steps": steps, "size": [w, h], "runs": []}
    think = use_thinker()
    if think is not None:
        result["thinker"] = think
        count_thinker(think["calls"])
    painter = Painter(model, steps=steps)
    for way in ways:
        if way == "mends":
            result["runs"].append(run_mends(out, painter, prompt, seed, (w, h)))
            (out / "bench.json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
            continue
        if way.startswith("handgen-"):
            seeds = [int(x) for x in os.environ.get("BENCH_SEEDS", "1,2,3,4,5,6").split(",")]
            result["runs"].append(run_handgen(out, painter, way.split("-", 1)[1], seeds, (w, h)))
            (out / "bench.json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
            continue
        if way == "handqc":
            seeds = [int(x) for x in os.environ.get("BENCH_SEEDS", "1,2,3,4,5,6").split(",")]
            result["runs"].append(run_handqc(out, painter, prompt, seeds, (w, h)))
            (out / "bench.json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
            continue
        if way in ("draws", "pixels"):
            result["runs"].append(run_draws(out, painter, prompt, seed, (w, h), way))
            (out / "bench.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
            continue
        studio = Studio(Words(), painter, out / way)
        studio.way = way
        t = time.perf_counter()
        said = []
        # 窓と同じく途中の絵を受け取り、窓へ渡る絵の数と時刻を残す。受け取らないと、本物の回で筆が何分も動かなくても記録に残らない
        on_preview, shown = shown_log(t)
        used, path = studio.draw(prompt, seed, on_status=lambda m: (said.append(m), print(f"[{way}] {m}", flush=True)), size=(w, h),
                                 on_preview=on_preview)
        secs = round(time.perf_counter() - t, 1)
        shutil.copy(path, out / f"{way}-s{seed}.png")
        from PIL import Image
        from atelier.ai import phase_tools as phasetools
        row = {"way": way, "seconds": secs, "prompt_used": used, "final": final_check(path, prompt),
               "tone": phasetools.tone(Image.open(path).convert("RGB")), "said": said[-40:]}   # 彩度（sat）を 1 回で描いた絵と比べる
        if studio.last_phases:
            row["phases"] = studio.last_phases
            row["per_phase"] = [{"phase": r["phase"], "seconds": r["seconds"], "mem_mb": r.get("mem_mb"), "numbers": r.get("numbers"),
                                 "left": r["after"] if r["fixed"] else r["found"]} for r in studio.last_phases]
            each = out / "phases" / f"s{seed}"
            each.mkdir(parents=True, exist_ok=True)
            for r in studio.last_phases:
                if r.get("image"):
                    shutil.copy(r["image"], each / Path(r["image"]).name)
            src = Path(studio.last_phases[-1]["image"] or "").parent / "phases.json"
            if src.exists():
                shutil.copy(src, each / "phases.json")
        if way == "phases":   # 何工程かかったか、描かない工程を何回描き直したか、全部の工程が検品を通ったか
            import re
            begun = [int(m.group(1)) for m in (re.match(r"工程 (\d+)/\d+「", str(x)) for x in said) if m]
            row["summary"] = {"passed": bool(getattr(studio, "last_passed", False)), "steps": max(begun) if begun else 0,
                              "total": sum(1 for r in (studio.last_phases or []) if r.get("image")),
                              "carried": sum(1 for x in said if "残った崩れとして次の工程へ進みます" in str(x)),
                              "fixes": sum(1 for x in said if "囲みの中だけを直しています" in str(x)),
                              "asked": bool(getattr(studio, "last_asked", None)), "minutes": round(secs / 60, 1),
                              "shown": shown_summary(shown)}
            print("SUMMARY " + json.dumps(row["summary"], ensure_ascii=False), flush=True)
        result["runs"].append(row)
        print(json.dumps({k: v for k, v in row.items() if k != "said"}, ensure_ascii=False), flush=True)
        (out / "bench.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    if think is not None:
        print("THINKER_SUMMARY " + json.dumps(think["calls"], ensure_ascii=False), flush=True)
        (out / "bench.json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    # BENCH_REQUIRE_COMPLETE=1 のときは、Pro モードが最後の工程まで検品を通らなければ落とす（precise-real.yml の段）
    if os.environ.get("BENCH_REQUIRE_COMPLETE") == "1":
        rows = [r for r in result["runs"] if r["way"] == "phases"]
        bad = [r.get("summary") for r in rows if not (r.get("summary") or {}).get("passed")]
        if not rows or bad:
            print("Pro モードが最後の工程まで検品を通らなかった: " + json.dumps(bad, ensure_ascii=False), flush=True)
            sys.exit(1)


if __name__ == "__main__":
    run(Path(sys.argv[1] if len(sys.argv) > 1 else "phase-out"))
