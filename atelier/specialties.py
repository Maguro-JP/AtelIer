"""分野ごとの部品の置き場を、担当の Designer の拡張から読む仕組み。

AtelIer は何でも描く道具で、分野に特化した部品（下の FIELDS）は持たない。持つのも育てるのも、担当の Designer。
`from atelier.person import eye_strokes` と読むと、CharacterDesigner の拡張の部品が読まれる。拡張が無ければ、同じ名前で
「測れない」と答える物（atelier/without_parts.py）が読まれ、人物も題材によらない描き方で最後まで描く。
1 枚の絵で新旧の部品が混ざらないように、分野の置き場ごと決める（分野のパッケージの __path__ を向ける）。

拡張の側の決まり: `<拡張のパッケージ>/atelier_parts/__init__.py` に API（口の版。同じ数だけを読む）、REVISION（中身の版。
大きいほど新しい）、NEEDS（要る AtelIer の版）を書き、分野の部品を全部そろえる。どれかが合わなければ、訳を出して、拡張が無いときと同じに動く。
"""
from __future__ import annotations

import importlib
import os
import re
import sys
from importlib.machinery import ModuleSpec
from pathlib import Path
from typing import NamedTuple

PARTS_FOLDER = "atelier_parts"


class Field(NamedTuple):
    package: str    # 担当の拡張のパッケージ
    title: str      # 知らせに出す名前
    modules: tuple
    api: int = 1    # 口の版。部品の名前や返す物の形を変えたら上げる
    later: tuple = ()   # あとから増えた部品。無い前の版の拡張も使うが、足りないことは言う（modules に入れると、前の版の拡張を全部使わなくなる）


FIELDS = {
    "person": Field("character_designer", "CharacterDesigner", (
        "atari_body", "bangs_lines", "body_check", "body_frame", "eye_fit", "eye_strokes", "face_features", "figure_details", "figure_guess",
        "hair_gloss", "hair_strokes", "hand_check", "hand_tools", "head_fit", "limb_check", "sanity"), later=("hand_judge",)),
    "garment": Field("fashion_designer", "FashionDesigner", ("garment_finish",)),
    "logo": Field("logo_designer", "LogoDesigner", ("logo_maker",)),
    "machine": Field("mechanical_designer", "MechanicalDesigner", ("wheels",)),
    "interior": Field("interior_designer", "InteriorDesigner", ("rooms",)),
    "solid": Field("designer3d", "3DDesigner", ("to_3d",)),
}


def dir_env(field: str) -> str:
    """拡張の開発と試験で、読む置き場を決める環境変数の名前。中身を "none" にすると、拡張があっても読まない"""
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
        from atelier.extensions import HIDDEN, dropin_roots
        from atelier.files.paths import data_home
        for root in dropin_roots(data_home()):
            out += sorted(p for p in root.glob(f"*/{package}/{PARTS_FOLDER}") if not p.relative_to(root).parts[0].startswith(HIDDEN))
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


def choose(field: str) -> tuple[Path | None, int, str]:
    """分野の (読む置き場, 中身の版, 使えない訳)。拡張が無ければ置き場は None"""
    package, title, modules, api, later = FIELDS[field]
    asked = os.environ.get(dir_env(field), "")
    if asked == "none":
        return None, 0, ""
    best, revision, why = None, 0, ""
    for folder in ([Path(asked).resolve()] if asked else _found(package)):
        theirs, unfit = _unfit(folder, modules, api)
        if unfit:
            if asked:
                raise ImportError(f"{dir_env(field)}={asked}: {unfit}")   # 試験で、違う物を測って気づかないことを防ぐ
            why = f"{title} の部品（{folder}）は使えません: {unfit}"
            print(f"[specialties] {why}", file=sys.stderr)
        elif best is None or theirs > revision:
            best, revision = folder, theirs
    lacks = [m for m in later if best is not None and not (best / f"{m}.py").is_file()]
    if lacks:
        print(f"[specialties] {title} の部品（{best}）は前の版で、{'、'.join(lacks)} がありません。その部品を使わずに描きます", file=sys.stderr)
    return best, revision, why


class _WithoutParts:
    """拡張の無い分野の部品を、atelier/without_parts.py の答えで作る"""

    def find_spec(self, name, path=None, target=None):
        parts = name.split(".")
        if len(parts) != 3 or parts[0] != "atelier" or parts[1] not in FIELDS or parts[2] not in FIELDS[parts[1]].modules:
            return None
        read = sys.modules.get(f"atelier.{parts[1]}")
        return ModuleSpec(name, self) if read is not None and read.FOLDER is None else None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        from atelier.without_parts import ANSWERS
        name = module.__name__.rsplit(".", 1)[1]
        if name not in ANSWERS:   # 窓の道具（ロゴ、3D）は、入口が拡張の有無を見てから読む
            raise ImportError(f"{FIELDS[module.__name__.split('.')[1]].title} の拡張が入っていません")
        module.__dict__.update(ANSWERS[name])


def install() -> None:
    if not any(isinstance(f, _WithoutParts) for f in sys.meta_path):
        sys.meta_path.append(_WithoutParts())   # 後ろに置く。拡張の部品があれば、そちらが先に見つかる


def ready(field: str) -> bool:
    """その分野の拡張の部品が使えるか"""
    return importlib.import_module(f"atelier.{field}").FOLDER is not None


def reopen(field: str) -> bool:
    """起動のあとに拡張を入れた分野を、開き直さずに拡張の部品で動くようにする。描いていない間に呼ぶ。返すのは、使えるようになったか。

    呼ぶ側は部品のモジュールを名前で持っているので、別の物に替えず、同じモジュールの中身を拡張の物に入れ替える。
    もう拡張の部品で動いている分野は替えない（1 枚の絵で新旧の部品を混ぜない）"""
    package = importlib.import_module(f"atelier.{field}")
    if package.FOLDER is not None:
        return True
    importlib.invalidate_caches()
    importlib.reload(package)
    if package.FOLDER is None:
        return False
    left = [m for name in FIELDS[field].modules if (m := sys.modules.get(f"atelier.{field}.{name}")) is not None]
    for module in left:   # 「測れない」と答える物を先に消す。残すと、部品どうしの読み込みで、古い答えが拡張の部品に入る
        for name in [n for n in vars(module) if not n.startswith("__")]:
            del module.__dict__[name]
    while left:
        waiting, why = [], None
        for module in left:
            try:
                importlib.reload(module)
            except ImportError as e:   # まだ読んでいない部品の名前を使う部品は、その部品のあとで読む
                waiting.append(module)
                why = e
        if len(waiting) == len(left):
            raise why
        left = waiting
    return True


def in_use() -> dict[str, str]:
    """読んだ分野のうち、拡張の部品で動く物: 部品の名前 → 拡張の名前"""
    out = {}
    for field, (_package, title, modules, *_rest) in FIELDS.items():
        read = sys.modules.get(f"atelier.{field}")
        if read is not None and read.FOLDER is not None:
            out.update({m: title for m in modules})
    return out
