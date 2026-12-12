"""精度優先（Pro）を偽の模型で最後まで流す試験のための「止める」。

偽の模型の絵は、Pro の検品（線の途切れ、色の散りなど）を通らない。全部の工程が済んでも検品を通っていなければ、
Pro は直しの工程を足して続け、止めのボタンでしか終わらない（atelier/ai/phases.py の again、tests/test_no_step_cap.py）。
工程の並びや記録を確かめる試験は、直しの工程を足し始めた所で利用者と同じく「止める」を押し、
止めた所までの記録（phases.json と progress.json）を返り値の代わりに読む"""
from __future__ import annotations

import json
import re
from pathlib import Path

from PIL import Image

from atelier.ai import phases

EXTENDED = "直しの工程を足して続けます"   # again が直しの工程を足すときの知らせ
REAL_DRAW = phases.draw   # 試験が phases.draw を差し替えて、そこからこれを呼んでも回り込まないように、読み込んだ時の物を使う
BACK = re.compile(r"の検品で崩れを見つけたので「(.+?)」へ戻り")   # recover_phase が工程へ戻るときの知らせ


def draw(painter, prompt, seed, size, keep, say=None, backs_to_stop=None, **kw) -> dict:
    """phases.draw と同じ引数で描く。検品を通って返ればその返り値を、直しの工程を足し始めたら（backs_to_stop があれば、
    同じ工程へ戻る直しがその回数に届いたときも）止めて、止めた所までの記録を返す（"stopped": True。"phases" は工程ごとの最後の記録、"image" は最後に描けた工程の絵）"""
    keep = Path(keep)
    backs: dict = {}
    extended = []

    def hear(message):
        if say is not None:
            say(message)
        back = BACK.search(message)
        if back:
            backs[back.group(1)] = backs.get(back.group(1), 0) + 1
        if EXTENDED in message:
            extended.append(True)
            painter.stop = True   # 利用者が「止める」を押した
        if back and backs_to_stop is not None and backs[back.group(1)] >= backs_to_stop:
            painter.stop = True   # 利用者が「止める」を押した

    try:
        return REAL_DRAW(painter, prompt, seed, size, keep, say=hear, **kw)
    except Exception as e:   # noqa: BLE001  止めのボタンで止まった（Stopped）ときだけ記録を読む
        if type(e).__name__ != "Stopped":
            raise
    finally:
        painter.stop = False
    rec = json.loads((keep / "phases.json").read_text(encoding="utf-8"))
    progress = json.loads((keep / "progress.json").read_text(encoding="utf-8"))
    last = {}
    for row in rec["history"]:
        last[row["phase"]] = row
    order = [row["phase"] for row in rec["history"]]
    rows = [last[name] for name in dict.fromkeys(order)]
    image = Image.open(progress["image"]).convert("RGB") if progress.get("image") else None
    # 戻った回数（backs）は、止める前に直しの工程を足した 1 回（again が工程へ戻った分）を数えない
    # 工程の並びも、足し始めた直しの工程（まだ済んでいない todo）を外し、足す前の並びにする
    backs = max(0, rec.get("backs", 0) - len(extended))
    plan = [s for s in rec["plan"] if s.get("status") != "todo"]
    return {**rec, "backs": backs, "plan": plan, "phases": rows, "image": image, "complete": False, "checked": False, "asked": None, "stopped": True}
