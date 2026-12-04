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


def missing(prompt: str, got: dict, least: float = 0.2) -> list[str]:
    """頼んだタグのうち、絵から読めなかったもの。模型の知らない言い方（タグの一覧に無い）と、構図・光の言い方は数えない
    （数えられないものを落ちたことにすると、描き直しが止まらない）。動きの言葉と、足元の入らない構図での足元の言葉も数えない"""
    vocab = vocabulary()
    low = prompt.lower()
    cropped = any(c in low for c in CROPPED)
    out = []
    for t in (x.strip().lower() for x in prompt.split(",")):
        if not t or t not in vocab or any(w in t for w in SKIP) or t in MOTION or (cropped and any(f in t for f in FEET)):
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
# 棚卸しでは SKIP の語を語として見る。部分一致では heart（art）・shotgun（shot）・flashlight（light）・drink（ink）・
# bodysuit（body）のような物の名前まで捨て、読めた頼んでいない物を数え落としていた
_SKIP_WORDS = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in SKIP) + r")\b")
# 名詞の句を閉じる語（前置詞・接続詞と、missing() が知っている持ち方の言い方）。頼みの句の中で、この語の前に来る語が
# 頼んだ物そのもの（sword on back の sword）。英語の文法の語で、物の意味の表ではない
_PHRASE_END = ("on", "in", "at", "with", "from", "over", "under", "behind", "between", "near", "by", "of", "and",
               "for", "to", "into", "onto", "around", "against", "beside", "across", "inside", "through", "above",
               "below", "holding", "wearing", "carrying")


def _asked_itself(t: str, asked: list[str]) -> bool:
    """読めたタグ t が、頼みのどれかの句で頼んだ物そのものか。句の終わり（red scarf の scarf、holding sword の sword）か、
    名詞の句を閉じる語の前（sword on back の sword）にあれば頼んだ物そのもの。前は頼みの文字列との部分一致で外していたので、
    cat ears を頼んで描かれた猫（cat）や、cathedral の中の cat まで、頼んだことにして数え落としていた。
    句の頭の飾りの語（cat ears の cat）は頼んだ物そのものではないので候補に残し、頼みの一部かは思考の模型が判断する。
    -ing の語は後ろに目的の語を取る動き（holding sword の holding、drinking tea の drinking）で、頼んだ動きそのもの"""
    end = r"(?:$|\s+(?:" + "|".join(_PHRASE_END) + r")\b)"
    head = re.compile(r"(?:^|\s)" + re.escape(t) + end)
    whole = re.compile(r"(?:^|\s)" + re.escape(t) + r"(?=\s|$)")
    verb = t.endswith("ing")
    return any(head.search(a) or (verb and whole.search(a)) for a in asked)


def inventory(prompt: str, got: dict, least: float = INVENTORY_LEAST) -> list[str]:
    """タガーが読めた全タグのうち、頼みにも見張り表の仕組み（人数・重複）にも無い物（棚卸しの候補）。
    extras() は見張り表（EXTRA_WATCH、服・持ち物）に当たる物しか候補にしないため、椅子・木・動物のように
    名前は付いているのに表に無い頼んでいない物が、黙って捨てられていた（名前の付けられない物の漏れの大部分）。
    ここでは絞りをやめて全量を候補にし、「頼みの一部か・頼んだ場所に当たり前にある物か」は思考の模型が
    その回の頼みで判断する（atelier/qc/request_check.inventory_of。言葉の意味を検品側に固定しない）。
    ここでする除外は、頼んだ物そのものと、物の名前ではないタグ（構図・質感。既存の SKIP と同じ種類）だけ。
    件数では打ち切らない。上限の件数で切ると、アニメ絵では髪・目・表情・服のタグで枠が埋まり、
    低めに読めた椅子・鉢植え・猫が候補に入らなかった（読めた頼んでいない物は全部数える決まり）"""
    # 読めたタグは下線を空白にしてある（_load）。頼みも同じ書き方にそろえて比べる（red_scarf と書いた頼みの scarf）
    asked = [x.strip() for x in prompt.lower().replace("_", " ").split(",") if x.strip()]
    taken = set(EXTRA_COUNT) | set(MANY_COUNT)
    out = []
    for t, p in sorted(got.items(), key=lambda kv: -kv[1]):
        if p < least or t in PEOPLE_TAGS or t in taken or _asked_itself(t, asked) or _SKIP_WORDS.search(t):
            continue
        out.append(t)
    return out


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
