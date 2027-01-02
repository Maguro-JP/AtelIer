"""名前の辞書: 日本語の名前を、絵の模型が学んだ名前（タグ）に読み替える。

絵の模型はキャラクターと作品を、学んだときの決まった書き方（五条悟 → gojou satoru, jujutsu kaisen）でだけ覚えている。
前はこの対応を持たず、有名な名前でも読めずに落ちるか、名前の中のかけらを別の物に訳していた（ドラゴンボールの悟空 → dragon, sky、
ワンピースのナミ → dress）。

辞書（atelier/assets/name_tags.tsv.gz）はネットも言葉の模型も無しで引ける。作り方と出典は scripts/build_name_tags.py。
読み方の決まり:
- 名前は長い物から、語として立っている所だけを読む（普通の語の中のかけらを名前にしない）
- 普通の語と同じ書き方の名前（ワンピース、セイバー、桜）は、作品とキャラクターが一緒に書かれて、つながったときだけ名前として読む
- 名字や下の名前だけ（悟空、ほむら）は、作品が書かれていればその作品の中から選ぶ。書かれていなければ、ほかと取り違えない名前だけを読む
- 見た目は名前そのものの髪・目・服だけを添える。頼みに髪の色や服が書かれていれば、頼みの方を正にして添えない
"""
from __future__ import annotations

import gzip
import re
import threading
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

FILE = Path(__file__).resolve().parents[1] / "assets" / "name_tags.tsv.gz"
_SKIP = set("・=＝ 　☆★♡-‐.．'’\"!！:：")     # 名前の区切りと飾り。書かれ方が揺れるので、比べるときは外す
# 役目・天気・花・動物などの普通の語。作品の中の呼び名として名前の一覧に入っているが、頼みでは普通の語として書かれる。
# 作品が一緒に書かれたとき（艦これの時雨）だけ、名前として読む
ROLES = frozenset("""先生 提督 指揮官 司令官 司令 博士 召喚師 監督生 審神者 代理人 管理人 管理員 同級生 開拓者 放浪者 旅人 将軍 女神官 女賢者 男勇者 主人公 男主人公
太郎 小悪魔 大妖精 悪魔 天使 騎士 血小板 下着 天子 半霊 天龍 時雨 夕立 五月雨 水無月 黄泉 鮮血 雪風 島風 浜風 金剛 赤城 大和 長門 山城 明石 北上 大井 川内 陸奥
鹿島 加賀 胡桃 銀狼 渋谷 花譜 物語 トレーナー ドクター プロデューサー マスター オリジナル アトリエ ヒカリ アーチャー パワー レッド
グリーン シルバー キャラ ライダー ルーラー シャンプー シリアス ランサー インフェルノ ガールフレンド バジル アクア シンデレラ
ツイッター サツキ ホタル リーフ ラズリ アンバー スイレン アイリス カスミ アカネ ミカン テキサス ハイプリースト スペクター
ブラックスワン フクロウ オカルトマニア リンドウ コハク サクラ スミレ ユリ ツバキ モミジ カエデ ヒマワリ サンゴ ルビー サファイア
エメラルド ダイヤ パール スズメ カラス ツバメ キツネ タヌキ ウサギ ネコ イヌ クマ オオカミ ライオン パンダ メイド ナース ドラゴン スライム ゴースト エンジェル デビル
ピエロ サンタ キング クイーン ジョーカー エース ナイト プリンセス プリンス ヒーロー ヒロイン モンスター ロボット ホーネット カオス アリーナ フリル
チャット レイヤー ドット パステル スケッチ ブラシ キャンバス ポーズ マシュマロ チョコ プリン バニラ ミント ココア オアシス レイン スノー サニー ムーン ステラ コメット オーロラ ネオン アイス""".split())
# 絵の頼みの中では描く物を指さない語。物の名前として当てると、頼んでいない物が描かれる（表情 → 表情集、背景 → 垂れ幕）
VAGUE = frozenset("表情 背景 ポーズ 道具 試験 画面 キー 途中 模様 前髪 絵 線 色 影 光 構図 部品 文字 場面 作品 素材 資料 画像 仕上げ 下書き 線画 塗り かわいい "
                  "凸 死 未 互 暗 気 円 列 手 頭 髪 腹 脚 首 目 顔 胴 対 罰 派 的 陰 只 束 柄 角 縁 穴 天 念 虚 福 喪 軍 食 板 輪 糸 皮 革 球 床 殻 帯 点 面".split())
_NOT_THING = re.compile(r"_(focus|theme|only|lineup)$|\(meme\)$|\(kanji\)$")      # 構図や配色の印で、物ではないタグ
_BREAK = re.compile(r"[のがをにでとはもやへ、。，,（）()「」『』【】\[\]\s/／]+")
ALONE_LEAST = 500       # 作品を書かずに名前の一部だけで読んでよい枚数（これだけ学ばれていれば、模型が名前で描き分ける）
SHORT_LEAST = 5000       # 漢字 2 字の名前（霊夢）を、作品を書かずに読んでよい枚数
SAME_LEAST = 3000        # タグに作品の注が付く名前（dot (pokemon)）は、普通の語と同じ書き方が多いので、これより少なければ作品と一緒のときだけ
ALONE_TIMES = 3.0        # 同じ書き方の 2 番目の名前より、これだけ多いときだけ 1 つに決める


_DROP = {ord(c): None for c in _SKIP}


class Entry(NamedTuple):
    kind: str            # c: キャラクター、w: 作品、t: ほかの物・場所
    tag: str
    count: int
    work: str
    who: str             # 1girl / 1boy / 空（人でない物と、分からない物）
    face: tuple          # 髪と目
    wear: tuple          # 服

    def say(self) -> str:
        """絵の模型に渡す書き方（下線を空白にする）"""
        return self.tag.replace("_", " ")


class Found(NamedTuple):
    start: int
    end: int
    entry: Entry


def squeeze(text: str) -> tuple[str, list[int]]:
    """比べるための形（全角と半角、大文字と小文字、区切りの有無をそろえた字）と、元の文での位置"""
    out, at = [], []
    for i, ch in enumerate(text):
        if ch in _SKIP:
            continue
        for c in unicodedata.normalize("NFKC", ch).lower():
            if c not in _SKIP:
                out.append(c)
                at.append(i)
    return "".join(out), at


def key(text: str) -> str:
    """squeeze の字だけ（位置は要らないとき）。辞書の 7 万の名前に使うので、1 字ずつ回さない"""
    return unicodedata.normalize("NFKC", text).lower().translate(_DROP)


class Book:
    def __init__(self, lines):
        self.names: dict[str, list[Entry]] = {}      # 名前の全体（括弧の注は外す）
        self.parts: dict[str, list[Entry]] = {}      # 区切りのある名前の 1 区切り（モンキー・D・ルフィ の ルフィ）
        self.hints: dict[str, set[str]] = {}         # 作品の呼び名（括弧の注から。リゼロ、グラブル）
        self.works: dict[str, list[tuple[str, Entry, tuple]]] = {}   # 作品のタグ → その作品のキャラクターの (名前, 項目, 名前の区切り)
        self.work_of: dict[str, Entry] = {}
        self.titles: list[tuple[str, str]] = []      # (作品の名前, 作品のタグ)
        self.tags: dict[str, Entry] = {}
        for line in lines:
            kind, tag, count, work, who, face, wear, names = line.rstrip("\n").split("\t")
            e = Entry(kind, tag, int(count), work, who, tuple(x for x in face.split(";") if x), tuple(x for x in wear.split(";") if x))
            self.tags[e.say().lower()] = e
            if kind == "w":
                self.work_of[tag] = e
            for name in names.split("|"):
                m = re.match(r"^(.+?)\s*[(（](.+?)[)）]?$", name)
                base, hint = (m.group(1), key(m.group(2))) if m else (name, "")
                k = key(base)
                if len(k) < 2 and (kind != "t" or not re.fullmatch(r"[一-鿿]", k)) or kind == "t" and _NOT_THING.search(tag):
                    continue
                self._add(self.names, k, e)
                if kind == "w":
                    self.titles.append((k, tag))
                elif kind == "c":
                    if hint and work and len(hint) >= 2:
                        self.hints.setdefault(hint, set()).add(work)
                    bits = [key(b) for b in re.split(r"[・=＝\s]", base)]
                    if len(bits) == 1:      # 漢字の名字と片仮名の名前（江戸川コナン）は、字の種類の変わり目で分ける
                        m = re.fullmatch(r"([一-鿿々]+)([ァ-ヺー]+)", base)
                        bits = [key(b) for b in m.groups()] if m else bits
                    if work:
                        self.works.setdefault(work, []).append((k, e, tuple(bits)))
                    if len(bits) > 1:
                        for b in (bits[0], bits[-1]):
                            if len(b) >= 2:
                                self._add(self.parts, b, e)
        by_head: dict[str, set[int]] = {}      # 最初の字ごとの、名前の長さ。長い頼みでも、当たり得る長さだけを見る
        for k in self.names:
            by_head.setdefault(k[:1], set()).add(len(k))
        self._titled: dict[str, list[str]] = {}
        self.lengths = {c: sorted(n, reverse=True) for c, n in by_head.items()}

    def titled(self, word: str) -> list[str]:
        """題の一部に word を含む作品。長い頼みに同じ語が何度出ても、題の一覧は 1 語につき 1 回だけ見る"""
        got = self._titled.get(word)
        if got is None:
            got = self._titled[word] = [tag for title, tag in self.titles if len(title) > len(word) and word in title]
        return got

    @staticmethod
    def _add(into: dict, k: str, e: Entry):
        got = into.setdefault(k, [])
        if e not in got:
            got.append(e)


_LOCK = threading.Lock()


@lru_cache(maxsize=1)
def _load() -> Book:
    try:
        with gzip.open(FILE, "rt", encoding="utf-8") as f:
            return Book(f)
    except (OSError, ValueError, EOFError):
        return Book([])


def book() -> Book:
    """辞書を 1 回だけ読む。ファイルが無い・壊れているときは空の辞書（名前が読めないだけで、描く流れは止めない）。
    画面の糸と描く糸が同時に初めて引いても、2 つで別々に読まない（同時に読むと、画面が 1 秒より長く止まった）"""
    with _LOCK:
        return _load()


def warm_up():
    """窓を開いたときに裏で読んでおく（頼みを打ち始めた画面を、辞書を読む間だけ止めない）"""
    threading.Thread(target=book, name="name-tags", daemon=True).start()


def _edge(text: str, i: int) -> bool:
    from atelier.words.japanese_terms import _cut
    if 0 < i < len(text) and (text[i] in "ノヶケ々" or text[i - 1] in "ノヶケ") and re.search(r"[一-鿿][ノヶケ][一-鿿]", text[max(0, i - 2):i + 2]):
        return False    # 江ノ島、自由ヶ丘 は 1 つの地名
    return _cut(text, i)


def _common(word: str) -> bool:
    """普通の語として読む書き方か（描く言葉の表か、役目の呼び方か、名前より物の方がよく知られている）"""
    from atelier.words.japanese_terms import TERMS
    if word in _plain(len(TERMS)) or word in ROLES or _read_by_table(word, len(TERMS)):
        return True
    same = book().names.get(word, ())
    thing = max((e.count for e in same if e.kind == "t"), default=0)
    return bool(thing) and max((e.count for e in same if e.kind != "t"), default=0) < ALONE_TIMES * thing


@lru_cache(maxsize=4096)
def _read_by_table(word: str, _size: int) -> bool:
    """描く言葉の表だけで、端から端まで読める語か（ミニスカートの女性）。読める語は、名前ではなく今までの訳に任せる"""
    from atelier.words.japanese_terms import _by_table, _gaps
    used = [False] * len(word)
    return bool(_by_table(word, word, used)) and not _gaps(word, used)


@lru_cache(maxsize=2)
def _plain(_size: int) -> frozenset:
    from atelier.words.japanese_terms import COLORS, TERMS
    return frozenset(key(t) for t in list(TERMS) + list(COLORS))


def _best(entries, works: set[str] = frozenset()) -> Entry | None:
    """同じ書き方の名前から 1 つ選ぶ。頼みに書かれた作品の物を先にし、無ければよく学ばれた物にする"""
    inside = [e for e in entries if e.work in works]
    pool = inside or list(entries)
    return max(pool, key=lambda e: (e.count, -len(e.tag))) if pool else None


def _clear(entries, least: int = ALONE_LEAST) -> Entry | None:
    """作品が書かれていないときに、名前の一部から 1 つに決められるか"""
    rank = sorted(entries, key=lambda e: -e.count)
    if not rank or rank[0].count < least or (len(rank) > 1 and rank[0].count < ALONE_TIMES * rank[1].count):
        return None
    return rank[0]


def _tokens(flat: str, at: list[int], text: str) -> list[tuple[int, int]]:
    """助詞と記号で区切ったまとまり（比べる形での位置）"""
    out, start = [], 0
    for i in range(1, len(flat) + 1):
        gap = i < len(flat) and _BREAK.search(text[at[i - 1] + 1:at[i]] or "")
        if i == len(flat) or gap or _BREAK.match(flat[i]) or _BREAK.match(flat[i - 1]):
            if i > start and not _BREAK.match(flat[start]):
                out.append((start, i))
            start = i
    return out


def find(text: str, taken: list[bool] | None = None, loose: bool = False) -> list[Found]:
    """頼みの中の名前を、頼みの順で返す。taken は先に読んだ字の印（利用者の辞書など）。
    loose は、ほかの表で読めなかった所に、物・場所の名前（通天閣、肩章）も当てる"""
    b = book()
    flat, at = squeeze(text)
    if not flat or not b.names:
        return []
    used = [bool(taken and taken[i]) for i in at]
    out: list[Found] = []

    def free(a: int, z: int) -> bool:
        return not any(used[a:z])

    def stands(a: int, z: int) -> bool:
        return _edge(text, at[a]) and _edge(text, at[z - 1] + 1)

    def take(a: int, z: int, e: Entry):
        used[a:z] = [True] * (z - a)
        out.append(Found(at[a], at[z - 1] + 1, e))

    hits = [(i, i + n, flat[i:i + n]) for i in range(len(flat)) for n in b.lengths.get(flat[i], ())
            if i + n <= len(flat) and (loose or n > 1) and flat[i:i + n] in b.names and free(i, i + n) and stands(i, i + n)]
    hits.sort(key=lambda h: (h[0] - h[1], h[0]))
    if loose:
        for i, j, word in hits:
            if word in VAGUE:
                continue
            if len(word) < 4 and re.fullmatch(r"[ぁ-ゖー]+", word):      # 平仮名の短い語は、ほかの語の中の字に当たる（静かに の かに）
                if len(word) < 3 or not re.match(r"(?:^|.*[^ぁ-ゖー]|.*[でをのとがに])$", flat[:i]) or not re.match(r"[をがのとにはも、。]|$", flat[j:]):
                    continue
            e = _best([x for x in b.names[word] if x.kind == "t"])
            if e and free(i, j):
                take(i, j, e)
        return sorted(out)

    # 1. 書かれている作品。作品の名前と同じ普通の語（ワンピース）は、つながるキャラクターが書かれているときだけ作品とする
    tokens = [(a, z) for a, z in _tokens(flat, at, text) if free(a, z)]
    asked: dict[str, list[tuple[int, int]]] = {}
    for i, j, word in hits:
        for e in b.names[word]:
            if e.kind == "w":
                asked.setdefault(e.tag, []).append((i, j))
    for a, z in tokens:
        word = flat[a:z]
        for w in b.hints.get(word, ()) if not _common(word) else ():
            asked.setdefault(w, []).append((a, z))
        for tag in b.titled(word) if len(word) >= 2 and not _common(word) else ():
            asked.setdefault(tag, []).append((a, z))

    # 2. 作品とつながるキャラクター（全体の名前、名字、下の名前）
    joined: dict[str, tuple[int, int]] = {}
    for a, z in sorted(tokens, key=lambda t: t[0] - t[1]):
        word = flat[a:z]
        if len(word) < 2 or not free(a, z):
            continue
        pool, plain = [], _common(word)      # 普通の語（少女、制服）は、名前の全体と同じときだけ
        for tag, places in asked.items():
            place = next(((i, j) for i, j in places if z <= i or j <= a), None)
            if place:
                pool += [(name == word, e.count, tag, e, place) for name, e, bits in b.works.get(tag, ())
                         if name == word or not plain and (word in bits or name.startswith(word) or name.endswith(word))]
        if pool:
            _whole, _n, tag, e, place = max(pool, key=lambda p: p[:2])
            take(a, z, e)
            joined[tag] = place
    for tag, (i, j) in joined.items():
        if free(i, j):
            used[i:j] = [True] * (j - i)
            hero = _hero(flat[i:j], tag)
            if hero:
                out.append(Found(at[i], at[j - 1] + 1, hero))
            elif tag in b.work_of:
                out.append(Found(at[i], at[j - 1] + 1, b.work_of[tag]))
            else:
                out.append(Found(at[i], at[j - 1] + 1, Entry("w", tag, 0, "", "", (), ())))

    # 3. 名前の全体。普通の語と同じ書き方と、2 字の名前は、よく学ばれた片仮名の名前（ナミ、レム）だけを読む
    for i, j, word in hits:
        if not free(i, j) or _common(word) or word.isascii() and not text[at[i]:at[j - 1] + 1].isupper():
            continue     # 英字の略（FGO）は大文字で書かれたときだけ（red scarf の red を作品の名前にしない）
        if re.fullmatch(r"[一-鿿々]{2}", word):
            e = _clear(_by_ending(word) + tuple(x for x in b.names[word] if x.kind == "c"), SHORT_LEAST)
            if e:
                take(i, j, e)
            continue
        people = [e for e in b.names[word] if e.kind == "c" and (e.count >= SAME_LEAST or "_(" not in e.tag or len(word) > 7
                  or any(x.kind == "w" for x in b.names[word]))]
        people = [] if word.isascii() else people
        works = [e for e in b.names[word] if e.kind == "w"]
        if len(word) == 2 and not (re.fullmatch(r"[ァ-ヺー]{2}", word) and _clear(people)):
            continue
        if re.fullmatch(r"[ぁ-ゖー]{1,3}", word):
            continue     # 平仮名だけの短い名前は、普通の文の一部と見分けられない
        e = _best(people) or _best(works)       # 作品と同じ名前の主人公（セーラームーン、ナルト）は、人の方を描く
        e = e and e.kind == "w" and _hero(word, e.tag) or e
        if e:
            take(i, j, e)
    # 4. 名前の一部だけ（ルフィ、炭治郎）。ほかと取り違えないときだけ
    for a, z in tokens:
        word = flat[a:z]
        if len(word) < 3 or not free(a, z) or _common(word) or not stands(a, z) or not re.search(r"[ァ-ヺ一-鿿]", word):
            continue
        e = _clear(b.parts.get(word, ())) or (_clear(_by_ending(word)) if re.fullmatch(r"[一-鿿々]{3}", word) else None)
        if e:
            take(a, z, e)
    return sorted(out)


def _hero(word: str, work: str) -> Entry | None:
    """作品の名前が、その作品の主人公の名前でもあるとき（ナルト）の、その人"""
    same = [e for name, e, bits in book().works.get(work, ()) if word == name or len(bits) > 1 and word in bits or name.endswith(word)]
    return max((e for e in same if e.count >= ALONE_LEAST), key=lambda e: e.count, default=None)


@lru_cache(maxsize=256)
def _by_ending(word: str) -> tuple:
    return tuple({e for name, es in book().names.items() if len(name) > len(word) and name.endswith(word) for e in es if e.kind == "c"})


_HAIR = re.compile(r"\bhair\b|twintails|ponytail|braid|bangs|ahoge|sidelocks|bun\b")


def words_for(found: list[Found], others: list[str] = ()) -> dict[int, str]:
    """見つけた名前ごとの、絵の模型に渡す言葉。others は頼みのほかの言葉（髪や服が書かれていれば、名前の側の髪や服を添えない）。
    2 人以上の名前があるときは見た目を添えない（隣の人の髪や服と混ざる）"""
    people = [f for f in found if f.entry.kind == "c"]
    said = ", ".join(others).lower()
    from atelier.words.japanese_terms import _COLOR_WORDS
    dressed = any(re.search(rf"\b{re.escape(w)}", said) for w in set(_COLOR_WORDS.values()) - {"hair", "eyes"}) \
        or re.search(r"uniform|suit|costume|armor|nude|clothes|wear|maid|outfit", said)
    shown: set[str] = set()
    out: dict[int, str] = {}
    for f in found:
        e = f.entry
        tags = [e.say()]
        if e.kind == "c":
            if e.work and e.work not in shown:
                tags.append(e.work.replace("_", " "))
                shown.add(e.work)
            if len(people) == 1:
                tags += [t for t in e.face if not (_HAIR.search(t) and "hair" in said) and not ("eyes" in t and "eyes" in said)]
                if not dressed:
                    tags += list(e.wear)
        elif e.kind == "w":
            if e.tag in shown:
                tags = []
            shown.add(e.tag)
        out[f.start] = ", ".join(dict.fromkeys(tags))
    return out


def people(found: list[Found]) -> tuple[int, int]:
    """名前の付いた人の (女の人数, 男の人数)。人でない物と、分からない人は数えない"""
    who = [f.entry.who for f in {f.entry.tag: f for f in found}.values()]
    return who.count("1girl"), who.count("1boy")


def knows(tag: str) -> Entry | None:
    """渡す言葉のうち、辞書にある名前か（検品が、作品や名前を「描かれていない物」と数えないため）"""
    return book().tags.get(tag.strip().lower().replace("_", " "))
