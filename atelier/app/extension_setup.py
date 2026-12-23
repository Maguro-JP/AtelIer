"""各 Designer の拡張を、AtelIer から 1 回の操作で入れる。

AtelIer は分野の部品を持たない（atelier/specialties.py）。拡張の配り方を知らなくても使えるように、AtelIer の版ごとに
確かめた拡張のファイルの一覧（atelier/assets/extensions.json と atelier/assets/extension_files.json）を持ち、それだけを取って拡張の置き場に置く。
取った中身は sha256 で照合し、違えば何も置かない。拡張の側のインストーラーで入れた新しい物があれば、そちらが読まれる。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import urllib.request
from pathlib import Path

from atelier.files.paths import ROOT, data_home

URL = os.environ.get("ATELIER_EXTENSIONS_URL", "https://raw.githubusercontent.com")
TIMEOUT = 15.0   # 1 つのファイルを待つ秒


def catalog() -> dict[str, dict]:
    """分野 → 拡張の版とファイル（placed は置き場の中の道、source はリポジトリの中の道）"""
    pins = json.loads((ROOT / "atelier" / "assets" / "extensions.json").read_text(encoding="utf-8"))
    files = json.loads((ROOT / "atelier" / "assets" / "extension_files.json").read_text(encoding="utf-8"))
    return {field: {**pin, "title": pin["repo"].split("/")[1], "files": files.get(field, {})} for field, pin in pins.items()}


def placed(field: str, pin: dict, source: str) -> str:
    """リポジトリの中の道を、拡張の置き場の中の道にする（各拡張の install.ps1 と同じ形）"""
    if source.startswith("atelier_extension/"):
        return source.split("/", 1)[1]
    return source


def folder(pin: dict) -> Path:
    # メニューを足す拡張は、install.ps1 と同じ名前のフォルダーに置く（同じ拡張が 2 つ並ばない）。人物は部品だけを置く
    return data_home() / "extensions" / (pin["title"] if "package" in pin else pin["title"] + "-parts")


def installed(field: str) -> bool:
    """使える部品（メニューを足すだけの拡張は、置き場の印）があるか。今の起動で読んだ物ではなく、置き場を見る"""
    from atelier import specialties
    if field in specialties.FIELDS:
        return specialties.choose(field)[0] is not None
    from atelier import extensions
    pin = catalog()[field]
    return any((root / pin["title"] / extensions.MANIFEST).is_file() for root in extensions.dropin_roots(data_home()))


def fetch(field: str, on_progress=None, opener=urllib.request.urlopen) -> Path:
    """拡張を取って置く。全部がそろって照合を通ってから置き、途中で切れても前の物を壊さない"""
    pin = catalog()[field]
    if not pin["files"]:
        raise RuntimeError(f"{pin['title']} の取り方が、この版の AtelIer にありません")
    target = folder(pin)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".getting-") as d:
        for i, (source, want) in enumerate(pin["files"].items(), 1):
            req = urllib.request.Request(f"{URL}/{pin['repo']}/{pin['ref']}/{source}", headers={"User-Agent": "AtelIer"})
            with opener(req, timeout=TIMEOUT) as r:
                body = r.read()
            if hashlib.sha256(body).hexdigest() != want:
                raise RuntimeError(f"{pin['title']} の {source} が、確かめた物と違います")
            to = Path(d) / placed(field, pin, source)
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes(body)
            if on_progress:
                on_progress(i, len(pin["files"]))
        for new in sorted(p for p in Path(d).rglob("*") if p.is_file()):   # 置き場にある、ほかの物（利用者が足した物）は消さない
            to = target / new.relative_to(d)
            to.parent.mkdir(parents=True, exist_ok=True)
            os.replace(new, to)
    for cache in target.rglob("__pycache__"):   # 時刻の同じ古い .pyc が、新しい物の代わりに読まれないようにする
        shutil.rmtree(cache, ignore_errors=True)
    return target


def carry_over(store, say=None) -> list[str]:
    """前の版から上げた人に、AtelIer から拡張へ移った部品を 1 回だけ入れる。返すのは入れた拡張の名前。

    前の版は部品を中に持っていた。上げただけで人物・服・ロゴ・3D が描けなくならないように、起動のときに入れる。
    初めて入れた人には入れない（メニューの「拡張」から選ぶ）。取れなければ次の起動でもう一度試す"""
    from atelier import specialties
    carried = str(store.value("parts_carried", "") or "")
    # 0.1.512 は、初めに移した 4 つの分野を入れた印として "1" と書いた。あとの版で移した分野は、まだ入れていない
    settled = {"person", "garment", "logo", "solid"} if carried == "1" else set(filter(None, carried.split(",")))
    if settled >= set(specialties.FIELDS):
        return []
    done, left = [], False
    if store.value("update_checked", ""):   # 前の版を使っていた印（起動して 5 秒で書かれる）
        for field in specialties.FIELDS:
            if field in settled or installed(field):
                continue
            title = specialties.FIELDS[field].title
            try:
                if say:
                    say(f"{title} の拡張を入れています")
                fetch(field)
                done.append(title)
            except (OSError, RuntimeError, ValueError) as e:
                left = True
                print(f"[extension_setup] {title} を入れられませんでした: {type(e).__name__}: {e}")
                break   # ネットに届かないときに、残りの分も待たせない
    if not left:
        store.setValue("parts_carried", ",".join(specialties.FIELDS))
    return done
