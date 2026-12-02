"""拡張の登録口。本体（atelier/）に、外の部品がメニュー・モード・欄・ファイルの種類を足すための入口。

本体は拡張の中身を知らない。拡張は `name` と `attach(window)` を持つ物で、窓ができたあとに 1 回ずつ呼ばれ、
窓の公開している口（メニューバーと `menu_extension_anchor`、`file_menu` と `file_extension_anchor`、`studio_hooks`、
`expression_sources`、`add_mode`、ライブラリーの欄の `tabs` と `refresh_hooks`）に自分の物を足す。
上のメニューは `add_menu` で本体の決めた置き場に入れ、項目を押したときの関数は `guard` で包む。
依存の向きは「拡張 → 本体」だけにする。本体が拡張を読むと、拡張を別のリポジトリへ移せなくなる。

拡張の入り方は 3 つ。同梱（`BUNDLED`、atelier/bundled/）、拡張の置き場（`load_dropins`）、entry points の
`atelier.extensions` の組（`load_entry_points`）。キャラクターデザインは CharacterDesigner のリポジトリの
`character_designer` パッケージで、entry points で入る。
"""
from __future__ import annotations

import os
import sys
import traceback
from typing import Protocol, runtime_checkable

GROUP = "atelier.extensions"                       # entry points の組の名前
NO_BUNDLED_ENV = "ATELIER_NO_BUNDLED_EXTENSIONS"   # 1 にすると同梱の拡張を読まない（本体だけで動くかを確かめる）
# 同梱の拡張（モジュールの名前を文字で持つ）。Designer 家族の 6 つを atelier/bundled/ に核まで入れて同梱する
# （各パッケージは自己完結し、本体は名前で読むだけ。中身は知らない）。
# キャラクターデザインは CharacterDesigner へ移り、entry points で入る（同梱にはしない）。
BUNDLED: tuple[str, ...] = (
    "atelier.bundled.logo_designer.extension",
    "atelier.bundled.emblem_designer.extension",
    "atelier.bundled.stamp_maker.extension",
    "atelier.bundled.designer3d.extension",
    "atelier.bundled.fashion_designer.extension",
    "atelier.bundled.virtual_designer.extension",
)


@runtime_checkable
class Extension(Protocol):
    """拡張の形。`unload()` を持っていれば、登録を外すときに呼ぶ（モードなど、窓の外に足した物を戻すため）。
    `words`（日本語 → 英語の dict）を持っていれば、付ける前に言葉の表（atelier/ui/i18n.py）へ足す"""

    name: str

    def attach(self, window) -> None: ...


_registered: list[Extension] = []
_bundled_loaded = False
_failures: list[tuple[str, str]] = []   # まだ窓に知らせていない失敗（誰が、何が起きたか）


def take_failures() -> list[tuple[str, str]]:
    """知らせ待ちの失敗を渡して空にする（同じ失敗を窓を開くたびに繰り返し知らせない）"""
    out = list(_failures)
    _failures.clear()
    return out


def _reason(e: BaseException) -> str:
    text = str(e).strip()
    return f"{type(e).__name__}: {text}" if text else type(e).__name__


def _warn(what: str, who: str | None = None) -> None:
    """拡張 1 つの失敗で本体を止めない。理由は捨てずに stderr へ出す。
    who を渡した失敗は、次に付ける窓の知らせにも出す。Windows の pythonw.exe では stderr は記録のファイル
    （atelier.log）にしか行かず、利用者からはメニューが無いようにしか見えなかったため"""
    print(f"[extensions] {what}\n{traceback.format_exc()}", file=sys.stderr)
    if who is not None:
        # 窓には誰の失敗かと理由だけを出す（モジュールの道のような細目は stderr の側に残す）
        e = sys.exc_info()[1]
        _failures.append((who, f"{who}（{_reason(e)}）" if e is not None else who))


def _tell(window) -> None:
    """溜めた失敗を、窓の知らせで 1 回だけ出す（本体と CharacterDesigner の知らせと同じ形）"""
    failed = take_failures()
    notify = getattr(window, "notify", None)
    if not failed or not callable(notify):
        return
    try:
        notify("使えない拡張があります", "error", "\n".join(how for _who, how in failed))
    except Exception:   # noqa: BLE001  知らせが出せなくても窓は開く。理由は stderr に残す
        _warn("拡張の失敗を窓に知らせられませんでした")


def register(extension: Extension) -> None:
    """拡張を足す。同じ名前の拡張があれば、その位置のまま入れ替える（同梱と entry points の両方から同じ物が来ても
    2 回付けない。製品を入れて同梱と入れ替わっても、メニューの並びの位置を変えない）"""
    same = [i for i, e in enumerate(_registered) if e is extension or e.name == extension.name]
    if not same:
        _registered.append(extension)
        return
    _registered[same[0]] = extension
    for i in reversed(same[1:]):
        del _registered[i]


def unregister(extension: Extension) -> None:
    """拡張を外す。次に作る窓から付かない。すでに開いている窓からは外さない"""
    if extension in _registered:
        _registered.remove(extension)
        unload = getattr(extension, "unload", None)
        if callable(unload):
            try:
                unload()
            except Exception:   # noqa: BLE001  登録からは外れているので、続けて外す処理（片付けなど）を止めない
                _warn(f"拡張 {extension.name} を外すときに失敗しました")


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
        who = module.split(".")[-2] if "." in module else module
        try:
            extension = importlib.import_module(module).EXTENSION
            if not isinstance(extension, Extension):
                raise TypeError(f"{module} は name と attach(window) を持っていません")
            register(extension)
        except ModuleNotFoundError as e:
            if _is_missing(module, e.name):
                continue   # 同梱の拡張が無い配り方（本体だけ）でも動く
            # 拡張の中の import の失敗（部品が無い、書き間違い）は、黙って捨てるとメニューが消えるだけになる
            _warn(f"同梱の拡張 {module} を読めませんでした", who)
        except Exception:   # noqa: BLE001
            _warn(f"同梱の拡張 {module} を読めませんでした", who)


def _is_missing(module: str, missing: str | None) -> bool:
    """無かったのが同梱のモジュールそのもの（かその親）なら True。拡張の中で読んだ別の物なら False"""
    if not missing:
        return False
    return module == missing or module.startswith(missing + ".")


def load_entry_points() -> list[str]:
    """入っているパッケージの拡張（entry points）を登録する。返すのは登録した拡張の名前"""
    from importlib.metadata import entry_points
    names = []
    try:
        found = list(entry_points(group=GROUP))
    except Exception:   # noqa: BLE001  パッケージの情報が壊れていても起動は続ける
        _warn("拡張の一覧を読めませんでした", "entry points")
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
            _warn(f"拡張 {point.name} を読めませんでした", point.name)
    return names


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
    if not root.is_dir():
        return names
    for folder in sorted(p for p in root.iterdir() if (p / MANIFEST).is_file()):
        added = None
        try:
            # utf-8-sig: Windows のメモ帳や PowerShell 5.1 で書くと頭に BOM が付き、utf-8 では JSON として読めなかった
            spec = json.loads((folder / MANIFEST).read_text(encoding="utf-8-sig"))
            where = str((folder / spec.get("path", ".")).resolve())
            if where not in sys.path:
                # 後ろに足す。拡張に AtelIer と同じ名前の物（tools/gen の台本など）があっても、AtelIer の物を先に読む
                sys.path.append(where)
                added = where
            module = importlib.import_module(spec["module"])
            # 2 つのフォルダーが同じモジュールの名前（atelier_extension など）を使うと、import は sys.modules に残った
            # 1 つ目を返し、2 つ目の拡張は黙って消えた。読んだ物がこのフォルダーの中の物かを確かめる
            source = getattr(module, "__file__", None) or next(iter(getattr(module, "__path__", ())), None)
            if source is None or not Path(source).resolve().is_relative_to(Path(where)):
                raise ImportError(f"{spec['module']} は別の拡張が先に使っているモジュールの名前です。"
                                  "拡張ごとに別のモジュールの名前にしてください")
            extension = getattr(module, spec.get("attr", "EXTENSION"))
            if isinstance(extension, type):
                extension = extension()
            if not isinstance(extension, Extension):
                raise TypeError(f"{spec['module']} は name と attach(window) を持っていません")
            register(extension)
            names.append(extension.name)
        except Exception:   # noqa: BLE001  1 つの拡張の失敗で、ほかの拡張と本体を止めない
            if added is not None and added in sys.path:
                sys.path.remove(added)   # 読めなかった拡張の道を、起動の間ずっと残さない
            _warn(f"拡張の置き場の {folder.name} を読めませんでした", folder.name)
    return names


def add_menu(window, menu) -> None:
    """拡張の上のメニューを、本体の決めた置き場（窓の menu_extension_anchor の前）に入れる。
    addMenu で足すと「ヘルプ」の後ろに並び、どれが本体の物か分からなくなった。同じ印の前に順に入れるので、拡張どうしは
    付けた順（同梱は BUNDLED の順）に並ぶ。項目のツールチップも見えるようにする（QMenu の既定では出ない）"""
    menu.setToolTipsVisible(True)
    anchor = getattr(window, "menu_extension_anchor", None)
    if anchor is None and getattr(window, "logo_menu", None) is not None:
        anchor = window.logo_menu.menuAction()
    if anchor is not None:
        window.menuBar().insertMenu(anchor, menu)
    else:
        window.menuBar().addMenu(menu)


def guard(window, label: str, fn):
    """拡張の項目（triggered）やボタン（clicked）に渡す関数を包む。Qt のスロットの中の例外は attach_all では拾えず、
    crash.log に書かれるだけで、押しても何も起きないように見えた。失敗は stderr に残し、窓の知らせにも出す"""
    def run(*_args):
        try:
            return fn()
        except Exception as e:   # noqa: BLE001  1 つの項目の失敗で窓を止めない
            print(f"[extensions] 「{label}」で失敗しました\n{traceback.format_exc()}", file=sys.stderr)
            notify = getattr(window, "notify", None)
            if callable(notify):
                try:
                    notify(f"「{label.rstrip('…')}」ができませんでした", "error", _reason(e))
                except Exception:   # noqa: BLE001  知らせが出せなくても、例外をスロットの外へ出さない
                    print(f"[extensions] 「{label}」の失敗を窓に知らせられませんでした\n{traceback.format_exc()}",
                          file=sys.stderr)
            return None
    return run


def attach_all(window) -> None:
    """登録した拡張を、窓に 1 つずつ付ける。窓のメニューと欄を作り終えたあとに呼ぶ。
    読めなかった拡張と付けられなかった拡張は、付け終えたあとに窓の知らせで 1 回だけ出す"""
    load_bundled()
    for extension in registered():
        try:
            words = getattr(extension, "words", None)
            if words:
                from atelier.ui import i18n
                i18n.add_words(words)   # メニューの言葉の引き換えは付けたあとに行うので、付ける前に表へ足す
            extension.attach(window)
        except Exception:   # noqa: BLE001  拡張が付かなくても、本体の窓は開く
            _warn(f"拡張 {extension.name} を窓に付けられませんでした", extension.name)
    _tell(window)
