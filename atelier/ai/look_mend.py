"""思考の模型に崩れの囲みを見せて、直し方を教えさせ、直したあとに確かめさせる（精度優先の囲みの直しの中で使う）。

検品が見つけた崩れの囲み（どの題材・どの項目でも同じ道）を、思考の模型（thinker.Vision、画像を読む形）に見せる。
- 見る: thinker.inspect が、囲みを拡大した切り出しと、同じ絵の文脈（左右の対の側、前の工程の同じ所）を並べて読み、
  見えた事実・判断・確かさを返す。1 つの正解の形とは比べず、頼みと文脈との食い違いを見る
- 教える: 判断が崩れ（wrong）なら、同じ切り出しで「何がどう食い違っていて、どう直すか」を問い、直しの言葉と強さを返させる
- 確かめる: 直した絵の同じ囲みを、もう一度見せる。崩れのままか判らないままなら、前の答えを添えて別の直し方を問う
判らない（unknown）・確かでない答えは推測で埋めず、崩れと同じく扱う（直して確かめ直す）。進まない回が続けば
stall.py で止め、「判らないまま／崩れたまま」として囲みの場所を付けて出す
"""
from __future__ import annotations

import json
import re

from atelier.ai import thinker

FIX_SYSTEM = ("You help repair one area of a picture. The first image is the enlarged area that disagrees with the request "
              "or with its context images. Do not guess. Reply with one JSON object only: "
              '{"wrong": "what exactly disagrees, in a few words", "fix": "short english tags describing how the area should look '
              'after the repair, only about things already in this area", "strength": 0.3-0.8}. '
              "Never add people, animals, places or objects that are not already in the request.")
MOST_FIX_WORDS = 8     # 直しの言葉の数の上限（多いと頼みの言葉が埋もれる。thinker の MOST_WORDS と同じ）
MOST_TAG_WORDS = 6     # 1 つの言葉の語数の上限（文を渡さない）
FIX_STRENGTH = (0.3, 0.8)   # 直しの強さの幅（強すぎると物が変わった。0.75 で手が崩れた run 46192219280）


def box_of(mask) -> tuple[int, int, int, int] | None:
    """囲み（L の絵）の外枠"""
    import numpy as np
    a = np.asarray(mask.convert("L")) > 0
    ys, xs = np.nonzero(a)
    if not len(xs):
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def fix_words_ok(words, prompt, negative=()) -> tuple[list[str], list[str]]:
    """直しの言葉を頼みと照らす。頼みに無い人物・動物・場所、打ち消した物、頼みの語を変える語は捨てる。
    形を正す言葉（その囲みにもうある物の形）は通す。許す語の表で絞ると、絵を見て出した具体的な直し方が全部捨てられたため"""
    low = str(prompt).lower()
    neg = [n.strip().lower() for n in negative if str(n).strip()]
    asked = set(thinker._tags(prompt))
    keep, drop = [], []
    for w in thinker._tags(words):
        if len(w.split()) > MOST_TAG_WORDS:
            drop.append(f"{w}（長すぎる）")
        elif any(thinker._has(w, p) for p in thinker.PERSON + thinker.ANIMAL) and not any(
                thinker._has(w, p) and thinker._has(low, p) for p in thinker.PERSON + thinker.ANIMAL):
            drop.append(f"{w}（頼みに無い人物・動物）")
        elif any(thinker._has(w, p.lower()) for p in thinker.PLACES) and not any(
                thinker._has(w, p.lower()) and thinker._has(low, p.lower()) for p in thinker.PLACES):
            drop.append(f"{w}（頼みと違う場所）")
        elif any(n and thinker._has(w, n) for n in neg):
            drop.append(f"{w}（打ち消した物）")
        elif any(w in g and (asked & g) and w not in asked for g in thinker.CLASH):
            drop.append(f"{w}（頼みの語を変える）")
        elif w not in keep:
            keep.append(w)
    return keep[:MOST_FIX_WORDS], drop


def parse_fix(reply) -> dict | None:
    m = re.search(r"\{.*\}", str(reply), re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(d, dict) or not isinstance(d.get("fix", ""), str) or not d.get("fix"):
        return None
    s = d.get("strength")
    if not isinstance(s, (int, float)) or isinstance(s, bool):
        s = None
    else:
        s = min(FIX_STRENGTH[1], max(FIX_STRENGTH[0], float(s)))
    return {"wrong": str(d.get("wrong", ""))[:200], "fix": d["fix"], "strength": s}


def judge(vision, image, box, request: str, item: str, previous=None) -> dict:
    """囲みが頼みや文脈と食い違うかを、同じ問いを 2 回（そのままの絵と左右反転の絵）聞いて決める。
    2 回の判断がそろったときだけ、その判断（ok / wrong）にする。そろわない・答えないときは unknown（推測で埋めない）。
    模型が自分で言う確かさの数は使わない。小さい模型は崩れていない手も「指が 6 本」と言い切った（vision-probe run 46249811446）"""
    from PIL import ImageOps
    first = thinker.inspect(vision, image, box, request, item, previous=previous)
    x0, y0, x1, y1 = box
    mbox = (image.width - x1, y0, image.width - x0, y1)
    second = thinker.inspect(vision, ImageOps.mirror(image), mbox, request, item,
                             previous=ImageOps.mirror(previous) if previous is not None else None)
    a, b = first.get("answer"), second.get("answer")
    va, vb = (a or {}).get("verdict"), (b or {}).get("verdict")
    agreed = va in ("ok", "wrong") and va == vb
    return {"verdict": va if agreed else "unknown", "answers": [va, vb], "seen": (a or {}).get("seen", []),
            "why": (a or {}).get("why", ""), "note": "" if agreed else "2 回の答えがそろわないので、判らないとします"}


def look(vision, image, mask, request: str, item: str, previous=None, tried=(), negative=()) -> dict:
    """検品が崩れと言った囲みを見せ、直し方（直しの言葉と強さ）を返させる。描き直すかどうかは決めない（検品の崩れは必ず直す）。
    返す欄: verdict（2 回の問いでそろった判断、そろわなければ unknown）・answers・seen・why・words・strength・dropped・box・note"""
    box = box_of(mask)
    base = {"verdict": "unknown", "answers": [], "seen": [], "why": "", "words": "", "strength": None, "dropped": [],
            "box": list(box) if box else None, "note": ""}
    if box is None:
        return {**base, "note": "囲みがありません"}
    if vision is None or not vision.ready():
        return {**base, "note": "画像を読む模型がありません"}
    out = {**base, **judge(vision, image, box, request, item, previous)}
    crop = thinker.zoom(image, box)
    text = (f"request: {request}\nitem: {item}\nthe inspection found: {item}\n"
            + (f"what was seen: {'; '.join(out['seen'])}\n" if out["seen"] else "")
            + (f"repairs already tried that did not work: {'; '.join(str(t) for t in tried)}\n" if tried else ""))
    try:
        fix = parse_fix(vision.ask([crop], f"{FIX_SYSTEM}\n\n{text}"))
    except Exception as e:   # 模型が落ちても描く流れを止めない
        return {**out, "note": f"直し方を答えませんでした（{type(e).__name__}）"}
    if fix is None:
        return {**out, "note": (out["note"] + " " if out["note"] else "") + "直し方の答えが決まった形に合いません"}
    keep, drop = fix_words_ok(fix["fix"], request, negative)
    return {**out, "words": ", ".join(keep), "strength": fix["strength"], "dropped": drop, "wrong": fix["wrong"]}


def recheck(vision, image, mask, request: str, item: str, previous=None) -> dict:
    """直したあとの確かめ。2 回の問いでそろった判断を返す（そろわなければ unknown）"""
    box = box_of(mask)
    if box is None or vision is None or not vision.ready():
        return {"verdict": "unknown", "answers": [], "box": list(box) if box else None, "note": "確かめられません"}
    return {**judge(vision, image, box, request, item, previous), "box": list(box)}


def unresolved(rec) -> bool:
    """まだ直っていない（崩れのまま、または判らないまま）か"""
    return rec.get("verdict") != "ok"
