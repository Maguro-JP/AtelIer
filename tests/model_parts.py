"""描く部品（torch、diffusers）の無い機械でも、偽の描き手で流す試験を流せるようにする。

窓・欄・赤ペン・レイヤー・言葉の試験の多くは、偽の描き手で流すので本物の部品を使わない。それでもアプリは、描く前や加工の入り口で
部品が置いてあるかを見て（importlib.util.find_spec）、無ければ止まる（製品として正しい止まり方）。部品を入れない機械
（Actions の regression、手元の Linux）ではその止まり方だけで試験が落ちるので、前はファイルごと飛ばしていて
（tests/needs_models.txt）、これらの試験は変更を確かめる所のどこでも流れていなかった。

本物の部品が無いときだけ、中身の無い torch と diffusers（tests/stubs）を読み込みの道の最後に足す。部品の有無を見る所は
「ある」と答え、部品の中身を使う所は AttributeError や ImportError で落ちる。中身を使う試験にだけ needs_real を付けて飛ばす
（本物の部品を入れた機械では流れる）。アプリの確かめは変えない。

使い方（試験のファイルに書く。そのファイルの試験を流す間だけ効き、終わったら外す。部品を借りるだけのほかのファイルには効かない）:

    def setUpModule():
        model_parts.assume_installed()

このファイルは標準の部品だけで書く（scripts/run_tests.py が、tests の一式を読み込まずにこのファイルだけを読む）。
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
import unittest
from pathlib import Path

STUBS = Path(__file__).resolve().parent / "stubs"
NAMES = ("torch", "diffusers")


def real(name: str) -> bool:
    """本物の部品が読み込みの道にあるか。空の部品（tests/stubs）は数えない。部品は読み込まずに、置き場だけを見る"""
    try:
        spec = importlib.util.find_spec(name)
    except (ImportError, ValueError):   # 名前だけの部品を sys.modules に置いた試験の中（__spec__ が無い）
        return False
    if spec is None or not spec.origin:
        return False
    return STUBS not in Path(spec.origin).resolve().parents


def have_real() -> bool:
    return all(real(name) for name in NAMES)


# 本物の torch・diffusers の中身を使う試験に付ける。空の部品では流せないので、本物を入れた機械でだけ流す
needs_real = unittest.skipUnless(have_real(), "本物の torch と diffusers が要る（空の部品では流せない。tests/model_parts.py）")


def _remove() -> None:
    while str(STUBS) in sys.path:
        sys.path.remove(str(STUBS))
    for name, mod in list(sys.modules.items()):
        if name.split(".")[0] in NAMES and STUBS in Path(getattr(mod, "__file__", None) or "/").resolve().parents:
            del sys.modules[name]
    importlib.invalidate_caches()


def assume_installed() -> None:
    """setUpModule から呼ぶ。本物の部品が無ければ、空の部品を読み込みの道の最後に足して、部品が置いてあることにする。
    本物があれば何もしない（最後に足すので、片方だけ本物がある機械でも本物を隠さない）。そのファイルの試験が終わったら外す"""
    if have_real() or str(STUBS) in sys.path:
        return
    sys.path.append(str(STUBS))
    importlib.invalidate_caches()
    unittest.addModuleCleanup(_remove)
