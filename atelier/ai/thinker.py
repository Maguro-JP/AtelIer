"""考える役: 思考の模型（言葉の模型）が、工程と直しの手順を考え、「AI の補完の指示」として描く模型に渡す。

描く模型は、頼みの言葉から絵を出すだけで、どこが崩れたかも、何で埋めればよいかも考えない。
そこで、検品の結果（崩れの場所と種類、描かれていない物、部位）を思考の模型に渡し、
直しの手順（囲む所、直し方、補完の言葉、強さ）を決まった形（JSON）で答えさせる。

利用者の指示（頼みの言葉）と AI の補完の指示は別の物として持つ。
- 補完の言葉は、その工程の、その囲みの中の描き直しにだけ足す。頼みの言葉・描くワード・履歴には足さない
- 補完は頼みと食い違ってはいけない。頼みに無い人物・動物、頼みと違う場所、打ち消した物を含む語は捨てる（check_words）
- 思考の模型が無い・答えない・形に合わない答えを返したときは、決まった手順（rules）が代わりを務める
- 思考の模型は間違える前提で扱う。答えは形・値の幅・頼みとの照らし合わせを通った物だけを使う
- 役目は間違いの直しだけ。直す間違い（検品の崩れ、描かれていない物）が 1 つも紐づかない補完は出さない。
  頼みに書いてある物（空の色、時間、天気）を変える語、頼みに無い好み（雰囲気、画風、光の演出）の語は捨てる
- 何も覚えない。答えや結果を次の既定・手本・言葉に積み上げず、同じ絵に寄せない。決まりは間違いの見つけ方と直し方だけ
"""
from __future__ import annotations

import json
import os
import re

HOWS = ("erase_redraw", "move", "rotate", "paste", "none")   # 直し方: 消して描く、移す、回す、切って貼る、直さない
AREAS = ("regions", "background", "person", "shape", "whole")   # 囲む所: 検品の枠、背景、人物、崩れの形、絵の全体
STRENGTH = (0.2, 0.85)   # 強さの幅。これより弱いと変わらず、強いと物が変わった（phases の MEND・FIXES の幅に合わせた。私の推測）
MOST_WORDS = 8           # 補完の言葉の数の上限。多いと頼みの言葉が埋もれる（私の推測）

# 場所ごとに、その場所に当たり前にある物の言葉。頼みにその場所があるときだけ、補完に使ってよい
SCENE = {
    "school": ["school building", "windows"], "学校": ["school building", "windows"],
    "classroom": ["classroom", "desks", "chalkboard", "windows"], "教室": ["classroom", "desks", "chalkboard", "windows"],
    "sky": ["sky"], "空": ["sky"],
    "sunset": ["sunset", "orange sky"], "夕日": ["sunset", "orange sky"],
    "夕暮れ": ["sunset", "orange sky"], "evening": ["evening", "orange sky"],
    "station": ["train station", "platform", "railway tracks"], "駅": ["train station", "platform", "railway tracks"],
    "platform": ["platform", "railway tracks"], "ホーム": ["platform", "railway tracks"],
    "shrine": ["shrine", "torii", "stone path", "lanterns"], "神社": ["shrine", "torii", "stone path", "lanterns"],
    "参道": ["stone path", "torii"], "torii": ["torii"],
    "sea": ["sea", "waves", "horizon"], "海": ["sea", "waves", "horizon"], "ocean": ["ocean", "waves", "horizon"],
    "beach": ["beach", "sand", "waves"], "海辺": ["beach", "sea", "waves"],
    "town": ["town", "houses", "rooftops"], "町": ["town", "houses", "rooftops"], "街": ["city", "buildings", "street"],
    "city": ["city", "buildings", "street"], "street": ["street", "road"], "道": ["path", "road"],
    "forest": ["forest", "trees", "foliage"], "森": ["forest", "trees", "foliage"],
    "path": ["path"], "小道": ["path", "dirt path"],
    "rain": ["rain", "wet ground", "puddles"], "雨": ["rain", "wet ground", "puddles"],
    "shopping street": ["shopping street", "shop signs", "storefronts"], "商店街": ["shopping street", "shop signs", "storefronts"],
    "room": ["room", "wall", "floor"], "部屋": ["room", "wall", "floor"], "indoors": ["indoors", "wall", "floor"],
    "park": ["park", "trees", "grass"], "公園": ["park", "trees", "grass"],
    "mountain": ["mountain", "sky"], "山": ["mountain", "sky"], "river": ["river", "water"], "川": ["river", "water"],
    "night": ["night", "night sky"], "夜": ["night", "night sky"],
}
# 部位や崩れの種類ごとに、形を正す言葉。頼みの中身を変えない（物を足さない）言葉だけを置く
PART = {
    "hand": ["correct hand", "five fingers"], "foot": ["correct foot"], "face": ["correct face", "symmetrical eyes"],
    "eyes": ["detailed eyes", "eye highlights"], "hair": ["neat hair strands"], "wear": ["clean clothing folds"],
    "line": ["clean lines"], "light": [], "shadow": [], "color": ["clean coloring"],
    "detail": ["fine details"], "perspective": ["correct perspective"], "background": [],
}
NEUTRAL = {w for ws in PART.values() for w in ws}   # 雰囲気・画風・光の演出の語（high quality、warm light など）は置かない

# 頼みに書いてある物を変えないための組。同じ組の別の語が頼みにあれば、その語は捨てる（青空の頼みに夕焼けを足さない）
CLASH = [
    {"sunset", "orange sky", "evening", "dusk", "night", "night sky", "day", "daytime", "noon", "morning", "blue sky",
     "starry sky", "dawn", "sunrise", "夕暮れ", "夕日", "夜", "昼", "朝", "青空"},
    {"rain", "wet ground", "puddles", "sunny", "snow", "snowing", "clear sky", "cloudy sky", "overcast", "fog"},
]

PERSON = ("girl", "boy", "woman", "man", "person", "people", "child", "children", "kid", "lady", "male", "female",
          "1girl", "1boy", "2girls", "2boys", "multiple", "crowd", "couple", "人", "少女", "少年", "女性", "男性", "子ども")
ANIMAL = ("dog", "cat", "bird", "horse", "fox", "animal", "犬", "猫", "鳥", "馬", "動物")
PLACES = tuple(SCENE) + ("cafe", "kitchen", "bedroom", "castle", "village", "desert", "snow", "cave", "space",
                         "underwater", "airport", "bridge", "island", "field", "garden", "lake")


def _tags(text) -> list[str]:
    return [t.strip().lower() for t in re.split(r"[,、\n]", str(text)) if t.strip()]


def _has(low: str, word: str) -> bool:
    return re.search(r"(?<![a-z])" + re.escape(word) + r"s?(?![a-z])", low) is not None


def places(prompt) -> list[str]:
    """頼みにある場所の語（SCENE の鍵）。長い語を先に見る（「shopping street」を「street」より先に）"""
    low = " " + str(prompt).lower() + " "
    out = []
    for k in sorted(SCENE, key=len, reverse=True):
        if _has(low, k.lower()) and not any(k in o for o in out):
            out.append(k)
    return out


def allowed(prompt) -> set[str]:
    """補完に使ってよい言葉: 頼みのタグ、頼みの場所に当たり前にある物、形を正す言葉"""
    ok = set(_tags(prompt)) | NEUTRAL
    for p in places(prompt):
        ok |= set(SCENE[p])
    return ok


# 線を残し強める語。線は下絵として扱い色で消えてよいので、線を強調する画風（漫画・線画など）の頼みのときだけ使う
LINE_WORDS = ("lineart", "line art", "clean lines", "bold outline", "outline", "thick outline", "inked", "ink lines", "linework")
LINE_STYLES = ("lineart", "line art", "manga", "comic", "monochrome", "greyscale", "ink", "sketch", "outline",
               "漫画", "マンガ", "線画", "モノクロ", "白黒")


def line_style(prompt) -> bool:
    low = str(prompt).lower()
    return any(w in low for w in LINE_STYLES)


CHUNK_WORDS = 4   # 区切りの無いこの語数以上の塊は、文として返った物とみなしてタグに割る（Qwen3.5 4B が文の塊で返した）


def split_chunks(words, prompt) -> tuple[list[str], list[str]]:
    """文の塊をタグに割る。(割ったタグ, 割れずに残った語)。
    塊の中から、許す語（頼みのタグ、頼みの場所の物、形を正す言葉）に一致する 1〜3 語の並びを長い順に拾う。
    残った語は頼んでいない物として捨てる側に回す（頼みに無い物を塊に紛れ込ませない）"""
    ok = allowed(prompt)
    tags, rest = [], []
    for t in _tags(words):
        w = re.sub(r"\b(and|with|on|in|the|a|an|of)\b", " ", t)
        parts = w.split()
        if len(parts) < CHUNK_WORDS:
            tags.append(t)
            continue
        i = 0
        while i < len(parts):
            for n in (3, 2, 1):
                g = " ".join(parts[i:i + n])
                if len(parts[i:i + n]) == n and g in ok:
                    tags.append(g)
                    i += n
                    break
            else:
                rest.append(parts[i])
                i += 1
    return list(dict.fromkeys(tags)), rest


def check_words(words, prompt, negative=()) -> tuple[list[str], list[str]]:
    """補完の言葉を頼みと照らす。(使う語, 捨てた語と理由)。
    捨てるのは、頼みに無い人物・動物（新しい人物）、頼みに無い場所（違う場所）、打ち消した物、許す語の表に無い語（頼んでいない物）"""
    low_prompt = str(prompt).lower()
    neg = [n.strip().lower() for n in negative if str(n).strip()]
    ok = allowed(prompt)
    keep, drop = [], []
    asked = set(_tags(prompt))
    split, rest = split_chunks(words, prompt)
    drop += [f"{w}（頼んでいない物）" for w in rest]
    for w in split:
        if any(lw in w for lw in LINE_WORDS) and not line_style(prompt):
            drop.append(f"{w}（線を強める画風の頼みではない）")
            continue
        clash = next((g for g in CLASH if w in g and (asked & g) and w not in asked), None)
        if clash:
            drop.append(f"{w}（頼みにある「{'、'.join(sorted(asked & clash))}」を変える）")
        elif any(_has(w, p) for p in PERSON + ANIMAL) and not any(_has(w, p) and _has(low_prompt, p) for p in PERSON + ANIMAL):
            drop.append(f"{w}（頼みに無い人物・動物）")
        elif any(_has(w, p.lower()) for p in PLACES) and not any(_has(w, p.lower()) and _has(low_prompt, p.lower()) for p in PLACES) \
                and w not in ok:
            drop.append(f"{w}（頼みと違う場所）")
        elif any(n and _has(w, n) for n in neg):
            drop.append(f"{w}（打ち消した物）")
        elif w not in ok:
            drop.append(f"{w}（頼んでいない物）")
        elif w not in keep:
            keep.append(w)
    return keep[:MOST_WORDS], drop


def _kind_of(item: str, regions) -> str:
    """直す項目と枠の種類から、PART の鍵を選ぶ"""
    types = [t for _b, t in (regions or [])]
    for t in ("hand", "foot", "face", "perspective"):
        if t in types:
            return t
    table = {"手": "hand", "足": "foot", "顔": "face", "目の光": "eyes", "頼んだ物": "wear", "線の強弱": "line",
             "線の途切れ": "line", "影": "shadow", "影の締まり": "shadow", "色の差": "color", "塗り残し": "color",
             "ディテール": "detail", "遠近の収束": "perspective", "背景": "background", "光": "light"}
    for k, v in table.items():
        if k in str(item):
            return v
    return ""


def rules(prompt, phase: str, item: str, flaws=(), missing=(), regions=()) -> dict:
    """思考の模型が無いときの決まった手順。描かれていない物・背景の崩れには頼みの場所の言葉、部位の崩れには形を正す言葉"""
    words: list[str] = []
    miss = [str(m).lower() for m in missing]
    scene = places(prompt)
    if item == "背景" or any(any(_has(m, p.lower()) for p in scene) for m in miss):
        area = "background"
        for p in scene:
            words += SCENE[p]
    else:
        area = "regions" if regions else "shape"
    words += [m for m in miss if m in _tags(prompt)]   # 描かれていない頼みの語は、補完ではなく頼みの語として強める
    words += PART.get(_kind_of(item, regions), [])
    keep, _drop = check_words(", ".join(words), prompt)
    return {"area": area, "how": "erase_redraw", "words": ", ".join(keep), "strength": None, "source": "rules"}


SYSTEM = ("You assist an image model that repairs one area of a picture. Reply with one JSON object only: "
          '{"area": one of ' + "|".join(AREAS) + ', "how": one of ' + "|".join(HOWS) +
          ', "words": "short english tags for what should appear inside the repaired area", "strength": 0.2-0.85}. '
          "Use only things the request already contains or that naturally belong to its place. "
          "Never add people, animals, places or objects the request does not contain. "
          "words must be a few short comma separated tags of one to three words each (for example: school building, windows), "
          "not a sentence.")


def ask_model(model, prompt, phase, item, flaws, missing, regions) -> str:
    """思考の模型に問う。model は engine.Words と同じ形（ask を持つ物）"""
    text = json.dumps({"request": str(prompt), "phase": phase, "item": item, "flaws": [str(f) for f in flaws][:6],
                       "missing": [str(m) for m in missing][:6],
                       "regions": [t for _b, t in (regions or [])][:6]}, ensure_ascii=False)
    return model.ask(SYSTEM, text, max_tokens=120, one_line=False)


def parse(reply: str) -> dict | None:
    """答えの JSON を取り出し、形と値の幅を確かめる。合わなければ None"""
    m = re.search(r"\{.*\}", str(reply), re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(d, dict) or d.get("area") not in AREAS or d.get("how") not in HOWS:
        return None
    w = d.get("words", "")
    if isinstance(w, list) and all(isinstance(x, str) for x in w):
        # Qwen3.5 4B は言葉を配列で返した（thinker-bench 46166400378 で 9 件中 9 件）。語の並びとして受ける
        w = ", ".join(w)
    if not isinstance(w, str):
        return None
    d["words"] = w
    s = d.get("strength")
    if s is not None:
        if not isinstance(s, (int, float)) or not STRENGTH[0] <= float(s) <= STRENGTH[1]:
            return None
        s = float(s)
    return {"area": d["area"], "how": d["how"], "words": d.get("words", ""), "strength": s}


def _default_model():
    try:
        from atelier.ai.engine import Words
        w = Words()
        return w if w.ready() else None
    except Exception:   # 言葉の模型の部品が無い機械でも、決まった手順で進める
        return None


NONE = {"area": "", "how": "none", "words": "", "strength": None, "source": "none", "dropped": [], "note": ""}


def complement(prompt, phase: str, item: str, flaws=(), missing=(), regions=(), negative=(), model="auto") -> dict:
    """直しの手順と AI の補完の指示を返す。
    返す欄: area・how・words（補完の言葉、頼みと照らし済み）・strength・source（thinker か rules）・dropped（捨てた語）・note"""
    if not list(flaws) and not list(missing):
        # 直す間違いが 1 つも無い所には、何も指示しない（好みを足して絵の向きを寄せない）
        return {"area": "", "how": "none", "words": "", "strength": None, "source": "none", "dropped": [],
                "note": "直す間違いが無いので、補完の指示はありません"}
    base = rules(prompt, phase, item, flaws, missing, regions)
    if model == "auto":
        model = _default_model()
    # 壊さないことが先: 思考の模型が無い・落ちた・形の合わない答え・頼みと食い違う答えのときは、補完を 0 件にし、
    # 今までと同じ言葉で描く（決まった手順の言葉も足さない。思考の模型が答えたときの土台にだけ使う）
    if model is None:
        return {**NONE, "note": "思考の模型が無いので、補完はしません"}
    try:
        ans = parse(ask_model(model, prompt, phase, item, flaws, missing, regions))
    except Exception as e:   # 模型が落ちても描く流れを止めない
        return {**NONE, "note": f"思考の模型が答えませんでした（{type(e).__name__}）。補完はしません"}
    if ans is None:
        return {**NONE, "note": "思考の模型の答えが決まった形に合わないので、補完はしません"}
    keep, drop = check_words(ans["words"], prompt, negative)
    if drop and not keep:
        return {**NONE, "dropped": drop, "note": "思考の模型の言葉が頼みと食い違うので、補完はしません"}
    # 決まった手順の言葉（場所・部位）を土台にし、思考の模型の言葉は照らし合わせを通った物だけ足す
    words = list(dict.fromkeys(_tags(base["words"]) + keep))[:MOST_WORDS]
    return {"area": ans["area"], "how": ans["how"], "words": ", ".join(words), "strength": ans["strength"],
            "source": "thinker", "dropped": drop, "note": ""}


def merge(user_words: str, extra: str) -> str:
    """描く模型に渡す言葉。利用者の指示を主（先頭）に置き、補完は後ろに足す。利用者の言葉に既にある語は重ねない"""
    have = set(_tags(user_words))
    add = [w for w in _tags(extra) if w not in have]
    return f"{user_words}, {', '.join(add)}" if add and user_words else (user_words or ", ".join(add))


# 調べて検品する: 検品の表に無い題材（知らない機材、特定の建物など）を、正しく描けているか確かめる項目を作る。
# 人物以外の検品（atelier/qc の下）へのつなぎ口は research(subject) -> checklist。項目の形は
#   {"name": 確かめる物, "kind": count|shape|ratio|order, "expect": 期待（数・形の語・比の数・並びの語の列）, "source": "words_model"|"web"}
# 調べ方は言葉の模型の知識が先。外へ取りに行くのは、ask_web（利用者にその場で聞く窓）が許したときだけ。
# 残すのは確かめる項目だけで、描く言葉や既定には積まない（絵の向きを寄せない）
CHECK_KINDS = ("count", "shape", "ratio", "order")
MOST_ITEMS = 8

RESEARCH_SYSTEM = ("List facts to verify that a drawing of the given subject is correct. Reply with one JSON array only, each item "
                   '{"name": "part name", "kind": "count|shape|ratio|order", "expect": number, word, ratio or list of words}. '
                   "Only physical facts of the real subject (part counts, shapes, proportions, order of parts). No style, mood or colors "
                   "unless the subject always has that color. If you do not know the subject, reply [].")


def parse_checklist(reply, source="words_model") -> list[dict]:
    """答えの JSON の配列から、形と値の幅に合う項目だけを取る"""
    m = re.search(r"\[.*\]", str(reply), re.S)
    if not m:
        return []
    try:
        items = json.loads(m.group(0))
    except ValueError:
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict) or it.get("kind") not in CHECK_KINDS or not str(it.get("name", "")).strip():
            continue
        e = it.get("expect")
        k = it["kind"]
        if k == "count" and not (isinstance(e, int) and not isinstance(e, bool) and 0 <= e <= 100):
            continue
        if k == "ratio" and not (isinstance(e, (int, float)) and not isinstance(e, bool) and 0 < float(e) <= 100):
            continue
        if k == "shape" and not (isinstance(e, str) and e.strip()):
            continue
        if k == "order" and not (isinstance(e, list) and len(e) >= 2 and all(isinstance(x, str) for x in e)):
            continue
        out.append({"name": str(it["name"]).strip(), "kind": k, "expect": e, "source": source})
    return out[:MOST_ITEMS]


def _research(subject: str, model="auto", ask_web=None, fetch=None) -> dict:
    """題材を正しく描けているか確かめる項目（checklist）を作る。
    返す欄: subject・checklist（項目の列）・source（words_model / web / none）・note。
    ask_web(subject) -> bool は利用者にその場で外へ取りに行く許しを聞く窓。fetch(subject) -> str は許されたときだけ呼ぶ取り手"""
    subject = str(subject).strip()
    if not subject:
        return {"subject": subject, "checklist": [], "source": "none", "note": "題材がありません"}
    if model == "auto":
        model = _default_model()
    items: list[dict] = []
    note = ""
    if model is not None:
        try:
            items = parse_checklist(model.ask(RESEARCH_SYSTEM, subject, max_tokens=300, one_line=False))
        except Exception as e:   # 模型が落ちても描く流れを止めない
            note = f"思考の模型が答えませんでした（{type(e).__name__}）"
    else:
        note = "思考の模型がありません"
    if items:
        return {"subject": subject, "checklist": items, "source": "words_model", "note": note}
    if ask_web is not None and fetch is not None and ask_web(subject):
        try:
            text = fetch(subject)
            if model is not None:   # 取ってきた文から項目を作るのも思考の模型。文そのものは残さない
                items = parse_checklist(model.ask(RESEARCH_SYSTEM, f"{subject}\n\nreference:\n{str(text)[:3000]}",
                                                  max_tokens=300, one_line=False), source="web")
        except Exception as e:
            note = f"外から取れませんでした（{type(e).__name__}）"
        if items:
            return {"subject": subject, "checklist": items, "source": "web", "note": note}
    return {"subject": subject, "checklist": [], "source": "none", "note": note or "確かめる項目を作れませんでした"}


# 画像を読む形（Qwen3.5 の mmproj を llama.cpp の llama-mtmd-cli で読む）。
# AI の目は大体でしか見ず、分からない所を誤魔化して埋める。そこで次の 3 つを決まりにする。
# 1. 答えを「見えた事実（seen）」「判断（verdict）」「確かさ（certainty）」に分け、判断できない所は unknown と返させる。
#    unknown や確かさの低い答えは推測で埋めずに使わない（usable が偽）。崩れが無いとも読まない（検品の側で読めなかった物として扱う）
# 2. 縮めた全体ではなく、囲みを拡大した切り出し（zoom）を読ませる。細部は全体の縮小では潰れる
# 3. 1 つの正解の形と比べず、頼みと、同じ絵の中の文脈（左右の対の側、前の工程の同じ所）との食い違いを見させる
VERDICTS = ("ok", "wrong", "unknown")
AGAINST = ("request", "left_right", "previous", "none")
ZOOM = 448       # 切り出しを拡大する長い辺の画素。mmproj が読む大きさに合わせる（私の推測）
MARGIN = 0.15    # 囲みの周りに足す余白の割合（縁で切れた物を読み違えないため。私の推測）

VISION_SYSTEM = ("You inspect one enlarged crop of a picture. Do not guess. Reply with one JSON object only: "
                 '{"seen": ["short facts you can actually see"], "verdict": "ok|wrong|unknown", '
                 '"certainty": 0.0-1.0, "against": "request|left_right|previous|none", "why": "short reason"}. '
                 "Judge only by disagreement with the request text and with the other images given as context "
                 "(the mirrored side of the same picture, the same area in the previous step). "
                 "Do not compare with an ideal or typical shape. If you cannot see it clearly, verdict must be unknown.")


def zoom(image, box, size: int = ZOOM, margin: float = MARGIN):
    """囲み (x0, y0, x1, y1) に余白を足して切り出し、長い辺を size に拡大する（縮めた全体では細部が潰れる）"""
    from PIL import Image
    x0, y0, x1, y1 = (float(v) for v in box)
    mw, mh = (x1 - x0) * margin, (y1 - y0) * margin
    x0, y0 = max(0, int(x0 - mw)), max(0, int(y0 - mh))
    x1, y1 = min(image.width, int(x1 + mw)), min(image.height, int(y1 + mh))
    if x1 <= x0 or y1 <= y0:
        return None
    crop = image.crop((x0, y0, x1, y1))
    k = size / max(crop.size)
    return crop.resize((max(1, round(crop.width * k)), max(1, round(crop.height * k))), Image.LANCZOS)


def mirror_box(box, width: int):
    """左右の対の側の囲み（同じ絵の中の文脈として並べる）"""
    x0, y0, x1, y1 = box
    return (width - x1, y0, width - x0, y1)


def parse_vision(reply) -> dict | None:
    """画像を読んだ答えを確かめる。形に合わなければ None。unknown はそのまま unknown として返す（推測で埋めない）"""
    m = re.search(r"\{.*\}", str(reply), re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(d, dict) or d.get("verdict") not in VERDICTS:
        return None
    seen = d.get("seen", [])
    if isinstance(seen, str):
        seen = [seen]
    if not isinstance(seen, list) or not all(isinstance(x, str) for x in seen):
        return None
    c = d.get("certainty", 0.0)   # 模型が自分で言う確かさは使わない（小さい模型は崩れていない手も言い切った）。形だけ確かめる
    if not isinstance(c, (int, float)) or isinstance(c, bool) or not 0.0 <= float(c) <= 1.0:
        c = 0.0
    against = d.get("against", "none")
    if against not in AGAINST:
        against = "none"
    verdict = d["verdict"]
    if verdict != "unknown" and not seen:
        verdict = "unknown"   # 見えた事実を挙げない判断は、見ずに決めた物として扱う
    return {"seen": seen[:8], "verdict": verdict, "certainty": float(c), "against": against, "why": str(d.get("why", ""))[:200]}


def usable(ans) -> bool:
    """使ってよい判断か。2 回（左右反転を含む）聞いて判断がそろった物だけ（agreed）。unknown・そろわない・形に合わない答えは使わない。
    使ってよい判断も、描き直すかどうかは決めない（DECIDES_REDRAW）。直し方の言葉と「判らない」を出す役だけ"""
    return bool(ans) and ans["verdict"] in ("ok", "wrong") and bool(ans.get("agreed"))


DECIDES_REDRAW = False   # 思考の模型の判断で描き直すかを決めない（vision-probe 46249811446: Gemma 3 4B は崩れていない手も「6 本」、
                         # Qwen3.5 2B は崩れていない手を「4 本」と言い切った）。描き直すかは数字の検品が決める
NO_THINK = "/no_think"   # 考える欄で出す長さを使い切って答えが切れた（Qwen3.5 2B、崩れた手 2 つ）。考えさせずに答えさせる


class Vision:
    """llama-mtmd-cli で画像を読む。部品（llama-mtmd-cli、言葉の模型の gguf、mmproj）が揃わなければ ready が偽。
    置き場は LLM_HOME/gguf（C:\\LLM と同じ決まり）。llama-mtmd-cli は ATELIER_MTMD か PATH から探す"""

    def __init__(self, model=None, mmproj=None, cli=None):
        import os
        import shutil
        from pathlib import Path
        from atelier.files.paths import find_gguf
        self.model = Path(model) if model else find_gguf("Qwen3.5-4B-Q4_K_M.gguf")
        self.mmproj = Path(mmproj) if mmproj else (find_gguf("mmproj-F16.gguf") or find_gguf("mmproj-BF16.gguf"))
        self.cli = cli or os.environ.get("ATELIER_MTMD") or shutil.which("llama-mtmd-cli")

    HANDLERS = ("MTMDChatHandler", "Qwen25VLChatHandler")   # llama-cpp-python 0.3.38 で Qwen3.5 2B の mmproj を読めた（vision-probe 46249811446）

    def _python(self):
        """アプリが既に持つ llama-cpp-python の受け口。読めればこちらを先に使う（別の実行ファイルを配らずに済む）"""
        if getattr(self, "_llm", None) is not None:
            return self._llm
        try:
            from llama_cpp import Llama
            from llama_cpp import llama_chat_format as fmt
        except ImportError:
            return None
        for h in self.HANDLERS:
            if hasattr(fmt, h):
                try:
                    self._llm = Llama(model_path=str(self.model), chat_handler=getattr(fmt, h)(clip_model_path=str(self.mmproj), verbose=False),
                                      n_ctx=4096, verbose=False)
                    return self._llm
                except Exception:   # この受け口では読めない。次を試す
                    continue
        return None

    def ready(self) -> bool:
        if not (self.model and self.model.is_file() and self.mmproj and self.mmproj.is_file()):
            return False
        if self.cli:
            return True
        try:
            from llama_cpp import llama_chat_format as fmt
        except ImportError:
            return False
        return any(hasattr(fmt, h) for h in self.HANDLERS)

    def ask(self, images, text: str, max_tokens: int = 400, timeout: int = 900) -> str:
        llm = None if self.cli and os.environ.get("ATELIER_VISION") == "cli" else self._python()
        if llm is not None:
            import base64
            import io
            content = []
            for im in images:
                buf = io.BytesIO()
                im.save(buf, "PNG")
                content.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}})
            content.append({"type": "text", "text": f"{VISION_SYSTEM}\n\n{text}\n{NO_THINK}"})
            r = llm.create_chat_completion(messages=[{"role": "user", "content": content}], max_tokens=max_tokens, temperature=0)
            return re.sub(r"<think>.*?(</think>|$)", "", r["choices"][0]["message"]["content"] or "", flags=re.S)
        return self._cli(images, text, max_tokens, timeout)

    def _cli(self, images, text: str, max_tokens: int = 400, timeout: int = 900) -> str:
        import subprocess
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            args = [str(self.cli), "-m", str(self.model), "--mmproj", str(self.mmproj), "-n", str(max_tokens), "--temp", "0"]
            for k, im in enumerate(images):
                p = Path(d) / f"{k}.png"
                im.save(p)
                args += ["--image", str(p)]
            args += ["-p", f"{VISION_SYSTEM}\n\n{text}\n{NO_THINK}"]
            out = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
            return re.sub(r"<think>.*?(</think>|$)", "", out.stdout, flags=re.S)


SHIFT = 0.08   # 2 回目の切り出しをずらす割合（囲みの幅・高さに対して。私の推測）


def again_box(box, size):
    """2 回目の切り出しの囲み。右下へ少しずらす（絵の外に出るなら左上へ）"""
    x0, y0, x1, y1 = box
    dx, dy = (x1 - x0) * SHIFT, (y1 - y0) * SHIFT
    if x1 + dx > size[0] or y1 + dy > size[1]:
        dx, dy = -dx, -dy
    return (x0 + dx, y0 + dy, x1 + dx, y1 + dy)


def views(image, box, previous=None, margin: float = MARGIN):
    """読ませる絵の並びと説明。(絵の列, 説明の列) か、囲みが絵の外なら None"""
    crop = zoom(image, box, margin=margin)
    if crop is None:
        return None
    images, names = [crop], ["image 1: the area to judge"]
    side = zoom(image, mirror_box(box, image.width), margin=margin)
    if side is not None:
        images.append(side)
        names.append(f"image {len(images)}: the mirrored side of the same picture")
    if previous is not None:
        prev = zoom(previous.resize(image.size), box, margin=margin)
        if prev is not None:
            images.append(prev)
            names.append(f"image {len(images)}: the same area in the previous step")
    return images, names


def inspect(vision, image, box, request: str, item: str, previous=None) -> dict:
    """囲みの中を拡大して読ませ、頼みと同じ絵の中の文脈（左右の対の側、前の工程の同じ所）との食い違いを答えさせる。
    返す欄: answer（parse_vision の形に agreed を足した物か None）、use（使ってよいか）、answers（2 回の答え）、note。
    読めない・使えない答えは崩れが無いとは読まない。use が真でも描き直すかは決めない（DECIDES_REDRAW）"""
    if vision is None or not vision.ready():
        return {"answer": None, "use": False, "note": "画像を読む模型がありません"}
    first = views(image, box, previous)
    if first is None:
        return {"answer": None, "use": False, "note": "囲みが絵の外です"}
    # 2 回目は、少しずらし、少し拡大を変えた切り出しで聞く。左右反転は使わない（文字・ロゴ・時計・矢印など、
    # 左右に意味のある物は反転すると別の物になり、反転した方の答えが正しく「おかしい」になってしまう）
    second = views(image, again_box(box, image.size), previous, margin=MARGIN * 1.6) or first
    answers = []
    try:
        # 確かさは模型の自己申告ではなく、同じ問いを 2 回聞いて判断がそろうかで測る
        for images, names in (first, second):
            text = f"request: {request}\nitem to judge: {item}\n" + "\n".join(names)
            answers.append(parse_vision(vision.ask(images, text)))
    except Exception as e:   # 模型が落ちても描く流れを止めない
        return {"answer": None, "use": False, "note": f"画像を読む模型が答えませんでした（{type(e).__name__}）"}
    a, b = answers
    if a is None or b is None:
        return {"answer": a or b, "use": False, "answers": answers, "note": "答えが決まった形に合わないので使いません"}
    ans = dict(a, agreed=a["verdict"] == b["verdict"] and a["verdict"] != "unknown")
    if not ans["agreed"]:
        ans["verdict"] = "unknown"   # そろわない判断は判らないとして扱う（推測で片方を取らない）
    return {"answer": ans, "use": usable(ans), "answers": answers,
            "note": "" if usable(ans) else "判断できない・2 回の答えがそろわないので使いません"}


# 調べて覚える・イレギュラーを分ける・部品ごとの検品から思考の模型へ任せていく。
# 人は判らない物を調べ、参考の絵を見て見比べ、調べて分かった事を覚えて次から使う。一般の常識は調べない。
# 思考の模型も同じにする。判らない・答えがそろわないときは推測せず、research で確かめる項目を作り、参考の絵を並べて読み直す。
# 覚えるのは事実（形・数・並び、参考の絵の在り処）と、部品ごとの検品との一致の数だけ。絵の向き・好み・描く言葉は覚えない。
# 置き場は利用者のデータの置き場（git に入れない）。
IRREGULAR_WORDS = ("unusual", "strange", "odd", "irregular", "deformed", "mutant", "extra", "asymmetric", "abstract", "surreal",
                   "変わった", "変な形", "異形", "いびつ", "非対称", "抽象", "シュール", "奇妙", "わざと")
HAND_OVER_LEAST = 30     # 部品ごとの検品と並べて数えた数がこれ未満なら、まだ任せない（私の推測）
HAND_OVER_MATCH = 0.95   # 部品ごとの検品との一致の割合がこれ以上の題材から、思考の模型に任せる（私の推測）
MOST_REFS = 3            # 並べる参考の絵の数（多いと読む秒が延びる。私の推測）


def knowledge_path():
    from atelier.files.paths import HOME
    return HOME / "thinker" / "knowledge.json"


def load_knowledge(path=None) -> dict:
    p = path or knowledge_path()
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_knowledge(data: dict, path=None):
    p = path or knowledge_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    # 覚えてよい欄だけを書く（事実と一致の数。好み・向き・描く言葉は書かない）
    clean = {k: {f: v[f] for f in ("checklist", "references", "matches") if f in v} for k, v in data.items() if isinstance(v, dict)}
    p.write_text(json.dumps(clean, ensure_ascii=False, indent=1), encoding="utf-8")


def remembered(subject: str, path=None) -> dict:
    return load_knowledge(path).get(str(subject).strip().lower(), {})


def learn(subject: str, checklist=None, references=None, path=None):
    """調べて分かった事（確かめる項目、参考の絵の在り処）を覚える。前に覚えた事に足す"""
    key = str(subject).strip().lower()
    data = load_knowledge(path)
    row = data.setdefault(key, {})
    if checklist:
        have = {(c["name"], c["kind"]) for c in row.get("checklist", [])}
        row["checklist"] = row.get("checklist", []) + [c for c in checklist if (c["name"], c["kind"]) not in have]
    if references:
        row["references"] = list(dict.fromkeys(row.get("references", []) + [str(r) for r in references]))
    save_knowledge(data, path)


def is_irregular(request) -> bool:
    """頼みに、わざと変わった形を頼む言葉があるか（参考と違っても崩れにしない）"""
    low = str(request).lower()
    return any(w in low for w in IRREGULAR_WORDS)


def library_refs(subject: str, root=None, most: int = MOST_REFS) -> list:
    """手元の library（見本や前に描いた絵）から、題材の語が名前か置き場に入っている絵を探す"""
    from pathlib import Path
    root = Path(root) if root else Path(__file__).resolve().parents[2] / "library"
    words = [w for w in re.split(r"[\s,_\-]+", str(subject).lower()) if len(w) >= 2]
    if not root.is_dir() or not words:
        return []
    out = []
    for p in sorted(root.rglob("*")):
        if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and any(w in str(p.relative_to(root)).lower() for w in words):
            out.append(p)
            if len(out) >= most:
                break
    return out


def consult(vision, image, box, request: str, item: str, subject: str, previous=None, model="auto",
            ask_web=None, fetch=None, fetch_images=None, library=None, path=None) -> dict:
    """読む → 判らなければ調べて参考の絵と並べて読み直す → 分かった事を覚える。
    ask_web(subject) -> bool は利用者にその場で外へ取りに行く許しを聞く窓。fetch_images(subject) -> [絵の道] は許されたときだけ呼ぶ。
    返す欄は inspect と同じに、steps（何をしたか）・irregular を足した物"""
    steps = ["読む"]
    got = inspect(vision, image, box, request, item, previous)
    if not got.get("use"):
        steps.append("調べる")
        known = remembered(subject, path)
        checklist = known.get("checklist") or research(subject, model=model, ask_web=ask_web, fetch=fetch)["checklist"]
        refs = [p for p in known.get("references", []) if __import__("os").path.isfile(p)] or library_refs(subject, library)
        if not refs and ask_web is not None and fetch_images is not None and ask_web(subject):
            refs = list(fetch_images(subject) or [])[:MOST_REFS]
            steps.append("外の参考を取る")
        if refs or checklist:
            steps.append("見比べる")
            got = inspect_with(vision, image, box, request, item, previous, refs, checklist)
            if got.get("use"):
                learn(subject, checklist=checklist, references=refs, path=path)
                steps.append("覚える")
    got["steps"] = steps
    got["irregular"] = False
    ans = got.get("answer")
    if ans and ans["verdict"] == "wrong" and is_irregular(request) and ans.get("against") in ("left_right", "previous", "none", "reference"):
        # 頼みが変わった形を頼んでいるなら、参考や左右と違っても崩れにしない（頼みとの食い違いだけを崩れにする）
        got["answer"] = dict(ans, verdict="ok")
        got["irregular"] = True
    return got


def inspect_with(vision, image, box, request, item, previous, refs, checklist) -> dict:
    """参考の絵と確かめる項目を添えて読み直す（inspect と同じく 2 回聞いてそろった判断だけを使う）"""
    from PIL import Image

    class WithRefs:
        def __init__(self, inner):
            self.inner = inner

        def ready(self):
            return inner_ready

        def ask(self, images, text, **k):
            add, names = [], []
            for p in refs[:MOST_REFS]:
                try:
                    im = Image.open(p).convert("RGB")
                    im.thumbnail((ZOOM, ZOOM))
                    add.append(im)
                    names.append(f"image {len(images) + len(add)}: a reference picture of the same kind of thing (a real example, not the only correct shape)")
                except OSError:
                    continue
            facts = "; ".join(f"{c['name']} {c['kind']} {c['expect']}" for c in (checklist or [])[:MOST_ITEMS])
            more = "\n".join(names) + (f"\nfacts to check: {facts}" if facts else "")
            return self.inner.ask(list(images) + add, text + "\n" + more, **k)
    inner_ready = vision is not None and vision.ready()
    return inspect(WithRefs(vision), image, box, request, item, previous)


def record_match(subject: str, thinker_verdict: str, qc_bad: bool, path=None):
    """思考の模型の判断と、部品ごとの検品（手の模型など）の判断を並べて数える。unknown は外れとして数える（判らないを任せない）"""
    key = str(subject).strip().lower()
    data = load_knowledge(path)
    m = data.setdefault(key, {}).setdefault("matches", {"n": 0, "same": 0})
    m["n"] += 1
    m["same"] += int((thinker_verdict == "wrong") == bool(qc_bad) and thinker_verdict in ("ok", "wrong"))
    save_knowledge(data, path)


def trusted(subject: str, path=None) -> bool:
    """この題材を、部品ごとの検品に頼らず思考の模型に任せてよいか。十分な数で、部品ごとの検品に追い付いたときだけ"""
    m = remembered(subject, path).get("matches") or {}
    n = m.get("n", 0)
    return n >= HAND_OVER_LEAST and m.get("same", 0) / n >= HAND_OVER_MATCH


def research(subject: str, model="auto", ask_web=None, fetch=None, path=None) -> dict:
    """覚えた確かめる項目があれば、それを使う（同じ事を調べ直さない）。無ければ調べ、分かった項目を覚える"""
    known = remembered(subject, path).get("checklist")
    if known:
        return {"subject": str(subject).strip(), "checklist": known, "source": "knowledge", "note": ""}
    got = _research(subject, model=model, ask_web=ask_web, fetch=fetch)
    if got["checklist"]:
        learn(subject, checklist=got["checklist"], path=path)
    return got
