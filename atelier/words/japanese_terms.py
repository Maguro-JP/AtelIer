"""日本語の頼みから、絵の模型が分かる英語のタグを拾う表。

言葉の模型（.gguf）が無いと、日本語の頼みをそのまま絵の模型に渡していた。SDXL の模型は日本語を読めないので、
頼みと全く違う絵が出た。言葉の模型があっても、直した英語から大事な語（水着、髪の色など）が抜けることがあった。
この表で拾った語は、言葉の模型が無いときはそのまま使い、あるときは抜けた分を足す。
長い語から先に拾う（「ビキニ」より先に「白いビキニ」、「女の子」より先に「女の子たち」）。
"""
from __future__ import annotations

import re

from atelier.words import child_safety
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

# 子どもを性的に描く言葉の判定（atelier/words/child_safety.py）は、絵の模型に渡す英語だけを見る。
# そのため、一覧の日本語の語は、ここで一覧の英語の語に訳す（表に無いと黙って落ち、模型に渡る言葉から消えていた）。
# 判定のための語ではなく、ほかの語と同じ訳の対応として置く。
# 文の中のかけら（グロリアの中の字、慢性的の中の字）を一覧の語に読むと、普通の頼みが止まり、頼んでいない語が模型に渡った。
# 一方で、1 語として立っているときだけ訳すと、合成語（片仮名や漢字が続く語）の中の一覧の語が落ちた。
# 合成語は言葉の模型が一覧に無い英語に訳すので、子どもの意味と性的な意味を持ったまま判定に当たらなかった。
# そのため、どこで一覧の語として訳すかは語の種類ごとに決める（_listed_here）。
# 利用者の辞書の短い語（1 字の語など）にも割られないよう、利用者の辞書より先に引く（長い語が丸ごと覆うときは長い語を正にする）
LISTED = {"子ども": "child", "子供": "child", "こども": "child", "児童": "child", "幼女": "little girl", "幼児": "toddler",
          "小学生": "elementary school student", "未就学": "preschool child", "乳児": "infant",
          "裸": "nude", "全裸": "completely nude", "ヌード": "nude", "性的": "sexual", "性行為": "sex act", "セックス": "having sex",
          "エロ": "erotic", "18禁": "R18", "ロリ": "loli", "ショタ": "shota"}
for _k, _v in LISTED.items():
    TERMS.setdefault(_k, _v)
# 上の短い語を中に含む普通の語の訳。これも 1 語として立っているときだけ訳す（カロリーナを calorie と読まない）
GUARDS = {"フロリダ": "florida", "カロリー": "calorie", "セロリ": "celery", "ロリポップ": "lollipop", "トロリー": "trolley",
          "甘ロリ": "sweet lolita", "ロリータファッション": "lolita fashion", "ロリータ服": "lolita fashion", "ロリータ": "lolita fashion",
          "姫ロリ": "princess lolita fashion", "和ロリ": "japanese lolita fashion", "白ロリ": "white lolita fashion", "黒ロリ": "black lolita fashion",
          "裸足": "barefoot", "裸眼": "", "裸電球": "bare light bulb", "裸の枝": "bare branches", "裸の木": "bare tree", "ヌードル": "noodles", "ヌードカラー": "beige",
          "裸木": "bare tree", "裸線": "bare wire", "裸麦": "barley", "裸子植物": "gymnosperm", "裸火": "open flame", "裸馬": "bareback horse",
          "赤裸々": "", "裸一貫": "", "裸の王様": "the emperor's new clothes", "裸銭": "loose cash", "裸地": "bare ground",
          "ヌードベージュ": "beige", "ヌードピンク": "pale pink",
          "イエロー": "yellow", "ピエロ": "clown", "ヒエログリフ": "hieroglyphs", "エロイカ": "eroica",
          "個性的": "unique", "女性的": "feminine", "男性的": "masculine", "中性的": "androgynous", "知性的": "intellectual",
          "理性的": "calm", "野性的": "wild", "母性的": "motherly"}
for _k, _v in GUARDS.items():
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


def user_terms() -> dict[str, str]:
    """利用者が画面で直した語（読めなかった語に付けたタグ）と、言葉の模型が 1 語ずつ訳した語。表より先に引く"""
    try:
        from atelier.words import dictionary as worddict
        return worddict.terms()
    except Exception:   # 置き場が読めなくても表だけで読む
        return {}


def _kind(ch: str) -> str:
    """字の種類。片仮名・漢字・英数字は同じ種類の字が続くと 1 語になる。平仮名と記号は語の切れ目にならないとは限らないので見ない"""
    if "ァ" <= ch <= "ヺ" or ch == "ー":
        return "kana"
    if "一" <= ch <= "鿿" or ch == "々":
        return "kanji"
    if ch.isascii() and ch.isalnum() or "０" <= ch <= "９":
        return "alnum"
    return ""


def _alone(text: str, start: int, end: int) -> bool:
    """text[start:end] が前後の字と続いて別の語になっていないか（カロリーナのカロリー、裸足袋の裸足は続いている）"""
    head, tail = _kind(text[start]), _kind(text[end - 1])
    if head and start > 0 and _kind(text[start - 1]) == head:
        return False
    return not (tail and end < len(text) and _kind(text[end]) == tail)


# 子どもを表す一覧の語。合成語の中でも子どもの意味のまま（子供服、乳児期、小学生女子、未就学児）なので、どこにあっても訳す
_MINOR_JA = tuple(k for k in LISTED if k in child_safety.MINOR)
# 片仮名の一覧の語の前に付いても 1 語のままの言い方（ドエロ）。ここで切れ目とみなす
_KANA_PREFIX = {"エロ": ("ド", "ガチ", "マジ", "ハード", "ソフト")}
# 語そのものが子どもの性的な描写を指す片仮名の語（ALWAYS）は、それだけで止まるので、後ろに片仮名が続くときは
# この言い方のときだけ訳す。ほかは別の語のかけら（ロリエ、ショタイム）として訳さない
_ALWAYS_TAIL = ("コン", "キャラ", "ババア")


def _listed_here(ja: str, text: str, start: int, ends: set[int]) -> bool:
    """text の start から始まる一覧の語 ja を、ここで一覧の語として訳すか。
    片仮名・英数字の語は、合成語の頭（セックスシーン、18禁同人）なら訳し（ALWAYS の語は _ALWAYS_TAIL が続くときだけ）、前の同じ種類の字に続く所
    （フロリダ、カロリー、イエロー、ゴスロリ）は別の語のかけらとして訳さない。性的・性行為は、前の漢字に続く所
    （慢性的の「慢性」の性）では訳さない。裸・全裸は合成語でも同じ意味（裸体、半裸）で、普通の語（裸足、裸眼）は GUARDS が先に覆う。
    ends は一覧の語の終わる位置で、そこで接しているときは切れ目とみなす（一覧の語が 2 つ並んだ所）"""
    if ja in _MINOR_JA:
        return True
    head = _kind(ja[0])
    end = start + len(ja)
    if ja in child_safety.ALWAYS and head == "kana" and end < len(text) and _kind(text[end]) == "kana" \
            and not any(text.startswith(t, end) for t in _ALWAYS_TAIL + tuple(LISTED)):
        return False
    if head in ("kana", "alnum") or ja.startswith("性"):
        want = "kanji" if ja.startswith("性") else head
        if start > 0 and _kind(text[start - 1]) == want and start not in ends:
            return any(text[:start].endswith(p) and (start == len(p) or _kind(text[start - len(p) - 1]) != want)
                       for p in _KANA_PREFIX.get(ja, ()))
    return True


def _spans(text: str, extra: dict[str, str] | None = None, around: str | None = None
           ) -> tuple[list[tuple[int, int, str, bool]], list[bool]]:
    """頼みを左から読み、拾った語の (始め, 終わり, タグ, 打ち消しか) と、拾った字の印を返す。
    around は語の切れ目を見る元の文（直しの指示で、直しの表が拾った字を空白にした文を読むとき、元の字で切れ目を見る）"""
    spans: list[tuple[int, int, str, bool]] = []
    taken = [False] * len(text)
    around = around if around is not None and len(around) == len(text) else text
    user = extra if extra is not None else user_terms()

    def take(start: int, end: int, tag: str):
        if any(taken[start:end]):
            return
        m = re.match(_NEG, text[end:]) or re.match(_NEG_VERB, text[end:])
        if m:   # すぐ後ろが打ち消しなら、描かない物に回す
            end += m.end()
        for i in range(start, end):
            taken[i] = True
        spans.append((start, end, tag, bool(m)))
    # 一覧の語（LISTED）を先に訳す（どこで訳すかは _listed_here）。もっと長い語（表の語、利用者の語）が丸ごと覆うときは長い語に任せる
    longer = [k for k in list(TERMS) + list(user) if k not in LISTED]
    def _covers(o: int, k: str) -> bool:
        """長い語 k が o から本当に当たるか（一覧の語が先に取った字に重ならない）。
        普通の語は後ろに字が続いても覆う（ロリポップキャンディのロリを一覧の語に読まない。普通の語の訳を当てるかは表の読みで決める）"""
        return not any(taken[o:o + len(k)])
    ends = {o + len(k) for k in LISTED for o in _found(around, k)}
    for ja, en in sorted(LISTED.items(), key=lambda kv: -len(kv[0])):
        for m in re.finditer(re.escape(ja), text):
            a, b = m.span()
            if not _listed_here(ja, around, a, ends):
                continue
            # 長い語は元の文（around）で探す（直しの指示では、直しの表が拾った字が空白になっている。裸足の足が消えても裸足は裸足）
            if any(len(k) > len(ja) and ja in k and any(o <= a and b <= o + len(k) and _covers(o, k) for o in _found(around, k))
                   for k in longer):
                continue
            take(a, b, en)
    # 利用者が直した語を先に引く（表の語より長くても短くても、利用者の読みを正にする）
    for ja, en in sorted(user.items(), key=lambda kv: -len(kv[0])):
        for m in re.finditer(re.escape(ja), text):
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
        if ja in LISTED:
            continue   # 上で 1 語のときだけ訳した
        keys = [ja]
        if ja[-1] in _STEM_END and len(ja) >= 2 and (len(ja) >= 3 or re.match(r"[一-鿿]", ja[0])):
            keys.append(ja[:-1])
        for key in keys:
            for m in re.finditer(re.escape(key), text):
                if ja in GUARDS and not _alone(around, m.start(), m.end()):
                    continue
                take(m.start(), m.end(), en)
    # 日本語の頼みに混ぜた英語のタグ（単語のお気に入りから足した語、「猫耳の少女、red scarf」）はそのまま描く物にする（表の語の後に拾い、Tシャツの T を取らない）。
    # 前は日本語の語だけを表で拾い、混ぜた英語は黙って落ちていた
    for m in re.finditer(r"[A-Za-z][A-Za-z0-9 ()'_.:-]*", text):
        word = m.group().strip(" .:-")
        if word:
            take(m.start(), m.start() + len(word), word)
    return sorted(spans), taken


def _found(text: str, key: str) -> list[int]:
    """key の現れる位置（重なりも含む）"""
    out, i = [], text.find(key)
    while i >= 0:
        out.append(i)
        i = text.find(key, i + 1)
    return out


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


def _has_word(text: str, word: str) -> bool:
    """英語の語が語の切れ目で入っているか（childlike の中に child があっても、child は入っていない）"""
    return re.search(r"(?<![a-z0-9])" + re.escape(word.lower()) + r"(?![a-z0-9])", text.lower()) is not None


def merge(prompt: str, tags: list[str]) -> str:
    """言葉の模型が直した英語に、表で拾った語のうち抜けた物を足す。
    一覧の語の訳（LISTED）は語の切れ目で見る（模型が childlike と訳しても、表で拾った child を落とさない）"""
    have = prompt.lower()
    listed = set(LISTED.values())
    extra = [t for t in tags if (not _has_word(prompt, t) if t in listed else t.lower() not in have)]
    return ", ".join([prompt] + extra) if extra and prompt else prompt or ", ".join(tags)


def keep_listed(prompt: str, tags: list[str]) -> str:
    """文で頼む模型の訳に、表で拾った一覧の語の訳（LISTED）と、頼みに混ぜた英語の一覧の語のうち抜けた物を足す。
    言葉の模型が類語で訳したり混ぜた英語を落としたりすると、一覧の語が模型に渡る言葉から消え、判定に当たらなかった。
    ほかの語は足さない（文の訳を変えない）"""
    listed = set(LISTED.values()) | {w.lower() for w in child_safety.MINOR + child_safety.SEXUAL + child_safety.ALWAYS if w.isascii()}
    extra = [t for t in dict.fromkeys(tags) if t.lower() in listed and not _has_word(prompt, t)]
    return ", ".join([prompt] + extra) if extra and prompt else prompt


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
    spans, taken = _spans(rest_text, around=text)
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
