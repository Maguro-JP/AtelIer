"""拡張の登録口。本体（atelier/）に、外の部品がメニュー・モード・欄・ファイルの種類を足すための入口。

本体は拡張の中身を知らない。拡張は `name` と `attach(window)` を持つ物で、窓ができたあとに 1 回ずつ呼ばれ、
窓の公開している口（メニューバー、`file_menu` と `file_extension_anchor`、`studio_hooks`、`expression_sources`、
`add_mode`、ライブラリーの欄の `tabs` と `refresh_hooks`）に自分の物を足す。
依存の向きは「拡張 → 本体」だけにする。本体が拡張を読むと、拡張を別のリポジトリへ移せなくなる。

拡張は別のパッケージに置き、entry points の `atelier.extensions` の組に拡張の物（かそのクラス）を書いて入れる。
キャラクターデザインは CharacterDesigner のリポジトリの `character_designer` パッケージで、この形で入る。
"""
from __future__ import annotations

import os
import sys
import traceback
from typing import Protocol, runtime_checkable

from atelier import figure

GROUP = "atelier.extensions"                       # entry points の組の名前
NO_BUNDLED_ENV = "ATELIER_NO_BUNDLED_EXTENSIONS"   # 1 にすると同梱の拡張を読まない（本体だけで動くかを確かめる）
# 同梱の拡張（モジュールの名前を文字で持つ）。いまは無い。本体はほかのアプリ（CharacterDesigner、FashionDesigner など）の
# 中身を持たず、それぞれの拡張は拡張の置き場とインストーラーで入る（load_dropins、entry points）。本体が同じ物を持って
# 起動のたびに足すと、置き場の拡張とメニューが二重に並び、初めの画面も簡素でなくなるため。
# 口は残す: 配る版に拡張を同梱したくなったとき、本体のほかの所を直さずに足せるようにするため
BUNDLED: tuple[str, ...] = ()


@runtime_checkable
class Extension(Protocol):
    """拡張の形。`unload()` を持っていれば、登録を外すときに呼ぶ（モードなど、窓の外に足した物を戻すため）。
    `figure_parts()` を持っていれば、登録のときに呼び、人物を描く部品をその物に替える（atelier/figure.py）。
    窓に付く前から効くので、窓の無い試験の台でも同じ部品で描く。`figure_label` は知らせに出す名前"""

    name: str

    def attach(self, window) -> None: ...


_registered: list[Extension] = []
_bundled_loaded = False


_troubles: list[str] = []   # 読めなかった・付けられなかった拡張と理由。窓がまだ無いうちに起きるので、溜めて窓が出す


def take_troubles() -> list[str]:
    """溜まった失敗を渡して空にする（窓が 1 回だけ知らせる）"""
    out = list(_troubles)
    _troubles.clear()
    return out


def _warn(what: str) -> None:
    """拡張 1 つの失敗で本体を止めない。理由は捨てずに stderr へ出し、窓の知らせにも回す（配った版では stderr が見えない）"""
    e = sys.exc_info()[1]
    _troubles.append(f"{what}（{type(e).__name__}: {e}）")
    print(f"[extensions] {what}\n{traceback.format_exc()}", file=sys.stderr)


def register(extension: Extension) -> None:
    """拡張を足す。同じ名前の拡張があれば入れ替える（同梱と entry points の両方から同じ物が来ても 2 回付けない）"""
    for old in [e for e in _registered if e is extension or e.name == extension.name]:
        _registered.remove(old)
        figure.withdraw(old.name)
    _registered.append(extension)
    give = getattr(extension, "figure_parts", None)
    if callable(give):
        try:
            figure.provide(extension.name, give(), getattr(extension, "figure_label", ""))
        except Exception:   # noqa: BLE001  部品を読めなくても、メニューなどほかの物は使える
            _warn(f"拡張 {extension.name} の人物の部品を読めませんでした")


def unregister(extension: Extension) -> None:
    """拡張を外す。次に作る窓から付かない。すでに開いている窓からは外さない"""
    if extension in _registered:
        _registered.remove(extension)
        figure.withdraw(extension.name)
        unload = getattr(extension, "unload", None)
        if callable(unload):
            unload()


def registered() -> tuple[Extension, ...]:
    return tuple(_registered)


def load_bundled(again: bool = False) -> None:
    """同梱の拡張を 1 回だけ登録する。外した拡張を次の窓で勝手に戻さないよう、2 回目からは何もしない（again で読み直す）"""
    global _bundled_loaded
    if os.environ.get(NO_BUNDLED_ENV, "") == "1" or (_bundled_loaded and not again):
        return
    _bundled_loaded = True
    import importlib
    for module in BUNDLED:
        try:
            register(importlib.import_module(module).EXTENSION)
        except ImportError:
            pass   # 同梱の拡張が無い配り方（本体だけ）でも動く
        except Exception:   # noqa: BLE001
            _warn(f"同梱の拡張 {module} を読めませんでした")


def load_entry_points() -> list[str]:
    """入っているパッケージの拡張（entry points）を登録する。返すのは登録した拡張の名前"""
    from importlib.metadata import entry_points
    names = []
    try:
        found = list(entry_points(group=GROUP))
    except Exception:   # noqa: BLE001  パッケージの情報が壊れていても起動は続ける
        _warn("拡張の一覧を読めませんでした")
        return names
    for point in found:
        try:
            extension = point.load()
            if isinstance(extension, type):
                extension = extension()
            if not isinstance(extension, Extension):
                raise TypeError(f"{point.value} は name と attach(window) を持っていません")
            register(extension)
            names.append(extension.name)
        except Exception:   # noqa: BLE001  1 つの拡張の失敗で、ほかの拡張と本体を止めない
            _warn(f"拡張 {point.name} を読めませんでした")
    return names


HIDDEN = "."   # 置き場で、この字から始まるフォルダーは拡張と見ない。入れている途中の仮の置き場（extension_setup.fetch の .getting-…）で、すぐ消える
MANIFEST = "extension.json"   # 拡張の置き場の 1 つの拡張の印: {"module": "...", "attr": "EXTENSION", "path": "."}


def load_dropins(root) -> list[str]:
    """拡張の置き場（C:\\ProgramData\\AtelIer\\extensions\\<名前>\\）の拡張を登録する。
    ほかのアプリのインストーラーは AtelIer の Python に pip で入れられないので、ここへパッケージを置く。
    <名前>（か extension.json の path）を sys.path の後ろに足し、module の attr を読む。返すのは登録した拡張の名前"""
    import importlib
    import json
    from pathlib import Path
    names: list[str] = []
    root = Path(root)
    try:
        if not root.is_dir():
            return names
        folders = [p for p in sorted(root.iterdir()) if not p.name.startswith(HIDDEN)]
    except OSError:   # 置き場を一覧にできなくても本体の窓は開く（起動は Window() の前にここを通る。#526）
        _warn(f"拡張の置き場 {root} を一覧にできませんでした")
        return names
    for folder in folders:
        try:
            if not (folder / MANIFEST).is_file():
                continue
            spec = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
            where = str((folder / spec.get("path", ".")).resolve())
            if where not in sys.path:
                # 後ろに足す。拡張に AtelIer と同じ名前の物（tools/gen の台本など）があっても、AtelIer の物を先に読む
                sys.path.append(where)
            extension = getattr(importlib.import_module(spec["module"]), spec.get("attr", "EXTENSION"))
            if isinstance(extension, type):
                extension = extension()
            if not isinstance(extension, Extension):
                raise TypeError(f"{spec['module']} は name と attach(window) を持っていません")
            register(extension)
            names.append(extension.name)
        except Exception:   # noqa: BLE001  1 つの拡張の失敗で、ほかの拡張と本体を止めない
            _warn(f"拡張の置き場の {folder.name} を読めませんでした")
    return names


def dropin_roots(home, windows: bool | None = None, env=None) -> list:
    """拡張の置き場の一覧。ほかのアプリのインストーラーは決まった置き場 %ProgramData%\\AtelIer\\extensions に置くので、
    ATELIER_HOME で本体の置き場をほかへ向けていても、そこを見る（見ないと導入が成功と出てもメニューに出なかった。#540）。
    本体の置き場（home/extensions）は後ろに置き、同じ名前の拡張は本体の置き場の物を勝たせる（register は後の物で入れ替える）"""
    from pathlib import Path
    if windows is None:
        windows = sys.platform == "win32"
    env = os.environ if env is None else env
    own = Path(home) / "extensions"
    roots = []
    if windows:
        shared = Path(env.get("ProgramData") or "C:\\ProgramData") / "AtelIer" / "extensions"
        if os.path.normcase(str(shared)) != os.path.normcase(str(own)):
            roots.append(shared)
    roots.append(own)
    return roots


def load_all_dropins(home, windows: bool | None = None, env=None) -> list[str]:
    """拡張の置き場をすべて読む。返すのは登録した拡張の名前"""
    names: list[str] = []
    for root in dropin_roots(home, windows, env):
        names += load_dropins(root)
    return names


def attach_all(window) -> None:
    """登録した拡張を、窓に 1 つずつ付ける。窓のメニューと欄を作り終えたあとに呼ぶ"""
    load_bundled()
    for extension in registered():
        try:
            extension.attach(window)
        except Exception:   # noqa: BLE001  拡張が付かなくても、本体の窓は開く
            _warn(f"拡張 {extension.name} を窓に付けられませんでした")
