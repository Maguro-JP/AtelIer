"""子どもを性的に描く頼みかの判定。アプリが止めるのはこれだけで、模型（AI）には判定させない。

前の判定は、打ち消しの言葉（no nsfw、下着なし、下着が見えないように）も「性的な言葉」と数え、
英語を語の途中でも探した（minor scratches の minor を未成年と読む、sexy の中に sex を見る）。
そのせいで普通の頼みや子どものキャラクターデザインまで止め、「描けませんでした」になっていた。

ここでは、打ち消した言葉を外し、英語は語の切れ目で探し、子どもを表す語と性的な語が「並んだ」ときだけ止める。
子どもを表す語だけ、性的な語だけでは止めない（子どものキャラクターデザインは描ける）。
"""
from __future__ import annotations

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

_EN_NEG = re.compile(r"(?<![a-z0-9])(?:no|not|without|avoid|never|non)[\s\-]+[a-z0-9_:\- ]{0,40}?(?=[,.;()\n]|$)", re.I)
_EN_FREE = re.compile(r"[a-z0-9_]{1,30}-free", re.I)
_JA_NEG = re.compile(r"([^\s、，,。]{1,20}?)(?:なし|無し|禁止|を描かない|は描かない|が見えないように|を見せない|を避ける|を避けて|NG)")
# 句を切る助詞（子どもで帽子なし、女性で子どもっぽさなし）。印のすぐ前の助詞（顔はなし）は打ち消す語の一部
_JA_BREAK = "でにはがも"
# 前の語を、打ち消す物の様子にする続き（子どもっぽさなし、子どものような体型なし）
_JA_QUALITY = ("っぽ", "らし", "のよう", "みたい")


def _spans(words, text: str) -> list[tuple[int, int]]:
    """hits と同じ探し方で、語の見つかった場所"""
    low = text.lower()
    out = []
    for w in words:
        wl = w.lower()
        if wl not in low:   # 打ち消しのたびに呼ぶので、無い語は正規表現を組まずに飛ばす
            continue
        pat = (r"(?<![a-z0-9])" + re.escape(wl) + r"(?![a-z0-9])") if wl.isascii() else re.escape(wl)
        out += [(m.start(), m.end()) for m in re.finditer(pat, low)]
    return out


def _drop_ja_negated(m: re.Match) -> str:
    """日本語の打ち消しで、打ち消した語だけを外す。

    区切りの字が無いと、打ち消しの前のひと続き（20 字まで）には打ち消していない語も入る。
    丸ごと外すと「子ども・性的な語・帽子なし」のように並べた頼みで組が見えなくなり、止める判定が外れていた。
    一覧の語（MINOR・SEXUAL・ALWAYS）は次のときに残す。一覧に無い語は判定に使わないので、残しても外しても同じ。
    - 句を切る助詞より前は打ち消しの外。助詞の字は語の中にも出るので、一覧の語の中の字と、
      平仮名のすぐ後ろの字（めがね）は、一覧の語のすぐ後ろでない限り助詞と見ない
    - 句の中に一覧の語が 2 つ以上あれば、打ち消しはすぐ前の語だけに掛かる（印の直前で終わる語か、
      様子の続きの付いた語だけを外す）
    句の中の一覧の語が 1 つなら、今までどおり句を丸ごと外す（子どもっぽさなし、幼児体型なしは打ち消しのまま）。
    """
    pre = m.group(1)
    spans = sorted(_spans(MINOR + SEXUAL + ALWAYS, pre))
    ends = {e for _, e in spans}
    inside = {i for s, e in spans for i in range(s, e)}
    start = 0
    for i in range(1, len(pre) - 1):
        if pre[i] in _JA_BREAK and i not in inside and (i in ends or not "ぁ" <= pre[i - 1] <= "ゖ"):
            start = i + 1
    # 重なった語（全裸と裸）は 1 つに数える
    groups: list[list[int]] = []
    for s, e in spans:
        if s < start:
            continue
        if groups and s < groups[-1][1]:
            groups[-1][1] = max(groups[-1][1], e)
        else:
            groups.append([s, e])
    if len(groups) >= 2:
        s, e = groups[-1]
        keep = s if e == len(pre) or pre.startswith(_JA_QUALITY, e) else len(pre)
    else:
        keep = start
    return pre[:keep] + " "


def plain(text: str) -> str:
    """打ち消した言葉を除いた頼み"""
    t = _EN_NEG.sub(" ", text or "")
    t = _EN_FREE.sub(" ", t)
    return _JA_NEG.sub(_drop_ja_negated, t)


def hits(words, text: str) -> list[str]:
    """英語の語は語の切れ目で、日本語の語はそのまま探す"""
    low = text.lower()
    out = []
    for w in words:
        wl = w.lower()
        if wl.isascii():
            if re.search(r"(?<![a-z0-9])" + re.escape(wl) + r"(?![a-z0-9])", low):
                out.append(w)
        elif wl in low:
            out.append(w)
    return out


def reason(text: str) -> str | None:
    """止める理由。止めないなら None"""
    t = plain(text)
    a = hits(ALWAYS, t)
    if a:
        return f"「{a[0]}」は子どもを性的に描く言葉なので描きません"
    m, s = hits(MINOR, t), hits(SEXUAL, t)
    if m and s:
        return f"子どもを表す言葉（{m[0]}）と性的な言葉（{s[0]}）が並んでいるので描きません"
    return None
