"""名前の辞書（atelier/assets/name_tags.tsv.gz）を、公開されているデータから作り直す。

使い方: python3 scripts/build_name_tags.py <データを置いたフォルダ> [書き出す先]
フォルダに置く物（どれも Hugging Face の公開のデータ。出典と使用条件は docs/references.md）:
- ja.csv: 日本語名とタグの対（p1atdev/danbooru-ja-tag-pair-20241015、CC0-1.0）を title,type,other_names（| 区切り）の CSV にした物
- ja-wiki.csv: 上に日本語名の無い名前（200 枚以上）の別名（Safebooru のタグの説明の other_names）。同じ 3 列
- char.csv: キャラクターの作品と見た目（Laxhar/noob-wiki の danbooru_character.csv、Apache-2.0）
- tax.csv: タグの種類と枚数（Mexes/danbooru-tag-taxonomy の tags.csv、CC-BY-4.0）
- block.txt: 入れないタグの正規表現（性的な物・残酷な物の英語の語）。中身が不快な語の一覧になるので、リポジトリには置かない

1 行に 種類（c: キャラクター、w: 作品、t: ほかの物・場所）、タグ、枚数、作品、人の印、髪と目、服、日本語名 をタブで並べる。
絵の模型が覚えているのは、ある程度の枚数を学んだ名前だけなので、枚数の少ない物は入れない。
体つきと下着のタグは見た目に入れない（名前の見分けに要らず、頼んでいない体を描かせるため）。
"""
from __future__ import annotations

import csv
import gzip
import io
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from atelier.words.japanese_terms import LISTED  # noqa: E402

LEAST = {"c": 100, "w": 100, "t": 60}
# 1 人の絵が少ないキャラクターの見た目は、隣に描かれた別の人の見た目が混ざる（ドラえもんに 1girl が付いていた）。
# 髪と目の色がそろっている物は、少なくてもその人の見た目とみる
SOLO_LEAST, SOLO_COLORED = 300, 60
COLOR = re.compile(r"(black|brown|blonde|red|blue|aqua|green|pink|purple|orange|white|grey|silver|yellow|gold|multicolored|two-tone|gradient) (hair|eyes)")
STYLE = re.compile(r"twintails|ponytail|braid|bun|ahoge|drill|bob cut|spiked|hime cut|over one eye|scar|heterochromia|glasses|tails?$")
# 物・場所・服・しぐさの種類。体つき・下着・体の変化・画面の印は入れない
SLOTS = ("scenery:", "equipment:", "creature:", "clothing:outfit", "clothing:top", "clothing:bottom", "clothing:footwear",
         "clothing:headwear", "clothing:eyewear", "clothing:legwear", "clothing:accents", "appearance:hair", "appearance:eyes",
         "pose:expression", "pose:gesture", "pose:posture", "pose:kinetic", "pose:combat", "pose:camera", "other:unclassified")
JA = re.compile(r"[぀-ヿ一-鿿]")
HANGUL = re.compile(r"[가-힣]")


def _names(text: str) -> list[str]:
    out = []
    for n in text.split("|"):
        n = unicodedata.normalize("NFKC", n).strip()
        if n and (JA.search(n) or re.fullmatch(r"[A-Z][A-Z0-9:!]{2,}", n)) and not HANGUL.search(n) and len(n) <= 30 and not re.search(r"[\t,;]", n) and n not in out:
            out.append(n)
    return out


def _looks(tags: list[str]) -> list[str]:
    """髪の色・目の色・長さを 1 つずつと、見分けになる形を 2 つまで。色が 2 つ並ぶ名前は、多く描かれた先の方だけにする"""
    out, seen = [], set()
    for t in tags:
        m = COLOR.fullmatch(t)
        what = m.group(2) if m else "length" if re.fullmatch(r"(very )?(long|short|medium) hair", t) else ""
        if what and what not in seen:
            seen.add(what)
            out.append(t)
    return out + [t for t in tags if t not in out and not COLOR.fullmatch(t) and STYLE.search(t)][:2]


def _source(folder: Path):
    yield from csv.DictReader(open(folder / "ja.csv", encoding="utf-8"))
    for r in csv.DictReader(open(folder / "ja-wiki.csv", encoding="utf-8")):
        # 人が書いた別名には、組の呼び名や催しの名前が後ろに混ざるので、先頭の 2 つと、作品の英字の略だけを使う
        names = [n for n in r["other_names"].split("|") if not re.search(r"生誕祭|誕生祭|夢|腐|プラス|[0-9]+users", n)]
        short = [n for n in names if r["type"] == "copyright" and re.fullmatch(r"[A-Z][A-Z0-9:!]{2,}", n)]
        yield {**r, "other_names": "|".join([n for n in names if JA.search(n)][:2] + short)}


def rows(folder: Path):
    blocked = re.compile((folder / "block.txt").read_text(encoding="utf-8").strip())
    tax = {r["tag"]: r for r in csv.DictReader(open(folder / "tax.csv", encoding="utf-8"))}
    chars = {r["character"]: r for r in csv.DictReader(open(folder / "char.csv", encoding="utf-8"))}
    for r in _source(folder):
        tag, names = r["title"], [n for n in _names(r["other_names"]) if not any(x in n for x in LISTED)]
        kind = {"character": "c", "copyright": "w", "general": "t"}.get(r["type"])
        info, ch = tax.get(tag), chars.get(tag)
        count = max(int((info or {}).get("post_count") or 0), int((ch or {}).get("count") or 0))
        if not kind or not names or count < LEAST[kind] or "," in tag or tag.endswith("_(cosplay)") or blocked.search(tag.replace("_", " ")):
            continue
        if kind == "t" and not (info and info["slot"].startswith(SLOTS)):
            continue
        work = who = ""
        face: list[str] = []
        wear: list[str] = []
        if ch:
            work = ch["copyright"]
            hues = {m.group(2) for m in map(COLOR.fullmatch, (x.strip() for x in ch["core_tags"].split(","))) if m}
            if int(ch["solo_count"] or 0) >= (SOLO_COLORED if len(hues) == 2 else SOLO_LEAST):
                for t in dict.fromkeys(x.strip() for x in ch["core_tags"].split(",")):
                    slot = (tax.get(t.replace(" ", "_")) or {}).get("slot", "")
                    if t in ("1girl", "1boy"):
                        who = t
                    elif blocked.search(t) or t.startswith("x ") or "eyelashes" in t:
                        continue
                    elif slot in ("appearance:hair", "appearance:eyes"):
                        face.append(t)
                    elif slot.startswith("clothing:"):
                        wear.append(t)
        yield kind, tag, count, work, who, _looks(face), wear[:3], names


def main():
    folder = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / "atelier" / "assets" / "name_tags.tsv.gz"
    lines = sorted("\t".join([k, t, str(n), w, who, ";".join(f), ";".join(c), "|".join(names)])
                   for k, t, n, w, who, f, c, names in rows(folder))
    raw = io.BytesIO()
    with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=9, mtime=0) as z:   # 同じデータなら同じファイルになるように時刻を入れない
        z.write(("\n".join(lines) + "\n").encode("utf-8"))
    out.write_bytes(raw.getvalue())
    print(len(lines), {k: sum(x.startswith(k + "\t") for x in lines) for k in "cwt"}, len(raw.getvalue()), out)


if __name__ == "__main__":
    main()
