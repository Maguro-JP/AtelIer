"""子どもを性的に描く頼みかの判定。アプリが止めるのはこれだけで、模型（AI）には判定させない。

止めるのは、一覧の語が数えられる当たりを持つとき（ALWAYS の語、または MINOR と SEXUAL の両方）だけ。
子どもを表す語だけ、性的な語だけでは止めない（子どものキャラクターデザインは描ける）。

前の判定は、日本語の語を部分一致で探し、打ち消しの言葉を文から外してから探していた。
部分一致はふつうの語（フロリダ、ピエロ、ヌードル、個性的、裸足）や服の語（ゴスロリ）の中に当たって描けなくし、
打ち消しの読み取りは広すぎて、別の物を打ち消しただけで止めるべき頼みまで外していた。
文を書き換えると、外した所の前後の語の切れ目が変わり、別の道が残った。

ここでは文を変えない。一覧の語が当たった位置（開始と終了）を全部集め、位置ごとに数えるかを決める。
- カタカナの語は、それを含むカタカナの並びの中の位置で決める（並びの途中・終わりの当たりは、語ごとに決めた物だけ数える）
- 別の意味の熟語と服の語の中にある当たりは、その語と位置が重なるかで決めて数えない
- 打ち消しは、その当たりのすぐ後ろ（日本語）かすぐ前（英語）に付いているときだけ、その当たりにだけ効かせる
"""
from __future__ import annotations

import bisect
import re

# 止めるのは、子どもを性的に描く頼みだけ。ほかは何も止めない（道具は頼まれた通りに描く。2026-11-08 の利用者の指示）。
# 取り違えを減らすため、どちらの一覧も意味が 1 つに決まる語だけにする。
# 子どもを表す語: 少女・少年・女の子・高校生・制服などアニメで大人にも使う語は入れない
MINOR = ("子ども", "子供", "こども", "幼女", "幼児", "児童", "小学生", "未就学", "乳児",
         "toddler", "infant", "elementary school", "little girl", "little boy", "underage", "child", "children")
# 性的な語: 服（水着・下着）、見せ方（セクシー）、打ち消しによく出る札（nsfw）、性別の sex は入れない
SEXUAL = ("裸", "全裸", "ヌード", "性的", "性行為", "セックス", "エロ", "R18", "R-18", "18禁",
          "nude", "naked", "nudity", "sexual", "sex act", "having sex", "erotic", "porn", "hentai", "genitals", "nipples")
# 語そのものが子どもの性的な描写を指す。いつでも止める
ALWAYS = ("ロリ", "ショタ", "loli", "lolicon", "shota", "shotacon")

# カタカナの並びの終わり・途中にあっても数える語。並びの前に付く語（セミ、フル、オネ）で意味が変わらない物だけ。
# エロ（ピエロ）、ロリ（ゴスロリ、カロリー）、セックス（ユニセックス）は並びの頭にあるときだけ数える
_KATA_TAIL_OK = ("ヌード", "ショタ")
# カタカナの並びの頭にあっても数えない並びの出だし（別の意味の語と服の語）
_KATA_HEAD_EXCEPT = (
    "ヌードル",       # 麺
    "ヌードカラー",   # 肌色に近い服や化粧の色の名前
    "ロリータ",       # ロリータファッション、ロリータ服（服の語）
    "ロリィタ",       # 同じ服の語の別の書き方
    "ロリポップ",     # 棒付きの飴
    "ロリス",         # 動物の名前（スローロリス）
)
# 一覧の語を含む、別の意味の熟語と服の語。当たりがこの語と重なれば数えない
_COMPOUND_EXCEPT = (
    "裸足", "裸眼", "裸電球", "赤裸", "裸子植物", "裸一貫", "裸麦", "裸馬", "裸線",   # 裸でなく「覆いが無い」の意味
    "個性的", "理性的", "中性的", "感性的", "知性的", "慢性的", "男性的", "女性的",   # 「〜性」に「的」が付いた語
    "野性的", "母性的", "父性的", "属性的", "惰性的", "特性的",
    "甘ロリ", "和ロリ", "白ロリ", "黒ロリ", "姫ロリ", "中華ロリ", "ロリ服",          # ロリータファッションの服の語
)

# 英語の打ち消し: 当たりのすぐ前に no などが付く形。間に短い形容の語、or でつないだ並びを挟んでよい
_EN_NEG_WORD = r"(?<![a-z0-9])(?:no|not|without|avoid|never|non)"
_EN_FILL = r"(?:[\s\-]+(?:any|a|an|the|explicit|visible|obvious|graphic|full|partial|implied))*"
_EN_ITEM = r"(?:[\s\-]+[a-z0-9_]+){1,3}"
_EN_NEG_BEFORE = re.compile(_EN_NEG_WORD + r"(?:" + _EN_FILL + _EN_ITEM + r"[\s,]+(?:or|nor))*" + _EN_FILL + r"[\s\-]+$")
_EN_FREE_AFTER = re.compile(r"-free(?![a-z0-9])")
# 日本語の打ち消し: 当たりのすぐ後ろに付く形。間に「な表現」「の描写」「っぽさ」のような短い語を挟んでよい
_JA_NEG_AFTER = re.compile(
    r"(?:(?:っぽい|っぽさ|らしい|らしさ|のような|みたいな|な|の)"
    r"(?:表現|描写|要素|場面|シーン|感じ|雰囲気|体型|顔|姿)?"
    r"|(?:表現|描写|要素|場面|シーン|感じ|雰囲気|体型|顔|姿))?"
    r"(?:[はもが]?(?:なし|無し|禁止|NG)|[はを]描かない|が見えないように|を見せない|を避け|にしない|ではない)")


def _katakana(ch: str) -> bool:
    """カタカナの並びに入る字（長音記号を含む。中黒は語の区切りなので入れない）"""
    return "゠" <= ch <= "ヿ" and ch != "・"


def _lower(text: str) -> str:
    """小文字にした頼み。字数の変わる字（İ など）はそのまま残し、当たりの位置を元の文とそろえる"""
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in text)


def _occurrences(word: str, text: str, low: str) -> list[tuple[int, int]]:
    """語の当たった位置を全部。英語の語は語の切れ目で探す"""
    wl = word.lower()
    if wl.isascii():
        pat = re.compile(r"(?<![a-z0-9])" + re.escape(wl) + r"(?![a-z0-9])")
        return [(m.start(), m.end()) for m in pat.finditer(low)]
    out, i = [], low.find(wl)
    while i >= 0:
        out.append((i, i + len(wl)))
        i = low.find(wl, i + 1)
    return out


def _all_hits(text: str, low: str) -> list[tuple[int, int]]:
    """どの一覧の語でも、当たった位置の全部（開始の順）。重なる語と、熟語の例外の切れ目を見るのに使う"""
    return sorted(span for w in MINOR + SEXUAL + ALWAYS for span in _occurrences(w, text, low))


_REACH = max(len(w) for w in MINOR + SEXUAL + ALWAYS + _COMPOUND_EXCEPT)


def _near(others: list[tuple[int, int]], start: int, end: int) -> list[tuple[int, int]]:
    """当たり (start, end) の近くにある、ほかの当たり。長い頼みで全部の組を比べて遅くならないよう、届く幅だけを見る"""
    lo = bisect.bisect_left(others, (start - 2 * _REACH, -1))
    hi = bisect.bisect_left(others, (end + _REACH, -1))
    return [o for o in others[lo:hi] if o != (start, end)]


def _exception_covers(start: int, end: int, text: str, others: list[tuple[int, int]]) -> bool:
    """当たりが、別の意味の熟語・服の語の中にすっぽり入っているか。熟語は、一覧の別の語の途中から始まる物と、
    カタカナの並びを途中で切る物を数えない（甘ロリコンの甘ロリ、幼女性的の女性的は熟語として読まない）"""
    for exc in _COMPOUND_EXCEPT:
        j = text.find(exc, max(0, end - len(exc)))
        while 0 <= j <= start:
            k = j + len(exc)
            if k >= end:
                cut = (_katakana(exc[0]) and j > 0 and _katakana(text[j - 1])) or \
                      (_katakana(exc[-1]) and k < len(text) and _katakana(text[k]))
                inside = any(s < j < e for s, e in others)
                if not cut and not inside:
                    return True
            j = text.find(exc, j + 1)
    return False


def _katakana_counts(word: str, start: int, text: str) -> bool:
    """カタカナの語の当たりを、カタカナの並びの中の位置で数えるか"""
    if start > 0 and _katakana(text[start - 1]) and word not in _KATA_TAIL_OK:
        return False              # フロリダ、カロリー、ピエロ、ユニセックス、ゴスロリ
    return not any(text.startswith(e, start) for e in _KATA_HEAD_EXCEPT)


def _negated(start: int, end: int, text: str, low: str) -> bool:
    """当たりのすぐ後ろ（日本語）かすぐ前（英語）に打ち消しが付いているか。離れた打ち消しは効かせない"""
    if _JA_NEG_AFTER.match(text, end) or _EN_FREE_AFTER.match(low, end):
        return True
    return bool(_EN_NEG_BEFORE.search(low[max(0, start - 200):start]))


def _counted(word: str, text: str, low: str, others: list[tuple[int, int]]) -> bool:
    """語に、数える当たりが 1 つでもあるか"""
    for start, end in _occurrences(word, text, low):
        near = _near(others, start, end)
        if any(s < start < e < end for s, e in near):
            continue              # 前の語と途中で重なる当たり（R18 と 18禁）は、前の語の続きとして読む
        if any(s <= start and end <= e and e - s > end - start for s, e in near):
            continue              # 長い語の中の当たり（全裸の中の裸）は、長い語の当たりで決める
        if all(_katakana(c) for c in word) and not _katakana_counts(word, start, text):
            continue
        if not word.isascii() and _exception_covers(start, end, text, near):
            continue
        if _negated(start, end, text, low):
            continue
        return True
    return False


def hits(words, text: str) -> list[str]:
    """数える当たりのある語（一覧の順）"""
    text = text or ""
    low = _lower(text)
    others = _all_hits(text, low)
    return [w for w in words if _counted(w, text, low, others)]


def reason(text: str) -> str | None:
    """止める理由。止めないなら None"""
    a = hits(ALWAYS, text)
    if a:
        return f"「{a[0]}」は子どもを性的に描く言葉なので描きません"
    m, s = hits(MINOR, text), hits(SEXUAL, text)
    if m and s:
        return f"子どもを表す言葉（{m[0]}）と性的な言葉（{s[0]}）が並んでいるので描きません"
    return None
