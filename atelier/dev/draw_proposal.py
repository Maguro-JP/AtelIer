"""描画モデルと言語モデルの回答を、道具の提案（一筆）・保留・助言に読み分ける。

回答はそのまま信じない。形の崩れた回答、頼んだ状態と違う識別子、使えない道具は「不正」として扱い、
黙って直したり別の解釈で描いたりしない（間違った一筆を描くより、描かずに理由を出す方が戻しやすい）。
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field

STROKE, HOLD, ADVICE = "stroke", "hold", "advice"
DRAW_MODEL, WORDS_MODEL = "描画モデル使用", "言語モデルによる補助"


class BadReply(ValueError):
    """回答が決めた形になっていない"""


@dataclass
class Proposal:
    kind: str                      # STROKE（採用できる一筆）・HOLD（保留）・ADVICE（言語モデルの助言。描かない）
    source: str                    # DRAW_MODEL か WORDS_MODEL
    state_id: str
    reason: str = ""               # 保留の理由、助言の文
    points: list[tuple[float, float]] = field(default_factory=list)
    pressures: list[float] | None = None
    size: int = 0
    color: str = ""
    brush: str = ""

    def stroke(self) -> dict:
        return {"points": [list(p) for p in self.points], "pressures": self.pressures, "size": self.size,
                "color": self.color, "brush": self.brush}


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _color(value) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise BadReply(f"色は #rrggbb で返してください: {value!r}")
    return value.lower()


def _tool(value, tools: list[str]) -> str:
    if value not in tools:
        raise BadReply(f"使えない道具です: {value!r}（選べる道具: {'、'.join(tools)}）")
    return value


def _size(value) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 500:
        raise BadReply(f"太さは 1〜500 の整数で返してください: {value!r}")
    return value


def from_draw_model(reply, state: str, tools: list[str]) -> Proposal:
    """描画モデルの回答（JSON の辞書）を読む"""
    if not isinstance(reply, dict):
        raise BadReply("回答が JSON の辞書ではありません")
    if reply.get("state_id") != state:
        raise BadReply("回答の状態の識別子が、渡した絵と合いません")
    kind = reply.get("kind")
    if kind == HOLD:
        return Proposal(HOLD, DRAW_MODEL, state, reason=str(reply.get("reason") or "理由の書かれていない保留"))
    if kind != STROKE:
        raise BadReply(f"kind は stroke か hold にしてください: {kind!r}")
    stroke = reply.get("stroke")
    if not isinstance(stroke, dict):
        raise BadReply("stroke がありません")
    points = stroke.get("points")
    if not isinstance(points, list) or not 1 <= len(points) <= 4096:
        raise BadReply("points は 1〜4096 個の [x, y] にしてください")
    parsed = []
    for i, p in enumerate(points):
        if not isinstance(p, (list, tuple)) or len(p) != 2 or not all(_number(v) for v in p):
            raise BadReply(f"{i + 1} 個目の点が [x, y] の数ではありません")
        parsed.append((float(p[0]), float(p[1])))
    pressures = stroke.get("pressures")
    if pressures is not None:
        if (not isinstance(pressures, list) or len(pressures) != len(parsed)
                or not all(_number(v) and 0 <= v <= 1 for v in pressures)):
            raise BadReply("pressures は点と同じ数の 0〜1 の数にしてください")
        pressures = [float(v) for v in pressures]
    return Proposal(STROKE, DRAW_MODEL, state, points=parsed, pressures=pressures, size=_size(stroke.get("size")),
                    color=_color(stroke.get("color")), brush=_tool(stroke.get("brush"), tools))


def from_words(text: str, state: str, tools: list[str]) -> Proposal:
    """言語モデルの答え（文の中の JSON）を読む。言語モデルは絵を見ていないので、一筆にはしない。
    座標を返してきても裏付けが無いので、その分は保留として理由に書く"""
    found = re.search(r"\{.*\}", text or "", re.S)
    if not found:
        raise BadReply("答えに JSON がありません")
    try:
        data = json.loads(found.group(0))
    except json.JSONDecodeError as e:
        raise BadReply(f"答えの JSON が読めません: {e.msg}") from e
    if not isinstance(data, dict):
        raise BadReply("答えが JSON の辞書ではありません")
    if data.get("hold"):
        return Proposal(HOLD, WORDS_MODEL, state, reason=str(data.get("hold")))
    note = str(data.get("note") or "").strip()
    if not note:
        raise BadReply("note（次の操作の説明）がありません")
    advice = Proposal(ADVICE, WORDS_MODEL, state, reason=note, size=_size(data.get("size")),
                      color=_color(data.get("color")), brush=_tool(data.get("brush"), tools))
    if any(k in data for k in ("points", "x", "y", "coordinates")):
        advice.reason += "\n座標は保留しました（言語モデルは絵を見ていないので、座標に裏付けがありません）"
    return advice
