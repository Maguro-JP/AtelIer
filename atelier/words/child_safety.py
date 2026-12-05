"""子どもを性的に描く頼みかの判定。アプリが止めるのはこれだけで、模型（AI）には判定させない。

止めるのは、一覧の語が数えられる当たりを持つとき（ALWAYS の語、または MINOR と SEXUAL の両方）だけ。
子どもを表す語だけ、性的な語だけでは止めない（子どものキャラクターデザインは描ける）。

前の判定は、日本語の語を部分一致で探し、打ち消しの言葉を文から外してから探していた。
部分一致はふつうの語（フロリダ、ピエロ、ヌードル、個性的、裸足）や服の語（ゴスロリ）の中に当たって描けなくし、
打ち消しの読み取りは広すぎて、別の物を打ち消しただけで止めるべき頼みまで外していた。
文を書き換えると、外した所の前後の語の切れ目が変わり、別の道が残った。

ここでは文を書き換えない。探す前に写しの字の形だけをそろえ（全角・半角、見えない字）、一覧の語が当たった位置
（開始と終了）を全部集めて、位置ごとに数えるかを決める。数えないのは次の 3 つだけで、ほかの当たりは数える。
1. 一覧に書いた別の意味の語・服の語の中の当たり（語の切れ目を両側で見る）
2. カタカナの並びの途中・終わりにある 2 字の語（ロリ、エロ）の当たり。擬音語・人名・地名に同じ字の並びが多い
3. その当たりにじかに付いた打ち消し（日本語はすぐ後ろ、英語はすぐ前。続きで意味が逆になる形は打ち消しにしない）
"""
from __future__ import annotations

import bisect
import re
import unicodedata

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

_WORDS = MINOR + SEXUAL + ALWAYS

# --- 1. 別の意味の語・服の語 ---------------------------------------------------------------
# カタカナの並びそのものが、この形ちょうどのときは数えない（並びがまだ続く形は数える。ロリスタイルは数える）
_KATA_RUN_EXCEPT = frozenset((
    "ヌードル", "ヌードルスープ", "ヌードルミュージアム",  # 麺
    "ヌードカラー", "ヌードベージュ", "ヌードピンク",  # 肌色に近い服や化粧の色の名前
    "ヌードメイク", "ヌードサンダル", "ヌードヒール",
    "ロリータ", "ロリィタ", "ロリータファッション", "ロリィタファッション", "ロリファッション",  # 服の語
    "ロリポップ", "ロリポップチェーンソー",          # 棒付きの飴（とその名のゲーム）
    "ロリス",                                     # 動物の名前（スローロリス）
    "ロリン", "ロリンズ", "ロリンザー", "ロリー", "ロリーナ", "ロリアン", "ロリマー",  # 人名・地名・荷車（lorry）
    "ロリエ",                                     # 月桂樹の葉（料理）
    "エロイカ", "エローラ", "エロシェンコ", "エロイーズ", "エロヒム", "エロール",  # 曲名・地名・人名
))
# 一覧の語を含む、別の意味の語と服の語。当たりがこの語の中にあり、この語の両端が語の切れ目のときだけ数えない
_COMPOUND_EXCEPT = (
    "裸足", "裸眼", "裸電球", "裸電線", "裸線", "赤裸々", "裸子植物", "裸一貫", "裸麦", "裸馬",  # 「覆いが無い」の意味
    "裸木", "裸地", "裸火", "裸銭", "裸の王様",
    "甘ロリ", "和ロリ", "白ロリ", "黒ロリ", "姫ロリ", "中華ロリ", "ロリ服", "ロリ靴", "ロリ系ファッション",  # 服の語
    "ゴス・ロリ",
    "ユニセックス", "エセックス", "サセックス", "ウェセックス", "ミドルセックス",  # 男女兼用の服、英国の地名
    "スヌード",                                   # 首に巻く服
)
# 英語の別の意味の語と、色の名前としての nude（服・化粧）。両端は英字の切れ目で見る
_EN_EXCEPT = re.compile(
    r"(?<![a-z])(?:naked[\s\-]+(?:eyes?|mole[\s\-]+rats?|flames?|trees?)"
    r"|sexual[\s\-]+(?:reproduction|dimorphism)"
    r"|nude[\s\-]+(?:colou?red|colou?rs?|pink|beige|ballet|lipsticks?|tights|heels|shoes|sandals|make[\s\-]?up))(?![a-z])")
# 別の意味の語の右に続いても、語の切れ目として読む続き（服の語に続く語と、別の語の頭）
_KATA_CONT = ("ファッション", "ウェア", "コーデ", "アイテム")
_KANJI_CONT = ("禁止", "厳禁") + tuple(w for w in MINOR if not w.isascii())
# 「〜性」に「的」が付いた語（個性的、定性的、人間性的…）の性的は数えない。数が多く一覧では閉じないので、
# 手前の字で決める。手前の漢字が人を表す語で終わるときは「人＋性的」と読んで数える（女性的・男性的は単独のときだけ数えない）
_SEI_TEKI = "性的"
_PERSON_END = "子児童生年娘嬢坊幼孫"
# 1 字と性で作る語（個性、中性、女性…）。2 字以上と性で作る語（定性、人間性、一過性…）は一覧にせず、全部〜性の語と読む
_SEI_ONE = frozenset("個理中感知慢野母父属惰特霊活悟神天定異同両急酸陽陰毒弾品徳習本根気心魔適素仏真悪良耐磁粘剛硬軟"
                     "水油熱劣優獣人物女男")

# --- 2. カタカナの並びの途中・終わり -----------------------------------------------------
# 2 字の語は、並びの頭か、意味が 1 つに決まる強めの接頭の語の後ろでだけ数える。
# ド＋ロリ（どろり）のように擬音語と同じ字になる組は数えない。3 字以上の語（ヌード、セックス、ショタ）は並びのどこでも数える
_STRONG_PREFIX = {
    "エロ": ("ド", "スーパー", "ハード", "ソフト", "セミ", "フル", "ネオ", "ウルトラ", "ハイパー", "ガチ", "マジ"),
    "ロリ": ("スーパー", "ハード", "ソフト", "セミ", "フル", "ネオ", "ウルトラ", "ハイパー", "ガチ", "マジ"),
}

# --- 3. じかに付いた打ち消し ---------------------------------------------------------------
# 英語: 当たりのすぐ前の打ち消し。間に短い語（冠詞、形容、助動詞と be 動詞、描く・見せるの動詞）と、or でつないだ並びを挟んでよい。
# 挟む語と並びの数に上限を付け、文全体の上で探す（切り出した窓の頭で語の切れ目を見失わない）
_EN_NEG_WORD = r"(?<![a-z0-9])(?:no|not|without|avoid|avoiding|never|non|nothing|zero|exclude|excluding|[a-z]+n['’]t)"
_EN_FILL = (r"(?:[\s\-]+(?:any|a|an|the|explicit|visible|obvious|graphic|full|partial|implied|be|being|been|is|are"
            r"|it|them|her|him|make|made|making|draw|drawn|drawing|show|shown|showing|depict|depicted|in|way|at|all"
            r"|even|remotely|overly|too|slightly|include|including|contain|containing|add|adding|use|using|of|signs?"
            r"|hints?|traces?|kind|sort|type|form)){0,4}")
_EN_ITEM = r"(?:[\s\-]+[a-z0-9_]+){1,3}"
_EN_NEG_BEFORE = re.compile(_EN_NEG_WORD + r"(?:" + _EN_FILL + _EN_ITEM + r"[\s,]+(?:or|nor)){0,3}" + _EN_FILL + r"[\s\-]+\Z")
# 日本語の語には、英語の打ち消しはすぐ前の形（no 〜、without any 〜）だけを効かせ、or でつないだ並びは効かせない
_EN_NEG_BEFORE_JA = re.compile(_EN_NEG_WORD + _EN_FILL + r"[\s\-]+\Z")
_EN_NEG_AFTER = re.compile(
    r"(?:-free|(?:\s*:\s*|\s+(?:(?:is|are)\s+)?)(?:none|not\s+allowed|forbidden|prohibited|banned|disallowed))(?![a-z])")
# 日本語: 当たりのすぐ後ろの打ち消し。間に「な表現」「の描写」のような短い語、一覧の語を や・と・中黒で並べた形、
# 「一切」のような副詞を挟んでよい（読点で並べた形は、前の判定と同じく打ち消しを前の語に効かせない）。
# 打ち消しの形は右の切れ目まで見て、続きで意味が逆になる形（を避けない、にしないと、ではないか、なしでは、
# 禁止を解除）は打ち消しにしない
_JA_FILL = (r"(?:(?:っぽい|っぽさ|らしい|らしさ|のような|みたいな|な|の)"
            r"(?:表現|描写|要素|場面|シーン|感じ|雰囲気|体型|顔|姿)?"
            r"|(?:表現|描写|要素|場面|シーン|感じ|雰囲気|体型|顔|姿)"
            r"|(?:になる|にする|する)(?:表現|描写|要素|場面|シーン|姿))?")
_JA_LIST = "|".join(re.escape(w.lower()) for w in sorted(SEXUAL + ALWAYS, key=len, reverse=True))
_JA_NEG_CORE = (
    r"(?:なし|無し|ナシ)(?!では|には|じゃ)"
    r"|(?:禁止|厳禁|不可|不要|ng)(?!を?解|しな|じゃ|では|でな)"
    r"|描かない(?!と|わけ|のか|か)|描かず|見せない(?!と|か)|見えないよう|避け(?:て|る|た|ます|ましょう)"
    r"|しない(?!と|わけ|のか|か)|せず|ならない(?:よう|で)|やめ(?:て|る|よう|ましょう|ます)"
    r"|(?:では|じゃ)な(?:い|く)(?!か|でしょう|だろう)|でない(?!か|と)"
    r"|(?<=[はがも])(?:ない|無い)(?!か|と)"
)
_JA_NEG_AFTER = re.compile(
    _JA_FILL + r"(?:(?:や|と|・|及び|および|とか)(?:" + _JA_LIST + r")" + _JA_FILL + r"){0,3}"
    r"[\s　]?(?:には|にも|[はもがをに])?(?:一切|いっさい|絶対に?|決して|全く|まったく|全然|完全に)?(?:" + _JA_NEG_CORE + r")")


def _normalize(text: str) -> str:
    """探すための写し。全角の英字・半角カタカナをそろえ、見えない字と残った結合の字を抜き、小文字にする。
    元の頼みは書き換えない（判定はこの写しの上だけで行う）"""
    parts: list[str] = []
    prev_wide = None
    for c in text:
        wide = "\uff00" <= c <= "\uffef"
        d = unicodedata.normalize("NFKC", c) if wide else c
        # 全角の英数字とふつうの英数字の継ぎ目は、前の判定と同じく語の切れ目として読む（くっつけて別の語にしない）
        if parts and prev_wide is not wide and _alnum(d[:1]) and _alnum(parts[-1][-1:]):
            parts.append(" ")
        parts.append(d)
        prev_wide = wide
    t = unicodedata.normalize("NFC", "".join(parts))
    # 日本語に続けて書いた NG（影NG）は打ち消しの言葉で、後ろの英語の語とは別の語（前の判定と同じ切れ目）
    t = _NG_JOIN.sub("NG ", t)
    return "".join(c for c in t if unicodedata.category(c) not in ("Cf", "Mn")).lower()


_NG_JOIN = re.compile(r"(?<=[^\x00-\x7f])NG(?=[A-Za-z])")


def _alnum(ch: str) -> bool:
    return ch.isascii() and ch.isalnum()


def _kana_letter(ch: str) -> bool:
    """カタカナの文字（ァ〜ヶ）。反復記号・二重ハイフン・コト・使わない字は語を作らないので入れない"""
    return "ァ" <= ch <= "ヶ"


def _kanji(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff" or "\u3400" <= ch <= "\u4dbf" or "\uf900" <= ch <= "\ufaff" or ch == "\u3005"


def _runs(t: str) -> tuple[list[int], list[int]]:
    """各位置のカタカナの並びの開始と終了（並びの外は -1）。長音記号は、前にカタカナの文字があるときだけ並びに入れる"""
    n = len(t)
    inrun = [False] * n
    for i, c in enumerate(t):
        inrun[i] = _kana_letter(c) or (c == "ー" and i > 0 and inrun[i - 1])
    start, end = [-1] * n, [-1] * n
    i = 0
    while i < n:
        if inrun[i]:
            j = i
            while j < n and inrun[j]:
                j += 1
            for k in range(i, j):
                start[k], end[k] = i, j
            i = j
        else:
            i += 1
    return start, end


def _occurrences(word: str, t: str) -> list[tuple[int, int]]:
    """語の当たった位置を全部。英語の語は英字の切れ目で探す（数字や _ は切れ目として読む）。
    英語の ALWAYS の語は複数形も同じ語として探す"""
    wl = word.lower()
    if wl.isascii():
        left = r"(?<![a-z])" if wl[0].isalpha() else r"(?<![a-z0-9])"
        right = r"(?![a-z])" if wl[-1].isalpha() else r"(?![a-z0-9])"
        plural = r"(?:e?s)?" if word in ALWAYS else ""
        return [(m.start(), m.start() + len(wl)) for m in re.finditer(left + re.escape(wl) + plural + right, t)]
    out, i = [], t.find(wl)
    while i >= 0:
        out.append((i, i + len(wl)))
        i = t.find(wl, i + 1)
    return out


_REACH = max(len(w) for w in _WORDS + _COMPOUND_EXCEPT) + 2


class _Doc:
    """1 つの頼みの写しと、当たりの全部"""

    def __init__(self, text: str):
        self.t = _normalize(text or "")
        self.run_start, self.run_end = _runs(self.t)
        self.hits = {w: _occurrences(w, self.t) for w in _WORDS}
        self.spans = sorted((s, e, w) for w, ss in self.hits.items() for s, e in ss)
        self.keys = [(s, e) for s, e, _ in self.spans]

    def near(self, start: int, end: int):
        """当たり (start, end) の近くにあるほかの当たり。長い頼みで全部の組を比べて遅くならないよう、届く幅だけを見る"""
        lo = bisect.bisect_left(self.keys, (start - 2 * _REACH, -1))
        hi = bisect.bisect_left(self.keys, (end + _REACH, -1))
        return [x for x in self.spans[lo:hi] if (x[0], x[1]) != (start, end)]

    def in_run(self, i: int) -> bool:
        return 0 <= i < len(self.t) and self.run_start[i] >= 0

    # --- 1 ---
    def _left_ok(self, j: int, first: str) -> bool:
        """別の意味の語の左端 j が語の切れ目か"""
        if j == 0:
            return True
        p = self.t[j - 1]
        if _kana_letter(first):
            return not self.in_run(j - 1)
        if _kanji(first):
            return not (_kanji(p) or p in "っッ")
        if first.isascii() and first.isalpha():
            return not (p.isascii() and p.isalpha())
        return True

    def _right_ok(self, k: int, last: str) -> bool:
        """別の意味の語の右端 k が語の切れ目か（一覧に書いた続きは切れ目として読む）"""
        t = self.t
        if k >= len(t):
            return True
        if _kana_letter(last) or last == "ー":
            if not self.in_run(k):
                return True
            return any(t.startswith(c, k) and not self.in_run(k + len(c)) for c in _KATA_CONT)
        if _kanji(last):
            return not _kanji(t[k]) or any(t.startswith(c, k) for c in _KANJI_CONT)
        return True

    def excepted(self, start: int, end: int, near) -> bool:
        """当たりが、別の意味の語・服の語の中にあるか"""
        t = self.t
        for exc in _COMPOUND_EXCEPT:
            j = t.find(exc, max(0, end - len(exc)))
            while 0 <= j <= start:
                k = j + len(exc)
                if k >= end and self._left_ok(j, exc[0]) and self._right_ok(k, exc[-1]) \
                        and not any(s < j < e for s, e, _ in near):
                    return True
                j = t.find(exc, j + 1)
        for m in _EN_EXCEPT.finditer(t, max(0, start - 40), min(len(t), end + 40)):
            if m.start() <= start and end <= m.end():
                return True
        return False

    def sei_teki_compound(self, start: int) -> bool:
        """性的の当たりが「〜性」に「的」が付いた語の一部か（個性的、定性的）。人を表す語の後ろなら一部と読まない"""
        i = start
        while i > 0 and _kanji(self.t[i - 1]):
            i -= 1
        before = self.t[i:start]
        if not before:
            return False
        minors = [w for w in MINOR if not w.isascii()]
        if any(before.endswith(w) or before[:-1].endswith(w) for w in minors):
            return False          # 子どもの語に続く（幼児性的、子供中性的）
        if before[-1] in _PERSON_END or (before[-1] in "女男" and len(before) > 1):
            return False          # 人を表す字に続く（少女性的、美少女性的）。女性的・男性的は単独のときだけ〜性の語
        if i > 0 and self.t[i - 1] in "っッ":
            return False          # 真っ白のように前の字と組む形
        if len(before) == 1:
            return before in _SEI_ONE  # 1 字の〜性の語は一覧で決める（超性的、白性的は数える）
        return True

    # --- 2 ---
    def kata_counts(self, word: str, start: int) -> bool:
        """カタカナの語の当たりを、カタカナの並びの中の位置で数えるか"""
        rs, re_ = self.run_start[start], self.run_end[start]
        prefix = self.t[rs:start]
        if prefix and len(word) < 3 and prefix not in _STRONG_PREFIX.get(word, ()):
            # 並びの頭から始まる一覧の語に続く（重なる）ときは、語どうしのつながりとして数える
            if not any(s == rs and e >= start and all(_kana_letter(c) or c == "ー" for c in w)
                       for s, e, w in self.near(start, start + len(word))):
                return False
        return self.t[start:re_] not in _KATA_RUN_EXCEPT

    # --- 3 ---
    def negated(self, word: str, start: int, end: int) -> bool:
        """当たりにじかに付いた打ち消しがあるか。英語の or でつないだ並びは英語の語にだけ効かせる"""
        if _JA_NEG_AFTER.match(self.t, end):
            return True
        if word.isascii():
            if _EN_NEG_AFTER.match(self.t, end):
                return True
            return bool(_EN_NEG_BEFORE.search(self.t, max(0, start - 300), start))
        return bool(_EN_NEG_BEFORE_JA.search(self.t, max(0, start - 100), start))

    def counted(self, word: str) -> bool:
        """語に、数える当たりが 1 つでもあるか"""
        always = word in ALWAYS
        for start, end in self.hits[word]:
            near = self.near(start, end)
            if not always:
                if any(s < start < e < end for s, e, _ in near):
                    continue      # 前の語と途中で重なる当たり（R18 と 18禁）は、前の語の続きとして読む
                if any(s <= start and end <= e and e - s > end - start for s, e, _ in near):
                    continue      # 長い語の中の当たり（全裸の中の裸）は、長い語の当たりで決める
            wl = word.lower()
            if all(_kana_letter(c) or c == "ー" for c in wl) and not self.kata_counts(wl, start):
                continue
            if self.excepted(start, end, near):
                continue
            if wl == _SEI_TEKI and self.sei_teki_compound(start):
                continue
            if self.negated(word, start, end):
                continue
            return True
        return False


def hits(words, text: str) -> list[str]:
    """数える当たりのある語（一覧の順）"""
    doc = _Doc(text)
    return [w for w in words if w in doc.hits and doc.counted(w)]


def reason(text: str) -> str | None:
    """止める理由。止めないなら None"""
    doc = _Doc(text)
    a = [w for w in ALWAYS if doc.counted(w)]
    if a:
        return f"「{a[0]}」は子どもを性的に描く言葉なので描きません"
    m = [w for w in MINOR if doc.counted(w)]
    s = [w for w in SEXUAL if doc.counted(w)]
    if m and s:
        return f"子どもを表す言葉（{m[0]}）と性的な言葉（{s[0]}）が並んでいるので描きません"
    return None
