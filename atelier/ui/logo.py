"""ロゴ「AtelIer」（読みはアトリエ）。A と I（AI）だけを大文字の差し色にして強調する。"""
from __future__ import annotations

from pathlib import Path

NAME = "AtelIer"
ACCENT_LETTERS = ("A", "I")   # 差し色にする字
ASSETS = Path(__file__).resolve().parents[1] / "assets"
LOGO_SVG = ASSETS / "logo.svg"
ICON_SVG = ASSETS / "icon.svg"


