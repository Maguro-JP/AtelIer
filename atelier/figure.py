"""人物・キャラクターと服を描く部品の口。拡張が、人物の部品をより正確な物に替えるための入口。

AtelIer は道具の本体で、人物（目・口・手・髪・骨組み・検品）の描き方を育てるのは CharacterDesigner、服は FashionDesigner の
拡張の役目。ここに載せた部品（目・髪・手・骨格・
アタリ・線など）は、拡張が入っていれば拡張の物で、入っていなければ本体の物で動く。本体の部品は、拡張の無い人の絵が
悪くならないための土台として残す。人物の描き方の改善は、ここではなく拡張の側に足す。

拡張は `figure_parts()` で {部品の名前: 関数} を返す（atelier/extensions.py の register が渡す）。関数の形は
`fn(base, *args, **kwargs)` で、base は本体の部品。本体の結果を直して返しても、まるごと置き換えてもよい。
返す物の形は本体の部品と同じにする。
"""
from __future__ import annotations

import functools
import importlib
import sys
import threading
import traceback

API = 1   # 口の版。部品の名前や返す物の形を変えたら上げる
# 部品の名前 → その部品のあるモジュール。名前は「モジュール.関数」。拡張が当てにしてよいのは、ここに載せた物だけ
PARTS = {
    "body_frame.measure": "atelier.ai.body_frame",         # 体の骨格を測る
    "figure_guess.points": "atelier.ai.figure_guess",      # 体の点の見当
    "atari_strokes.strokes": "atelier.ai.atari_strokes",   # アタリの線
    "eye_fit.measure": "atelier.ai.eye_fit",               # 目の形を測る
    "eye_strokes.find": "atelier.ai.eye_strokes",          # 目の場所と形を見つける
    "eye_strokes.strokes":       "atelier.ai.eye_strokes",    # 目の線の引き方（まぶた・まつ毛・瞳・光の順、太さ、筆圧）
    "eye_strokes.lash_paths":    "atelier.ai.eye_strokes",    # まつ毛の束の形
    "eye_strokes.iris_path":     "atelier.ai.eye_strokes",    # 瞳の輪郭の形
    "eye_strokes.paint_roles":   "atelier.ai.eye_strokes",    # 目の塗り分け（白目・瞳・瞳孔・光）
    "hair_strokes.mask": "atelier.ai.hair_strokes",        # 髪の範囲
    "bangs_lines.place": "atelier.ai.bangs_lines",         # 前髪の線
    "figure_ink.paths": "atelier.ai.figure_ink",           # 人物の線をなぞる
    "trace_lines.closer": "atelier.ai.trace_lines",        # 小さい顔と手を拡大してなぞる
    "trace_lines.face_lines": "atelier.ai.trace_lines",    # 顔の線
    "rough_strokes.face_marks":  "atelier.ai.rough_strokes",  # 描き込みラフの目・眉・鼻・口の線
    "trace_lines.mouth_lines":   "atelier.ai.trace_lines",    # 口の線
    "atari_strokes.finger_lines": "atelier.ai.atari_strokes",  # アタリの指の骨の線
    "hand_check.finger_points":  "atelier.qc.hand_check",     # 手の関節の点を測る
    "phases.fix_words":          "atelier.ai.phases",         # 手・足・顔を描き直すときに模型へ渡す言葉
    "hand_check.check": "atelier.qc.hand_check",           # 手・足・顔の検品
    "sanity.check": "atelier.qc.sanity",                   # 体のつじつまの検品
    # 服（FashionDesigner の拡張が育てる）
    "phase_tools.wear_mask":     "atelier.ai.phase_tools",    # 服・髪・持ち物を描いてよい範囲
    "garment_finish.resolve":    "atelier.ai.garment_finish", # 服の色を直してよい範囲
    "garment_finish.correct":    "atelier.ai.garment_finish", # 服の色の直し方
}

_given: dict[str, tuple[str, object]] = {}    # 部品の名前 → (拡張の名前, 関数)
_labels: dict[str, str] = {}                  # 拡張の名前 → 知らせに出す名前（版つき）
_troubles: list[str] = []                     # 拡張の部品が落ちて、本体の部品で続けた記録
_lock = threading.Lock()


def part(name: str):
    """本体の人物の部品に付ける印。呼ばれたときに、拡張の部品があればそれを、無ければ本体の物を使う"""
    if name not in PARTS:
        raise KeyError(f"{name} は atelier/figure.py の PARTS に無い")

    def wrap(base):
        @functools.wraps(base)
        def call(*args, **kwargs):
            owner = _given.get(name)
            if owner is None:
                return base(*args, **kwargs)
            try:
                return owner[1](base, *args, **kwargs)
            except Exception as e:   # noqa: BLE001  拡張の不具合で、描いている絵を止めない
                if _is_stop(e):
                    raise   # 利用者が止めた合図は、不具合ではない
                _note(owner[0], name, e)
                return base(*args, **kwargs)
        call.figure_part = name
        return call
    return wrap


def _is_stop(error) -> bool:
    engine = sys.modules.get("atelier.ai.engine")   # 読まれていなければ、止める合図も出ない
    return engine is not None and isinstance(error, engine.Stopped)


def _note(owner: str, name: str, error) -> None:
    text = f"{_labels.get(owner, owner)} の {name} が使えなかったので、本体の部品で続けました（{type(error).__name__}: {error}）"
    with _lock:
        if text in _troubles:
            return   # 1 枚の絵で何百回も呼ぶ部品がある。同じ訳は 1 回だけ出す
        _troubles.append(text)
    print(f"[figure] {text}\n{traceback.format_exc()}", file=sys.stderr)


def provide(owner: str, parts: dict, label: str = "") -> list[str]:
    """拡張 owner の部品を入れる。返すのは入れた部品の名前。前に入れた owner の部品は入れ替える。
    知らない名前（新しい拡張と古い本体の組）は入れずに知らせる。残りの部品は使える"""
    withdraw(owner)
    taken = []
    for name, fn in parts.items():
        if name not in PARTS or not callable(fn):
            print(f"[figure] {label or owner} の部品 {name} は、この版の AtelIer では使えません", file=sys.stderr)
            continue
        _given[name] = (owner, fn)
        taken.append(name)
    if taken:
        _labels[owner] = label or owner
    return taken


def withdraw(owner: str) -> None:
    """拡張 owner の部品を外し、本体の部品に戻す"""
    for name in [n for n, (who, _fn) in _given.items() if who == owner]:
        del _given[name]
    _labels.pop(owner, None)


def in_use() -> dict[str, str]:
    """いま拡張の物で動く部品: 部品の名前 → 拡張の名前（版つき）"""
    return {name: _labels.get(who, who) for name, (who, _fn) in _given.items()}


def summary() -> str:
    """描き始めに出す知らせ。拡張の部品が無ければ空"""
    used = in_use()
    if not used:
        return ""
    return "人物が写る絵は、" + "・".join(f"{who} の部品 {list(used.values()).count(who)} 個" for who in sorted(set(used.values()))) + "を使って描きます"


def troubles() -> tuple[str, ...]:
    return tuple(_troubles)


def base_of(name: str):
    """本体の部品そのもの（拡張の物を通さない）。拡張の試験と、前と後の比べに使う"""
    module, attr = PARTS[name], name.split(".", 1)[1]
    return getattr(importlib.import_module(module), attr).__wrapped__
