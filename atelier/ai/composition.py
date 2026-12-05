"""頼みに書かれた意図の言葉（迫力、躍動感、静か など）から構図を選び、描く言葉に足す。

構図を模型任せにすると、毎回の出来が運で決まった。かといって頼まれていない構図を種で足すと、
頼みと違う絵になり崩れた。だから、頼みの中に意図の言葉がはっきり書かれているときだけ構図を足し、
書かれていなければ何も返さない。足すのは構図（視点の高さ、カメラの距離と角度、線の向き、配置）の言葉だけで、
場所・服・髪・体の言葉は足さない（tests の FORBIDDEN が見る）。知識と出典は docs/knowledge/composition.md。
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Composition:
    name: str        # 画面に出す構図の名前
    tags: tuple      # タグで頼む模型（SDXL のアニメの模型など）に渡す言葉
    sentence: str    # 文で頼む模型（FLUX など）に渡す言葉


# 意図の言葉 → 構図。順は問わず、頼みの中で先に出た意図から使う。
# 日本語は部分一致、英語は語の境目で一致させる（"calm" が "calmly" に、"still" が "still life" 以外に当たりすぎないよう語で見る）
TABLE: list[tuple[tuple, tuple, Composition]] = [
    (("迫力", "大迫力", "威圧", "圧倒"), ("powerful", "imposing", "overwhelming", "intimidating"),
     Composition("遠近法（あおり）", ("from below", "dynamic angle", "foreshortening", "perspective"),
                 "seen from a low angle with strong perspective and foreshortening")),
    (("躍動感", "躍動", "動きのある", "勢いのある", "勢い"), ("dynamic", "energetic", "lively", "action-packed"),
     Composition("対角線", ("diagonal composition", "dynamic angle", "dutch angle"),
                 "with a diagonal composition and a tilted dynamic angle")),
    (("静か", "穏やか", "のどか", "安らか"), ("quiet", "peaceful", "serene", "tranquil"),
     Composition("水平（真横）", ("horizontal composition", "from side", "eye level"),
                 "with a calm horizontal composition, seen from the side at eye level")),
    (("落ち着いた", "落ち着き", "安定感", "安定した"), ("calm", "stable", "steady"),
     Composition("日の丸（中央）", ("centered composition", "balanced composition", "eye level"),
                 "with a centered, balanced composition at eye level")),
    (("規則正しい", "整然", "端正", "厳か", "荘厳"), ("orderly", "formal", "solemn", "symmetrical"),
     Composition("垂直・左右対称", ("vertical composition", "symmetrical composition", "straight-on"),
                 "with a vertical, symmetrical composition seen straight on")),
    (("壮大", "雄大", "スケール感", "広大"), ("epic", "grand", "majestic", "vast"),
     Composition("引きのあおり", ("wide shot", "from below", "perspective"),
                 "as a wide shot from a low angle with deep perspective")),
    (("親しみ", "親近感", "身近"), ("friendly", "intimate", "approachable"),
     Composition("寄りの目の高さ", ("close-up", "eye level"),
                 "as a close-up at eye level")),
    (("緊張感", "不安", "不穏", "緊迫"), ("tense", "tension", "uneasy", "suspenseful"),
     Composition("傾き（ダッチアングル）", ("dutch angle", "tight framing"),
                 "with a tilted dutch angle and tight framing")),
    (("孤独", "寂しさ", "寂しげ", "余白"), ("lonely", "solitary", "isolated"),
     Composition("余白の多い引き", ("wide shot", "negative space", "rule of thirds"),
                 "as a wide shot with lots of negative space, subject on a third")),
    (("無力", "弱々しい", "小さく見せ"), ("helpless", "vulnerable"),
     Composition("俯瞰", ("from above", "high angle"),
                 "seen from a high angle looking down")),
]

# 意図の数では切らない（書かれた意図を黙って捨てない）。見る向きが逆になる構図の組だけを、先に書かれた方に合わせる。
# 前は先の 2 つまでに切っていたので、3 つ目の意図は書いても絵に届かなかった
OPPOSED = (({"from below"}, {"from above", "high angle"}),
           ({"dutch angle"}, {"straight-on", "horizontal composition", "symmetrical composition"}),
           ({"close-up", "tight framing"}, {"wide shot"}))


def _clash(a, b) -> bool:
    """2 つの構図の言葉が、見る向き・寄り引きで逆になるか"""
    ta, tb = set(a.tags), set(b.tags)
    return any((ta & x and tb & y) or (ta & y and tb & x) for x, y in OPPOSED)


# 意図の語が頼みの中の人の表情・場所・動きの様子を書いているときは、絵の構図の頼みではない（「穏やかな笑顔」「静かな図書館で」
# 「安らかに眠る」）。語の部分一致だけで拾うと、笑顔を頼んだ絵に横からの構図を足して横向きの絵にし、頼んでいない構図で絵が変わった。
# 語のすぐ後ろのつなぎ（な・そうな・の・のある・に）と、つないだ先の語で見分ける。「不安感のある表情」「穏やかさのある笑顔」
# 「親しみやすい笑顔」のように語の後ろに「感」「さ」「やすい」が付いた形も、同じつなぎとして読む（付いた所で読むのをやめると、
# 表情の様子から構図を足していた）
_LINK = re.compile(r"(?:そう|げ|感|さ|やすい)?(のある|ある|な|の|に|とした)?")
_HAVE = re.compile(r"(?:満ち|あふれ|溢れ)(?:た|る|て)?")   # 迫力に満ちた、躍動感にあふれる（「に」でも物を飾るつなぎ）
_DRAW = ("描", "見せ", "表現", "仕上")                      # 静かに描いて（「に」が飾るのが、絵を描くこと自体）
# 「に」の後ろが文の終わり・して・する・なる なら、絵をそうしてという頼み（穏やかにして、もっと穏やかに）。
# 動きの様子（安らかに眠る）は「に」の後ろに動く語が続くときだけで、ここを動きとして読むと絵の意図まで落とした
_MAKE = re.compile(r"(?:$|[、。，．,.!！?？\s・）)」]|し(?:て|た|ろ)|する|させ|な(?:る|って|った))")
_NOUN = re.compile(r"[一-鿿々ァ-ヴー]+")
# 「に」の前が絵の語に付いた を・は・が・も なら、絵そのものをそうしてという頼み（絵を静かに、雰囲気を静かに保って）
_PICTURE_BEFORE = re.compile(r"([一-鿿々ァ-ヴー]+)(?:を|は|が|も)(?:もっと|もう少し|少し|より|とても|さらに)?$")
# 絵そのものを書いた語。ここに付いた意図は絵の意図として読む（静かな雰囲気で、迫力のある構図、勢いのある線で、迫力のある筆致で）
_PICTURE = ("絵", "画", "イラスト", "構図", "雰囲気", "印象", "空気", "場面", "シーン", "光景", "感じ", "世界観", "作品", "一枚",
            "風景", "景色", "色", "トーン", "タッチ", "全体", "背景", "表現", "線", "筆", "描", "塗", "作風", "陰影", "明暗", "光", "影",
            "仕上")
_NOT_PICTURE = ("線路", "画廊")   # 絵の語で始まるが、場所を書いた語（静かな線路で、静かな画廊で）
# 表情を書いた語。語の中に含まれていれば表情とみる（笑顔、横顔、顔立ち、表情、目つき、眼差し、口元）
_FACE = ("顔", "表情", "目", "瞳", "眼差", "笑", "口元", "眉", "声")
_FACE_KANA = ("まなざし", "ほほえ")
# 動きの起きる所として書く印（図書館で、海辺に立つ、森の中、道を歩く）。「で」は様子の印にもなるので、
# 姿勢や動きの語（躍動感のあるポーズで）は場所とみない
_PLACE_MARK = re.compile(r"(?:で|の中|の奥|に(?:い|立|座|佇|寝|腰)|を(?:歩|散歩|走|進)|へ)")
_POSE = ("ポーズ", "姿", "動き", "構え", "仕草")
# 出来事・動きの語（戦闘で、決闘で、ダンスで）と時の語（夜に佇む、朝に立つ、夜で）は、後ろに「で」「に立つ」が付いても場所ではない。
# 場所と読むと、「迫力のある戦闘で剣を振る騎士」「静かな夜に佇む少女」のように前は足していた絵の意図の構図まで落とした
# （英語の in a tense duel、on a quiet night と同じ扱いにする）。語の終わりで見る（空中戦、必殺技、一撃、真夜中、休日）
_EVENT = ("戦", "闘", "撃", "技", "バトル", "アクション", "ダンス", "演奏", "演技", "演舞", "舞", "試合", "勝負", "対決", "ライブ",
          "コンサート", "パフォーマンス", "ショー", "パレード", "レース", "ジャンプ", "跳躍", "疾走", "突進", "動作", "魔法", "儀式",
          "合唱", "歌唱")
_TIME = ("夜", "朝", "昼", "夕", "晩", "宵", "日", "時", "頃", "夕方", "朝方", "夜中", "黄昏", "午後", "午前", "曜", "春", "夏", "秋",
         "冬", "季節", "瞬間", "時間")
# 「穏やかで優しい笑顔」のように「で」で別の様子の語とつないだときは、その語を飛ばして、掛かる先の語で見る
_AND_ADJ = re.compile(r"で(?:[一-鿿々]{1,3}[ぁ-ゖ]{0,3}|[ぁ-ゖ]{1,5})(?:い|な)(?=[一-鿿々ァ-ヴー])")
# 「笑顔が穏やかな」「表情を穏やかにして」のように、表情の語を前に置いて が・は・も・を で受けたときも表情の様子
_FACE_BEFORE = re.compile(r"([一-鿿々ァ-ヴー]+|まなざし|ほほえみ)(?:が|は|も|を)(?:もっと|もう少し|少し|より|とても|さらに)?$")


def _picture(word: str) -> bool:
    return word.startswith(_PICTURE) and not word.startswith(_NOT_PICTURE)


def _describes(text: str, start: int, end: int) -> bool:
    """text[start:end] にある意図の語が、表情・場所・動きの様子を書いているか"""
    face = _FACE_BEFORE.search(text[:start])
    if face and not _picture(face.group(1)) and (any(f in face.group(1) for f in _FACE) or face.group(1) in _FACE_KANA):
        return True   # 色目を穏やかに は絵の色の頼みなので、絵の語は表情とみない
    rest = text[end:]
    link = _LINK.match(rest)
    joint = link.group(1) or ""
    rest = rest[link.end():]
    if not joint:
        chain = _AND_ADJ.match(rest)
        if chain:
            rest = rest[chain.end():]
    if joint == "に":
        have = _HAVE.match(rest)
        if have:
            rest = rest[have.end():]
        else:
            before = _PICTURE_BEFORE.search(text[:start])
            after = _NOUN.match(rest)
            # 「静かに背景を描いて」「穏やかに絵を仕上げて」のように「に」の後ろが絵の語なら、絵をそうしてという頼み
            if rest.startswith(_DRAW) or _MAKE.match(rest) or (before and _picture(before.group(1))) or \
                    (after and _picture(after.group())):
                return False
            return True   # 安らかに眠る、不安そうに見つめる: 動きの様子
    noun = _NOUN.match(rest)
    word = noun.group() if noun else ""
    if _picture(word):
        return False
    if any(f in word for f in _FACE) or rest.startswith(_FACE_KANA):
        return True
    if not word or word.startswith(_POSE) or word.endswith(_EVENT) or word.endswith(_TIME):
        return False
    return bool(_PLACE_MARK.match(rest[len(word):]))


# 英語の頼みも同じ決まりで見る（構図を勝手に足さない決まりは、頼みの言語を問わない）。形容詞のすぐ後ろが表情の語なら表情の様子
# （a peaceful smile、a calm expression）、前に場所の前置詞があれば場所の様子（in a quiet library）。ただし前置詞の後ろでも、
# 絵・姿勢・出来事・時を書いた語（in a dynamic pose、in a quiet mood、in a dynamic battle、on a calm day）は、前と同じく意図として読む
_EN_FACE = ("smile", "smiles", "smiling", "expression", "expressions", "face", "faces", "faced", "eyes", "eye", "eyed",
            "gaze", "glance", "stare", "voice", "mouth", "lips", "eyebrows", "brows")
_EN_KEEP = ("picture", "image", "illustration", "painting", "drawing", "artwork", "art", "composition", "atmosphere", "mood",
            "ambience", "ambiance", "feel", "feeling", "impression", "scene", "scenery", "shot", "view", "frame", "framing",
            "tone", "tones", "color", "colors", "colour", "colours", "palette", "style", "touch", "line", "lines", "linework",
            "stroke", "strokes", "brushwork", "lighting", "light", "background", "landscape", "pose", "poses", "posture", "stance",
            "motion", "movement", "action", "gesture", "battle", "fight", "duel", "moment", "day", "night", "morning", "evening",
            "afternoon",
            # 出来事・動きと時の語も、日本語（_EVENT、_TIME）と同じく場所ではない（a dancer in a dynamic dance）
            "dance", "dancing", "performance", "concert", "show", "fighting", "combat", "attack", "clash", "match", "contest",
            "showdown", "chase", "race", "jump", "leap", "strike", "spell", "ritual", "parade", "dawn", "dusk", "twilight",
            "midnight", "noon", "sunrise", "sunset", "season", "spring", "summer", "autumn", "winter", "time", "hour", "holiday",
            "weekend")
_EN_NEXT = re.compile(r"[\s-]+([a-z]+)")
# 「a calm and peaceful smile」のように and・or でつないだ形容詞は飛ばして、掛かる先の語で見る
_EN_AND = re.compile(r"(?:,?\s+(?:and|or|yet|but)\s+[a-z]+)+")
_EN_PLACE_BEFORE = re.compile(r"(?<![a-z])(?:in|at|on|inside|into|through|across|along|near|beside|within|around|under)\s+"
                              r"(?:(?:a|an|the|this|that|some)\s+)?(?:(?:very|really|so|quite|rather|more)\s+)?$")


def _describes_en(low: str, start: int, end: int) -> bool:
    """low[start:end] にある英語の意図の語が、表情・場所の様子を書いているか（low は小文字にした頼み）"""
    chain = _EN_AND.match(low, end)
    if chain:
        end = chain.end()
    nxt = _EN_NEXT.match(low, end)
    word = nxt.group(1) if nxt else ""
    if word in _EN_FACE:
        return True
    return word not in _EN_KEEP and bool(_EN_PLACE_BEFORE.search(low[:start]))


def _find(text: str, ja: tuple, en: tuple) -> tuple[int, str]:
    """意図の言葉が最初に出た位置と、その語。無ければ (-1, "")。表情・場所・動きの様子を書いた所は飛ばし、後ろに書いた意図を探す"""
    best, found = -1, ""
    # 表の長い語の中に入っている短い語（躍動感の中の躍動、勢いのあるの中の勢い）は、長い語の判定に従う。
    # 短い語を別に見ると、長い語を様子と判定した所で短い語が判定を通り、表情の様子から構図を足していた
    spans = [(m.start(), m.end(), w) for w in ja for m in re.finditer(re.escape(w), text)]
    spans.sort(key=lambda s: (s[0], s[0] - s[1]))
    for s, e, w in spans:
        if any(s2 <= s and e <= e2 and e2 - s2 > e - s for s2, e2, _w in spans):
            continue
        if not _describes(text, s, e):
            best, found = s, w
            break
    low = text.lower()
    for w in en:
        for m in re.finditer(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low):
            if _describes_en(low, m.start(), m.end()):
                continue
            if best < 0 or m.start() < best:
                best, found = m.start(), w
            break
    return best, found


def pick(text: str) -> list[tuple[str, Composition]]:
    """頼みに書かれた意図と、それに合う構図。意図が書かれていなければ []"""
    if not text:
        return []
    hits = []
    for ja, en, comp in TABLE:
        i, word = _find(text, ja, en)
        if i >= 0:
            hits.append((i, word or text[i:i + 4], comp))
    hits.sort(key=lambda h: h[0])
    out, seen = [], set()
    for _, word, comp in hits:
        if comp.name not in seen and not any(_clash(comp, c) for _w, c in out):
            seen.add(comp.name)
            out.append((word, comp))
    return out


def add(text: str, prompt: str, tags: bool = True) -> tuple[str, str]:
    """描く言葉に構図を足した物と、チャットに出す 1 行。意図が無ければ (prompt, "") をそのまま返す"""
    hits = pick(text)
    if not hits:
        return prompt, ""
    have = prompt.lower()
    added, notes = [], []
    for word, comp in hits:
        if tags:
            new = [t for t in comp.tags if t.lower() not in have and t not in added]
        else:
            new = [comp.sentence] if comp.sentence.lower() not in have else []
        if new:
            added += new
            notes.append(f"「{word}」から{comp.name}の構図")
    if not added:
        return prompt, ""
    joined = ", ".join(added)
    out = f"{prompt}, {joined}" if prompt else joined
    return out, "、".join(notes) + "を足しました: " + joined
