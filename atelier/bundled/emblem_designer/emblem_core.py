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
import unicodedata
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

    The first characters of the first two words that start with a letter
    or digit are used (``Maguro JP`` -> ``MJ``, ``東京 FC`` -> ``東F``,
    ``3D Lab`` -> ``3L``). Words are not skipped for their script, so the
    initials always start where the name starts. Names with no ASCII
    letter or digit keep a single character (``将史`` -> ``将``,
    ``山田 太郎`` -> ``山``), as two kanji read as a different word.
    """
    words = str(name).strip().split()
    if not words:
        return ""
    heads = [w[0] for w in words if w[0].isalnum()]
    if not heads:
        return words[0][0]
    if not any(c.isascii() for c in heads):
        return heads[0]
    return "".join(c.upper() for c in heads[:2])


def _fmt(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


# Widest advance (in em) of each printable ASCII character across common
# sans-serif faces (Inter, DejaVu Sans, Liberation Sans / Arial; bold and
# italic), rounded up to 0.1. The SVG names system fonts, so the real width
# is unknown here; estimating from the widest face keeps the text inside
# the emblem on any viewer, and text that already fits keeps its size.
_ASCII_EM = {ch: em for em, chars in (
    (0.4, "'ijl |I,./\\:;"),
    (0.5, "f!()[]-tr`"),
    (0.6, '"_*zJcs'),
    (0.7, "?LxvykaeTEFo0123456789$"),
    (0.8, "hnu{}bdgpqSZYPCBRXAVK"),
    (0.9, "UGDHN#+<=>^~OQ&"),
    (1.0, "wM"),
    (1.1, "%@mW"),
) for ch in chars}
CANVAS_MARGIN = 40      # keep text this far from the left and right edges
RIBBON_PADDING = 30     # keep the motto this far inside the ribbon


def _char_em(ch: str) -> float:
    if ch in _ASCII_EM:
        return _ASCII_EM[ch]
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 1.05   # kanji and kana are 1 em; some faces are a little wider
    return 1.0


def text_em(text: str) -> float:
    """Estimated width of ``text`` in em (an upper bound for common fonts)."""
    return sum(_char_em(ch) for ch in text)


def fit_font_size(text: str, base: float, width: float) -> float:
    """``base`` if ``text`` fits in ``width``, otherwise the size that fits.

    Names (30 characters) and mottos (60 characters) that pass validation
    used to run past the edge of the emblem or off the ribbon.
    """
    em = text_em(text)
    if em <= 0:
        return base
    return min(base, width / em)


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
    """Two laurel branches, open at the top like a wreath.

    Each branch is a stem curving up one side from the bottom, with pairs of
    leaves pointing towards its tip and one leaf at the tip. A single ring
    of loose leaves read as a dotted circle rather than as branches. This is
    a stylised approximation, not a botanical drawing.
    """
    parts: list[str] = []
    stem_r = r * 0.91
    tilt = math.radians(35)          # leaves lean out of the stem towards the tip
    for side in (-1, 1):
        # Angles are in SVG coordinates, where positive y points down: 90 is the
        # bottom, 180 the left and 270 the top. The left stem grows 105 -> 228
        # degrees, the right one 75 -> -48, leaving the top open.
        start, end = (105.0, 228.0) if side < 0 else (75.0, -48.0)
        a0, a1 = math.radians(start), math.radians(end)
        parts.append(
            f'<path d="M {_fmt(cx + stem_r * math.cos(a0))} {_fmt(cy + stem_r * math.sin(a0))} '
            f'A {_fmt(stem_r)} {_fmt(stem_r)} 0 0 {1 if side < 0 else 0} '
            f'{_fmt(cx + stem_r * math.cos(a1))} {_fmt(cy + stem_r * math.sin(a1))}" fill="none" '
            f'stroke="{fill}" stroke-width="{_fmt(r * 0.025)}" stroke-linecap="round"/>'
        )

        def leaf(angle: float, lean: float, scale: float) -> str:
            px, py = cx + stem_r * math.cos(angle), cy + stem_r * math.sin(angle)
            # Direction of growth along the stem, and the outward direction.
            tx, ty = (-math.sin(angle), math.cos(angle)) if side < 0 else (math.sin(angle), -math.cos(angle))
            ox, oy = math.cos(angle), math.sin(angle)
            dx = tx * math.cos(lean) + ox * math.sin(lean)
            dy = ty * math.cos(lean) + oy * math.sin(lean)
            rx, ry = r * 0.12 * scale, r * 0.045 * scale
            x, y = px + dx * rx, py + dy * rx          # the leaf's base touches the stem
            rotation = math.degrees(math.atan2(dy, dx))
            return (f'<ellipse cx="{_fmt(x)}" cy="{_fmt(y)}" rx="{_fmt(rx)}" ry="{_fmt(ry)}" fill="{fill}" '
                    f'transform="rotate({_fmt(rotation)} {_fmt(x)} {_fmt(y)})"/>')

        for f in (0.1, 0.3, 0.5, 0.7, 0.9):
            angle = a0 + (a1 - a0) * f
            scale = 1.0 - 0.25 * f        # smaller towards the tip
            parts.append(leaf(angle, tilt, scale))
            parts.append(leaf(angle, -tilt, scale))
        parts.append(leaf(a1, 0.0, 0.75))
    return parts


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

    def shape_element(scale: float = 1.0, fill_value: str | None = None, stroke_value: str | None = None,
                      outline_only: bool = False) -> str:
        """The crest form. ``outline_only`` draws just the outer outline (for the vintage double border),
        leaving out the star, the leaves and the inner ring so they are drawn once."""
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
            outer = f'<circle cx="{_fmt(cx)}" cy="{_fmt(cy)}" r="{_fmt(rr)}" {attrs}/>'
            if outline_only:
                return outer
            return (
                outer + f'<circle cx="{_fmt(cx)}" cy="{_fmt(cy)}" r="{_fmt(rr * 0.82)}" '
                f'fill="none" stroke="{accent}" stroke-width="{_fmt(w * 0.6)}"/>'
            )
        if crest == "star":
            return f'<polygon points="{_star_points(cx, cy, rr, rr * 0.45)}" {attrs}/>'
        if crest == "laurel":
            # Laurel is drawn as branches plus a centre disc.
            parts = [f'<circle cx="{_fmt(cx)}" cy="{_fmt(cy)}" r="{_fmt(rr * 0.72)}" {attrs}/>']
            if not outline_only:
                parts.extend(_laurel_leaves(cx, cy, rr, primary if style == "minimal" else accent))
            return "".join(parts)
        # crest: shield with a star above it
        shield = f'<path d="{_shield_path(cx, cy + rr * 0.12, rr * 0.88)}" {attrs}/>'
        if outline_only:
            return shield
        star = _star_points(cx, cy - rr * 0.78, rr * 0.28, rr * 0.12)
        return f'{shield}<polygon points="{star}" fill="{accent}"/>'

    elements = [shape_element()]
    if style == "vintage":
        # Double border: a smaller copy of the outline only. Copying the whole form drew a second,
        # shifted star on the crest and a second ring of leaves on the laurel.
        elements.append(shape_element(0.86, fill_value="none", stroke_value=accent, outline_only=True))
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
        # The motto is white, so any part outside the ribbon would vanish on a white background.
        f'<text x="{_fmt(cx)}" y="{_fmt(y + 54)}" text-anchor="middle" '
        f'font-family="system-ui, sans-serif" '
        f'font-size="{_fmt(fit_font_size(spec["motto"], 40, width - 2 * RIBBON_PADDING))}" font-style="italic" '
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
    motto = _escape(spec["motto"])
    text_color = spec["text_color"]
    # Centred text may use the width between the margins; crest-left text starts right of the crest.
    centred = 1000 - 2 * CANVAS_MARGIN
    beside = 1000 - CANVAS_MARGIN - 580

    def size(text: str, base: float, width: float) -> str:
        return _fmt(fit_font_size(text, base, width))

    if layout == "text-only":
        parts.append(
            f'<text x="500" y="480" text-anchor="middle" font-family="system-ui, sans-serif" '
            f'font-size="{size(spec["name"], 96, centred)}" font-weight="700" fill="{text_color}">{name}</text>'
        )
        if spec["motto"]:
            parts.append(
                f'<text x="500" y="580" text-anchor="middle" font-family="system-ui, sans-serif" '
                f'font-size="{size(spec["motto"], 44, centred)}" font-style="italic" fill="{text_color}">{motto}</text>'
            )
    elif layout == "crest-only":
        parts.extend(_crest_elements(spec, 500, 500, 340))
    elif layout == "crest-left":
        parts.extend(_crest_elements(spec, 280, 500, 240))
        parts.append(
            f'<text x="580" y="480" font-family="system-ui, sans-serif" '
            f'font-size="{size(spec["name"], 84, beside)}" font-weight="700" fill="{text_color}">{name}</text>'
        )
        if spec["motto"]:
            parts.append(
                f'<text x="580" y="560" font-family="system-ui, sans-serif" '
                f'font-size="{size(spec["motto"], 42, beside)}" font-style="italic" fill="{text_color}">{motto}</text>'
            )
    else:  # crest-top
        parts.extend(_crest_elements(spec, 500, 360, 260))
        parts.append(
            f'<text x="500" y="740" text-anchor="middle" font-family="system-ui, sans-serif" '
            f'font-size="{size(spec["name"], 88, centred)}" font-weight="700" fill="{text_color}">{name}</text>'
        )
        if spec["motto"]:
            parts.extend(_ribbon(spec, 500, 800, 620))

    parts.append("</svg>")
    return "".join(parts)
