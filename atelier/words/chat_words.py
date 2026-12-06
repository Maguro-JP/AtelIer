"""チャットで描くワードを変える頼みを読む。

描くワード（AI の欄の頼みの欄）は描画の模型への設定で、チャットは言語の模型への指示。チャットの文で描くワードを
書き換えるのは、「描くワードを〜に変えて」「描くワードに〜を足して」「描くワードから〜を消して」と頼まれたときだけにする。
前はチャットで「〜を描いて」と書くと、その文で描くワードの欄を置き換えていた（docs/knowledge/chat-vs-words.md の表）。
ここは言葉の決まりだけで読む（模型が無くても同じに動く）。読めなければ None。
"""
from __future__ import annotations

import re

_WORDS = r"(?:描くワード|描く言葉|描く内容|頼みの欄)"
_Q = r"[「『\"]?(.+?)[」』\"]?"
_SET = re.compile(rf"^\s*{_WORDS}\s*(?:を|は)\s*([「『\"]?)(.+?)[」』\"]?\s*(?:に|へ)\s*(変えて|替えて|換えて|して|書き換えて|置き換えて)")
# 変える頼みに続く「描いて」（「描くワードを「猫」にして描いて」）。変えたあと、その描くワードで描く
_THEN_DRAW = re.compile(r"\s*[、,，]?\s*(?:から|それで)?\s*(?:描いて|かいて|描け|描く)(?:ください|下さい)?[。！!\s]*")
_ADD = re.compile(rf"^\s*{_WORDS}\s*(?:に|へ)\s*{_Q}\s*を?\s*(?:足して|追加して|加えて|入れて|付けて)")
_DEL = re.compile(rf"^\s*{_WORDS}\s*(?:から)\s*{_Q}\s*を?\s*(?:消して|外して|削って|取って|抜いて|除いて)")
_CLEAR = re.compile(rf"\s*{_WORDS}\s*を?\s*(?:消して|空にして|空けて|クリアして)(?:ください)?")
SEP = "、"


def _set(t: str):
    """描くワードを置き換える頼みの match（値は group(2)）。「X にして」で置き換えるのは、X を「」で括ったときだけにする。
    括っていない「シンプルにして」「英語にして」「短めにして」は今の描くワードを X に直す頼みで、前は X の 1 語に置き換えて
    元の描くワードが消えた（欄の元に戻すの履歴も消えて戻らなかった）。どこまでを値と読むかは前と同じ 1 つの決まりで決める"""
    m = _SET.match(t)
    return m if m and (m.group(3) != "して" or m.group(1)) else None


def _join(cur: str, add: str) -> str:
    cur = cur.strip().rstrip("、,， ")
    return f"{cur}{SEP}{add}" if cur else add


def _remove(cur: str, word: str) -> str:
    parts = [p.strip() for p in re.split(r"[、,，]", cur) if p.strip()]
    kept = [p for p in parts if p != word]
    if len(kept) == len(parts):   # 区切りの中の一部なら、その語だけを抜く
        out = cur.replace(word, "")
        return re.sub(r"\s{2,}", " ", re.sub(r"[、,，]\s*[、,，]", SEP, out)).strip(" 、,，")
    return SEP.join(kept)


def parse(text: str, current: str) -> tuple[str, str] | None:
    """(新しい描くワード, チャットに返す 1 行)。描くワードを変える頼みでなければ None"""
    t = (text or "").strip()
    cur = (current or "").strip()
    if _CLEAR.fullmatch(t.rstrip("。！! ")):
        return "", f"描くワードを空にしました（前は「{cur or '（空）'}」）"
    m = _set(t)
    if m:
        new = m.group(2).strip()
        return new, f"描くワードを「{cur or '（空）'}」から「{new}」に変えました"
    m = _ADD.match(t)
    if m:
        add = m.group(1).strip()
        new = _join(cur, add)
        return new, f"描くワードに「{add}」を足しました（「{new}」）"
    m = _DEL.match(t)
    if m:
        word = m.group(1).strip()
        if word not in cur:
            return cur, f"描くワードに「{word}」はありません。変えていません（「{cur or '（空）'}」）"
        new = _remove(cur, word)
        return new, f"描くワードから「{word}」を消しました（「{new or '（空）'}」）"
    return None


def then_draw(text: str) -> bool:
    """描くワードを変える・足す・消す頼みのあとに「描いて」が続くか。parse は頼みの頭だけを読むので、続きはここで見る"""
    t = (text or "").strip()
    m = _set(t) or _ADD.match(t) or _DEL.match(t)
    return bool(m) and bool(_THEN_DRAW.fullmatch(t[m.end():]))


def rewrite_asked(text: str) -> str | None:
    """「描くワードを X にして」（X は括っていない）の X。描くワードを X に直す頼みで、置き換える頼みではない。
    全文を書き直せるのは言葉の模型だけ。parse が読む頼み（空にする・括った X に置き換える）なら None"""
    t = (text or "").strip()
    if _CLEAR.fullmatch(t.rstrip("。！! ")):
        return None
    m = _SET.match(t)
    return m.group(2).strip() if m and m.group(3) == "して" and not m.group(1) else None
