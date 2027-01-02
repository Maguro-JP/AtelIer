"""固有名詞（キャラクター・作品・製品・建物・場所の名前）を、絵の模型が知っている表記のまま渡す。

前は、表に無い名前が「読めなかった語」になって落ちていた（東京タワーの夜景 → night だけ）。言葉の模型が入っていても、
1 語ずつの訳（ASK_WORD）は「絵の模型のタグを 1〜3 個」と頼むので、名前を一般の語（tower、boy）や音の当て字に変えていた。

流れ（どれも、名前の読みを利用者の辞書 worddict.terms に覚え、次からは表より先に引く。頼みの読み取り jaterms.user_terms が読む）:
1. 利用者が登録した名前（描くワードの欄の右クリック「固有名詞を登録…」、読めなかった語の段で付けたタグ）を先に使う
2. 下の表（広く知られた建物・場所）を使う。言葉の模型もネットも要らない
3. 表に無い名前の候補（片仮名・漢字が 3 字以上続く所、「」『』で囲んだ所）は、描く前に調べる:
   ネットが使えればウィキペディアで正式な英語の名前と説明の文と絵を集め（research.py）、言葉の模型があれば、
   集めた説明か模型の知識から、その名前の見た目の説明（髪・服・色・形）を短い英語のタグにする
展開は「その名前の見た目」に限る（場所・ポーズ・背景・光を足さない。利用者の決まり「頼んでいない言葉を足さない」）。
名前が普通の語だと言葉の模型が答えたら、何も覚えず、今までの 1 語ずつの訳に任せる。
"""
from __future__ import annotations

import re

# 広く知られた建物・場所。名前のあとに、絵の模型が知らないときの見た目の説明を付ける（説明は形と色だけ）
TABLE = {
    "東京タワー": "Tokyo Tower, red and white lattice steel tower",
    "東京スカイツリー": "Tokyo Skytree, tall white lattice broadcasting tower",
    "スカイツリー": "Tokyo Skytree, tall white lattice broadcasting tower",
    "エッフェル塔": "Eiffel Tower, wrought-iron lattice tower",
    "富士山": "Mount Fuji, snow-capped conical volcano",
    "金閣寺": "Kinkaku-ji, golden pavilion temple",
    "銀閣寺": "Ginkaku-ji, wooden pavilion temple",
    "清水寺": "Kiyomizu-dera, wooden temple stage on pillars",
    "姫路城": "Himeji Castle, white japanese castle",
    "厳島神社": "Itsukushima Shrine, red torii gate in the sea",
    "自由の女神": "Statue of Liberty, green copper statue holding a torch",
    "凱旋門": "Arc de Triomphe, stone triumphal arch",
    "ビッグ・ベン": "Big Ben, gothic clock tower",
    "ビッグベン": "Big Ben, gothic clock tower",
    "タージ・マハル": "Taj Mahal, white marble mausoleum with domes",
    "タージマハル": "Taj Mahal, white marble mausoleum with domes",
    "コロッセオ": "Colosseum, ancient stone amphitheater",
    "ピサの斜塔": "Leaning Tower of Pisa, white marble leaning bell tower",
    "サグラダ・ファミリア": "Sagrada Familia, basilica with tall stone spires",
    "サグラダファミリア": "Sagrada Familia, basilica with tall stone spires",
}

# 名前の候補: 片仮名・漢字（・ と ー を含む）が 3 字以上続く所と、鉤括弧の中
_RUN = re.compile(r"[ァ-ヺー・一-鿿々]{3,}")
_QUOTED = re.compile(r"[「『]([^「」『』]{1,40})[」』]")

ASK_NAME = ("Decide whether the phrase is the name of one specific existing thing (a character, a work, a product, a building, "
            "a landmark, a place or a brand). If it is, reply with its official English name only; for a character, add the title "
            "of the work in parentheses. If it is a common word, reply no.")
ASK_LOOKS = ("Describe how the named thing looks, for an illustration model. Reply with one line of up to six short comma-separated "
             "English tags about its visible features only (hair, clothes, colors, shape). Do not add a place, a pose, a background, "
             "lighting or anything that is not part of the thing itself. If you do not know it, reply unknown.")

MAX_LOOKS = 6
_NOT_NAME: set[str] = set()   # 言葉の模型が普通の語と答えた語（この起動の間は聞き直さない）


def _ascii_name(out: str) -> str:
    """言葉の模型の答えを名前として使えるか確かめる。使えなければ空"""
    out = (out or "").strip().strip(".\"'`").strip()
    if not out or not out.isascii() or len(out) > 60 or not re.search(r"[A-Za-z]", out):
        return ""
    if out.lower().rstrip(".") in ("no", "none", "unknown", "n/a", "not a name"):
        return ""
    return out


def looks_tags(out: str) -> list[str]:
    """見た目の説明の答えをタグにする。英語でない物・長すぎる物・答えられなかった印は捨てる"""
    out = (out or "").strip()
    if not out or not out.isascii() or out.lower().strip(".") in ("unknown", "none", "no"):
        return []
    tags = []
    for t in re.split(r"[,\n]", out):
        t = t.strip().strip(".\"'").strip()
        if t and len(t) <= 40 and t.lower() not in (x.lower() for x in tags):
            tags.append(t)
    return tags[:MAX_LOOKS]


def table() -> dict[str, str]:
    """表の名前（利用者の辞書より後に引く。利用者が直した読みを正にする）"""
    return dict(TABLE)


def _taken_by_user(word: str, user: dict[str, str]) -> bool:
    return word in user or word in TABLE


def candidates(text: str) -> list[str]:
    """まだ読みの無い名前の候補。表と利用者の辞書で読めた所、表（jaterms）で全部拾えた所は外す"""
    from atelier.words.japanese_terms import _spans, user_terms
    user = user_terms()
    spans, taken = _spans(text)
    out: list[str] = []
    for m in _QUOTED.finditer(text):
        w = m.group(1).strip()
        if w and not w.isascii() and not _taken_by_user(w, user):
            out.append(w)
    for m in _RUN.finditer(text):
        w = m.group().strip("・").lstrip("ー")       # 後ろの長音は名前の一部（ズーマー、ロードスター）
        if len(w) < 3 or _taken_by_user(w, user) or any(w in o for o in out):
            continue
        # 表で全部拾えた語（図書館、ワンピース など）は名前として調べない（前に伝わっていた訳を変えない）
        if all(taken[i] for i in range(m.start(), m.end()) if text[i] not in "・ー"):
            continue
        out.append(w)
    return [w for w in dict.fromkeys(out) if w not in _NOT_NAME]


def names_in(text: str) -> list[tuple[str, str]]:
    """頼みに入っている、読みのある名前の (語, 渡すタグ)。表と、名前として覚えた語（source が name・user）"""
    from atelier.words import dictionary as worddict
    user = worddict.terms()
    found = []
    for word, tags in list(user.items()) + list(TABLE.items()):
        if word in text and tags and (word in TABLE or worddict.is_name(word)):
            if word not in (w for w, _t in found):
                found.append((word, tags if word in user else TABLE[word]))
    from atelier.words.japanese_terms import _spans, names_read
    spans, _taken = _spans(text)
    said = {a: tag for a, _b, tag, _neg in spans}
    for f in names_read(spans):     # 名前の辞書で読んだ名前。言葉の模型の訳で、名前が一般の語に変わらないようにする
        if said.get(f.start) and text[f.start:f.end] not in (w for w, _t in found):
            found.append((text[f.start:f.end], said[f.start]))
    return found


def english_name(tags: str) -> str:
    """覚えた読みの先頭（名前）"""
    return tags.split(",")[0].strip()


def resolve(text: str, words=None, say=None, web: bool | None = None) -> list[dict]:
    """頼みの中の名前の候補を調べて、読みを辞書に覚える。返すのは調べた名前ごとの記録（資料の置き場を含む）。
    言葉の模型もネットも無ければ何も覚えず、候補は今までどおり「読めなかった語」として画面に出る"""
    from atelier.words import dictionary as worddict
    from atelier.words import research
    say = say or (lambda _m: None)
    ready = bool(words is not None and getattr(words, "ready", lambda: False)())
    if web is None:   # 利用者が外した（描くワードの欄の右クリック）か、ネットを使わない環境（試験）なら調べない
        import os
        web = bool(worddict.option("research_web", True)) and not os.environ.get("ATELIER_NO_WEB")
    out = []
    for word in candidates(text):
        rec = {"word": word, "name": "", "looks": [], "source": "", "page": "", "image": "", "text": "", "folder": ""}
        # 言葉の模型があれば、先に名前かどうかを聞く（普通の語をネットで調べて、説明を足さないため）
        if ready:
            try:
                rec["name"] = _ascii_name(words.ask(ASK_NAME, word, max_tokens=24))
            except Exception:
                rec["name"] = ""
            if not rec["name"]:
                _NOT_NAME.add(word)
                continue
            rec["source"] = "言葉の模型"
        found = None
        if web:
            say(f"調べています: {word}")
            try:
                # 先に、絵の模型が学んだ名前を調べる。あればその書き方がいちばん伝わるので、ウィキペディアは引かない
                known = research.trained_tag(word)
                if known:
                    rec.update(name=known["tag"], looks=[known["work"]] if known["work"] else [], source="名前の一覧", page=known["page"])
                    worddict.set_term(word, ", ".join([rec["name"]] + rec["looks"]), source="name")
                    say(f"資料: 「{word}」を名前の一覧で調べました")
                    out.append(rec)
                    continue
            except research.Offline:
                pass    # 名前の一覧につながらなければ、ウィキペディアで調べる
            try:
                found = research.lookup(word)
            except research.Offline as e:
                say(f"ネットで調べられませんでした（{e}）。言葉の模型の知識で補います" if ready
                    else f"ネットで調べられませんでした（{e}）。「{word}」は読めなかった語として出します")
                web = False   # 同じ回の次の名前で、つながらないネットを待ち直さない
            if found:
                rec.update(name=found.get("title") or rec["name"], source="ウィキペディア", page=found.get("page", ""))
            elif not ready and web:
                say(f"「{word}」は見つかりませんでした")
        if not rec["name"]:
            continue
        if ready:
            ref = (found or {}).get("extract", "")
            ask = rec["name"] + (f"\nReference text: {ref[:600]}" if ref else "")
            try:
                rec["looks"] = looks_tags(words.ask(ASK_LOOKS, ask, max_tokens=48))
            except Exception:
                rec["looks"] = []
        if found:
            try:
                saved = research.keep(word, rec["name"], found)
                rec["folder"], rec["image"], rec["text"] = saved.get("folder", ""), saved.get("image", ""), saved.get("text", "")
            except OSError as e:
                say(f"資料を保存できませんでした（{e}）")
        worddict.set_term(word, ", ".join([rec["name"]] + [t for t in rec["looks"] if t.lower() != rec["name"].lower()]),
                          source="name")
        say(f"資料: 「{word}」を{rec['source']}で調べました"
            + ("（説明の文と参考の絵）" if rec["image"] else "（説明の文）" if found else "")
            + (f"。保存先 {rec['folder']}" if rec["folder"] else ""))
        out.append(rec)
    return out
