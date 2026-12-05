"""考える役: 思考の模型（言葉の模型）が、工程と直しの手順を考え、「AI の補完の指示」として描く模型に渡す。

描く模型は、頼みの言葉から絵を出すだけで、どこが崩れたかも、何で埋めればよいかも考えない。
そこで、検品の結果（崩れの場所と種類、描かれていない物、部位）を思考の模型に渡し、
直しの手順（囲む所、直し方、補完の言葉、強さ）を決まった形（JSON）で答えさせる。

利用者の指示（頼みの言葉）と AI の補完の指示は別の物として持つ。
- 補完の言葉は、その工程の、その囲みの中の描き直しにだけ足す。頼みの言葉・描くワード・履歴には足さない
- 補完は頼みと食い違ってはいけない。頼みに無い人物・動物、頼みと違う場所、打ち消した物を含む語は捨てる（check_words）
- 補完の言葉は、思考の模型がその回に答えた語のうち、頼みにある語と、直す崩れの形を正す語だけ。決まった表から語を足さない。
  頼みに無い物（その場所に当たり前にある物も）と、質のタグに近い好みの語は、表に載っていても通さない
- 思考の模型が無い・答えない・形に合わない答えを返したときは、補完を 0 件にし、頼みの言葉だけで描く。
  決まった手順（rules）の言葉を代わりに足すことはしない（頼んでいない言葉を模型に渡さない）
- 思考の模型は間違える前提で扱う。答えは形・値の幅・頼みとの照らし合わせを通った物だけを使う
- 役目は間違いの直しだけ。直す間違い（検品の崩れ、描かれていない物）が 1 つも紐づかない補完は出さない。
  頼みに書いてある物（空の色、時間、天気）を変える語、頼みに無い好み（雰囲気、画風、光の演出）の語は捨てる
- 何も覚えない。答えや結果を次の既定・手本・言葉に積み上げず、同じ絵に寄せない。決まりは間違いの見つけ方と直し方だけ
"""
from __future__ import annotations

import json
import re

HOWS = ("erase_redraw", "move", "rotate", "paste", "none")   # 直し方: 消して描く、移す、回す、切って貼る、直さない
AREAS = ("regions", "background", "person", "shape", "whole")   # 囲む所: 検品の枠、背景、人物、崩れの形、絵の全体
STRENGTH = (0.2, 0.85)   # 強さの幅。これより弱いと変わらず、強いと物が変わった（phases の MEND・FIXES の幅に合わせた。私の推測）
MOST_WORDS = 8           # 補完の言葉の数の上限。多いと頼みの言葉が埋もれる（私の推測）

# 場所の語の表。頼みにある場所を見分ける（places）ために使う。表の物の言葉は、頼みに無ければ補完に使わない
# （場所に当たり前にある物でも、頼んでいない物を描く模型に足さない）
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
# 部位や崩れの種類ごとに、形を正す言葉。その種類の崩れを直すときだけ通す（直す崩れに紐づかない語は足さない）。
# 頼みの中身を変えない（物を足さない）言葉だけを置き、質のタグに近い好みの語（detailed、fine、neat、symmetrical など）は置かない。
# 線の clean lines は、線を強調する画風の頼みのときだけ通る（line_style）
PART = {
    "hand": ["correct hand", "five fingers"], "foot": ["correct foot"], "face": ["correct face"],
    "eyes": ["eye highlights"], "hair": [], "wear": [],
    "line": ["clean lines"], "light": [], "shadow": [], "color": [],
    "detail": [], "perspective": ["correct perspective"], "background": [],
}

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


def allowed(prompt, fix=()) -> set[str]:
    """補完に使ってよい言葉: 頼みのタグと、直す崩れの形を正す言葉（fix）だけ。頼みに無い物と好みの語は入れない"""
    return set(_tags(prompt)) | {str(w).strip().lower() for w in fix if str(w).strip()}


# 線を残し強める語。線は下絵として扱い色で消えてよいので、線を強調する画風（漫画・線画など）の頼みのときだけ使う
LINE_WORDS = ("lineart", "line art", "clean lines", "bold outline", "outline", "thick outline", "inked", "ink lines", "linework")
LINE_STYLES = ("lineart", "line art", "manga", "comic", "monochrome", "greyscale", "ink", "sketch", "outline",
               "漫画", "マンガ", "線画", "モノクロ", "白黒")


def line_style(prompt) -> bool:
    low = str(prompt).lower()
    return any(w in low for w in LINE_STYLES)


def check_words(words, prompt, negative=(), fix=()) -> tuple[list[str], list[str]]:
    """補完の言葉を頼みと照らす。(使う語, 捨てた語と理由)。fix は、直す崩れの形を正す言葉（PART のその種類の語）。
    捨てるのは、頼みに無い人物・動物（新しい人物）、頼みに無い場所（違う場所）、打ち消した物、頼みにも fix にも無い語（頼んでいない物・好み）"""
    low_prompt = str(prompt).lower()
    neg = [n.strip().lower() for n in negative if str(n).strip()]
    ok = allowed(prompt, fix)
    keep, drop = [], []
    asked = set(_tags(prompt))
    for w in _tags(words):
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
    """決まった手順の言葉: 描かれていない物・背景の崩れには頼みの場所の言葉、部位の崩れには形を正す言葉。
    補完（complement）はこれを呼ばない。思考の模型が無いときも、答えたときの土台としても、この言葉は描く模型に渡さない
    （表の言葉を毎回足すと、頼んでいない物と好みの語が渡った）。言葉は check_words で頼みと照らしてから返す"""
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
    fix = PART.get(_kind_of(item, regions), [])
    words += fix
    keep, _drop = check_words(", ".join(words), prompt, fix=fix)   # 場所の表の物は、頼みに無ければここで落ちる
    return {"area": area, "how": "erase_redraw", "words": ", ".join(keep), "strength": None, "source": "rules"}


SYSTEM = ("You assist an image model that repairs one area of a picture. Reply with one JSON object only: "
          '{"area": one of ' + "|".join(AREAS) + ', "how": one of ' + "|".join(HOWS) +
          ', "words": "short english tags for what should appear inside the repaired area", "strength": 0.2-0.85}. '
          "Use only things the request already contains, or words that correct the broken shape. "
          "Never add people, animals, places, objects, styles or quality words the request does not contain.")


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
    if not isinstance(d, dict) or d.get("area") not in AREAS or d.get("how") not in HOWS or not isinstance(d.get("words", ""), str):
        return None
    s = d.get("strength")
    if s is not None:
        if not isinstance(s, (int, float)) or not STRENGTH[0] <= float(s) <= STRENGTH[1]:
            return None
        s = float(s)
    return {"area": d["area"], "how": d["how"], "words": d.get("words", ""), "strength": s}


def _chosen_words() -> tuple[bool, str]:
    """利用者が言葉の模型を選んだか（「使わない」を含む）と、その値（"auto"・""・模型の道）。
    設定はアプリと同じ置き場（QSettings）から読む。読めない環境では (False, "auto") として、
    今までどおり目録から選ぶ（選んだことにはしない）"""
    try:
        from PySide6.QtCore import QSettings
        store = QSettings("AtelIer", "atelier-settings")
        if not int(store.value("words_chosen", 0) or 0):
            return False, "auto"
        return True, str(store.value("words_model", "") or "")
    except Exception:   # noqa: BLE001  設定の部品が無い機械では、選んでいないものとして扱う
        return False, "auto"


def _default_model():
    try:
        from pathlib import Path

        from atelier.ai.engine import Words, _LOADED
        if _LOADED:
            # 既に読んである模型を使う。その模型は、利用者が選んだ物か、頼みに合わせて選ばれて読まれた物。
            # ここで目録の先頭を出すと、読み直しに 100 秒以上かかり、読んであった物も捨てられる（_LOADED は 1 つだけ）
            w = Words(Path(next(iter(_LOADED))))
            return w if w.ready() else None
        chosen, value = _chosen_words()
        if chosen:
            if not value:
                return None   # 「使わない」を選んだ。思考の模型も使わない（選んだ物は勝手に替えない）
            if value != "auto":
                w = Words(Path(value))
                return w if w.ready() else None
        w = Words()
        return w if w.ready() else None
    except Exception as e:   # 言葉の模型の部品が無い機械でも、補完なしで進める
        _pass_stop(e)
        return None


def _pass_stop(e: BaseException):
    """「止める」の知らせ（Stopped）だけは捨てずに外へ通す。模型が落ちたときに流れを止めないための except で
    緊急停止が投げ込んだ Stopped まで捨てると、止めたのに次の重い処理へ進み、止まるまで長く待たされた"""
    from atelier.ai.engine import Stopped
    if isinstance(e, Stopped):
        raise e


NONE = {"area": "", "how": "none", "words": "", "strength": None, "source": "none", "dropped": [], "note": ""}


def complement(prompt, phase: str, item: str, flaws=(), missing=(), regions=(), negative=(), model="auto", say=None) -> dict:
    """直しの手順と AI の補完の指示を返す。
    返す欄: area・how・words（補完の言葉、頼みと照らし済み）・strength・source（thinker か none）・dropped（捨てた語）・note。
    思考の模型が無い・答えない・答えが形に合わない・答えが頼みと食い違うときは、補完 0 件（source は none）を返す"""
    if not list(flaws) and not list(missing):
        # 直す間違いが 1 つも無い所には、何も指示しない（好みを足して絵の向きを寄せない）
        return {"area": "", "how": "none", "words": "", "strength": None, "source": "none", "dropped": [],
                "note": "直す間違いが無いので、補完の指示はありません"}
    if model == "auto":
        model = _default_model()
    # 壊さないことが先: 思考の模型が無い・落ちた・形の合わない答え・頼みと食い違う答えのときは、補完を 0 件にし、
    # 今までと同じ言葉で描く（決まった手順 rules の言葉も足さない。思考の模型が答えたときも土台にしない）
    if model is None:
        return {**NONE, "note": "思考の模型が無いので、補完はしません"}
    if say is not None:
        from atelier.ai.engine import words_loaded
        if hasattr(model, "path") and not words_loaded(model):   # 読むのに数十秒〜数分かかる。知らせないと、進みが止まって見えた
            say("思考の模型（言葉の模型）を読んでいます。初めの 1 回は時間がかかります")
    try:
        ans = parse(ask_model(model, prompt, phase, item, flaws, missing, regions))
    except Exception as e:   # 模型が落ちても描く流れを止めない
        _pass_stop(e)
        return {**NONE, "note": f"思考の模型が答えませんでした（{type(e).__name__}）。補完はしません"}
    if ans is None:
        return {**NONE, "note": "思考の模型の答えが決まった形に合わないので、補完はしません"}
    # 通すのは、思考の模型がこの回に答えた語のうち、頼みにある語と、直す崩れの種類の形を正す語だけ。
    # 決まった表の語（場所に当たり前にある物、部位の好みの語）を先頭に足していたときは、神社の背景の直しに
    # 頼んでいない torii・stone path・lanterns が、目の直しに detailed eyes が、毎回描く模型へ渡った
    keep, drop = check_words(ans["words"], prompt, negative, fix=PART.get(_kind_of(item, regions), []))
    if drop and not keep:
        return {**NONE, "dropped": drop, "note": "思考の模型の言葉が頼みと食い違うので、補完はしません"}
    return {"area": ans["area"], "how": ans["how"], "words": ", ".join(keep), "strength": ans["strength"],
            "source": "thinker", "dropped": drop, "note": ""}


def merge(user_words: str, extra: str) -> str:
    """描く模型に渡す言葉。利用者の指示を主（先頭）に置き、補完は後ろに足す。利用者の言葉に既にある語は重ねない"""
    have = set(_tags(user_words))
    add = [w for w in _tags(extra) if w not in have]
    return f"{user_words}, {', '.join(add)}" if add and user_words else (user_words or ", ".join(add))


BELONG_SYSTEM = ("You judge whether items read from a drawing belong to what the request asks for. "
                 "Reply with one JSON array only: the items from the given list that are naturally part of, or included in, "
                 "the requested things (for example parts of a requested outfit), judged from the request itself in context. "
                 "List only items given to you. If none belong, reply [].")


def parse_belong(reply, candidates) -> set | None:
    """答えの JSON 配列から、候補に挙がっていた物だけを取る。形に合わなければ None（判断できなかった）"""
    m = re.search(r"\[.*\]", str(reply), re.S)
    if not m:
        return None
    try:
        items = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(items, list) or not all(isinstance(x, str) for x in items):
        return None
    have = {str(c).lower(): c for c in candidates}
    return {have[x.strip().lower()] for x in items if x.strip().lower() in have}


def judge_belong(prompt, candidates, model="auto") -> set | None:
    """絵から読めた物が頼みの一部かを、思考の模型にその回の頼みで判断させる。返すのは一部と判断された物の組。
    模型が無い・落ちた・答えが形に合わないときは None（判断できなかった）。
    「制服にはスカートが含まれる」のような語の意味は、検品側に固定した定義として持たない
    （利用者の指示、2026-12-01: それを思考モデルが判断できるなら問題はない。検品用を作って固定するからぶつかる）"""
    candidates = [str(c) for c in candidates]
    if not candidates:
        return set()   # 判断する物が無い。模型は呼ばない
    if model == "auto":
        model = _default_model()
    if model is None:
        return None
    try:
        reply = model.ask(BELONG_SYSTEM, json.dumps({"request": str(prompt), "items": candidates}, ensure_ascii=False),
                          max_tokens=120, one_line=False)
    except Exception as e:   # 模型が落ちても検品の流れを止めない
        _pass_stop(e)
        return None
    return parse_belong(reply, candidates)


INVENTORY_SYSTEM = ("You sort items read from a drawing. Reply with one JSON array only: the items from the given list "
                    "that are part of what the request asks for (including parts, clothing, held items and attributes of "
                    "requested people or things), or that naturally belong to the place or scene the request describes "
                    "(for example the sea at a beach, desks in a classroom). Judged from the request itself in context. "
                    "List only items given to you. If none qualify, reply [].")


def judge_inventory(prompt, candidates, model="auto") -> set | None:
    """絵から読めた物の全量が、頼みの一部か・頼んだ場所に当たり前にある物かを、思考の模型にその回の頼みで判断させる。
    返すのは「頼みの一部か、場所に当たり前」と判断された物の組（崩れにしない側）。
    judge_belong と同じ作りで、模型が無い・落ちた・答えが形に合わないときは None（判断できなかった）。
    見張り表に無い物（椅子・木・動物など）まで候補にする棚卸し（atelier/qc/request_check.inventory_of）で使う。
    「何が物の名前か」「何がその場所に当たり前か」も、検品側に固定した定義として持たない（2026-12-01 の決まり）"""
    candidates = [str(c) for c in candidates]
    if not candidates:
        return set()   # 判断する物が無い。模型は呼ばない
    if model == "auto":
        model = _default_model()
    if model is None:
        return None
    try:
        reply = model.ask(INVENTORY_SYSTEM, json.dumps({"request": str(prompt), "items": candidates}, ensure_ascii=False),
                          max_tokens=200, one_line=False)
    except Exception as e:   # 模型が落ちても検品の流れを止めない
        _pass_stop(e)
        return None
    return parse_belong(reply, candidates)


MULTIPLICITY_SYSTEM = ("You judge whether drawing more than one of an item is part of what the request asks for. "
                       "Reply with one JSON array only: the items from the given list whose multiplicity is part of, or "
                       "included in, the request (for example a requested two-sword fighting style or a pair of matching "
                       "items), judged from the request itself in context. List only items given to you. If none, reply [].")


def judge_multiplicity(prompt, candidates, model="auto") -> set | None:
    """同じ物を複数描いたことが頼みの一部かを、思考の模型にその回の頼みで判断させる。返すのは一部と判断された物の組。
    judge_belong と同じ作りで、模型が無い・落ちた・答えが形に合わないときは None（判断できなかった）。
    「二刀流は剣が 2 本で頼みのとおり」のような数の意味も、検品側に固定した定義として持たない（2026-12-01 の決まり）"""
    candidates = [str(c) for c in candidates]
    if not candidates:
        return set()   # 判断する物が無い。模型は呼ばない
    if model == "auto":
        model = _default_model()
    if model is None:
        return None
    try:
        reply = model.ask(MULTIPLICITY_SYSTEM, json.dumps({"request": str(prompt), "items": candidates}, ensure_ascii=False),
                          max_tokens=120, one_line=False)
    except Exception as e:   # 模型が落ちても検品の流れを止めない
        _pass_stop(e)
        return None
    return parse_belong(reply, candidates)


THING_SYSTEM = ("You judge which of the given words name a physical thing or a creature that would be visible if it "
                "were drawn, including imaginary things and creatures from stories. Reply with one JSON array only: "
                "the words from the given list that name such a thing or creature, judged from the request itself in "
                "context. Styles, quality words, actions, moods and abstract words do not count. "
                "List only words given to you. If none, reply [].")


def judge_things(prompt, candidates, model="auto") -> set | None:
    """頼みの語が、描けば見える物や生き物を指す語かを、思考の模型にその回の頼みで判断させる。返すのは物と判断された語の組。
    タグの模型が知らない語（架空の生き物・架空の道具など）が頼みにあったとき、その語が物かどうかを確かめるために使う。
    「物とは何か」も検品側に固定した定義として持たない（2026-12-01 の決まりと同じ考え方）。
    模型が無い・落ちた・答えが形に合わないときは None（判断できなかった）"""
    candidates = [str(c) for c in candidates]
    if not candidates:
        return set()   # 判断する物が無い。模型は呼ばない
    if model == "auto":
        model = _default_model()
    if model is None:
        return None
    try:
        reply = model.ask(THING_SYSTEM, json.dumps({"request": str(prompt), "items": candidates}, ensure_ascii=False),
                          max_tokens=120, one_line=False)
    except Exception as e:   # 模型が落ちても検品の流れを止めない
        _pass_stop(e)
        return None
    return parse_belong(reply, candidates)


PLACE_SYSTEM = ("You place one missing item in a drawing made from the given request. Reply with one JSON object only: "
                '{"box": [x0, y0, x1, y1]} with fractions of the picture width and height (0 to 1), the smallest box where the item '
                "naturally belongs in this request (for example a hat on the head, a held item in the hand). If you cannot tell, reply {}.")
LABEL_SYSTEM = ("You match one item read from a drawing to one body or clothing part label where it appears. "
                'Reply with one JSON object only: {"label": number} using a number from the given labels. If none fits, reply {}.')


def parse_place(reply):
    """答えの JSON から枠（0〜1 の割合）を取る。形に合わない・幅や高さの無い枠は None"""
    m = re.search(r"\{.*\}", str(reply), re.S)
    if not m:
        return None
    try:
        got = json.loads(m.group(0))
    except ValueError:
        return None
    box = got.get("box") if isinstance(got, dict) else None
    if not isinstance(box, list) or len(box) != 4 or not all(isinstance(v, (int, float)) for v in box):
        return None
    x0, y0, x1, y1 = (min(1.0, max(0.0, float(v))) for v in box)
    if x1 - x0 < 0.01 or y1 - y0 < 0.01:
        return None
    return (x0, y0, x1, y1)


def ask_place(prompt, thing, model="auto"):
    """描かれていない物（足りない物・足した物）を描く置き場と大きさを、思考の模型にその回の頼みで 1 問だけ聞く（judge_belong と同じ形）。
    返すのは (x0, y0, x1, y1)（絵の幅と高さの割合）か None（模型が無い・落ちた・答えが形に合わない）。
    語を場所へ引く固定の表は持たない（制服にスカートが含まれるかを表で固定してぶつかったのと同じことになる）"""
    if model == "auto":
        model = _default_model()
    if model is None:
        return None
    try:
        reply = model.ask(PLACE_SYSTEM, json.dumps({"request": str(prompt), "item": str(thing)}, ensure_ascii=False),
                          max_tokens=60, one_line=False)
    except Exception as e:   # 模型が落ちても描く流れを止めない
        _pass_stop(e)
        return None
    return parse_place(reply)


def pick_label(prompt, thing, labels, model="auto"):
    """頼んでいない物が、部位分けのどの札（帽子・鞄など）に当たるかを思考の模型に選ばせる。返すのは札の番号か None"""
    if model == "auto":
        model = _default_model()
    if model is None:
        return None
    try:
        reply = model.ask(LABEL_SYSTEM, json.dumps({"request": str(prompt), "item": str(thing),
                                                    "labels": {str(k): v for k, v in dict(labels).items()}}, ensure_ascii=False),
                          max_tokens=30, one_line=False)
    except Exception as e:
        _pass_stop(e)
        return None
    m = re.search(r"\{.*\}", str(reply), re.S)
    if not m:
        return None
    try:
        got = json.loads(m.group(0))
    except ValueError:
        return None
    lab = got.get("label") if isinstance(got, dict) else None
    try:
        lab = int(lab)
    except (TypeError, ValueError):
        return None
    return lab if lab in dict(labels) else None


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


def research(subject: str, model="auto", ask_web=None, fetch=None) -> dict:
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
            _pass_stop(e)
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
            _pass_stop(e)
            note = f"外から取れませんでした（{type(e).__name__}）"
        if items:
            return {"subject": subject, "checklist": items, "source": "web", "note": note}
    return {"subject": subject, "checklist": [], "source": "none", "note": note or "確かめる項目を作れませんでした"}
