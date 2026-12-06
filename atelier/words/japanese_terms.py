"""日本語の頼みから、絵の模型が分かる英語のタグを拾う表。

言葉の模型（.gguf）が無いと、日本語の頼みをそのまま絵の模型に渡していた。SDXL の模型は日本語を読めないので、
頼みと全く違う絵が出た。言葉の模型があっても、直した英語から大事な語（水着、髪の色など）が抜けることがあった。
この表で拾った語は、言葉の模型が無いときはそのまま使い、あるときは抜けた分を足す。
長い語から先に拾う（「ビキニ」より先に「白いビキニ」、「女の子」より先に「女の子たち」）。
"""
from __future__ import annotations

import re
import unicodedata

from atelier.words.body_words import WOMAN

COLORS = {"赤": "red", "青": "blue", "黒": "black", "白": "white", "金": "blonde", "銀": "silver", "緑": "green", "茶": "brown",
          "ピンク": "pink", "紫": "purple", "黄": "yellow", "オレンジ": "orange", "水色": "light blue", "紺": "navy blue", "灰": "grey"}

TERMS = {
    # 人
    "女性": WOMAN, "女の人": WOMAN,
    "大人の女性": WOMAN, "お姉さん": WOMAN,
    "女の子": "1girl", "少女": "1girl", "男性": "1boy", "男の人": "1boy",
    "男の子": "1boy", "少年": "1boy", "老人": "old man", "おばあさん": "old woman",
    "騎士": "knight", "女騎士": "1girl, knight", "魔法使い": "mage", "メイド": "maid",
    "猫耳": "cat ears", "狐耳": "fox ears", "エルフ": "elf",
    # 服
    "ビキニ": "bikini", "水着": "swimsuit", "競泳水着": "competition swimsuit", "スクール水着": "school swimsuit",
    "ワンピース水着": "one-piece swimsuit", "制服": "school uniform", "セーラー服": "serafuku",
    "ドレス": "dress", "着物": "kimono", "浴衣": "yukata", "鎧": "armor", "パーカー": "hoodie", "スカート": "skirt",
    "ジーンズ": "jeans", "ジャケット": "jacket", "コート": "coat", "マフラー": "scarf", "セーター": "sweater", "Tシャツ": "t-shirt",
    "シャツ": "shirt", "ブラウス": "blouse", "ブーツ": "boots", "リボン": "ribbon", "ネクタイ": "necktie", "手袋": "gloves",
    "スーツ": "suit", "白衣": "lab coat", "エプロン": "apron", "ショートパンツ": "shorts", "ミニスカート": "miniskirt",
    "ロングスカート": "long skirt", "マント": "cape", "ピアス": "earrings", "ネックレス": "necklace", "サングラス": "sunglasses", "眼鏡": "glasses", "メガネ": "glasses", "帽子": "hat", "麦わら帽子": "straw hat",
    # 髪と目
    "長い髪": "long hair", "長髪": "long hair", "ロングヘア": "long hair", "短い髪": "short hair", "ショートヘア": "short hair",
    "髪ロング": "long hair", "髪ショート": "short hair", "ロング": "long hair", "ポニーテール": "ponytail", "ツインテール": "twintails", "おさげ": "braid", "ボブ": "bob cut",
    # 表情と姿勢
    "笑顔": "smile", "笑う": "smile", "微笑む": "light smile", "泣く": "crying", "怒る": "angry", "照れる": "blush",
    "立つ": "standing", "立っている": "standing", "座る": "sitting", "座っている": "sitting", "走る": "running",
    "寝る": "lying", "振り返る": "looking back", "手を振る": "waving", "ピース": "peace sign", "腕を組む": "crossed arms",
    "日よけ": "shading eyes", "腰に手": "hand on own hip", "腰に当て": "hand on own hip", "手を上げ": "hand up",
    "両手を上げ": "arms up", "手を組": "own hands clasped", "見上げ": "looking up", "見下ろ": "looking down", "歩": "walking",
    "跳": "jumping", "飛ぶ": "flying", "飛ん": "flying", "泳": "swimming", "ほうき": "broom", "箒": "broom", "傘": "umbrella",
    "剣": "sword", "銃": "gun", "弓": "bow (weapon)", "盾": "shield", "カップ": "cup", "スマホ": "smartphone", "鞄": "bag", "バッグ": "bag", "杖": "staff", "花": "flower", "本": "book", "しゃがむ": "squatting", "しゃが": "squatting", "持つ": "holding", "泣い": "crying", "腕を組": "crossed arms", "ひざまず": "kneeling", "抱え": "holding", "持っ": "holding",
    "読ん": "reading", "読む": "reading", "食べ": "eating", "飲ん": "drinking", "飲む": "drinking", "歌っ": "singing", "歌う": "singing",
    "踊": "dancing", "料理": "cooking", "戦っ": "fighting", "戦う": "fighting", "眠": "sleeping", "ウインク": "wink", "目を閉じ": "closed eyes",
    "正面": "facing viewer", "横顔": "profile", "後ろ姿": "from behind", "背中": "from behind",
    "全身": "full body", "上半身": "upper body", "顔": "face",
    # 場所と時
    "海": "ocean", "砂浜": "beach", "浜辺": "beach", "海辺": "beach", "夏": "summer", "ビーチ": "beach", "プール": "pool", "森": "forest", "街": "city street",
    "教室": "classroom", "部屋": "room", "空": "sky", "夜": "night", "夕焼け": "sunset", "夕日": "sunset",
    "図書館": "library", "カフェ": "cafe", "公園": "park", "城": "castle", "神社": "shrine", "屋上": "rooftop", "駅": "train station",
    "山": "mountain", "川": "river", "室内": "indoors", "屋外": "outdoors", "朝": "morning", "昼": "day", "砂漠": "desert", "草原": "grassland",
    "雨": "rain", "雪": "snow", "桜": "cherry blossoms", "白い背景": "white background",
}

# 役柄と生き物。表に無いと、言葉の模型が無いときに落ちて、ただの人物が描かれた
for _k, _v in {"魔女": "witch", "天使": "angel", "悪魔": "demon", "吸血鬼": "vampire",
               "侍": "samurai", "忍者": "ninja", "巫女": "miko", "アイドル": "idol", "看護師": "nurse", "警察官": "police uniform",
               "海賊": "pirate", "魔法少女": "magical girl", "メカ": "mecha", "ロボット": "robot",
               "猫": "cat", "犬": "dog", "鳥": "bird", "狼": "wolf", "うさ耳": "rabbit ears", "角": "horns", "翼": "wings", "尻尾": "tail",
               "雨傘": "umbrella", "ヘッドホン": "headphones", "ギター": "guitar", "カメラ": "camera", "星空": "starry sky",
               "月": "moon", "炎": "fire", "水中": "underwater", "宇宙": "space"}.items():
    TERMS.setdefault(_k, _v)

# 頼みの 30 本の試験（tests/test_words.py）で落ちた語と、その周りのよく使う語。表に無いと、言葉の模型が無いときに
# 黙って捨てられ、頼みと違う絵が出た（紅茶を運ぶメイドが、何も持たないメイドになった）
for _k, _v in {"紅茶": "tea", "お茶": "tea", "コーヒー": "coffee", "ケーキ": "cake", "パン": "bread",
               "りんご": "apple", "アイス": "ice cream", "お弁当": "bento", "運ん": "carrying", "運ぶ": "carrying",
               "弾く": "playing instrument", "弾い": "playing instrument", "ピアノ": "piano", "バイオリン": "violin",
               "弓使い": "archer", "構え": "fighting stance", "構える": "fighting stance", "窓際": "by the window", "窓": "window",
               "手をつな": "holding hands", "手を繋": "holding hands", "抱きしめ": "hug", "羽織": "", "巻い": "", "巻く": "", "巻": "",
               "屋根": "rooftop", "刀": "katana", "川辺": "riverside", "病院": "hospital", "廊下": "hallway", "見て": "looking at viewer",
               "見る": "looking", "見つめ": "staring", "乗っ": "riding", "乗る": "riding", "乗": "riding", "祭り": "festival", "夏祭り": "summer festival",
               "金魚すくい": "goldfish scooping", "金魚": "goldfish", "船": "ship", "電車": "train", "車": "car", "自転車": "bicycle",
               "前": "", "上": "", "辺": "", "使い": "", "の上": "", "の前": "", "横": "", "隣": "", "中": "",
               "ベッド": "bed", "椅子": "chair", "机": "desk", "階段": "stairs", "橋": "bridge", "庭": "garden", "台所": "kitchen",
               # 場所の語で、表に無く黙って落ちていた語（夕暮れの教室が教室だけ、公園のベンチがベンチ無し、工場が空の頼み）
               "夕暮れ": "evening", "放課後": "after school", "ホーム": "platform", "境内": "", "ベンチ": "bench",
               "商店街": "shopping street, storefront", "工場": "factory", "雪の降る": "snowing", "降る": "", "降": "",
               "学校": "school", "遊園地": "amusement park", "水族館": "aquarium", "ステージ": "stage", "教会": "church", "廃墟": "ruins",
               "雲": "cloud", "虹": "rainbow", "雷": "lightning", "風": "wind", "霧": "fog", "光": "light rays", "影": "shadow",
               "春": "spring (season)", "秋": "autumn", "冬": "winter", "紅葉": "autumn leaves", "向日葵": "sunflower", "ひまわり": "sunflower", "薔薇": "rose", "バラ": "rose",
               "泣き顔": "crying", "驚く": "surprised", "驚い": "surprised", "悲しい": "sad", "眠そう": "sleepy", "真剣": "serious",
               "ドヤ顔": "smug", "舌を出": "tongue out", "頬杖": "head rest", "手を伸ば": "reaching out", "指さ": "pointing", "指差": "pointing",
               "ジャンプ": "jumping", "寝転": "lying", "伸び": "stretching", "書い": "writing", "描い": "drawing", "撮っ": "taking picture",
               "子猫": "kitten", "うさぎ": "rabbit", "ドラゴン": "dragon", "妖精": "fairy", "人魚": "mermaid", "獣耳": "animal ears",
               "王女": "princess", "姫": "princess", "王子": "prince", "王様": "king", "女王": "queen", "シスター": "nun", "探偵": "detective",
               "学生": "student", "先生": "teacher", "医者": "doctor", "兵士": "soldier", "冒険者": "adventurer", "弓": "bow (weapon)",
               "髪飾り": "hair ornament", "カチューシャ": "hairband", "ヘアピン": "hairclip", "靴": "shoes", "サンダル": "sandals",
               "ニーソ": "thighhighs", "タイツ": "pantyhose", "ワンピース": "dress", "ローブ": "robe", "フード": "hood", "和服": "kimono",
               "ゴスロリ": "gothic lolita", "チャイナドレス": "china dress", "体操服": "gym uniform", "パジャマ": "pajamas",
               "赤髪": "red hair", "茶髪": "brown hair", "青髪": "blue hair", "白髪": "white hair", "銀髪": "silver hair", "金髪": "blonde hair",
               "黒髪": "black hair", "ピンク髪": "pink hair", "オッドアイ": "heterochromia", "そばかす": "freckles", "八重歯": "fang",
               "笑": "smile", "微笑": "light smile", "怒っ": "angry", "照れ": "blush"}.items():
    TERMS.setdefault(_k, _v)

# 描く物を変えない言い回し。拾ったことにして、伝わらない言葉の欄に出さない（タグは付けない）
QUIET = ("かけた", "かけて", "着た", "着て", "着てい", "身につけ", "付けた", "している", "いる", "下で", "の下", "前で", "中で", "姿", "人物", "描いて", "描く",
         "キャラクター", "イラスト", "感じ", "雰囲気", "かぶっ", "かぶる", "かぶり", "被っ", "被る", "締め", "さし", "さす",
         "二人", "2人", "２人", "ふたり", "三人", "3人", "３人", "四人", "4人", "４人")   # 人数は _count で読む
for _q in QUIET:
    TERMS.setdefault(_q, "")

# 「長い茶髪」「短い黒髪」のように、長さと色が髪に付いた言い方
_LENGTH = {"長い": "long hair", "短い": "short hair"}
# 色はすぐ後ろの物に付ける（「赤い帽子と青いドレス」を red hat と blue dress にする。色だけ別に渡すと、模型は色を別の物に塗った）
_COLOR_WORDS = {"髪": "hair", "目": "eyes", "瞳": "eyes", "ビキニ": "bikini", "水着": "swimsuit", "ドレス": "dress", "服": "clothes",
                "帽子": "hat", "スカート": "skirt", "着物": "kimono", "浴衣": "yukata", "リボン": "ribbon", "マフラー": "scarf",
                "ジャケット": "jacket", "コート": "coat", "セーター": "sweater", "シャツ": "shirt", "ブーツ": "boots", "靴": "shoes",
                "傘": "umbrella", "手袋": "gloves", "ネクタイ": "necktie", "鎧": "armor", "マント": "cape", "エプロン": "apron",
                "ワンピース": "dress", "ローブ": "robe", "セーラー服": "serafuku", "パーカー": "hoodie"}

# 打ち消し（「帽子なし」「眼鏡は無し」「傘を持たない」）。打ち消した物は描く言葉に入れず、描かない物（negative prompt）に回す。
# 打ち消しを読まずに「帽子」だけ拾うと、頼みと逆に帽子が描かれた
_NEG = r"(?:は|を|も)?(?:なし|無し|ナシ|なく|無く|ない|無い|抜き|不要|いらない|要らない|禁止)"
_NEG_VERB = r"(?:を)?(?:(?:持た|かけ|被ら|かぶら|着|付け)(?:ない|ず)|外し|脱い|脱ぎ)"

# 人数。「二人の女性」は 2girls にし、1 人の言葉（1girl、solo）を外す
_COUNT = {"二人": 2, "2人": 2, "２人": 2, "ふたり": 2, "三人": 3, "3人": 3, "３人": 3, "四人": 4, "4人": 4, "４人": 4}
_FEMALE = ("女性", "女の人", "お姉さん", "女の子", "少女", "女騎士", "女")
_MALE = ("男性", "男の人", "男の子", "少年", "男")


_STEM_END = "るうくぐすつぬぶむ"

# 「風」は 1 字なので、どの語の中からも拾っていた。「水彩風」「アニメ風」「手描き風」の「〜風」は画風を頼む言い方、
# 「こんな風に」は やり方 を指す言い回し、風景・風船は別の語で、どれも吹く風ではない。拾うと、頼んでいない wind が描く言葉に入った。
# 吹く風として立っている所だけを拾う。直す前に wind を渡していた吹く風の言い方（強い風、雨風、風雨、風吹く丘）は落とさない。
#
# 吹く風の語は表（TERMS）に足さない。足すと、wind の訳の見出し（dictionary._reverse）が「風」から 2 字の語に替わる。
# 前に何が付いても吹く風の語（大型台風、花鳥風月）
_WIND_ALWAYS = ("型台風", "季節風", "偏西風", "隙間風", "花鳥風", "そよ風", "追い風", "向かい風", "つむじ風", "すきま風",
                "からっ風", "空っ風")
# 前に漢字が続かないときだけ吹く風の語。「海風」「春風」「台風」は吹く風でも、「深海風」「青春風」「舞台風」は画風の言い方
_WIND_KINDS = ("北風", "南風", "東風", "西風", "春風", "夏風", "秋風", "冬風", "朝風", "夕風", "夜風", "潮風", "海風", "浜風", "川風",
               "山風", "谷風", "雨風", "雪風", "台風", "強風", "突風", "暴風", "烈風", "微風", "涼風", "冷風", "旋風", "疾風", "熱風",
               "寒風", "爆風", "順風", "逆風")
# 「風」で始まる、吹く風ではない語。頼みの頭や助詞の後ろにあっても拾わない（風景の絵、赤い風船、お風呂）
_NOT_WIND = ("風景", "風船", "風呂", "風邪", "風紀", "風鈴", "風車", "風見鶏", "風格", "風味", "風習", "風貌", "風情", "風流",
             "風刺", "風評", "風土", "風物", "風合", "風采", "風変", "風化", "風潮", "風雅")
# やり方を指す言い回し（こんな風に、そういう風に、同じ風に）の前の語
_SUCH_WAY = re.compile(r"(?:こんな|そんな|あんな|どんな|いう|いった|同じ|おなじ)$")
# すぐ後ろが吹く風の動き。前に語が続いていても吹く風にする（桜風に舞う、ひらひら風に舞う、ゆっくり風が吹く）。
# 画風の語の後ろにも来る言い方（漫画風に吹き出しを、和風に舞妓を）は除く
_WIND_NEXT = re.compile(r"[にで](?:なび|靡|揺|ゆれ|ゆら|吹(?!き出し)|ふか|舞[うっいわ]|そよ|あおら|煽|はため|翻|ひるがえ|たなび)"
                        r"|が(?:吹(?!き出し)|ふ[いく]|そよ|心地|気持|冷た|涼し|止[むんま])|を(?:受け|浴び|切っ|切る|はら|孕)")
_WORD_CHAR = r"[一-鿿々ぁ-ゖァ-ヺーＡ-Ｚａ-ｚ０-９A-Za-z0-9]"   # 中黒（・）は語の区切りなので入れない（雨・風）
# 仮名のすぐ後ろの「風」は、その仮名が助詞や活用の終わり（海の風、強い風、吹き抜ける風、立って風を待つ）なら吹く風、
# 語の続き（手描き風、落書き風、ゆるふわ風）なら画風の言い方
_JOIN_END = set("のがをにでとはもへやいなるくぐうすむぶぬただて")
_JOIN_WORDS = ("から", "より")   # 終わりの字が上に無い助詞
# 助詞や活用の終わりと同じ字で終わる、画風の語（まんが風、魔法使い風）
_KANA_STYLES = ("まんが", "こども", "子ども", "おとな", "使い", "見習い")


def _kana_style(before: str) -> bool:
    """「風」の前が、助詞や活用の終わりと同じ字で終わる画風の語か（まんが風、魔法使い風、ほのぼの風）"""
    if before.endswith(_KANA_STYLES):
        return True
    tail = before[-4:]
    if not re.fullmatch(r"[ぁ-ゖ]{4}", tail):
        return False
    # 同じ 2 字を重ねた様子の語（ほのぼの、ゆるゆる、わくわく）。濁点の違いは同じ字として比べる
    plain = "".join(ch for ch in unicodedata.normalize("NFD", tail) if ch not in "\u3099\u309a")
    return plain[:2] == plain[2:]


def _such_way(text: str, start: int, end: int) -> bool:
    """text[start:end] の「風」が、やり方を指す言い回し（こんな風に、そういう風に）の中か"""
    return text[start:end] == "風" and bool(_SUCH_WAY.search(text[:start])) and text[end:end + 1] in ("に", "で", "だ", "な")


def _lone_wind(text: str, start: int, end: int) -> bool:
    """text[start:end] の「風」が、吹く風の語として立っているか"""
    before, after = text[:start], text[end:]
    if text.startswith(_NOT_WIND, start):
        return False   # 風景、風船、お風呂、夏風邪
    if before.endswith(tuple(w[:-1] for w in _WIND_ALWAYS)):
        return True    # 大型台風、そよ風、追い風
    for w in _WIND_KINDS:
        if before.endswith(w[:-1]) and not re.search(r"[一-鿿々]$", before[:start - len(w) + 1]):
            return True    # 北風、雨風、朝の海風
    if _such_way(text, start, end):
        return False   # こんな風に、そういう風に
    prev = before[-1:]
    if re.search(r"[A-Za-z0-9Ａ-Ｚａ-ｚ０-９]\s+$", before):
        prev = before.rstrip()[-1]   # 英数字の語と間を空けて書く「3D 風」「RPG 風」も、続けて書くのと同じ画風の言い方
    if not re.match(_WORD_CHAR, prev):
        return True    # 頼みの頭と区切りの後ろ（風の強い丘、風吹く丘、風雨、雨・風）
    if _WIND_NEXT.match(after):
        return True    # 夏草風に揺れる、ひらひら風に舞う
    if not re.match(r"[ぁ-ゖ]", prev):
        return False   # 前が漢字・カタカナ・英数字（水彩風、アニメ風、和風、3D風）
    if before.endswith(_JOIN_WORDS):
        return True    # 下から風、海より風
    return prev in _JOIN_END and not _kana_style(before)   # 海の風、強い風 ／ 手描き風、ゆるふわ風、ほのぼの風


# 前後を見てから拾う語。ほかの語の中の字を取らないようにする
_GUARDS = {"風": _lone_wind}


def _breaks(text: str, taken: list[bool], i: int) -> bool:
    """i 番目の字が、読めなかった語の切れ目か（_gaps と同じ見方）"""
    return not 0 <= i < len(text) or taken[i] or text[i] in _FILLER or not re.match(r"[぀-ヿ一-鿿]", text[i])


def _own_word(text: str, taken: list[bool], start: int, end: int) -> bool:
    """拾わなかった text[start:end] が、周りの拾えなかった字と合わせて 1 語として残るか（水彩風、和風、風景）。
    周りが仮名 1 字まで（手描き風の「き」）なら語にならない。その切れ端は、直す前も読めなかった語に出していない"""
    a, b = start, end
    while not _breaks(text, taken, a - 1):
        a -= 1
    while not _breaks(text, taken, b):
        b += 1
    rest = text[a:start] + text[end:b]
    return len(rest) >= 2 or bool(re.search(r"[一-鿿]", rest))


def user_terms() -> dict[str, str]:
    """利用者が画面で直した語（読めなかった語に付けたタグ）と、言葉の模型が 1 語ずつ訳した語。表より先に引く"""
    try:
        from atelier.words import dictionary as worddict
        return worddict.terms()
    except Exception:   # 置き場が読めなくても表だけで読む
        return {}


def _spans(text: str, extra: dict[str, str] | None = None) -> tuple[list[tuple[int, int, str, bool]], list[bool]]:
    """頼みを左から読み、拾った語の (始め, 終わり, タグ, 打ち消しか) と、拾った字の印を返す"""
    spans: list[tuple[int, int, str, bool]] = []
    taken = [False] * len(text)
    refused: list[tuple[int, int]] = []   # 前後を見て拾わなかった字（水彩風の「風」）

    def take(start: int, end: int, tag: str):
        if any(taken[start:end]):
            return
        m = re.match(_NEG, text[end:]) or re.match(_NEG_VERB, text[end:])
        if m:   # すぐ後ろが打ち消しなら、描かない物に回す
            end += m.end()
        for i in range(start, end):
            taken[i] = True
        spans.append((start, end, tag, bool(m)))
    # 利用者が直した語を先に引く（表の語より長くても短くても、利用者の読みを正にする）
    for ja, en in sorted((extra if extra is not None else user_terms()).items(), key=lambda kv: -len(kv[0])):
        for m in re.finditer(re.escape(ja), text):
            # 辞書に「風」があっても、ほかの語の中の字には当てない。辞書は表より先に引くので、当てると「水彩風」が wind に戻る
            if ja in _GUARDS and not _GUARDS[ja](text, m.start(), m.end()):
                continue
            take(m.start(), m.end(), en)
    # 色と物の組（赤い髪、青い目、白いビキニ）を先に拾う
    for cj, ce in sorted(COLORS.items(), key=lambda kv: -len(kv[0])):
        for wj, we in sorted(_COLOR_WORDS.items(), key=lambda kv: -len(kv[0])):
            for m in re.finditer(f"{cj}(?:色)?(?:い|の)?{wj}", text):
                take(m.start(), m.end(), f"{ce} {we}")
    for lj, le in _LENGTH.items():
        for m in re.finditer(f"{lj}(?=[^、。 ]{{0,3}}髪)", text):
            take(m.start(), m.end(), le)
    for ja, en in sorted(TERMS.items(), key=lambda kv: -len(kv[0])):
        # 動きの言葉は終わりの形を変えて書かれる（振る・振っている・振って、寝る・寝ている）。終わりの 1 字を除いた語幹でも拾う。
        # 語幹が仮名だけで 1 字になるもの（「いる」の「い」）は、ほかの語の字を取ってしまうので拾わない
        keys = [ja]
        if ja[-1] in _STEM_END and len(ja) >= 2 and (len(ja) >= 3 or re.match(r"[一-鿿]", ja[0])):
            keys.append(ja[:-1])
        for key in keys:
            for m in re.finditer(re.escape(key), text):
                if key in _GUARDS and not _GUARDS[key](text, m.start(), m.end()):
                    refused.append(m.span())
                    continue
                take(m.start(), m.end(), en)
    # 日本語の頼みに混ぜた英語のタグ（単語のお気に入りから足した語、「猫耳の少女、red scarf」）はそのまま描く物にする（表の語の後に拾い、Tシャツの T を取らない）。
    # 前は日本語の語だけを表で拾い、混ぜた英語は黙って落ちていた
    for m in re.finditer(r"[A-Za-z][A-Za-z0-9 ()'_.:-]*", text):
        word = m.group().strip(" .:-")
        if word:
            take(m.start(), m.start() + len(word), word)
    # 拾わなかった「風」が 1 字だけで残るとき（メイド風・風船: メイド・船は表で拾った）と、やり方を指す言い回し（同じ風に）のときは、
    # 描く物を変えない言い回しとして拾う。読めなかった語に残すと、言葉の模型が「風」1 字を wind と訳して描く言葉に足し、
    # 辞書にも覚えて、次から「水彩風」も wind に戻った
    for a, b in refused:
        if not any(taken[a:b]) and (_such_way(text, a, b) or not _own_word(text, taken, a, b)):
            taken[a:b] = [True] * (b - a)
            spans.append((a, b, "", False))
    return sorted(spans), taken


def _scan(text: str) -> tuple[list[tuple[int, str]], list[tuple[int, str]], list[bool]]:
    """頼みを左から読み、(位置, タグ) の描く物・描かない物と、拾った字の印を返す"""
    spans, taken = _spans(text)
    found = [(a, tag) for a, _b, tag, neg in spans if tag and not neg]
    negs = [(a, tag) for a, _b, tag, neg in spans if tag and neg]
    return found, negs, taken


def _flat(pairs: list[tuple[int, str]]) -> list[str]:
    out: list[str] = []
    for _, tag in sorted(pairs):
        for t in tag.split(", "):
            if t and t not in out:
                out.append(t)
    return out


def _count(text: str, tags: list[str]) -> list[str]:
    """人数の言葉（二人の女性、女性と男性）を、1 人の言葉（1girl、solo）と食い違わないタグに直す"""
    n = next((v for k, v in _COUNT.items() if k in text), 0)
    girl = any(w in text for w in _FEMALE)
    boy = any(w in text for w in _MALE)
    if not n and not (girl and boy):
        return tags
    rest = [t for t in tags if t not in ("1girl", "1boy", "solo")]
    if n and girl and not boy:
        head = [f"{n}girls"]
    elif n and boy and not girl:
        head = [f"{n}boys"]
    elif n > 2:
        head = ["1girl", "1boy", "multiple people"]
    else:
        head = ["1girl", "1boy"]
    return head + rest


def tags_from(text: str) -> list[str]:
    """日本語の頼みから拾った描く物のタグ（順は頼みの中の順）。打ち消した物は入れない"""
    found, negs, _ = _scan(text)
    neg = set(_flat(negs))
    return _count(text, [t for t in _flat(found) if t not in neg])


def negatives(text: str) -> list[str]:
    """打ち消した物（帽子なし → hat）。描かない物（negative prompt）に足す"""
    return _flat(_scan(text)[1])


_FILLER = set("のがをにでとはもへやてっいるたなだですますしたいる、。・ 　!！?？")


def _gaps(text: str, taken: list[bool]) -> list[tuple[int, str]]:
    """拾えなかった字のまとまり（つなぎの字を除く）を (位置, 語) で返す"""
    out, cur, at = [], "", 0
    for i, (ch, t) in enumerate(zip(text, taken)):
        if t or ch in _FILLER or not re.match(r"[぀-ヿ一-鿿]", ch):
            if len(cur) >= 2 or re.search(r"[一-鿿]", cur):   # 漢字は 1 字でも意味がある（乗った、持った）
                out.append((at, cur))
            cur = ""
        else:
            if not cur:
                at = i
            cur += ch
    if len(cur) >= 2 or re.search(r"[一-鿿]", cur):
        out.append((at, cur))
    return out


def leftover(text: str) -> list[str]:
    """表で拾えなかった言葉（つなぎの字を除いた残り）。模型に伝わらない言葉として利用者に見せる"""
    return [w for _a, w in _gaps(text, _spans(text)[1])]


def align(text: str) -> list[dict]:
    """頼みを語ごとに分け、どの語がどのタグになったかを頼みの順で返す。
    kind は draw（描く物）、neg（描かない物）、quiet（描く物を変えない言い回し）、lost（読めなかった語）。
    読めなかった語は捨てずに返し、画面で利用者が直せるようにする（黙って落とすと、頼みと違う絵になった）"""
    spans, taken = _spans(text)
    rows = [(a, {"word": text[a:b], "tags": [t for t in tag.split(", ") if t],
                 "kind": "neg" if neg else ("draw" if tag else "quiet")}) for a, b, tag, neg in spans]
    rows += [(a, {"word": w, "tags": [], "kind": "lost"}) for a, w in _gaps(text, taken)]
    return [r for _a, r in sorted(rows, key=lambda x: x[0])]


def coverage(text: str) -> tuple[int, int]:
    """(語の数, 読めなかった語の数)。言い回し（quiet）は語に数えない"""
    rows = [r for r in align(text) if r["kind"] != "quiet"]
    return len(rows), sum(r["kind"] == "lost" for r in rows)


def merge(prompt: str, tags: list[str]) -> str:
    """言葉の模型が直した英語に、表で拾った語のうち抜けた物を足す"""
    have = prompt.lower()
    extra = [t for t in tags if t.lower() not in have]
    return ", ".join([prompt] + extra) if extra and prompt else prompt or ", ".join(tags)


# ---- 赤ペン・範囲の直しの指示 ----
# 直しの指示（「目を大きくして」「髪を赤くして」「手を直して」）は、描く頼みの表では読めなかった。
# 部位と変化の語が表に無く空になり、「指を5本に」は「本」を book と誤って読んだ。空の言葉で囲みを描き直すと、
# 指示に関係なく同じような直しになった。直しの指示はこの表で先に読み、残りを描く頼みの表で読む
_PARTS = {"右手": "right hand", "左手": "left hand", "両手": "hands", "手": "hands", "指": "fingers", "目": "eyes", "瞳": "eyes",
          "髪": "hair", "前髪": "bangs", "顔": "face", "口": "mouth", "鼻": "nose", "耳": "ears", "眉": "eyebrows", "首": "neck",
          "腕": "arms", "足": "legs", "脚": "legs", "胸": "chest", "腰": "waist", "体": "body", "服": "clothes", "肌": "skin"}
_CHANGE = {"大きく": "large", "小さく": "small", "細く": "slender", "太く": "thick", "長く": "long", "短く": "short",
           "明るく": "bright", "暗く": "dark", "濃く": "deep", "薄く": "pale"}
# 部位ごとの言い方。SD 系のタグで通じる形にする（細い目 → narrow eyes、細い腕 → slender arms）
_CHANGE_PART = {("細く", "eyes"): "narrow eyes", ("細く", "hair"): "thin hair", ("太く", "eyebrows"): "thick eyebrows",
                ("細く", "eyebrows"): "thin eyebrows", ("大きく", "eyes"): "large eyes, big eyes", ("小さく", "mouth"): "small mouth",
                ("大きく", "mouth"): "open mouth", ("小さく", "face"): "small face"}
# 「直して」「整えて」は崩れを直す頼み。部位ごとに、正しく描けた形の言葉にする
_REPAIR = r"(?:直し|直す|直せ|整え|修正し|綺麗にし|きれいにし)"
_GOOD = {"hands": "detailed hands, five fingers, correct hand anatomy", "right hand": "detailed right hand, five fingers",
         "left hand": "detailed left hand, five fingers", "fingers": "five fingers, detailed fingers",
         "eyes": "detailed eyes, symmetrical eyes", "face": "detailed face, symmetrical face", "mouth": "detailed mouth",
         "hair": "detailed hair", "legs": "correct leg anatomy", "body": "correct anatomy"}
_NUM = {"1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "一": "one", "二": "two", "三": "three",
        "四": "four", "五": "five", "六": "six"}
_FIX_QUIET = ("もう少し", "少し", "もっと", "ちょっと", "にして", "して", "させて", "させ", "ください", "下さい", "ほしい", "欲しい")


def _fix_rules(text: str) -> list[tuple[int, int, str]]:
    """直しの指示から (始め, 終わり, タグ) を拾う。長い言い方から先に拾い、重なる所は拾わない"""
    out: list[tuple[int, int, str]] = []
    used = [False] * len(text)

    def take(m, tag: str):
        a, b = m.span()
        if any(used[a:b]):
            return
        for i in range(a, b):
            used[i] = True
        out.append((a, b, tag))
    parts = "|".join(sorted(map(re.escape, _PARTS), key=len, reverse=True))
    nums = "".join(_NUM) + "０-９"
    colors = "|".join(sorted(map(re.escape, COLORS), key=len, reverse=True))
    soft = r"(?:を|は|が|の)?(?:もう少し|少し|もっと|ちょっと)?"
    # 右手に剣を持たせて → holding sword, sword in right hand（持つ手を落とさない）
    for m in re.finditer(r"(右手|左手|両手)(?:に|で)([^、。にでを]{1,8}?)を?(?:持た|持っ|持つ|握ら|握っ|握)", text):
        thing = tags_from(m.group(2))
        if thing:
            side = _PARTS[m.group(1)]
            obj = thing[0]
            take(m, f"holding {obj}, {obj} in {side}" if side != "hands" else f"holding {obj}, two-handed")
    # 指を5本に、5本指 → five fingers（「本」を book と読まない）
    for m in re.finditer(rf"指(?:を|は|が)?([{nums}])本|([{nums}])本(?:の)?指", text):
        n = (m.group(1) or m.group(2)).translate(str.maketrans("０１２３４５６７８９", "0123456789"))
        take(m, f"{_NUM.get(n, n)} fingers")
    # 部位＋色（髪を赤くして、目を青に）
    for m in re.finditer(rf"({parts}){soft}({colors})(?:色)?(?:く|に)", text):
        take(m, f"{COLORS[m.group(2)]} {_PARTS[m.group(1)]}")
    # 部位＋形（目を大きく、髪を長く）
    for m in re.finditer(rf"({parts}){soft}({'|'.join(_CHANGE)})", text):
        part = _PARTS[m.group(1)]
        take(m, _CHANGE_PART.get((m.group(2), part), f"{_CHANGE[m.group(2)]} {part}"))
    # 右手を下げて、両手を上げて（部位の向きを変える指示。前は部位も動きも落ち、空の言葉で描き直していた）
    for m in re.finditer(rf"(右手|左手|両手|右腕|左腕|両腕|手|腕){soft}(上げ|下げ|挙げ)", text):
        side = {"右手": "right arm", "左手": "left arm", "右腕": "right arm", "左腕": "left arm"}.get(m.group(1), "arms")
        take(m, f"{side} {'down' if m.group(2) == '下げ' else 'up'}")
    # 目を閉じて、口を開けて
    for m in re.finditer(rf"(目|瞳|口){soft}(閉じ|閉じさせ|つぶ|瞑|開け|開か)", text):
        shut = m.group(2)[0] in "閉つ瞑"
        take(m, ("closed eyes" if shut else "open eyes") if m.group(1) != "口" else ("closed mouth" if shut else "open mouth"))
    # 部位＋直して（手を直して、顔を整えて）
    for m in re.finditer(rf"({parts}){soft}{_REPAIR}", text):
        part = _PARTS[m.group(1)]
        take(m, _GOOD.get(part, f"detailed {part}"))
    # 部位の無い形の言葉（もう少し細く）
    for m in re.finditer(rf"({'|'.join(_CHANGE)})", text):
        take(m, {"細く": "slender, slim", "太く": "thick", "大きく": "large", "小さく": "small"}.get(m.group(1), _CHANGE[m.group(1)]))
    # 部位の無い直して（直して、崩れを直して）は崩れを直す頼み
    for m in re.finditer(rf"(?:崩れ(?:を|た所を)?)?{_REPAIR}", text):
        take(m, "best quality, correct anatomy")
    # 言い回し（もう少し、して）と、部位だけの語（服を青いドレスに の「服」）は描く物を変えない
    for q in sorted(_FIX_QUIET + tuple(_PARTS), key=len, reverse=True):
        for m in re.finditer(re.escape(q), text):
            if not any(used[m.start():m.end()]):
                take(m, "")
    return out


def fix_tags(text: str) -> tuple[list[str], list[str]]:
    """直しの指示を (描く言葉のタグ, 読めなかった語) にする。直しの表で先に読み、残りは描く頼みの表で読む"""
    rules = _fix_rules(text)
    rest = list(text)
    for a, b, _t in rules:
        for i in range(a, b):
            rest[i] = " "   # 拾った所は空白にし、描く頼みの表が同じ字を別の語に読まないようにする
    rest_text = "".join(rest)
    spans, taken = _spans(rest_text)
    found = [(a, tag) for a, _b, tag, neg in spans if tag and not neg] + [(a, t) for a, _b, t in rules if t]
    return _flat(found), [w for _a, w in _gaps(rest_text, taken)]


# 直しの言葉とぶつかる元の絵の言葉。指示で髪を赤くするなら、元の「black hair」を外す（両方渡すと模型はどちらかを選ぶだけで、指示が負けた）
_COLOR_SET = set(COLORS.values()) | {"blonde", "light blue", "navy blue", "dark blue", "light brown", "dark", "pale", "bright", "deep",
                                     "aqua", "gray", "multicolored", "two-tone", "gradient", "streaked"}
_SIZE_SET = {"large", "big", "small", "huge", "tiny", "narrow", "wide"}
_LENGTH_SET = {"long", "short", "medium", "very long", "very short", "absurdly long"}
_CLOTHES = ("dress", "shirt", "skirt", "clothes", "kimono", "yukata", "uniform", "serafuku", "swimsuit", "bikini", "hoodie", "jacket",
            "coat", "sweater", "blouse", "robe", "armor", "suit", "apron", "pajamas", "t-shirt", "outfit")


def _slot(tag: str) -> tuple[str, str] | None:
    """タグの (物, 種類)。black hair → (hair, color)、long hair → (hair, length)、white dress → (clothes, item)"""
    t = tag.strip().lower()
    if t.endswith(" in right hand") or t.endswith(" in left hand"):
        return (t.rsplit(" in ", 1)[1], "held")
    m = re.match(r"(one|two|three|four|five|six|\d) fingers$", t)
    if m:
        return ("fingers", "count")
    if any(re.search(rf"\b{re.escape(c)}\b", t) for c in _CLOTHES):
        return ("clothes", "item")
    words = t.split()
    if len(words) < 2:
        return None
    mod, noun = " ".join(words[:-1]), words[-1]
    if mod in _COLOR_SET or words[0] in _COLOR_SET:
        return (noun, "color")
    if mod in _LENGTH_SET:
        return (noun, "length")
    if mod in _SIZE_SET:
        return (noun, "size")
    return None


def fix_merge(instruction: list[str], source: str) -> tuple[list[str], list[str]]:
    """直しの言葉（指示の訳を前、元の絵の言葉を後ろ）と、ぶつかるので外した元の語。
    元の絵の言葉は、その絵を描いたときの頼み（利用者が前に頼んだ言葉）。囲みの中を指示の語だけで描かせると、周りと合わない物が出た"""
    slots = {s for s in map(_slot, instruction) if s}
    have = {t.strip().lower() for t in instruction}
    keep, dropped = [], []
    for t in [x.strip() for x in source.split(",") if x.strip()]:
        if t.lower() in have:
            continue
        if _slot(t) in slots:
            dropped.append(t)
            continue
        keep.append(t)
    return list(instruction) + keep, dropped


def fix_kind(tags: list[str]) -> str:
    """直しの種類。color（色を変える）、shape（形・物を変える）、repair（崩れを直す）、other。
    本物の模型で、色を変える指示は強さ 0.75 では元の色が残って変わらなかった（docs/knowledge/redpen-fix.md）"""
    if any(t.startswith(("detailed ", "correct ", "symmetrical ")) for t in tags):
        return "repair"
    slots = [s for s in map(_slot, tags) if s]
    if any(k == "color" for _n, k in slots):
        return "color"
    if slots or any(t in ("closed eyes", "open eyes", "closed mouth", "open mouth") or t.startswith("holding ") for t in tags):
        return "shape"
    return "other"
