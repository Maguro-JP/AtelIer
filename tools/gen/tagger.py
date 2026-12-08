"""出来た絵からタグを読み、頼んだ描く言葉が描かれたかを突き合わせる（docs/app/PLAN.md の M8 の T1）。

模型は SmilingWolf/wd-vit-tagger-v3（Apache-2.0、約 380MB の ONNX）。アニメ絵を Danbooru のタグで読む。
描く模型（Animagine）も同じ Danbooru のタグで描くので、頼んだタグと読んだタグをそのまま比べられる。

置き場は .cache/assets/tagger（model.onnx と selected_tags.csv）。`sh tools/gen/setup.sh` が取る（単独では `python3 tools/gen/tagger.py setup`）。

  python3 tools/gen/tagger.py read 絵.png                 読んだタグ（確からしさ付き）
  python3 tools/gen/tagger.py check 絵.png "1girl, red scarf, knight"   頼んだうち描かれていないタグ
"""
from __future__ import annotations

import cdhome
import csv
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIR = cdhome.HOME / "assets" / "tagger"
REPO = "https://huggingface.co/SmilingWolf/wd-vit-tagger-v3/resolve/main"
_SESSION = None
_TAGS = None

# 確かめないタグ。構図・光・画質・背景の言い方は絵から読みにくく、描けていても読めないことが多い
SKIP = ("lighting", "light", "shadow", "quality", "masterpiece", "aesthetic", "absurdres", "shot", "view", "body",
        "background", "solo", "contrast", "source", "focus", "detailed",
        # 塗りと見せ方の言葉（casts/paint-styles.json）。物ではなく描き方なので、絵から読めなくても描けていないとは言えない
        "coloring", "flat color", "shading", "lineart", "medium", "traditional", "sketch", "texture", "brushstroke", "painting",
        "colors", "monochrome", "greyscale", "screentone", "hatching", "ink", "outline", "page", "sheet", "views", "art",
        "composition", "pose", "angle", "perspective", "palette")


def setup():
    DIR.mkdir(parents=True, exist_ok=True)
    for name in ("model.onnx", "selected_tags.csv"):
        if not (DIR / name).exists():
            tmp = DIR / (name + ".part")
            urllib.request.urlretrieve(f"{REPO}/{name}", tmp)
            tmp.replace(DIR / name)
    return str(DIR)


def _load():
    global _SESSION, _TAGS
    if _SESSION is None:
        import onnxruntime as ort
        _SESSION = ort.InferenceSession(str(DIR / "model.onnx"), providers=["CPUExecutionProvider"])
        with open(DIR / "selected_tags.csv", newline="") as f:
            # category: 0 一般、4 キャラクター、9 年齢区分
            _TAGS = [(r["name"].replace("_", " "), int(r["category"])) for r in csv.DictReader(f)]
    return _SESSION, _TAGS


def read(path: str, threshold: float = 0.35) -> dict:
    """絵のタグと確からしさ。白で正方形に埋め、模型の大きさ（448）に縮め、BGR の 0〜255 で渡す（模型の作りの決まり）"""
    import numpy as np
    from PIL import Image
    sess, tags = _load()
    inp = sess.get_inputs()[0]
    size = inp.shape[1]
    im = Image.open(path).convert("RGBA")
    canvas = Image.new("RGBA", im.size, (255, 255, 255, 255))
    canvas.alpha_composite(im)
    im = canvas.convert("RGB")
    side = max(im.size)
    sq = Image.new("RGB", (side, side), (255, 255, 255))
    sq.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    x = np.asarray(sq.resize((size, size), Image.BICUBIC), dtype=np.float32)[:, :, ::-1][None]
    probs = sess.run(None, {inp.name: np.ascontiguousarray(x)})[0][0]
    # 年齢区分（category 9: general / sensitive / questionable / explicit）は絵のタグと混ぜず、別に控える。
    # 捨てていたため、露出の度合いを測る経路が無かった。rating() が同じ絵をもう一度読まずに返す
    _RATING[str(path)] = {t: round(float(p), 3) for (t, cat), p in zip(tags, probs) if cat == 9}
    return {t: round(float(p), 3) for (t, cat), p in zip(tags, probs) if cat != 9 and p >= threshold}


_RATING: dict = {}


def rating(path: str) -> dict:
    """年齢区分の確からしさ（general / sensitive / questionable / explicit）。read() を済ませた絵は読み直さない"""
    if str(path) not in _RATING:
        read(path)
    return dict(_RATING[str(path)])


def vocabulary() -> set:
    return {t for t, _ in _load()[1]}


# 歩く・走るなどの動きは、止まった絵のタグでは読み分けにくい（歩いている絵 2 枚で walking を「無い」と出した。描画確認 段階1）
MOTION = ("walking", "running", "jumping", "dancing", "standing", "turning")
# 足元が画面に入らない構図。この構図では足元の言葉の欠けを数えない（cowboy shot で靴の言葉が全部「無い」と出た）
CROPPED = ("cowboy shot", "upper body", "portrait", "close-up", "knee up", "half body", "bust")
FEET = ("shoes", "boots", "footwear", "socks", "sandals", "sneakers", "heels", "feet", "barefoot", "loafers", "thighhighs", "kneehighs")
# 腰から上だけの構図。この構図では腰から下の服の言葉の欠けも数えない（画面に入らない頼んだスカートを「無い」とすると、
# 描き直しが頼んだ構図を崩す方へ向く。close-up は「親しみのある」の頼みに構図の言葉として足される）。膝まで入る cowboy shot・knee up では数える
WAIST_UP = ("upper body", "portrait", "close-up", "bust")
LEGWEAR = ("skirt", "pants", "shorts", "jeans", "trousers", "leggings", "pantyhose", "hakama")


def missing(prompt: str, got: dict, least: float = 0.2) -> list[str]:
    """頼んだタグのうち、絵から読めなかったもの。模型の知らない言い方（タグの一覧に無い）と、構図・光の言い方は数えない
    （数えられないものを落ちたことにすると、描き直しが止まらない）。動きの言葉と、足元の入らない構図での足元の言葉も数えない"""
    vocab = vocabulary()
    low = prompt.lower()
    cropped = any(c in low for c in CROPPED)
    waist_up = any(c in low for c in WAIST_UP)
    out = []
    for t in (x.strip().lower() for x in prompt.split(",")):
        if not t or t not in vocab or any(w in t for w in SKIP) or t in MOTION or (cropped and any(f in t for f in FEET)):
            continue
        if waist_up and any(f in t for f in LEGWEAR):
            continue
        # 「holding lantern」が読めなくても lantern が読めれば描けている（持ち方の言い方は読み分けにくい）
        core = t.split(" ", 1)[1] if t.startswith(("holding ", "wearing ", "carrying ")) else t
        if max(got.get(t, 0.0), got.get(core, 0.0)) < least:
            out.append(t)
    return out


# 頼んでいないのに描かれやすい物（服と持ち物）。強く読めたのに頼みに無ければ、頼みと違う絵として描き直しの理由にする
# （白いビキニを頼んで、白い上着を羽織った絵が出た。Windows の描画 種 7）
EXTRA_WATCH = ("shirt", "jacket", "coat", "hoodie", "sweater", "cardigan", "vest", "skirt", "pants", "shorts", "jeans", "dress",
               "kimono", "apron", "cape", "sarong", "pareo", "shawl", "robe", "towel", "hat", "cap", "glasses", "sunglasses", "mask", "bag", "umbrella", "sword", "weapon",
               "gloves", "scarf", "necktie", "pantyhose", "thighhighs", "clothes",
               # 手首の飾りと 2 本目の武器。頼んでいない腕輪・時計、剣と並べた槍が、検品の台で 1 枚も拾えていなかった
               "bracelet", "bangle", "wristband", "wristwatch", "watch", "polearm", "spear", "lance", "shield")
# 物の数の取り違え。1 本を頼んで 2 本描いた絵（剣を両手に 1 本ずつ）は、タグでは dual wielding が 0.25〜0.3 で読めた
EXTRA_COUNT = {"dual wielding": 0.2}
# 同じ物を頼んだ数より多く描いたと読めるタグと、その下限。物差しは tools/gen/qc.py の held_items と同じ実測
# （dual wielding は上の 0.2。ほかの「multiple 〜」は held_items の下限 0.5 に判断の幅 0.8 を掛けた 0.4）
MANY_COUNT = {"dual wielding": 0.2, "multiple swords": 0.4, "multiple weapons": 0.4,
              "multiple cups": 0.4, "multiple bottles": 0.4, "multiple books": 0.4}


def duplicates(prompt: str, got: dict) -> list[str]:
    """同じ物を複数描いたと読めるタグ（物の重複の候補）。頼み自体が複数を頼んでいれば候補にしない
    （tools/gen/qc.py の held_items と同じ見方: 頼みに two や multiple があれば、複数形の読みは頼みのとおり）。
    候補が崩れになるかは、頼みの一部かを思考の模型が判断してから決める（atelier/qc/request_check.duplicates_of）"""
    low = prompt.lower()
    if "two " in low or "multiple" in low:
        return []
    return [t for t, least in MANY_COUNT.items() if got.get(t, 0) >= least]


def unknown(prompt: str, vocab: set | None = None) -> list[str]:
    """頼みの語のうち、タグの模型の語彙に無い語。missing() は語彙に無い語を数えない作りなので、
    架空の生き物・架空の道具のような頼みは、描けていなくても崩れにならなかった（台帳 #5 の穴）。
    物でない言葉（SKIP の画風・品質の語、MOTION の動きの語）は物の候補にしない。
    候補が本当に物や生き物を指すかは、思考の模型がその回の頼みで判断する（atelier/qc/request_check.fictional_of）"""
    vocab = vocabulary() if vocab is None else vocab
    out = []
    for t in (x.strip().lower() for x in prompt.split(",")):
        if t and t not in vocab and t not in MOTION and not any(w in t for w in SKIP):
            out.append(t)
    return out


# 人数の読みは request_check.people() が数える。棚卸しの候補にはしない（二重に数えない）
PEOPLE_TAGS = ("1girl", "1boy", "1other", "2girls", "3girls", "4girls", "5girls", "6girls",
               "2boys", "3boys", "multiple girls", "multiple boys", "multiple views")
INVENTORY_LEAST = 0.35   # 棚卸しの下限。見張り表の extras（0.3）より高めに置く（私の推測。候補が増える分、仕分けの質に依存するため）
# 棚卸しで外す、物の名前ではないタグ（SKIP の語）は、文字の部分一致のままにせず、語の作りで見る。部分一致では heart（art）・
# shotgun（shot）・flashlight（light）のような物の名前まで外し、読めた頼んでいない物を数え落としていた。
# 頼みの文字列の中にある読みは、突き合わせでは前と同じ部分一致で頼んだ物とみて数えない（inventory）。思考の模型が判断できる
# 回だけ、そのうち頼んだ物そのものと決まらない読み（cat ears の cat、scar の car、sunflower field の flower）を候補に渡し、
# 頼みの一部かを決めさせる（inventory_in_request）。突き合わせのほうを語の作りで狭めると、判断できない回（言葉の模型が
# 無い利用者は毎回）に、頼んだ sunflower field の sunflower や handgun の gun を「頼んでいない」と数えて描かない物に足した
# （2026-12-01「判断できないときは、読めた語と頼みの語の突き合わせのまま返す」）。
# 語の作りは、タグの模型の語彙（selected_tags.csv の名前）で見る。物の意味の表は持たず、「その語の並びが模型の知っている
# 1 つの名前か」だけを見る（sun・gun は名前、flash・tri・style は名前でない）
_LEXICON: dict = {}
# 名詞の句を閉じる語（前置詞・接続詞と、missing() が知っている持ち方の言い方）。頼みの中で、この語の前に来る語が
# 頼んだ物そのもの（sword on back の sword）。英語の文法の語で、物の意味の表ではない
_PHRASE_END = ("on", "in", "at", "with", "from", "over", "under", "behind", "between", "near", "by", "of", "and",
               "for", "to", "into", "onto", "around", "against", "beside", "across", "inside", "through", "above",
               "below", "holding", "wearing", "carrying")
# 頼みの句の切れ目。頼んだ物の後ろの語を見るとき、ここで止める（重み・括弧・文の句点も切れ目）
_PHRASE_MARKS = re.compile(r"[,.;:!?()\[\]{}<>|/\n、。]")
# 語尾の変化（viewer・lights・screentones）。SKIP の語にこれが付いた語は、同じ語の形とみる
_INFLECT = ("s", "es", "er", "ers", "ing", "ed", "d")
# この長さ以上の SKIP の語は、別の語にたまたま含まれることがまず無いので、語の中にあればその語の形とみる
# （backlighting・sidelighting の lighting、crosshatching の hatching）。短い語（art・ink・angle・light）は
# heart・pink・triangle のように別の語の中にたまたま入るので、語の作りで見る
_LONG = 6
# タグの名前の終わりの括弧（star (sky)、bow (weapon)、painting (object)）。語彙が同じ綴りの名前を分けるための物
_QUALIFIER = re.compile(r"\s*\(([^()]*)\)\s*$")


def _forms(w: str) -> set:
    """w と、w が複数形ならなりうる単数の形（cookies の cookie、cherries の cherry、buses の bus、tomatoes の tomato）。
    英語の複数形は綴りだけでは 1 つの単数に決まらない（houses は house、buses は bus）ので、1 つの形にそろえず、
    なりうる形を全部挙げて比べる"""
    out = {w}
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        out.add(w[:-1])
        if w.endswith("es"):
            out.add(w[:-2])
        if w.endswith("ies"):
            out.add(w[:-3] + "y")
    return out


def _same(a: str, b: str) -> bool:
    """2 つの語が、単数と複数の違いを除いて同じ語か"""
    return a == b or a in _forms(b) or b in _forms(a)


def _words(text: str) -> list[str]:
    """語に分ける。下線は空白（読めたタグは下線を空白にしてある）、ハイフンや記号は語の切れ目"""
    return re.findall(r"[a-z0-9]+", str(text).lower().replace("_", " "))


def _base(t: str) -> str:
    """タグの名前の終わりの括弧を外した本体（artoria pendragon (lancer) (fate) の artoria pendragon）"""
    while (m := _QUALIFIER.search(t)):
        t = t[:m.start()]
    return t


def _lexicon_of(names) -> dict:
    """語彙の名前を、最初の語（となりうる単数の形）から引ける形にする（cat ears は cat から）。語彙は同じ綴りの名前を
    括弧で分けている（star (sky)、bow (weapon)）ので、括弧の中は外して名前の本体だけを見る。顔文字（:p、;d）のような
    記号の名前は入れない（記号を外すと p や d のような 1 文字が名前になり、pink を p と ink の複合語と読み違えた）"""
    out: dict = {}
    for n in names:
        n = _base(str(n).lower().replace("_", " ")).replace("-", " ").strip()
        if re.fullmatch(r"[a-z0-9]+(?: [a-z0-9]+)*", n):
            ws = tuple(n.split())
            for f in _forms(ws[0]):
                out.setdefault(f, set()).add(ws)
    return out


def _lexicon() -> dict:
    """タグの模型の語彙。読む部品（selected_tags.csv）が無ければ空。タグを読めた回は必ず読めている（read が同じファイルを読む）"""
    key = str(DIR)
    if key not in _LEXICON:
        if _TAGS is not None:
            names = [t for t, cat in _TAGS if cat != 9]
        else:
            try:
                with open(DIR / "selected_tags.csv", newline="") as f:
                    names = [r["name"] for r in csv.DictReader(f) if r.get("category") != "9"]
            except OSError:
                return {}   # 置き場は後で整うことがあるので、無かったことは覚えない
        _LEXICON[key] = _lexicon_of(names)
    return _LEXICON[key]


def _named(ws, lexicon, longer: int = 0) -> bool:
    """語の並び ws（の先頭）が、語彙の 1 つの名前か（語ごとの単数・複数の違いは見ない）。longer を渡すと、
    longer 語より長い名前が ws の先頭にあるか（cat に続く ears で cat ears になるか）を見る"""
    ws = list(ws)
    if not ws:
        return False
    for f in _forms(ws[0]):
        for name in lexicon.get(f, ()):
            k = len(name)
            if (k > longer if longer else k == len(ws)) and k <= len(ws) and all(map(_same, name, ws[:k])):
                return True
    return False


def _after_inflection(s: str, rest: str) -> list[str]:
    """SKIP の語 s のすぐ後ろ rest から、語尾の変化を外した残り（angle の後ろの rfish は、angler の r を外した fish）。
    e で終わる語は e を重ねない（angle に er で angler）ので、e で始まる語尾は e を除いた形でも見る"""
    out = [rest[len(f):] for f in _INFLECT if rest.startswith(f)]
    if s.endswith("e"):
        out += [rest[len(f) - 1:] for f in _INFLECT if f.startswith("e") and rest.startswith(f[1:])]
    return [n for n in out if n]


def _skip_word(w: str, lexicon: dict) -> bool:
    """1 つの語 w が、物の名前ではない SKIP の語か、その語の形か。語尾の変化（viewer）、SKIP の語で終わり前も名前の
    複合語（sunlight は sun の light、candlelight）、SKIP の語に名前でない語が付いた形（artstyle、lightning）は SKIP の語の形。
    SKIP の語に名前が付いた複合語（shotgun は gun、lighthouse・bodysuit・sketchbook。語尾の変化を挟んだ anglerfish の fish も）と、
    SKIP の語がたまたま入っただけの語（heart・pink・drink・triangle・flashlight。前が名前でない）は物の名前"""
    for s in SKIP:
        if " " in s or s not in w:
            continue
        if w == s:
            return True
        i = w.find(s)
        rest = w[i + len(s):]
        if rest and rest not in _INFLECT and _named([rest], lexicon):
            continue   # 名前が付いた複合語（shotgun、sketchbook）
        if any(_named([n], lexicon) for n in _after_inflection(s, rest)):
            continue   # 語尾の変化のあとに名前が付いた複合語（anglerfish は angler の fish）
        if len(s) >= _LONG:
            return True
        if i == 0 or (w.endswith(s) and _named([w[:i]], lexicon)):
            return True
    return False


def _not_a_thing(t: str, lexicon: dict) -> bool:
    """読めたタグ t が、物の名前ではない語（SKIP）か、その語の形か。括弧が付いた名前は、括弧が SKIP の語（painting (medium)、
    hatching (texture)）なら描き方の言い方、ほかの括弧（painting (object)、artoria pendragon (fate)）なら語彙が物や
    キャラクターとして分けた名前とみる。名前の本体は、最後の SKIP の語の形の後ろの語が名前で終わっていれば（body armor の armor、
    light machine gun の machine gun）、SKIP の語は名前の飾りなので物の名前。後ろに語が無い（upper body、looking at viewer）か、
    後ろが名前にならない（light rays、traditional media）なら物の名前ではない"""
    if not lexicon:
        return any(w in t for w in SKIP)   # 語の作りを確かめられないので、前と同じ部分一致で外す側に倒す
    base, quals = t, []
    while (m := _QUALIFIER.search(base)):
        quals.append(m.group(1).strip())
        base = base[:m.start()]
    if quals:
        return any(q in SKIP for q in quals)
    words = _words(base)
    last = max((i for i, w in enumerate(words) if _skip_word(w, lexicon)), default=-1)
    for s in SKIP:
        sw = s.split()
        if len(sw) > 1:
            last = max([last] + [i + len(sw) - 1 for i in range(len(words) - len(sw) + 1) if words[i:i + len(sw)] == sw])
    if last < 0:
        return False
    rest = words[last + 1:]
    return not any(_named(rest[k:], lexicon) for k in range(len(rest)))


def _asked_itself(t: str, low: str, lexicon: dict) -> bool:
    """頼みの文字列の中にある読み t が、頼み low のどこかで頼んだ物そのものと決まるか。決まる物は思考の模型にも渡さない
    （答えから落ちると、頼んだ物を描かない物に足すことになるため）。決まらないのは、語の中にたまたま入っただけの読み
    （scar の car、street の tree、cathedral の cat、busy の bus、handgun の gun）と、後ろの語と合わせて語彙の 1 つの名前に
    なる読み（cat ears の cat、sunflower field の sunflower）。名前で始まり t で終わる 1 語（sunflower の flower）は t の一種を
    頼んだとみる。後ろに s・es の付いた語（cookies、buses、tomatoes）は t の複数形。句を閉じる語（sword on back の on）の前の t と、
    -ing の語（holding sword の holding。後ろに目的の語を取る動き）は頼んだ物そのもの"""
    tw = _words(_base(t))
    start = 0
    while (p := low.find(t, start)) >= 0:
        start = p + 1
        left = re.search(r"[a-z0-9]*$", low[:p]).group(0)
        if left and not _named([left], lexicon):
            continue
        plural = re.match(r"(?:e?s)?(?![a-z0-9])", low[p + len(t):])
        if plural is None:
            continue
        after = _PHRASE_MARKS.split(low[p + len(t) + plural.end():], 1)[0]
        nxt = _words(after)
        if tw and not t.endswith("ing") and nxt and nxt[0] not in _PHRASE_END and _named(tw + nxt, lexicon, len(tw)):
            continue
        return True
    return False


def _tails(t: str) -> list[str]:
    """タグの名前の本体と、その後ろの部分（lightning bolt hair ornament の hair ornament、ornament）"""
    ws = _base(t).split()
    return [" ".join(ws[i:]) for i in range(len(ws))]


def _split_inventory(prompt: str, got: dict, least: float) -> tuple[list[str], list[str]]:
    """棚卸しの読みを、突き合わせで数える物（頼みの文字列に無い物）と、頼みの文字列の中にあって頼んだ物そのものとは
    決まらない物（思考の模型に決めさせる物）に分ける。どちらも確からしさの高い順"""
    lexicon = _lexicon()
    # 読めたタグは下線を空白にしてある（_load）。頼みも同じ書き方にそろえて比べる（red_scarf と書いた頼みの scarf）
    low = prompt.lower().replace("_", " ")
    taken = set(EXTRA_COUNT) | set(MANY_COUNT)
    counted, to_judge = [], []
    for t, p in sorted(got.items(), key=lambda kv: -kv[1]):
        if p < least or t in PEOPLE_TAGS or t in taken or _not_a_thing(t, lexicon):
            continue
        # 前は SKIP の語の部分一致で外れていた名前は、その一部（black bodysuit の bodysuit、light smile の smile、
        # painting (object) の painting）が頼みの文字列にあれば、頼みの文字列の中にある読みとして扱う。候補に戻した名前で、
        # 前は数えていなかった描けている物を、判断できない回に「頼んでいない」と言わないため
        parts = [t] + (_tails(t) if any(w in t for w in SKIP) else [])
        found = [x for x in parts if x in low]
        if not found:
            counted.append(t)
        # 語彙が読めないときは、頼んだ物そのものかを語の作りで確かめられないので、思考の模型にも渡さない（前と同じ）
        elif lexicon and not any(_asked_itself(x, low, lexicon) for x in found):
            to_judge.append(t)
    return counted, to_judge


def inventory(prompt: str, got: dict, least: float = INVENTORY_LEAST) -> list[str]:
    """タガーが読めた全タグのうち、頼みにも見張り表の仕組み（人数・重複）にも無い物（棚卸しの候補）。
    extras() は見張り表（EXTRA_WATCH、服・持ち物）に当たる物しか候補にしないため、椅子・木・動物のように
    名前は付いているのに表に無い頼んでいない物が、黙って捨てられていた（名前の付けられない物の漏れの大部分）。
    ここでは絞りをやめて全量を候補にし、「頼みの一部か・頼んだ場所に当たり前にある物か」は思考の模型が
    その回の頼みで判断する（atelier/qc/request_check.inventory_of。言葉の意味を検品側に固定しない）。
    ここに入れないのは、頼みの文字列の中にある読み（突き合わせでは頼んだ物とみる。思考の模型に渡す分は
    inventory_in_request）と、物の名前ではないタグ（構図・質感。既存の SKIP と同じ種類）だけ。
    件数では打ち切らない。上限の件数で切ると、アニメ絵では髪・目・表情・服のタグで枠が埋まり、
    低めに読めた椅子・鉢植え・猫が候補に入らなかった（読めた頼んでいない物は全部数える決まり）"""
    return _split_inventory(prompt, got, least)[0]


def inventory_in_request(prompt: str, got: dict, least: float = INVENTORY_LEAST) -> list[str]:
    """棚卸しの読みのうち、頼みの文字列の中にあるが、頼んだ物そのものとは決まらない物（cat ears の cat、scar の car、
    sunflower field の flower、handgun の gun）。頼んだ物か、その一部か、別の物かは、思考の模型がその回の頼みで判断する
    （atelier/qc/request_check.inventory_of）。判断できない回は、突き合わせのまま頼んだ物とみて数えない"""
    return _split_inventory(prompt, got, least)[1]


def extras(prompt: str, got: dict, least: float = 0.3) -> list[str]:
    """頼みに無い服・持ち物のうち、絵から読めたもの（確からしさ least 以上）。頼みに同じ語があれば数えない。
    ここで返すのは候補まで。「頼んだ服の一部か」（制服のスカートなど、語の意味で決まる所）は検品側に固定した
    定義を持たず、思考の模型がその回の頼みに照らして判断する（atelier/qc/request_check.py の judged_extras。
    利用者の指示、2026-12-01: 検品用に定義を作って固定するからぶつかる）。
    薄い羽織りは確からしさが低く出る（白い開いたシャツが 0.37）ので、least は低めにして描き直しの側に倒す"""
    low = prompt.lower()
    out = []
    for t, p in sorted(got.items(), key=lambda kv: -kv[1]):
        if p < least or t in low:
            continue
        words = t.replace("_", " ").split()
        if words and words[-1] in EXTRA_WATCH and words[-1] not in low:
            out.append(t)
    for t, least in EXTRA_COUNT.items():
        if got.get(t, 0.0) >= least and t not in low and t not in out and "multiple" not in low:
            out.append(t)
    return out


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "setup":
        print(setup())
    elif cmd == "read":
        print(json.dumps(dict(sorted(read(sys.argv[2]).items(), key=lambda x: -x[1])), ensure_ascii=False, indent=1))
    elif cmd == "check":
        got = read(sys.argv[2], threshold=0.05)
        print(json.dumps({"missing": missing(sys.argv[3], got)}, ensure_ascii=False))
    else:
        print(__doc__)
