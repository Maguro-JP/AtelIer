"""描く前の調べ物: 固有名詞の正式な英語の名前・説明の文・参考の絵を、ウィキペディアから集めて手元に残す。

ウィキペディアを使うのは、鍵も登録も要らず、日本語の記事から英語の記事へ言語間リンクで渡れ、
記事の頭の要約と代表の絵（pageimages）を一度に取れるため。検索のサービスの答えを読み解くより確か。
集めた物は利用者ごとのデータの置き場（data_home()/research/<名前>/）にだけ置き、リポジトリには入れない。
絵の使用条件は記事ごとに違うので、元のページの場所を info.json に残し、手元の参考にだけ使う。

つながらないとき（ネットが無い、相手が応じない）は Offline を投げ、呼ぶ側が進みの表示に 1 行出して、
言葉の模型の知識による展開に戻す（黙って失敗しない）。
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TIMEOUT = 8.0
UA = "AtelIer-paint/1.0 (desktop drawing app; reference lookup)"
IMAGE_PX = 512


class Offline(Exception):
    """ネットで調べられなかった（つながらない・相手が応じない）"""


# 相手ごとの、最後につながらなかった時刻と理由。少しの間は待ち直さない（描くたびに待たせない）。
# 相手を分けるのは、ウィキペディアが混み合って断っても、名前の一覧は引けるようにするため
_DOWN: dict[str, tuple[float, str]] = {}
RETRY_AFTER = 300.0


def _get(url: str, opener=None) -> bytes:
    import time
    host = urllib.parse.urlparse(url).hostname or ""
    at, why = _DOWN.get(host, (0.0, ""))
    if opener is None and at and time.monotonic() - at < RETRY_AFTER:
        raise Offline(f"少し前につながりませんでした（{why}）")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        return _read(req, opener)
    except Offline as e:
        if opener is None:
            _DOWN[host] = (time.monotonic(), str(e))
        raise


def _read(req, opener=None) -> bytes:
    try:
        with (opener or urllib.request.urlopen)(req, timeout=TIMEOUT) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return b""
        raise Offline(f"相手が応じません（{e.code}）") from e
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
        raise Offline(f"つながりません（{getattr(e, 'reason', e)}）") from e


def _api(lang: str, params: dict, opener=None) -> dict:
    q = urllib.parse.urlencode({"format": "json", "formatversion": "2", **params})
    raw = _get(f"https://{lang}.wikipedia.org/w/api.php?{q}", opener)
    try:
        return json.loads(raw or b"{}")
    except ValueError as e:
        raise Offline("答えを読めません") from e


def _page(lang: str, title: str, opener=None) -> dict | None:
    """記事 1 つの (題, 要約, 絵, 英語の題)。記事が無い・曖昧さ回避の記事なら None"""
    data = _api(lang, {"action": "query", "titles": title, "redirects": "1", "prop": "extracts|pageimages|langlinks|pageprops",
                       "exintro": "1", "explaintext": "1", "exsentences": "4", "piprop": "thumbnail", "pithumbsize": str(IMAGE_PX),
                       "lllang": "en", "ppprop": "disambiguation"}, opener)
    pages = (data.get("query") or {}).get("pages") or []
    if not pages or pages[0].get("missing") or "disambiguation" in (pages[0].get("pageprops") or {}):
        return None
    p = pages[0]
    links = p.get("langlinks") or []
    return {"title": p.get("title", ""), "extract": p.get("extract", ""), "image_url": (p.get("thumbnail") or {}).get("source", ""),
            "en": links[0].get("title", "") if links else (p.get("title", "") if lang == "en" else "")}


def _search(lang: str, word: str, opener=None) -> str:
    data = _api(lang, {"action": "query", "list": "search", "srsearch": word, "srlimit": "1"}, opener)
    hits = (data.get("query") or {}).get("search") or []
    return hits[0].get("title", "") if hits else ""


def _same(word: str, title: str) -> bool:
    """記事の題が、調べた名前のことを書いているか（括弧の注と区切りを外して比べる）"""
    a, b = (re.sub(r"[・=＝\s]", "", re.sub(r"[(（].*?[)）]", "", x)).lower() for x in (word, title))
    return bool(a and b) and (a in b or b in a)


def lookup(word: str, opener=None) -> dict | None:
    """名前を調べる。返すのは {title: 英語の正式な名前, extract: 英語の説明の文, image_url, page}。見つからなければ None。
    日本語の名前は日本語の記事を引き、言語間リンクで英語の記事へ渡る。英語の記事が無ければ None（名前を英語にできない）"""
    ja = bool(re.search(r"[぀-ヿ一-鿿]", word))
    lang = "ja" if ja else "en"
    page = _page(lang, word, opener)
    if page is None:
        hit = _search(lang, word, opener)
        page = _page(lang, hit, opener) if hit and _same(word, hit) else None
    # 転送の先や検索の結果が、名前そのものの記事でないとき（登場人物の一覧、関係の無い記事）は使わない。
    # 一覧の記事の題を名前として渡すと、模型は全く別の絵を描く
    if page is None or not page.get("en") or ja and not _same(word, page["title"]) or re.match(r"(List|Characters) of ", page["en"]):
        return None
    en = None
    if lang == "en":
        en = page
    else:
        try:   # 英語の記事が引けなくても（混み合いの 429 など）、言語間リンクの題で名前は分かる
            en = _page("en", page["en"], opener)
        except Offline:
            en = None
    en = en or {"title": page["en"], "extract": "", "image_url": ""}
    title = en.get("title") or page["en"]
    return {"title": title, "extract": en.get("extract", ""), "image_url": en.get("image_url") or page.get("image_url", ""),
            "page": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))}


TAG_SITE = "https://safebooru.donmai.us"


def trained_tag(word: str, opener=None) -> dict | None:
    """名前を、絵の模型が学んだタグで調べる（Danbooru のタグの説明の別名。全年齢の入口 Safebooru を使う）。
    返すのは {tag, work, count, page}。別名が名前とちょうど同じ物だけを使い、似た名前は使わない。
    キャラクター（4）と作品（3）を先にし、無ければ物・場所（0）を使う。
    アプリに入れた辞書（name_tags.py）より後に出た作品と、数の少ない名前のため"""
    def ask(path: str, params: dict):
        raw = _get(f"{TAG_SITE}/{path}.json?{urllib.parse.urlencode(params)}", opener)
        try:
            return json.loads(raw or b"[]")
        except ValueError as e:
            raise Offline("答えを読めません") from e
    pages = ask("wiki_pages", {"search[other_names_match]": word, "only": "title,other_names,tag", "limit": "20"})
    best = None
    for p in pages if isinstance(pages, list) else []:
        tag = p.get("tag") or {}
        kind = tag.get("category")
        if kind not in (0, 3, 4) or word not in [n.replace("_", " ") for n in p.get("other_names") or []] + (p.get("other_names") or []):
            continue
        row = {**tag, "title": p.get("title", ""), "rank": (kind != 0, int(tag.get("post_count") or 0))}
        if row["rank"][1] >= (20 if kind else 1) and (best is None or row["rank"] > best["rank"]):
            best = row
    if best is None:
        return None
    name, work = best["title"].replace("_", " "), ""
    if best["category"] == 4:
        near = ask("related_tag", {"query": best["title"], "category": "Copyright", "limit": "1"})
        rows = near.get("related_tags") if isinstance(near, dict) else None
        work = str(((rows or [{}])[0].get("tag") or {}).get("name", "")).replace("_", " ")
    return {"tag": name, "work": work, "count": int(best["post_count"]), "page": f"{TAG_SITE}/wiki_pages/" + urllib.parse.quote(best["title"])}


def folder_for(word: str) -> Path:
    from atelier.files.paths import data_home
    safe = re.sub(r"[\\/:*?\"<>|\s]+", "_", word).strip("._") or "name"
    return data_home() / "research" / safe[:60]


def keep(word: str, name: str, found: dict, opener=None) -> dict:
    """集めた資料を手元に残す。説明の文は info.json と notes.txt、絵は ref.<拡張子>。絵が取れなくても文は残す"""
    folder = folder_for(word)
    folder.mkdir(parents=True, exist_ok=True)
    image = ""
    url = found.get("image_url", "")
    if url.startswith("https://"):
        try:
            raw = _get(url, opener)
        except Offline:
            raw = b""
        ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
        if raw and ext in (".jpg", ".jpeg", ".png", ".webp"):
            path = folder / f"ref{ext}"
            path.write_bytes(raw)
            image = str(path)
    info = {"word": word, "name": name, "page": found.get("page", ""), "extract": found.get("extract", ""),
            "image": image, "image_url": url, "note": "絵の使用条件は元のページで確かめてください。手元の参考にだけ使います"}
    (folder / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    text = folder / "notes.txt"
    text.write_text(f"{word}\n{name}\n{info['page']}\n\n{info['extract']}\n", encoding="utf-8")
    return {"folder": str(folder), "image": image, "text": str(text)}
