"""分野ごとの部品の置き場を、担当の Designer の拡張と切り替える仕組み。

AtelIer は何でも描く道具で、分野に特化した部品を育てるのは担当の Designer の役目（下の FIELDS）。`atelier/<分野>/` にある .py は、
拡張の無い人の絵が今より悪くならないための基本の物で、改善は足さない（落ちるバグだけを直す）。
`from atelier.person import eye_strokes` と読むと、CharacterDesigner に使える部品があればそちらを、無ければ基本の物を読む。
1 枚の絵で新旧の部品が混ざらないように、分野の置き場ごと切り替える（分野のパッケージの __path__ を向ける）。

拡張の側の決まり: `<拡張のパッケージ>/atelier_parts/__init__.py` に API（口の版。同じ数だけを読む）、REVISION（中身の版。
大きいほど新しい）、NEEDS（要る AtelIer の版）を書き、分野の部品を全部そろえる。どれかが合わなければ、訳を出して基本の物で動く。
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import NamedTuple

PARTS_FOLDER = "atelier_parts"


class Field(NamedTuple):
    package: str    # 担当の拡張のパッケージ
    title: str      # 知らせに出す名前
    modules: tuple


FIELDS = {
    "person": Field("character_designer", "CharacterDesigner", (
        "bangs_lines", "body_check", "body_frame", "eye_fit", "eye_strokes", "face_features", "figure_details", "figure_guess",
        "hair_gloss", "hair_strokes", "hand_check", "hand_tools", "head_fit", "limb_check", "sanity")),
    "garment": Field("fashion_designer", "FashionDesigner", ("garment_finish",)),
    "logo": Field("logo_designer", "LogoDesigner", ("logo_maker",)),
    "solid": Field("designer3d", "3DDesigner", ("to_3d",)),
}


def dir_env(field: str) -> str:
    """拡張の開発と試験で、読む置き場を決める環境変数の名前。中身を "base" にすると、拡張があっても基本の物を読む"""
    return f"ATELIER_{field.upper()}_DIR"


def _numbers(text: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", text)[:3])


def _found(package: str) -> list[Path]:
    """拡張の部品の置き場の候補。窓が拡張を読むより先に決まるので、置き場を直に見る（拡張の中身は動かさない）"""
    out = []
    try:
        from importlib.util import find_spec
        spec = find_spec(package)
        out += [Path(p) / PARTS_FOLDER for p in (spec.submodule_search_locations or ())] if spec else []
    except (ImportError, ValueError):   # 読み込みの途中や、壊れた置き場
        pass
    try:
        from atelier.extensions import dropin_roots
        from atelier.files.paths import data_home
        for root in dropin_roots(data_home()):
            out += sorted(root.glob(f"*/{package}/{PARTS_FOLDER}"))
    except OSError:
        pass
    return [p for p in dict.fromkeys(out) if (p / "__init__.py").is_file()]


def _unfit(folder: Path, modules: tuple, api: int) -> tuple[int, str]:
    """(中身の版, 使えない訳)。使えるときの訳は空"""
    try:
        head = (folder / "__init__.py").read_text(encoding="utf-8")
    except (OSError, UnicodeError) as e:
        return 0, f"読めません（{type(e).__name__}）"
    said = {k: m[1] for k in ("API", "REVISION", "NEEDS") if (m := re.search(rf'^{k} = "?([\d.]+)"?', head, re.M))}
    if said.get("API") != str(api):
        return 0, f"口の版が違います（拡張 {said.get('API')}、AtelIer {api}）"
    revision = _numbers(said.get("REVISION", "0"))[0]
    here = Path(__file__).resolve().parents[1] / "VERSION"
    if here.is_file() and _numbers(said.get("NEEDS", "0")) > _numbers(here.read_text(encoding="utf-8")):
        return revision, f"AtelIer {said['NEEDS']} より新しい版が要ります"
    lacks = [m for m in modules if not (folder / f"{m}.py").is_file()]
    if lacks:
        return revision, "部品が足りません（" + "、".join(lacks) + "）"
    return revision, ""


def choose(field: str, base: Path, api: int, revision: int) -> tuple[Path, int, str]:
    """分野の (読む置き場, 中身の版, 拡張を使わなかった訳)"""
    package, title, modules = FIELDS[field]
    asked = os.environ.get(dir_env(field), "")
    if asked == "base":
        return base, revision, ""
    best, why = (base, revision), ""
    for folder in ([Path(asked).resolve()] if asked else _found(package)):
        theirs, unfit = _unfit(folder, modules, api)
        if unfit:
            if asked:
                raise ImportError(f"{dir_env(field)}={asked}: {unfit}")   # 試験で、違う物を測って気づかないことを防ぐ
            why = f"{title} の部品（{folder}）は使えません: {unfit}"
            print(f"[specialties] {why}", file=sys.stderr)
        elif theirs > best[1] or best[0] == base and theirs == best[1]:
            best = (folder, theirs)
    return (*best, why)


def in_use() -> dict[str, str]:
    """読んだ分野のうち、拡張の部品で動く物: 部品の名前 → 拡張の名前"""
    out = {}
    for field, (_package, title, modules) in FIELDS.items():
        read = sys.modules.get(f"atelier.{field}")
        if read is not None and read.FOLDER != read.BASE:
            out.update({m: title for m in modules})
    return out
