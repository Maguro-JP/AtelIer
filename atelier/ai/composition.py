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
# 静かに描いて、静かにまとめて（「に」が飾るのが、絵を描く・仕上げること自体）。ここに無い語は動きの様子と読むので、
# 絵を作る語が抜けていると「静かにまとめて」「穏やかに整えて」のように前は足していた絵の意図を落とした
_DRAW = ("描", "見せ", "表現", "表し", "表す", "仕上", "仕立", "まとめ", "纏め", "整え", "演出", "構成", "塗", "作", "撮", "収め")
# 「に」の後ろが文の終わり・して・する・なる なら、絵をそうしてという頼み（穏やかにして、もっと穏やかに）。
# 動きの様子（安らかに眠る）は「に」の後ろに動く語が続くときだけで、ここを動きとして読むと絵の意図まで落とした
_MAKE = re.compile(r"(?:$|[、。，．,.!！?？\s・）)」]|し(?:て|た|ろ)|する|させ|な(?:る|って|った))")
_NOUN = re.compile(r"[一-鿿々ァ-ヴー]+")
# 「に」の前が絵の語に付いた を・は・が・も なら、絵そのものをそうしてという頼み（絵を静かに、雰囲気を静かに保って）
_PICTURE_BEFORE = re.compile(r"([一-鿿々ァ-ヴー]+)(?:を|は|が|も)(?:もっと|もう少し|少し|より|とても|さらに)?$")
# 絵そのものを書いた語。ここに付いた意図は絵の意図として読む（静かな雰囲気で、迫力のある構図、勢いのある線で、迫力のある筆致で）。
# 語の頭（雰囲気、色合い、筆致）と語の終わり（戦闘シーン、雪景色、風景画）の両方で見る。頭だけで見ると、絵の語を後ろに持つ
# 合成語（迫力のある戦闘シーンで、静かな雪景色の中で）を絵の語と読めなかった
_PICTURE = ("絵", "画", "イラスト", "構図", "雰囲気", "印象", "空気", "場面", "シーン", "光景", "感じ", "世界観", "作品", "一枚",
            "風景", "景色", "色", "トーン", "タッチ", "全体", "背景", "表現", "線", "筆", "描", "塗", "作風", "陰影", "明暗", "光", "影",
            "仕上")
# 語の終わりで見る絵の語。1 字の語（色、線、光）を終わりで見ると、顔色や視線のような絵ではない語まで当たるので、2 字以上の語と画・絵だけ
_PICTURE_END = ("絵", "画", "イラスト", "構図", "雰囲気", "印象", "空気感", "場面", "シーン", "光景", "世界観", "作品", "一枚",
                "風景", "景色", "トーン", "タッチ", "背景", "表現", "描写", "筆致", "作風", "陰影", "明暗")
# 表情を書いた語。語の中に含まれていれば表情とみる（笑顔、横顔、顔立ち、表情、目つき、眼差し、口元）
_FACE = ("顔", "表情", "目", "瞳", "眼差", "笑", "口元", "眉", "声")
_FACE_KANA = ("まなざし", "ほほえ")
# 場所を書いた語。意図の語がここに掛かるとき（静かな図書館で、穏やかな海辺の少女、迫力のある城）は、場所の様子で構図の頼みではない。
# 前は語の後ろの助詞（で・の中・へ・に立…）だけで場所と決めたので、人や物や出来事（迫力のある騎士で、迫力のあるドラゴンに立ち向かう、
# 迫力のある爆発の中で）まで場所と読み、前は足していた意図の構図を落とした。場所かどうかは語そのもので決め、一覧に無い語は場所とみない
# （分からない語は前と同じく足す）。語の終わりで見る（市立図書館、雪山、校舎）。1 字の語は、終わりに来ても場所のままの字だけを置き、
# 場所ではない語の終わりにも来る字（家: 作家、道: 剣道、場: 登場、地: 生地、殿: 騎士殿、林: 小林、社: 結社）は 2 字以上の語か、
# その字だけの語で見る
_PLACE_END = (
    # 建物と部屋
    "館", "院", "室", "堂", "宮", "店", "園", "駅", "港", "城", "寺", "塔", "橋", "宿", "寮", "舎", "邸", "荘", "宅", "神殿", "宮殿", "御殿",
    "部屋", "小屋", "本屋", "花屋", "茶屋", "屋上", "屋根", "屋敷", "楽屋", "実家", "民家", "一軒家", "神社", "会社", "教会", "学校",
    "高校", "大学", "廊下", "回廊", "画廊", "階段", "玄関", "縁側", "書斎", "台所", "居間", "広間", "倉庫", "車庫", "地下", "室内",
    "屋内", "屋外", "野外", "店内", "校内", "館内", "車内", "工場", "広場", "市場", "劇場", "戦場", "会場", "酒場", "牧場", "浴場",
    "闘技場", "駐車場", "運動場", "練習場", "競技場", "道場", "現場", "職場", "式場", "球場", "波止場", "境内",
    # 自然と町
    "森", "森林", "竹林", "密林", "雑木林", "山", "川", "河", "海", "湖", "池", "沼", "滝", "浜", "島", "岬", "崖", "谷", "丘", "原",
    "畑", "岸", "畔", "辺", "湾", "渚", "入江", "峠", "洞窟", "洞穴", "遺跡", "城跡", "廃墟", "砂漠", "荒野", "平野", "湿地", "墓地",
    "路地", "団地", "基地", "聖地", "遊園地", "住宅地", "観光地", "大地", "盆地", "高地", "街", "町", "村", "都", "里", "郷", "都会",
    "都市", "郊外", "路地裏", "裏路地", "夜道", "坂道", "山道", "小道", "歩道", "参道", "街道", "並木道", "雪道", "道路", "線路", "通路",
    "水路", "迷路", "通学路", "家路", "帰路", "中庭", "校庭", "裏庭", "窓際", "水際", "水中", "海中",
    # カタカナ
    "カフェ", "ビーチ", "プール", "オフィス", "レストラン", "ホテル", "キッチン", "リビング", "ガーデン", "パーク", "ストリート", "タウン",
    "シティ", "ジャングル", "ビル", "マンション", "アパート", "スタジオ", "ライブラリ", "ライブラリー", "グラウンド", "ダンジョン", "ホール",
    "アリーナ", "スタジアム", "コンビニ", "デパート", "モール", "ホーム", "ステーション", "キャンパス", "チャペル", "ベランダ", "テラス",
    "バルコニー")
_PLACE_ONLY = ("家", "道", "庭", "林", "ジム", "バー")   # この字だけで書いたときに場所
# 場所の字で終わる名前（中村さん、小林くん）は人なので場所とみない
_HONORIFIC = re.compile(r"(?:さん|くん|君|ちゃん|様|さま|氏|殿|先輩|先生)")
# 場所の後ろに「の」で絵の語が続く（静かな図書館の風景、穏やかな海辺の雰囲気、雄大な山の絵）なら、絵の様子を書いた頼みとして足す
_OF = re.compile(r"の(?:ような|みたいな)?")
# 「穏やかで優しい笑顔」のように「で」で別の様子の語とつないだときは、その語を飛ばして、掛かる先の語で見る
_AND_ADJ = re.compile(r"で(?:[一-鿿々]{1,3}[ぁ-ゖ]{0,3}|[ぁ-ゖ]{1,5})(?:い|な)(?=[一-鿿々ァ-ヴー])")
# 「笑顔が穏やかな」「表情を穏やかにして」のように、表情の語を前に置いて が・は・も・を で受けたときも表情の様子
_FACE_BEFORE = re.compile(r"([一-鿿々ァ-ヴー]+|まなざし|ほほえみ)(?:が|は|も|を)(?:もっと|もう少し|少し|より|とても|さらに)?$")


def _place_word(word: str) -> bool:
    return word in _PLACE_ONLY or word.endswith(_PLACE_END)


def _picture(word: str) -> bool:
    return bool(word) and (word.startswith(_PICTURE) or word.endswith(_PICTURE_END)) and not _place_word(word)


def _place(word: str, after: str) -> bool:
    """意図の語が掛かる語 word（後ろの続きが after）が、場所を書いた語か"""
    if not _place_word(word) or _HONORIFIC.match(after):
        return False
    of = _OF.match(after)
    nxt = _NOUN.match(after, of.end()) if of else None
    return not (nxt and _picture(nxt.group()))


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
    if _place(word, rest[len(word):]):
        return True
    if _picture(word):
        return False
    return any(f in word for f in _FACE) or rest.startswith(_FACE_KANA)


# 英語の頼みも同じ決まりで見る（構図を勝手に足さない決まりは、頼みの言語を問わない）。形容詞のすぐ後ろが表情の語なら表情の様子
# （a peaceful smile、a calm expression）、形容詞が掛かる名詞（続く名詞の並びの最後の語）が場所の語なら場所の様子
# （in a quiet library、a quiet coffee shop）。場所かどうかは日本語と同じく語そのもので決め、一覧に無い語は場所とみない。
# 前は場所の前置詞（in、on）の後ろなら一覧に無い語を全部場所と読んだので、a knight on a powerful horse、a girl in quiet rain の
# ように前は足していた意図の構図を落とした。並びの最後の語で見るのは、英語では最後の語が掛かる先で、前の語はそれを飾るだけだから
# （a dynamic street dancer は踊る人、a quiet library scene は絵の場面で、場所ではない）
_EN_FACE = ("smile", "smiles", "smiling", "expression", "expressions", "face", "faces", "faced", "eyes", "eye", "eyed",
            "gaze", "glance", "stare", "voice", "mouth", "lips", "eyebrows", "brows")
# 場所の語。意味が場所に決まらない語（stage、space、field、square、court、bar、spring）は置かない（分からない語は前と同じく足す）
_EN_PLACE = frozenset((
    "library", "libraries", "classroom", "school", "campus", "hallway", "corridor", "room", "rooms", "bedroom", "kitchen", "office",
    "studio", "museum", "gallery", "theater", "theatre", "hall", "church", "cathedral", "chapel", "shrine", "temple", "monastery",
    "abbey", "castle", "palace", "tower", "fortress", "ruins", "dungeon", "arena", "stadium", "colosseum", "battlefield", "cafe",
    "café", "restaurant", "shop", "store", "market", "bakery", "bookstore", "inn", "tavern", "hotel", "hospital", "factory",
    "warehouse", "laboratory", "lab", "workshop", "rooftop", "alley", "alleyway", "alleys", "plaza", "courtyard", "yard",
    "backyard", "playground", "aquarium", "zoo", "mansion", "house", "home", "cottage", "cabin", "apartment", "attic",
    "basement", "lobby", "balcony", "porch", "veranda", "terrace", "greenhouse", "station", "platform", "airport", "harbor",
    "harbour", "port", "pier", "dock", "bridge", "street", "streets", "road", "roads", "path", "trail", "city", "town",
    "village", "hamlet", "suburb", "suburbs", "neighborhood", "neighbourhood", "downtown", "metropolis", "countryside", "land",
    "kingdom", "farm", "ranch", "orchard", "vineyard", "garden", "gardens", "park", "forest", "forests", "woods", "jungle",
    "beach", "shore", "seashore", "coast", "seaside", "sea", "ocean", "lake", "lakeside", "pond", "river", "riverside", "riverbank",
    "stream", "waterfall", "mountain", "mountains", "mountainside", "hill", "hills", "hillside", "valley", "canyon", "cliff",
    "cliffs", "cave", "cavern", "desert", "meadow", "meadows", "fields", "grassland", "grasslands", "plains", "prairie",
    "savanna", "island", "bay", "lagoon", "glacier", "tundra", "swamp", "marsh", "oasis", "graveyard", "cemetery", "pool",
    "poolside", "roadside", "underwater", "indoors", "outdoors", "interior"))
# 名詞の並びの終わりの印。ここから後ろの語は形容詞の掛かる先ではない（a girl quiet at home、a powerful knight in a castle）
_EN_STOP = frozenset(("a", "an", "the", "in", "at", "on", "of", "with", "by", "for", "to", "from", "and", "or", "but", "as",
                      "near", "under", "inside", "into", "through", "across", "along", "beside", "within", "around", "is", "are",
                      "was", "were", "while", "who", "that", "which"))
_EN_NEXT = re.compile(r"[\s-]+([a-z\u00e0-\u00ff]+)")
# 「a calm and peaceful smile」のように and・or でつないだ形容詞は飛ばして、掛かる先の語で見る
_EN_AND = re.compile(r"(?:,?\s+(?:and|or|yet|but)\s+[a-z]+)+")


def _describes_en(low: str, start: int, end: int) -> bool:
    """low[start:end] にある英語の意図の語が、表情・場所の様子を書いているか（low は小文字にした頼み）"""
    chain = _EN_AND.match(low, end)
    if chain:
        end = chain.end()
    words = []
    for _ in range(4):
        m = _EN_NEXT.match(low, end)
        if not m:
            break
        words.append(m.group(1))
        end = m.end()
    if words and words[0] in _EN_FACE:
        return True
    # 形容詞の後ろに続く名詞の並び（a quiet coffee shop の coffee、shop）。前置詞などの印と、並びの後ろに来た -ing・-ed の語
    # （a quiet library reading books、a quiet room filled with books の reading、filled）で並びを切る
    phrase = []
    for word in words:
        if word in _EN_STOP or (phrase and word.endswith(("ing", "ed"))):
            break
        phrase.append(word)
    return bool(phrase) and phrase[-1] in _EN_PLACE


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
