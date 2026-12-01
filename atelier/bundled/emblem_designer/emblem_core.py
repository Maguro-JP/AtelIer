"""Pure emblem (crest/badge) generation for EmblemDesigner.

An emblem is a heraldic badge: a crest form (shield, crest, badge,
laurel or star) carrying initials, with an optional motto on a ribbon.
The first release builds a single valid SVG from one emblem spec. It is
not an AI image generator and it does not embed fonts: the SVG uses
system fonts, so the exact glyph rendering depends on the viewer.

No third-party runtime dependency is required.
"""
from __future__ import annotations

import math
import re
from typing import Any
from xml.sax.saxutils import escape as _escape

FORMAT = "emblemdesigner.emblem.v1"

CRESTS = ("shield", "crest", "circle-badge", "laurel", "star")
STYLES = ("classic", "modern", "minimal", "vintage")
LAYOUTS = ("crest-top", "crest-left", "crest-only", "text-only")

_DEFAULTS = {
    "motto": "",
    "crest": "shield",
    "style": "classic",
    "primary": "#132c45",
    "accent": "#c9a227",
    "text_color": "#17212b",
    "background": "#ffffff",
    "layout": "crest-top",
    "size": 512,
}

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class EmblemError(ValueError):
    """Raised when an emblem spec cannot safely be turned into an SVG."""


def _check_text(value: Any, field: str, max_len: int, required: bool) -> str:
    if not isinstance(value, str):
        raise EmblemError(f"{field} must be a string")
    text = value.strip()
    if required and not text:
        raise EmblemError(f"{field} must not be empty")
    if len(text) > max_len:
        raise EmblemError(f"{field} must be at most {max_len} characters")
    if _CONTROL_RE.search(text):
        raise EmblemError(f"{field} must not contain control characters")
    return text


def _check_hex(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _HEX_RE.match(value):
        raise EmblemError(f"{field} must be a #RRGGBB colour")
    return value.lower()


def _check_size(value: Any) -> int:
    if isinstance(value, bool):
        raise EmblemError("size must be an integer")
    if isinstance(value, float):
        if not value.is_integer():
            raise EmblemError("size must be an integer")
        value = int(value)
    if not isinstance(value, int):
        raise EmblemError("size must be an integer")
    if value < 128 or value > 2048:
        raise EmblemError("size must be between 128 and 2048")
    return value


def validate_spec(data: Any) -> dict:
    """Validate a raw emblem spec and return a normalised copy."""
    if not isinstance(data, dict):
        raise EmblemError("emblem spec must be an object")
    if "format" in data and data["format"] != FORMAT:
        raise EmblemError(f"format must be {FORMAT}")
    spec: dict = {"format": FORMAT}
    spec["name"] = _check_text(data.get("name"), "name", 30, required=True)
    spec["motto"] = _check_text(data.get("motto", ""), "motto", 60, required=False)
    for field, allowed in (
        ("crest", CRESTS),
        ("style", STYLES),
        ("layout", LAYOUTS),
    ):
        value = data.get(field, _DEFAULTS[field])
        if value not in allowed:
            raise EmblemError(f"{field} must be one of {', '.join(allowed)}")
        spec[field] = value
    for field in ("primary", "accent", "text_color"):
        spec[field] = _check_hex(data.get(field, _DEFAULTS[field]), field)
    background = data.get("background", _DEFAULTS["background"])
    if isinstance(background, str) and background.lower() == "transparent":
        spec["background"] = "transparent"
    else:
        spec["background"] = _check_hex(background, "background")
    spec["size"] = _check_size(data.get("size", _DEFAULTS["size"]))
    return spec


def initials(name: str) -> str:
    """Return 1-2 initials for a name.

    Latin names use the first letters of the first two words
    (``Maguro JP`` -> ``MJ``). Non-Latin names fall back to the
    first character (``将史`` -> ``将``).
    """
    words = str(name).strip().split()
    if not words:
        return ""
    latin = [w[0].upper() for w in words if w and w[0].isalpha() and w[0].isascii()]
    if len(latin) >= 2:
        return latin[0] + latin[1]
    if latin:
        return latin[0]
    return words[0][0]


def _fmt(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _star_points(cx: float, cy: float, outer: float, inner: float) -> str:
    points = []
    for i in range(10):
        radius = outer if i % 2 == 0 else inner
        angle = -math.pi / 2 + i * math.pi / 5
        points.append(f"{_fmt(cx + radius * math.cos(angle))},{_fmt(cy + radius * math.sin(angle))}")
    return " ".join(points)


def _polygon_points(cx: float, cy: float, radius: float, sides: int, rotation: float = -math.pi / 2) -> str:
    points = []
    for i in range(sides):
        angle = rotation + i * 2 * math.pi / sides
        points.append(f"{_fmt(cx + radius * math.cos(angle))},{_fmt(cy + radius * math.sin(angle))}")
    return " ".join(points)


def _shield_path(cx: float, cy: float, r: float) -> str:
    return (
        f"M {_fmt(cx - r)} {_fmt(cy - r * 0.75)} "
        f"L {_fmt(cx + r)} {_fmt(cy - r * 0.75)} "
        f"L {_fmt(cx + r)} {_fmt(cy + r * 0.2)} "
        f"Q {_fmt(cx + r)} {_fmt(cy + r * 0.75)} {_fmt(cx)} {_fmt(cy + r)} "
        f"Q {_fmt(cx - r)} {_fmt(cy + r * 0.75)} {_fmt(cx - r)} {_fmt(cy + r * 0.2)} Z"
    )


def _laurel_leaves(cx: float, cy: float, r: float, fill: str) -> list[str]:
    """Two curved laurel branches flanking the centre.

    Each branch is a row of small ellipses placed along an arc.
    This is a stylised approximation, not a botanical drawing.
    """
    leaves: list[str] = []
    for side in (-1, 1):
        # Left branch sweeps 110..250 degrees, right branch -70..70,
        # passing through 180 (left) / 0 (right). Angles are in SVG
        # coordinates, where positive y points down.
        start = 110 if side < 0 else -70
        for i in range(6):
            angle_deg = start + i * 28
            angle = math.radians(angle_deg)
            x = cx + r * 0.95 * math.cos(angle)
            y = cy + r * 0.95 * math.sin(angle)
            rotation = angle_deg + 90
            leaves.append(
                f'<ellipse cx="{_fmt(x)}" cy="{_fmt(y)}" rx="{_fmt(r * 0.13)}" '
                f'ry="{_fmt(r * 0.05)}" fill="{fill}" '
                f'transform="rotate({_fmt(rotation)} {_fmt(x)} {_fmt(y)})"/>'
            )
    return leaves


def _crest_elements(spec: dict, cx: float, cy: float, r: float) -> list[str]:
    """Return SVG elements for the crest form, centred at (cx, cy)."""
    style = spec["style"]
    primary = spec["primary"]
    accent = spec["accent"]
    crest = spec["crest"]
    init = initials(spec["name"])

    if style == "minimal":
        fill = "none"
        stroke = primary
        stroke_width = 10
        inner_fill = primary
    elif style == "vintage":
        fill = primary
        stroke = accent
        stroke_width = 8
        inner_fill = "#ffffff"
    else:  # classic, modern
        fill = primary
        stroke = accent if style == "classic" else "none"
        stroke_width = 8 if style == "classic" else 0
        inner_fill = "#ffffff"

    def shape_element(scale: float = 1.0, fill_value: str | None = None, stroke_value: str | None = None) -> str:
        f = fill if fill_value is None else fill_value
        s = stroke if stroke_value is None else stroke_value
        w = stroke_width * scale
        rr = r * scale
        attrs = f'fill="{f}"'
        if s != "none":
            attrs += f' stroke="{s}" stroke-width="{_fmt(w)}"'
        if crest == "shield":
            return f'<path d="{_shield_path(cx, cy, rr)}" {attrs}/>'
        if crest == "circle-badge":
            return (
                f'<circle cx="{_fmt(cx)}" cy="{_fmt(cy)}" r="{_fmt(rr)}" {attrs}/>'
                f'<circle cx="{_fmt(cx)}" cy="{_fmt(cy)}" r="{_fmt(rr * 0.82)}" '
                f'fill="none" stroke="{accent}" stroke-width="{_fmt(w * 0.6)}"/>'
            )
        if crest == "star":
            return f'<polygon points="{_star_points(cx, cy, rr, rr * 0.45)}" {attrs}/>'
        if crest == "laurel":
            # Laurel is drawn as branches plus a centre disc.
            parts = [f'<circle cx="{_fmt(cx)}" cy="{_fmt(cy)}" r="{_fmt(rr * 0.72)}" {attrs}/>']
            parts.extend(_laurel_leaves(cx, cy, rr, primary if style == "minimal" else accent))
            return "".join(parts)
        # crest: shield with a star above it
        shield = _shield_path(cx, cy + rr * 0.12, rr * 0.88)
        star = _star_points(cx, cy - rr * 0.78, rr * 0.28, rr * 0.12)
        return f'<path d="{shield}" {attrs}/><polygon points="{star}" fill="{accent}"/>'

    elements = [shape_element()]
    if style == "vintage":
        # Double border: a smaller copy of the outline, stroke only.
        elements.append(shape_element(0.86, fill_value="none", stroke_value=accent))
    font_size = r * 0.62 if len(init) <= 1 else r * 0.5
    elements.append(
        f'<text x="{_fmt(cx)}" y="{_fmt(cy + font_size * 0.36)}" '
        f'text-anchor="middle" font-family="system-ui, sans-serif" '
        f'font-size="{_fmt(font_size)}" font-weight="700" fill="{inner_fill}">'
        f"{_escape(init)}</text>"
    )
    return elements


def _ribbon(spec: dict, cx: float, y: float, width: float) -> list[str]:
    """A banner ribbon carrying the motto, centred at (cx, y)."""
    height = 84
    x = cx - width / 2
    primary = spec["primary"]
    accent = spec["accent"]
    parts = [
        # Folded ends.
        f'<polygon points="{_fmt(x)},{_fmt(y)} {_fmt(x - 42)},{_fmt(y + height / 2)} '
        f'{_fmt(x)},{_fmt(y + height)}" fill="{accent}"/>',
        f'<polygon points="{_fmt(x + width)},{_fmt(y)} {_fmt(x + width + 42)},{_fmt(y + height / 2)} '
        f'{_fmt(x + width)},{_fmt(y + height)}" fill="{accent}"/>',
        f'<rect x="{_fmt(x)}" y="{_fmt(y)}" width="{_fmt(width)}" height="{_fmt(height)}" fill="{primary}"/>',
        f'<text x="{_fmt(cx)}" y="{_fmt(y + 54)}" text-anchor="middle" '
        f'font-family="system-ui, sans-serif" font-size="40" font-style="italic" '
        f'fill="#ffffff">{_escape(spec["motto"])}</text>',
    ]
    return parts


def build_svg(data: Any) -> str:
    """Build the emblem SVG for a raw (unvalidated) spec."""
    spec = validate_spec(data)
    size = spec["size"]
    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 1000 1000">'
    ]
    if spec["background"] != "transparent":
        parts.append(f'<rect width="1000" height="1000" fill="{spec["background"]}"/>')

    layout = spec["layout"]
    name = _escape(spec["name"])
    text_color = spec["text_color"]

    if layout == "text-only":
        parts.append(
            f'<text x="500" y="480" text-anchor="middle" font-family="system-ui, sans-serif" '
            f'font-size="96" font-weight="700" fill="{text_color}">{name}</text>'
        )
        if spec["motto"]:
            parts.append(
                f'<text x="500" y="580" text-anchor="middle" font-family="system-ui, sans-serif" '
                f'font-size="44" font-style="italic" fill="{text_color}">{_escape(spec["motto"])}</text>'
            )
    elif layout == "crest-only":
        parts.extend(_crest_elements(spec, 500, 500, 340))
    elif layout == "crest-left":
        parts.extend(_crest_elements(spec, 280, 500, 240))
        parts.append(
            f'<text x="580" y="480" font-family="system-ui, sans-serif" '
            f'font-size="84" font-weight="700" fill="{text_color}">{name}</text>'
        )
        if spec["motto"]:
            parts.append(
                f'<text x="580" y="560" font-family="system-ui, sans-serif" '
                f'font-size="42" font-style="italic" fill="{text_color}">{_escape(spec["motto"])}</text>'
            )
    else:  # crest-top
        parts.extend(_crest_elements(spec, 500, 360, 260))
        parts.append(
            f'<text x="500" y="740" text-anchor="middle" font-family="system-ui, sans-serif" '
            f'font-size="88" font-weight="700" fill="{text_color}">{name}</text>'
        )
        if spec["motto"]:
            parts.extend(_ribbon(spec, 500, 800, 620))

    parts.append("</svg>")
    return "".join(parts)
