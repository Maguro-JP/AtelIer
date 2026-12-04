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
# 語のすぐ後ろのつなぎ（な・そうな・の・のある・に）と、つないだ先の語で見分ける。
_LINK = re.compile(r"(?:そう|げ)?(のある|ある|な|の|に|とした)?")
_HAVE = re.compile(r"(?:満ち|あふれ|溢れ)(?:た|る|て)?")   # 迫力に満ちた、躍動感にあふれる（「に」でも物を飾るつなぎ）
_DRAW = ("描", "見せ", "表現", "仕上")                      # 静かに描いて（「に」が飾るのが、絵を描くこと自体）
_NOUN = re.compile(r"[一-鿿々ァ-ヴー]+")
# 絵そのものを書いた語。ここに付いた意図は絵の意図として読む（静かな雰囲気で、迫力のある構図）
_PICTURE = ("絵", "画", "イラスト", "構図", "雰囲気", "印象", "空気", "場面", "シーン", "光景", "感じ", "世界観", "作品", "一枚",
            "色", "トーン", "タッチ")
# 表情を書いた語。語の中に含まれていれば表情とみる（笑顔、横顔、顔立ち、表情、目つき、眼差し、口元）
_FACE = ("顔", "表情", "目", "瞳", "眼差", "笑", "口元", "眉", "声")
_FACE_KANA = ("まなざし", "ほほえ")
# 動きの起きる所として書く印（図書館で、海辺に立つ、森の中、道を歩く）。「で」は様子の印にもなるので、
# 姿勢や動きの語（躍動感のあるポーズで）は場所とみない
_PLACE_MARK = re.compile(r"(?:で|の中|の奥|に(?:い|立|座|佇|寝|腰)|を(?:歩|散歩|走|進)|へ)")
_POSE = ("ポーズ", "姿", "動き", "構え", "仕草")


def _describes(text: str, end: int) -> bool:
    """text[:end] の終わりにある意図の語が、表情・場所・動きの様子を書いているか"""
    rest = text[end:]
    link = _LINK.match(rest)
    joint = link.group(1) or ""
    rest = rest[link.end():]
    if joint == "に":
        have = _HAVE.match(rest)
        if have:
            rest = rest[have.end():]
        else:
            return not rest.startswith(_DRAW)   # 安らかに眠る、不安そうに見つめる: 動きの様子
    noun = _NOUN.match(rest)
    word = noun.group() if noun else ""
    if word.startswith(_PICTURE):
        return False
    if any(f in word for f in _FACE) or rest.startswith(_FACE_KANA):
        return True
    return bool(word) and not word.startswith(_POSE) and bool(_PLACE_MARK.match(rest[len(word):]))


def _find(text: str, ja: tuple, en: tuple) -> tuple[int, str]:
    """意図の言葉が最初に出た位置と、その語。無ければ (-1, "")。表情・場所・動きの様子を書いた所は飛ばし、後ろに書いた意図を探す"""
    best, found = -1, ""
    low = text.lower()
    for w in ja:
        for m in re.finditer(re.escape(w), text):
            if _describes(text, m.end()):
                continue
            if best < 0 or m.start() < best:
                best, found = m.start(), w
            break
    for w in en:
        m = re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low)
        if m and (best < 0 or m.start() < best):
            best, found = m.start(), w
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
