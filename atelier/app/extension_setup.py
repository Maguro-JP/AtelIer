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
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from atelier.files.paths import ROOT, data_home

URL = os.environ.get("ATELIER_EXTENSIONS_URL", "https://raw.githubusercontent.com")
TIMEOUT = 15.0   # 1 つのファイルを待つ秒
# Pro の質に要る拡張。Pro で描くときに無ければ、その場で入れる。Plus・Select・AI モードは、無くても描ける
PRO = ("person", "garment", "machine", "interior")
AT_ONCE = 8      # 同時に取るファイルの数
MARK = ".from-atelier.json"   # AtelIer が置いた物の印（版と、置いたファイルの sha256）
# 印を書く前の版（0.1.512）が置いた拡張の、メニューの本体の sha256。これと同じなら AtelIer が置いた物として新しくする
PLACED_BY_0_1_512 = {
    "garment": "4052fa3dd9d0af75117dffa7b1ff3d4c9f42115fec8e426339e529704bd33639",
    "logo": "2906a1d0083985d8833e9b7d232fb2efbc197dbef3e07f767fdb52e85090e0ca",
    "solid": "918cde50bf64360c19825b265b2a5a90aa8741edb17c6eb2015577e8640cda26",
    "emblem": "31a32c48dd89bd59709813c756edf779730a46a60ea16cf076591826b754278c",
    "stamp": "6145d8e925a2650fea4831b91fa7ffe17e9ec7c23f8c0f37c567ce0d8ed9c7cc",
    "virtual": "359bed1c21da8130ec01077158fa4029ec09c4753115b25b95042da201671e00"}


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
    # メニューを足す拡張は、install.ps1 と同じ名前のフォルダーに置く（同じ拡張が 2 つ並ばない）。部品だけの拡張は名前を分ける
    return data_home() / "extensions" / (pin["title"] if "package" in pin else pin["title"] + "-parts")


def _has_menu(package: str) -> bool:
    """拡張のメニューまで入っているか。置き場の名前は入れ方で違うので、印（extension.json）の中身で見る"""
    from importlib.util import find_spec
    from atelier import extensions
    for root in extensions.dropin_roots(data_home()):
        for said in root.glob(f"*/{extensions.MANIFEST}"):
            if said.parent.name.startswith(extensions.HIDDEN):
                continue
            try:
                if json.loads(said.read_text(encoding="utf-8")).get("module", "").startswith(package + "."):
                    return True
            except (OSError, ValueError, AttributeError):   # 壊れた印は、入っていないのと同じ
                continue
    try:
        spec = find_spec(package)   # pip で入れた拡張
    except (ImportError, ValueError):
        return False
    return any((Path(p) / "extension.py").is_file() for p in (spec.submodule_search_locations or ())) if spec else False


def installed(field: str) -> bool:
    """使える部品と、メニューを足す拡張ならメニューがあるか。今の起動で読んだ物ではなく、置き場を見る"""
    from atelier import specialties
    pin = catalog()[field]
    if "package" in pin and not _has_menu(pin["package"]):
        return False
    return field not in specialties.FIELDS or specialties.choose(field)[0] is not None


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _placed_files(field: str, pin: dict) -> dict[str, str] | None:
    """AtelIer が置いて、そのまま残っている物（置き場の中の道 → sha256）。ほかの入れ方で入れた物や、書き換えた物なら None"""
    target = folder(pin)
    try:
        if (target / MARK).is_file():
            files = json.loads((target / MARK).read_text(encoding="utf-8"))["files"]
            return files if all(_sha(target / name) == want for name, want in files.items()) else None
        first = target / pin.get("package", "") / "extension.py"
        return {} if first.is_file() and _sha(first) == PLACED_BY_0_1_512.get(field) else None
    except (OSError, ValueError, KeyError, AttributeError):
        return None


def fetch(field: str, on_progress=None, opener=urllib.request.urlopen) -> Path:
    """拡張を取って置く。全部がそろって照合を通ってから置き、途中で切れても前の物を壊さない"""
    pin = catalog()[field]
    if not pin["files"]:
        raise RuntimeError(f"{pin['title']} の取り方が、この版の AtelIer にありません")
    target = folder(pin)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".getting-") as d:
        def get(source: str) -> bytes:
            req = urllib.request.Request(f"{URL}/{pin['repo']}/{pin['ref']}/{source}", headers={"User-Agent": "AtelIer"})
            with opener(req, timeout=TIMEOUT) as r:
                return r.read()
        mark = {}
        with ThreadPoolExecutor(AT_ONCE) as pool:
            jobs = {source: pool.submit(get, source) for source in pin["files"]}
            try:
                for i, (source, want) in enumerate(pin["files"].items(), 1):
                    body = jobs[source].result()
                    if hashlib.sha256(body).hexdigest() != want:
                        raise RuntimeError(f"{pin['title']} の {source} が、確かめた物と違います")
                    to = Path(d) / placed(field, pin, source)
                    to.parent.mkdir(parents=True, exist_ok=True)
                    to.write_bytes(body)
                    mark[to.relative_to(d).as_posix()] = want
                    if on_progress:
                        on_progress(i, len(pin["files"]))
            except BaseException:   # 1 つでも取れなければ、残りを待たずにやめる
                pool.shutdown(wait=False, cancel_futures=True)
                raise
        if "manifest" in pin:
            from atelier.extensions import MANIFEST
            body = json.dumps({**pin["manifest"], "version": pin["ref"].lstrip("v")}, ensure_ascii=False).encode("utf-8")
            (Path(d) / MANIFEST).write_bytes(body)
            mark[MANIFEST] = hashlib.sha256(body).hexdigest()
        (Path(d) / MARK).write_text(json.dumps({"ref": pin["ref"], "files": mark}, ensure_ascii=False), encoding="utf-8")
        gone = set(_placed_files(field, pin) or ()) - set(mark)   # 前に置いて、新しい版で無くなった物
        for new in sorted(p for p in Path(d).rglob("*") if p.is_file()):   # 置き場にある、ほかの物（利用者が足した物）は消さない
            to = target / new.relative_to(d)
            to.parent.mkdir(parents=True, exist_ok=True)
            os.replace(new, to)
    for name in gone:
        (target / name).unlink(missing_ok=True)
    for cache in target.rglob("__pycache__"):   # 時刻の同じ古い .pyc が、新しい物の代わりに読まれないようにする
        shutil.rmtree(cache, ignore_errors=True)
    return target


def refresh(say=None) -> list[str]:
    """AtelIer が置いた拡張を、この版の AtelIer が確かめた版に替える。返すのは新しくした拡張の名前。

    替えないと、Designer の側で直した物が、もう入れている人に届かない。利用者が自分で入れた物・書き換えた物には触らない"""
    done = []
    for field, pin in catalog().items():
        old = folder(pin)
        parts_only = data_home() / "extensions" / f"{pin['title']}-parts"   # 0.1.512 は人物の部品だけを置いた。メニューまで入れる
        if "package" in pin and parts_only.is_dir() and not _has_menu(pin["package"]):
            stale = True
        elif _placed_files(field, pin) is None:
            continue
        else:
            names = {placed(field, pin, source): want for source, want in pin["files"].items()}
            stale = any(not (old / name).is_file() or _sha(old / name) != want for name, want in names.items())
        if not stale:
            continue
        try:
            if say:
                say(f"{pin['title']} の拡張を新しくしています")
            fetch(field)
            done.append(pin["title"])
        except Exception as e:   # noqa: BLE001  取れなくても、今ある物で起動する。次の起動でまた試す
            print(f"[extension_setup] {pin['title']} を新しくできませんでした: {type(e).__name__}: {e}")
            break   # ネットに届かないときに、残りの分も待たせない
    return done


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
