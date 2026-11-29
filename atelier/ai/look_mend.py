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


PLACE_GRID = 4    # 絵を 4×4 の升に分けて場所を答えさせる（座標の数を答えさせると、小さい模型はでたらめな数を返す）
PLACE_SYSTEM = ("The image is divided into a labelled grid (columns A-D from left, rows 1-4 from top). The inspection says the "
                "picture disagrees with the request in a way that has no single place yet (a missing object, too many or too "
                "few objects, a wrong background). Do not guess. Reply with one JSON object only: "
                '{"action": "add" or "remove" or "change", "cells": ["B2", ...], "why": "a few words"}. '
                "For add, name the empty cells where the missing thing fits the picture; for remove, the cells holding the "
                "extra things; for change, the cells that are wrong. Name only cells you can see.")


def _grid(image, n=PLACE_GRID):
    """升の名前を書いた絵（見せる用）"""
    from PIL import ImageDraw
    im = image.convert("RGB").copy()
    d = ImageDraw.Draw(im)
    w, h = im.size
    for i in range(1, n):
        d.line([(w * i // n, 0), (w * i // n, h)], fill=(255, 0, 0), width=2)
        d.line([(0, h * i // n), (w, h * i // n)], fill=(255, 0, 0), width=2)
    for c in range(n):
        for r in range(n):
            x, y = w * c // n + 4, h * r // n + 4
            d.rectangle([x, y, x + 22, y + 14], fill=(255, 255, 255))
            d.text((x + 2, y + 1), f"{chr(65 + c)}{r + 1}", fill=(255, 0, 0))
    return im


def _cells(reply, n=PLACE_GRID):
    m = re.search(r"\{.*\}", str(reply), re.S)
    if not m:
        return None, set()
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None, set()
    if not isinstance(d, dict):
        return None, set()
    got = set()
    for c in d.get("cells") or []:
        c = str(c).strip().upper()
        if len(c) >= 2 and "A" <= c[0] < chr(65 + n) and c[1:].isdigit() and 1 <= int(c[1:]) <= n:
            got.add((ord(c[0]) - 65, int(c[1:]) - 1))
    act = d.get("action") if d.get("action") in ("add", "remove", "change") else None
    return act, got


def place(vision, image, request: str, flaw: str, n=PLACE_GRID) -> dict:
    """囲みの無い崩れ（数の違い、描かれていない物、背景の違い）に、描き足す・消す・直す場所を思考の模型に決めさせる。
    升の名前を書いた絵を、そのままと左右反転で 2 回見せ、2 回とも挙げた升だけを囲みにする（そろわなければ囲まない＝判らない）。
    返す欄: boxes（(枠, 崩れ) の並び）・action・answers・note"""
    from PIL import ImageOps
    if vision is None or not vision.ready():
        return {"boxes": [], "action": None, "answers": [], "note": "画像を読む模型がありません"}
    text = f"{PLACE_SYSTEM}\n\nrequest: {request}\nthe inspection found: {flaw}"
    try:
        a1, c1 = _cells(vision.ask([_grid(image, n)], text), n)
        a2, c2 = _cells(vision.ask([_grid(ImageOps.mirror(image), n)], text), n)
    except Exception as e:   # 模型が落ちても描く流れを止めない
        return {"boxes": [], "action": None, "answers": [], "note": f"場所を答えませんでした（{type(e).__name__}）"}
    c2 = {(n - 1 - c, r) for c, r in c2}   # 反転の升を元の向きに戻す
    both = sorted(c1 & c2)
    answers = [sorted(c1), sorted(c2)]
    if not both or a1 != a2:
        return {"boxes": [], "action": None, "answers": answers, "note": "2 回の答えの場所がそろわないので、判らないとします"}
    w, h = image.size
    boxes = [((w * c // n, h * r // n, w * (c + 1) // n, h * (r + 1) // n), f"{a1}: {flaw}") for c, r in both]
    return {"boxes": boxes, "action": a1, "answers": answers, "note": ""}
