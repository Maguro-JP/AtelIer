"""描画モデルの置き場を探す。

置き場は共通の模型の置き場（C:\\LLM、LLM_HOME、設定で選んだ所。atelier/files/paths.py の LLM_HOME）の下の draw\\。
gguf\\ や huggingface\\ と同じく、模型の種類ごとに 1 つのフォルダを持つ作法に合わせる。
1 つの描画モデルは draw\\<名前>\\model.json を持つフォルダで、model.json は次の形（試作の取り決め）:

    {"name": "表示の名前", "protocol": 1, "command": ["python", "run.py"], "tools": ["ペン", "鉛筆"]}

command はフォルダの中で動かす命令（相対のパスはフォルダから読む）。標準入力に頼み（JSON）を 1 つ受け、
標準出力に答え（JSON）を 1 つ返す。頼みと答えの形は atelier/dev/draw_advisor.py。
版（protocol）の合わない物は使わずに理由を出す（古い形の回答を今の形と読み違えないため）。
"""
from __future__ import annotations

import json
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

PROTOCOL = 1


@dataclass(frozen=True)
class DrawModel:
    name: str
    folder: Path
    command: tuple[str, ...]
    tools: tuple[str, ...]


def root() -> Path:
    from atelier.files.paths import LLM_HOME
    return LLM_HOME / "draw"


def _command(folder: Path, raw) -> tuple[str, ...]:
    if not isinstance(raw, list) or not raw or not all(isinstance(a, str) and a for a in raw):
        raise ValueError("command は文字の並びにしてください")
    first = raw[0]
    if first in ("python", "python3"):
        first = sys.executable   # 同梱の Python で動かす（利用者の PATH の Python に頼らない）
    elif (folder / first).is_file():
        first = str(folder / first)
    elif shutil.which(first) is None:
        raise ValueError(f"命令が見つかりません: {first}")
    return (first, *(str(folder / a) if (folder / a).is_file() else a for a in raw[1:]))


def find(where: Path | None = None) -> tuple[DrawModel | None, str]:
    """使える描画モデルを 1 つ（名前の順で最初の物）と、使わなかった物の理由を返す。使える物が無ければ (None, 理由)。
    使える物があっても理由を捨てない（新しい版の物を入れたのに、前の物が黙って使われ続ける）"""
    base = where if where is not None else root()
    if not base.is_dir():
        return None, "描画モデルが入っていません"
    found, problems = None, []
    for folder in sorted(p for p in base.iterdir() if p.is_dir()):
        manifest = folder / "model.json"
        if not manifest.is_file():
            continue
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("model.json が辞書ではありません")
            if data.get("protocol") != PROTOCOL:
                raise ValueError(f"版が合いません（protocol {data.get('protocol')!r}、AtelIer は {PROTOCOL}）")
            tools = data.get("tools")
            if not isinstance(tools, list) or not tools or not all(isinstance(t, str) for t in tools):
                raise ValueError("tools（使える道具の名前）がありません")
            model = DrawModel(str(data.get("name") or folder.name), folder, _command(folder, data.get("command")), tuple(tools))
            found = found or model
        except (OSError, ValueError) as e:   # json の読み違いも ValueError
            problems.append(f"{folder.name}: {e}")
    why = "描画モデルを読めません（" + "／".join(problems) + "）" if problems else ""
    if found is not None or why:
        return found, why
    return None, "描画モデルが入っていません"
