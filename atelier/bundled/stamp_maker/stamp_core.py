"""StampMaker の純粋なロジック（標準ライブラリのみ）。

仕様フォーマット: ``stampmaker.stamp.v1``

このモジュールは入出力やネットワークを一切行わない。
検証・正規化・SVG 生成だけを担当する。
"""

from __future__ import annotations

import re
from xml.sax.saxutils import escape

__all__ = ["StampError", "FORMAT", "SHAPES", "BORDERS",
           "validate_spec", "build_svg"]

FORMAT = "stampmaker.stamp.v1"

SHAPES = ("circle", "square")
BORDERS = ("double", "single")

DEFAULTS = {
    "format": FORMAT,
    "text": "",
    "shape": "circle",
    "border": "double",
    "color": "#c73e2c",
    "background": "transparent",
    "size": 512,
}

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

# はんこらしい明朝系フォント（環境に無い場合は serif に落ちる）
FONT_FAMILY = '"Hiragino Mincho ProN", "Yu Mincho", "Noto Serif JP", "MS Mincho", serif'


class StampError(ValueError):
    """仕様が不正な場合に送出されるエラー。"""


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value)


def _require_str(data: dict, key: str, default: str | None = None) -> str:
    value = data.get(key, default)
    if not isinstance(value, str):
        raise StampError(f"{key} は文字列である必要があります")
    return value


def _validate_hex(value: object, key: str) -> str:
    if not isinstance(value, str) or not _HEX_RE.match(value):
        raise StampError(f"{key} は #RRGGBB 形式である必要があります: {value!r}")
    return value.lower()


def validate_spec(data) -> dict:
    """仕様 dict を検証し、正規化した dict を返す。

    欠けている任意項目は既定値で補う。未知のキーは無視する。
    """
    if not isinstance(data, dict):
        raise StampError("仕様はオブジェクトである必要があります")

    # format: あれば一致していること。なければ補う。
    fmt = data.get("format", FORMAT)
    if not isinstance(fmt, str) or fmt != FORMAT:
        raise StampError(f"format は {FORMAT} である必要があります")

    if "text" not in data:
        raise StampError("text は必須です")
    text = data["text"]
    if not isinstance(text, str):
        raise StampError("text は文字列である必要があります")
    text = text.strip()
    if not text:
        raise StampError("text は空にできません")
    if len(text) > 4:
        raise StampError("text は 4 文字以内である必要があります")
    if _has_control_chars(text):
        raise StampError("text に制御文字を含めることはできません")

    shape = _require_str(data, "shape", "circle")
    if shape not in SHAPES:
        raise StampError(f"shape が不明です: {shape!r}")

    border = _require_str(data, "border", "double")
    if border not in BORDERS:
        raise StampError(f"border が不明です: {border!r}")

    color = _validate_hex(data.get("color", "#c73e2c"), "color")

    background = data.get("background", "transparent")
    if isinstance(background, str) and background.lower() == "transparent":
        background = "transparent"
    else:
        background = _validate_hex(background, "background")

    size = data.get("size", 512)
    # bool は int のサブクラスなので先に弾く。float の NaN / inf も弾く。
    if isinstance(size, bool) or not isinstance(size, int):
        raise StampError("size は整数である必要があります")
    if size < 128 or size > 2048:
        raise StampError("size は 128 から 2048 の範囲である必要があります")

    return {
        "format": FORMAT,
        "text": text,
        "shape": shape,
        "border": border,
        "color": color,
        "background": background,
        "size": size,
    }


def _num(value: float) -> str:
    """SVG 用の数値を短く整形する（整数は整数のまま）。"""
    rounded = round(float(value), 2)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def _char_cells(count: int) -> list[tuple[float, float, float]]:
    """文字数に応じた各文字の (中心 x, 中心 y, フォントサイズ) を、
    印面の中心を (0, 0) とする相対座標（印面の一辺を 1 とする割合）で返す。

    はんこの読み順に合わせ、2 文字・3 文字は縦一列、4 文字は
    右列（上→下）→左列（上→下）の 2 列にする。
    """
    if count == 1:
        return [(0.0, 0.0, 0.62)]
    if count == 2:
        return [(0.0, -0.21, 0.40), (0.0, 0.21, 0.40)]
    if count == 3:
        return [(0.0, -0.27, 0.30), (0.0, 0.0, 0.30), (0.0, 0.27, 0.30)]
    if count == 4:
        return [(0.19, -0.19, 0.34), (0.19, 0.19, 0.34),
                (-0.19, -0.19, 0.34), (-0.19, 0.19, 0.34)]
    raise StampError(f"text は 1〜4 文字である必要があります: {count}")


def _border_elements(spec: dict, size: int) -> list[str]:
    """枠の要素を返す。円形は円、角形は角丸の四角。二重なら内側にもう 1 本引く。"""
    color = spec["color"]
    c = size / 2
    outer_w = size * 0.045
    inner_w = size * 0.02
    parts: list[str] = []
    if spec["shape"] == "circle":
        r_out = size * 0.46
        parts.append(
            f'<circle cx="{_num(c)}" cy="{_num(c)}" r="{_num(r_out)}" '
            f'fill="none" stroke="{color}" stroke-width="{_num(outer_w)}"/>')
        if spec["border"] == "double":
            r_in = size * 0.375
            parts.append(
                f'<circle cx="{_num(c)}" cy="{_num(c)}" r="{_num(r_in)}" '
                f'fill="none" stroke="{color}" stroke-width="{_num(inner_w)}"/>')
    else:  # square
        pad = size * 0.04
        rx = size * 0.06
        parts.append(
            f'<rect x="{_num(pad)}" y="{_num(pad)}" '
            f'width="{_num(size - 2 * pad)}" height="{_num(size - 2 * pad)}" '
            f'rx="{_num(rx)}" fill="none" stroke="{color}" '
            f'stroke-width="{_num(outer_w)}"/>')
        if spec["border"] == "double":
            pad2 = size * 0.115
            parts.append(
                f'<rect x="{_num(pad2)}" y="{_num(pad2)}" '
                f'width="{_num(size - 2 * pad2)}" height="{_num(size - 2 * pad2)}" '
                f'rx="{_num(rx * 0.7)}" fill="none" stroke="{color}" '
                f'stroke-width="{_num(inner_w)}"/>')
    return parts


def build_svg(spec) -> str:
    """正規化済み（または未検証の）仕様から SVG 文字列を生成する。

    テキストは XML エスケープする。script 要素やイベントハンドラは
    一切出力しない。
    """
    s = validate_spec(spec)
    size = s["size"]
    c = size / 2

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 {size} {size}" role="img">'
    ]
    if s["background"] != "transparent":
        parts.append(f'<rect width="{size}" height="{size}" fill="{s["background"]}"/>')

    parts.extend(_border_elements(s, size))

    # 文字の置ける範囲は内枠の内側。円形は内円に収まるよう少し小さくする。
    span = size * (0.66 if s["shape"] == "circle" else 0.72)
    for ch, (fx, fy, ff) in zip(s["text"], _char_cells(len(s["text"]))):
        x = c + fx * span
        y = c + fy * span
        parts.append(
            f'<text x="{_num(x)}" y="{_num(y)}" text-anchor="middle" '
            f'dominant-baseline="central" font-family=\'{FONT_FAMILY}\' '
            f'font-size="{_num(ff * span)}" font-weight="700" '
            f'fill="{s["color"]}">{escape(ch)}</text>')

    parts.append("</svg>")
    return "".join(parts)
