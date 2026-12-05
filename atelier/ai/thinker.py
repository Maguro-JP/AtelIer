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

import contextlib
import json
import re
import threading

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


def check_words(words, prompt, negative=()) -> tuple[list[str], list[str]]:
    """補完の言葉を頼みと照らす。(使う語, 捨てた語と理由)。
    捨てるのは、頼みに無い人物・動物（新しい人物）、頼みに無い場所（違う場所）、打ち消した物、許す語の表に無い語（頼んでいない物）"""
    low_prompt = str(prompt).lower()
    neg = [n.strip().lower() for n in negative if str(n).strip()]
    ok = allowed(prompt)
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
          "Never add people, animals, places or objects the request does not contain.")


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
    except Exception as e:   # 言葉の模型の部品が無い機械でも、決まった手順で進める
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


BELONG_SYSTEM = ("You judge whether items read from a drawing belong to what the request asks for. "
                 "Reply with one JSON array only: the items from the given list that are naturally part of, or included in, "
                 "the requested things (for example parts of a requested outfit), judged from the request itself in context. "
                 "List only items given to you. If none belong, reply [].")

INVENTORY_SYSTEM = ("You sort items read from a drawing. Reply with one JSON array only: the items from the given list "
                    "that are part of what the request asks for (including parts, clothing, held items and attributes of "
                    "requested people or things), or that naturally belong to the place or scene the request describes "
                    "(for example the sea at a beach, desks in a classroom). Judged from the request itself in context. "
                    "List only items given to you. If none qualify, reply [].")

MULTIPLICITY_SYSTEM = ("You judge whether drawing more than one of an item is part of what the request asks for. "
                       "Reply with one JSON array only: the items from the given list whose multiplicity is part of, or "
                       "included in, the request (for example a requested two-sword fighting style or a pair of matching "
                       "items), judged from the request itself in context. List only items given to you. If none, reply [].")

THING_SYSTEM = ("You judge which of the given words name a physical thing or a creature that would be visible if it "
                "were drawn, including imaginary things and creatures from stories. Reply with one JSON array only: "
                "the words from the given list that name such a thing or creature, judged from the request itself in "
                "context. Styles, quality words, actions, moods and abstract words do not count. "
                "List only words given to you. If none, reply [].")

# 挙げさせて照らす（頼みの一部か・場所に当たり前か）の問い。読めた物は見せず、頼みに書かれた物が含む物を挙げさせる。
# 小さい模型（Qwen3.5 2B）に読めた物を見せて選ばせると、配列では数個しか選ばずに取りこぼし（並びで答えが変わった）、
# 1 件ずつ はい・いいえ で聞くと頼みと一緒に描かれがちな別の物（頼んでいない持ち物）にも はい と答えた。
# 読めた物を見せなければ、模型は読めた物に引きずられず、頼みから思い付く物だけを挙げる。
# 問いの文には特定の物の名前（服・持ち物・場所の物）を見本として並べない（docs/knowledge/decisions.md の 2026-12-06）
LISTING_SYSTEM = ("You list what a drawing request includes, so that tags read from the finished drawing can be checked "
                  "against it. Reply with one JSON array of short lowercase English tags only. For every person, outfit, "
                  "worn or held item, action and place written in the request, list: the thing itself; every part it is "
                  "made of and the details of those parts; for a person, their body parts and the visible traits of their "
                  "appearance and expression; for an action, the poses and gestures it shows; for a place, the things that "
                  "are always found there; and the other common names of each of these, both more specific and more "
                  "general. Do not list separate things that are only often drawn together with them. "
                  "If the request asks for nothing, reply [].")
LISTING_TOKENS = 320   # 頼みの全体を 1 回で挙げさせるときの答えの長さ（私の推測で余裕を見た）
# 頼みの語（タグ）ごとに 1 回ずつ挙げさせる問い。頼みの全体を 1 回で挙げさせると、小さい模型は頼みの語を並べ直した所で
# 同じ語を繰り返し始め、服の部品や場所の物まで届かなかった（Actions 47547130484）
LISTING_PART_SYSTEM = ("You list what one part of a drawing request includes, so that tags read from the finished drawing "
                       "can be checked against it. Reply with one JSON array of short lowercase English tags only. "
                       "The part is a person, outfit, worn or held item, action, pose or place written in the request. "
                       "List: the part itself; every part it is made of and the details of those parts; if it is a person, "
                       "their body parts and the visible traits of their appearance and expression; if it is an action or "
                       "pose, the body positions and gestures it shows; if it is a place, the things that are always found "
                       "there; and the other common names of each of these, both more specific and more general. "
                       "Do not list separate things that are only often drawn together with it. "
                       "If the part is a count, a camera word or a style, reply [].")
LISTING_PART_TOKENS = 160   # 頼みの語 1 つの答えの長さ（私の推測）
# 文で書かせる問い。JSON の配列で挙げさせると、小さい模型は頼みの語を並べ直すか、同じ語を繰り返し、部品まで届かなかった
PROSE_PART_SYSTEM = ("You describe one part of a drawing request, so that tags read from the finished drawing can be checked "
                     "against it. The part is a person, outfit, worn or held item, action, pose or place. In three to five "
                     "plain English sentences, name every piece it is made of, the usual details of those pieces and their "
                     "other common names; for a person, their body and appearance; for an action or pose, the body "
                     "positions and gestures; for a place, the things that are always found there. Name only what belongs "
                     "to it, never other things that are only often seen with it. If the part is a count, a camera word or "
                     "a style, reply with the word none.")
PROSE_SYSTEM = ("You describe what a drawing request includes, so that tags read from the finished drawing can be checked "
                "against it. For every person, outfit, worn or held item, action, pose and place written in the request, "
                "in plain English sentences, name every piece it is made of, the usual details of those pieces and their "
                "other common names; for a person, their body and appearance; for an action or pose, the body positions "
                "and gestures; for a place, the things that are always found there. Name only what belongs to them, "
                "never other things that are only often seen with them.")
PROSE_PART_TOKENS = 200
PROSE_TOKENS = 400
LISTING_WAY = "tags"        # tags・whole: JSON の配列で挙げさせる（語ごと・全体）、prose_tags・prose_whole: 文で書かせる
LISTING_CONTEXT = True      # 語ごとに聞くとき、頼みの全体も一緒に渡すか

# 判断ごとの聞き方（Qwen3.5 2B で測って選んだ。数字は docs/knowledge/tech/judge-belong-steady.md）。
# 欄: (配列の問い, 配列の答えの長さ, 聞き方)。聞き方は 3 つ。
# - "enum": 頼みに書かれた物が含む物を 1 回の描画につき 1 回だけ挙げさせ（LISTING_SYSTEM）、読めた物を語の形で照らす。
#   照らして合った物だけを一部にし、合わなかった物は「いいえ」（頼んでいない物に残す）
# - "enum_list": enum で合わなかった物を、配列の問いでもう 1 回聞き、挙がった物も一部にする（和を取る）
# - "list": 配列のまま聞く。数（multiplicity）と物の名前か（things）は、挙げさせる形にできない（数・語の種類の判断）
JUDGES = {
    "judge_belong": (BELONG_SYSTEM, 120, "enum"),
    "judge_inventory": (INVENTORY_SYSTEM, 200, "enum"),
    "judge_multiplicity": (MULTIPLICITY_SYSTEM, 120, "list"),
    "judge_things": (THING_SYSTEM, 120, "list"),
}

# 判断の覚え: (模型、問い、頼み、物) → 一部か、と (模型、頼み) → 挙げさせた語。同じ回（1 回の描画、one_run の中）の中だけ、同じ頼みと同じ物に同じ答えを返す。
# 回の外では覚えず、回が替われば捨てる（最初に出た間違った答えが、次の回にも描き直しにも残り続けないため）。
# ファイルにも次の既定にも残さない（何も積み上げない決まりのまま）。模型を替えたら全部捨てる。判断できなかった物は覚えない。
# 物は書かれたままの表記で覚える（表記の違う候補に別の候補の答えを使い回さない）。
# 回と覚えは糸ごとに持つ。Pro の回は 1 本の糸で描き（Studio._draw_phases が phases.draw をそのまま呼ぶ）、
# 全体で 1 つにすると、Pro の回が開いている間に別の糸の回の外の呼び出し（AI モードなど）まで覚えを引いたため
MEMO_MOST = 4096    # 覚える数の上限。1 回の Pro の回で聞く物は数十件（私の推測で十分な余裕）
_LOCAL = threading.local()


def _state():
    """この糸の回の数（runs）、覚え（memo）、覚えの持ち主（who）"""
    st = _LOCAL
    if not hasattr(st, "runs"):
        st.runs, st.memo, st.who = 0, {}, None
    return st


def forget():
    """この糸の判断の覚えを全部捨てる（測る台が揺れを測るとき、模型を替えたとき、回の初めと終わり）"""
    st = _state()
    st.memo.clear()
    st.who = None


def run_depth() -> int:
    """この糸で開いている回の数。0 のときは覚えない"""
    return _state().runs


def memo_size() -> int:
    """この糸の覚えの数"""
    return len(_state().memo)


@contextlib.contextmanager
def one_run(fresh: bool = True):
    """1 回の描画の間だけ判断を覚える。fresh=False は同じ回の続き（再開）で、前の覚えが残っていれば使う"""
    st = _state()
    if fresh and st.runs == 0:
        forget()
    st.runs += 1
    try:
        yield
    finally:
        st.runs -= 1
        if st.runs == 0:
            forget()


def _who(model):
    """覚えの持ち主。本物の言葉の模型はファイルの道で、ほかは物そのもの（id は使い回されるので使わない）"""
    path = getattr(model, "path", None)
    return ("path", str(path)) if path is not None else ("object", model)


def _recall(model, key):
    st = _state()
    if not st.runs:
        return None
    who = _who(model)
    if st.who != who:
        forget()
        st.who = who
        return None
    return st.memo.get((who, *key))


def _remember(model, key, value):
    st = _state()
    who = _who(model)
    if not st.runs or st.who != who:
        return   # 回の外か、別の模型が覚えの持ち主になった。この答えは覚えない
    k = (who, *key)
    st.memo.pop(k, None)
    st.memo[k] = value
    while len(st.memo) > MEMO_MOST:
        st.memo.pop(next(iter(st.memo)))   # 古い物から捨てる


class Judged(set):
    """「はい」と判断された物の組。undecided は判断できなかった物（模型が落ちた・答えが形に合わない）。
    組に無い物が「いいえ」と判断された物か、判断できなかった物かを、呼ぶ側が見分けられるようにする"""

    def __init__(self, items=(), undecided=()):
        super().__init__(items)
        self.undecided = tuple(undecided)


def _ask(model, system: str, text: str, max_tokens: int) -> str:
    """判断の問いを模型に渡す。決まった答えを出す問い方（decide）があればそれを使う"""
    decide = getattr(model, "decide", None)
    if callable(decide):
        return decide(system, text, max_tokens=max_tokens)
    return model.ask(system, text, max_tokens=max_tokens, one_line=False)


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


def parse_listing(reply) -> list[str] | None:
    """挙げさせた答え（JSON の文字列の配列）。空の配列は「何も含まない」という答え。
    長さの上限で途中で切れた配列は、閉じた文字列だけを取る（挙げた所までは模型の答え）。
    配列が無い・文字列が 1 つも無い答えは None（判断できなかった）"""
    text = str(reply)
    start = text.find("[")
    if start < 0:
        return None
    m = re.search(r"\[.*\]", text[start:], re.S)
    if m:
        try:
            items = json.loads(m.group(0))
        except ValueError:
            items = None
        if isinstance(items, list):
            words = [x.strip() for x in items if isinstance(x, str) and x.strip()]
            if words or not items:
                return list(dict.fromkeys(words))
    words = []
    for s in re.findall(r'"((?:[^"\\]|\\.)*)"', text[start:]):
        try:
            w = json.loads(f'"{s}"').strip()
        except ValueError:
            continue
        if w:
            words.append(w)
    return list(dict.fromkeys(words)) or None


# 照らし方は語の形だけで決める（物の名前の表は持たない）。小文字にそろえ、英語の複数形を単数にそろえ、
# 語の並びの終わり（英語の名詞の句では、終わりの語が何の物かを決める）が合うかで照らす。
# 挙がった語が読めた物の並びの終わりにある（skirt と pleated skirt）か、読めた物が挙がった語の並びの終わりにある
# （pleated skirt が挙がり、skirt を読めた）ときに合ったとする。並びの途中に入っているだけでは合わせない
# （頼んだ場所の語が、その場所の名前を頭に付けた別の持ち物に入っていて、頼んでいない物を通すため）
_LEADING = ("a", "an", "the")   # 挙がった語の頭の冠詞（文法の語で、物の名前ではない）


def _singular(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("ches", "shes", "xes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _terms(text) -> tuple:
    words = [_singular(w) for w in re.findall(r"[a-z0-9]+", str(text).lower())]
    while words and words[0] in _LEADING:
        words.pop(0)
    return tuple(words)


def listed_match(item, listed) -> bool:
    """読めた物が、挙げさせた語のどれかと語の形で合うか"""
    mine = _terms(item)
    if not mine:
        return False
    for w in listed:
        theirs = _terms(w)
        if theirs and (mine[-len(theirs):] == theirs or theirs[-len(mine):] == mine):
            return True
    return False


def request_parts(request: str) -> list[str]:
    """頼みを語（タグ）に分ける。区切りは読点とカンマ、括弧の重み（(red scarf:1.2)）は外す"""
    out = []
    for part in re.split(r"[,、，\n]+", str(request)):
        part = re.sub(r":\s*[\d.]+\s*(?=[)\]]|$)", "", part.strip())
        part = part.strip(" ()[]{}").strip()
        if part:
            out.append(part)
    return list(dict.fromkeys(out))


def _ask_listing(model, system: str, text: str, max_tokens: int) -> str:
    listing = getattr(model, "listing", None)
    if callable(listing):
        return listing(system, text, max_tokens=max_tokens)
    return _ask(model, system, text, max_tokens)


def _listed_once(model, key, system: str, text: str, max_tokens: int, prose: bool = False) -> tuple | None:
    """1 回の挙げさせる問い。同じ回の中では 1 回だけ聞いて使い回す。落ちた・形に合わない答えは None で、覚えない。
    文で書かせた答え（prose）は、文の語を 1 語ずつ照らす語にする"""
    got = _recall(model, key)
    if got is not None:
        return got
    try:
        reply = _ask_listing(model, system, text, max_tokens)
    except Exception as e:   # 模型が落ちても検品の流れを止めない
        _pass_stop(e)
        return None
    if prose:
        words = list(dict.fromkeys(" ".join(t) for t in ((w,) for w in _terms(reply)))) or None
    else:
        words = parse_listing(reply)
    if words is None:
        return None
    got = tuple(words)
    _remember(model, key, got)
    return got


def _listing(model, request: str) -> tuple[tuple, bool] | None:
    """頼みに書かれた物が含む物を挙げさせる。返すのは (挙がった語と頼みの語, 全部の問いに答えが出たか)。
    1 つも答えが出なければ None（判断できなかった）。頼みの語そのものも照らす語に入れる（頼みに書いてある物）"""
    parts = request_parts(request)
    prose = LISTING_WAY.startswith("prose")
    if LISTING_WAY in ("whole", "prose_whole"):
        system, most = (PROSE_SYSTEM, PROSE_TOKENS) if prose else (LISTING_SYSTEM, LISTING_TOKENS)
        text = f"Request: {request}" if prose else json.dumps({"request": request}, ensure_ascii=False)
        got = _listed_once(model, ("listing", LISTING_WAY, request), system, text, most, prose)
        return None if got is None else (tuple(parts) + got, True)
    system, most = (PROSE_PART_SYSTEM, PROSE_PART_TOKENS) if prose else (LISTING_PART_SYSTEM, LISTING_PART_TOKENS)
    words, ok, any_ok = list(parts), True, False
    for part in parts:
        if prose:
            text = (f"Request: {request}\nPart: {part}" if LISTING_CONTEXT else f"Part: {part}")
        else:
            text = json.dumps({"request": request, "part": part} if LISTING_CONTEXT else {"part": part}, ensure_ascii=False)
        got = _listed_once(model, ("listing", LISTING_WAY, LISTING_CONTEXT, request, part), system, text, most, prose)
        if got is None:
            ok = False
        else:
            any_ok = True
            words.extend(got)
    return (tuple(dict.fromkeys(words)), ok) if any_ok else None


def _judge(name: str, prompt, candidates, model) -> set | None:
    """4 つの判断の共通の本体。返すのは「はい」と判断された物の組。候補が無ければ模型を呼ばずに空の組。
    模型が無い・落ちた・答えが形に合わず、1 件も判断できなかったときは None（判断できなかった）。
    一部だけ判断できなかったときは、組（Judged）の undecided にその物を入れて返す（組には入れない）"""
    candidates = list(dict.fromkeys(str(c) for c in candidates))
    if not candidates:
        return set()   # 判断する物が無い。模型は呼ばない
    if model == "auto":
        model = _default_model()
    if model is None:
        return None
    system, most, how = JUDGES[name]
    request = str(prompt)
    out, todo = set(), []
    for c in candidates:
        v = _recall(model, (name, how, request, c))
        if v is None:
            todo.append(c)
        elif v:
            out.add(c)
    decided = len(candidates) - len(todo)

    def ask_list(items):
        try:
            return parse_belong(_ask(model, system, json.dumps({"request": request, "items": items}, ensure_ascii=False),
                                     most), items)
        except Exception as e:   # 模型が落ちても検品の流れを止めない
            _pass_stop(e)
            return None

    verdict = {}   # 今回決まった物 → 一部か。決まらなかった物は入れない（覚えず、次に聞いたときにもう一度聞く）
    if todo and how in ("enum", "enum_list"):
        got = _listing(model, request)
        if got is not None:
            listed, whole = got
            for c in todo:
                if listed_match(c, listed):
                    verdict[c] = True
                elif whole:
                    verdict[c] = False   # 答えの出なかった語があるときは、合わなかった物を「いいえ」と決めない（判断できなかった物）
            rest = [c for c in todo if verdict.get(c) is False]
            if how == "enum_list" and rest:
                got = ask_list(rest)   # 読めなかった・落ちたときは、挙げさせた答えの「いいえ」のまま
                if got:
                    verdict.update({c: True for c in got})
    elif todo:
        got = ask_list(todo)
        if got is not None:
            verdict.update({c: c in got for c in todo})
    for c, v in verdict.items():
        _remember(model, (name, how, request, c), v)
        if v:
            out.add(c)
    decided += len(verdict)
    return Judged(out, [c for c in todo if c not in verdict]) if decided else None


def judge_belong(prompt, candidates, model="auto") -> set | None:
    """絵から読めた物が頼みの一部かを、思考の模型にその回の頼みで判断させる。返すのは一部と判断された物の組。
    模型が無い・落ちた・答えが形に合わないときは None（判断できなかった）。
    「制服にはスカートが含まれる」のような語の意味は、検品側に固定した定義として持たない
    （利用者の指示、2026-12-01: それを思考モデルが判断できるなら問題はない。検品用を作って固定するからぶつかる）"""
    return _judge("judge_belong", prompt, candidates, model)


def judge_inventory(prompt, candidates, model="auto") -> set | None:
    """絵から読めた物の全量が、頼みの一部か・頼んだ場所に当たり前にある物かを、思考の模型にその回の頼みで判断させる。
    返すのは「頼みの一部か、場所に当たり前」と判断された物の組（崩れにしない側）。
    judge_belong と同じ作りで、模型が無い・落ちた・答えが形に合わないときは None（判断できなかった）。
    見張り表に無い物（椅子・木・動物など）まで候補にする棚卸し（atelier/qc/request_check.inventory_of）で使う。
    「何が物の名前か」「何がその場所に当たり前か」も、検品側に固定した定義として持たない（2026-12-01 の決まり）"""
    return _judge("judge_inventory", prompt, candidates, model)


def judge_multiplicity(prompt, candidates, model="auto") -> set | None:
    """同じ物を複数描いたことが頼みの一部かを、思考の模型にその回の頼みで判断させる。返すのは一部と判断された物の組。
    judge_belong と同じ作りで、模型が無い・落ちた・答えが形に合わないときは None（判断できなかった）。
    「二刀流は剣が 2 本で頼みのとおり」のような数の意味も、検品側に固定した定義として持たない（2026-12-01 の決まり）"""
    return _judge("judge_multiplicity", prompt, candidates, model)


def judge_things(prompt, candidates, model="auto") -> set | None:
    """頼みの語が、描けば見える物や生き物を指す語かを、思考の模型にその回の頼みで判断させる。返すのは物と判断された語の組。
    タグの模型が知らない語（架空の生き物・架空の道具など）が頼みにあったとき、その語が物かどうかを確かめるために使う。
    「物とは何か」も検品側に固定した定義として持たない（2026-12-01 の決まりと同じ考え方）。
    模型が無い・落ちた・答えが形に合わないときは None（判断できなかった）"""
    return _judge("judge_things", prompt, candidates, model)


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
