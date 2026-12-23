"""人物を描く・測る・検品する部品の置き場。CharacterDesigner の拡張が入っていれば、拡張の部品を読む。

AtelIer は何でも描く道具で、人物の部品（目・口・手・髪・骨組み・人物の検品）を育てるのは CharacterDesigner の役目。
ここにある .py は、拡張の無い人の絵が悪くならないための基本の物で、改善は足さない（落ちるバグだけを直す）。
`from atelier.person import eye_strokes` と読むと、拡張の `character_designer/figure/` に使える物があればそちらを、
無ければここの物を読む。1 枚の絵で両方が混ざらないように、置き場ごと切り替える（下の __path__）。

拡張の側の決まり: `figure/__init__.py` に API（口の版。ここの API と同じ物だけを読む）、REVISION（中身の版。数が大きいほど新しい）、
NEEDS（要る AtelIer の版）を書き、MODULES の部品を全部そろえる。どれかが合わなければ、訳を残してここの物で動く。
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

API = 1
REVISION = 1
MODULES = ("bangs_lines", "body_check", "body_frame", "eye_fit", "eye_strokes", "face_features", "figure_details", "figure_guess",
           "hair_gloss", "hair_strokes", "hand_check", "hand_tools", "head_fit", "limb_check", "sanity")
DIR_ENV = "ATELIER_PERSON_DIR"   # 拡張の開発と試験で、読む置き場を決める。"base" なら、拡張があってもここの物を読む
BASE = Path(__file__).resolve().parent


def _numbers(text: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", text)[:3])


def _found() -> list[Path]:
    """拡張の置き場の候補。窓が拡張を読むより先に決まるので、置き場を直に見る（拡張の中身は動かさない）"""
    out = []
    try:
        from importlib.util import find_spec
        spec = find_spec("character_designer")
        out += [Path(p) / "figure" for p in (spec.submodule_search_locations or ())] if spec else []
    except (ImportError, ValueError):   # 読み込みの途中や、壊れた置き場
        pass
    try:
        from atelier.extensions import dropin_roots
        from atelier.files.paths import data_home
        for root in dropin_roots(data_home()):
            out += sorted(root.glob("*/character_designer/figure"))
    except OSError:
        pass
    return [p for p in dict.fromkeys(out) if (p / "__init__.py").is_file()]


def _unfit(folder: Path) -> tuple[int, str]:
    """(中身の版, 使えない訳)。使えるときの訳は空"""
    try:
        head = (folder / "__init__.py").read_text(encoding="utf-8")
    except (OSError, UnicodeError) as e:
        return 0, f"読めません（{type(e).__name__}）"
    said = {k: m[1] for k in ("API", "REVISION", "NEEDS") if (m := re.search(rf'^{k} = "?([\d.]+)"?', head, re.M))}
    if said.get("API") != str(API):
        return 0, f"口の版が違います（拡張 {said.get('API')}、AtelIer {API}）"
    revision = int(_numbers(said.get("REVISION", "0"))[0])
    here = (BASE.parents[1] / "VERSION")
    if here.is_file() and _numbers(said.get("NEEDS", "0")) > _numbers(here.read_text(encoding="utf-8")):
        return revision, f"AtelIer {said['NEEDS']} より新しい版が要ります"
    lacks = [m for m in MODULES if not (folder / f"{m}.py").is_file()]
    if lacks:
        return revision, "部品が足りません（" + "、".join(lacks) + "）"
    return revision, ""


def choose() -> tuple[Path, int, str]:
    """(読む置き場, 中身の版, 拡張を使わなかった訳)"""
    asked = os.environ.get(DIR_ENV, "")
    if asked == "base":
        return BASE, REVISION, ""
    best, why = (BASE, REVISION), ""
    for folder in ([Path(asked).resolve()] if asked else _found()):
        revision, unfit = _unfit(folder)
        if unfit:
            if asked:
                raise ImportError(f"{DIR_ENV}={asked}: {unfit}")   # 試験で、違う物を測って気づかないことを防ぐ
            why = f"CharacterDesigner の人物の部品（{folder}）は使えません: {unfit}"
            print(f"[person] {why}", file=sys.stderr)
        elif revision > best[1] or best[0] == BASE and revision == best[1]:
            best = (folder, revision)
    return (*best, why)


FOLDER, USED, WHY = choose()
__path__ = [str(FOLDER)]


def from_extension() -> bool:
    return FOLDER != BASE
