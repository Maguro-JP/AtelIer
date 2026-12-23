"""AtelIer のアイコンの絵と .ico。"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

import atelier
from atelier.paint.cutout import square


ICON_DIR = Path(atelier.__file__).resolve().parent / "ai" / "icon"     # 選ばれたアイコンの絵（app.png）を置く所。無い間は今のアイコンのまま
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def icon_png() -> Path | None:
    p = ICON_DIR / "app.png"
    return p if p.exists() else None


def make_ico(png, ico) -> Path:
    """選ばれた絵（PNG）から Windows の .ico（16〜256 画素の組）を作る。窓のアイコンとインストーラーが使う"""
    im = square(Image.open(png), 256, 8)
    ico = Path(ico)
    ico.parent.mkdir(parents=True, exist_ok=True)
    im.save(ico, format="ICO", sizes=ICO_SIZES)
    return ico

