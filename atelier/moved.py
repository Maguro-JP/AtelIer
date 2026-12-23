"""置き場を移した部品を、前の名前でも読めるようにする。

分野ごとの部品は atelier/ai・atelier/qc から atelier/person などへ移した。先に入っている拡張は前の名前（atelier.qc.hand_check など）で
読むので、同じ物をそのまま返す。写しを作らないので、どちらの名前で読んでも控え（読んだ模型など）は 1 つ。
"""
from __future__ import annotations

import importlib
import sys
from importlib.machinery import ModuleSpec

from atelier.specialties import FIELDS

_QC = ("body_check", "hand_check", "sanity")   # 前の置き場が atelier/qc だった物。ほかは atelier/ai
_NEW = ("atari_body",)                         # 移すときに切り出した物。前の名前は無い
MOVED = {f"atelier.{'qc' if m in _QC else 'ai'}.{m}": f"atelier.{field}.{m}" for field, spec in FIELDS.items() for m in spec.modules if m not in _NEW}


class _Moved:
    def find_spec(self, name, path=None, target=None):
        return ModuleSpec(name, self) if name in MOVED else None

    def create_module(self, spec):
        module = importlib.import_module(MOVED[spec.name])
        spec.loader_state = module.__spec__   # 読み込みの仕組みが、このあと __spec__ を前の名前の物に替える
        return module

    def exec_module(self, module):
        module.__spec__ = module.__spec__.loader_state


def install() -> None:
    if not any(isinstance(f, _Moved) for f in sys.meta_path):
        sys.meta_path.insert(0, _Moved())
