"""絵の切り出し（Image.crop）に、numpy の数のままの囲みを渡せるようにする。

囲みは numpy で数えた行と列から作る所が多い。Pillow 13.1.0 の crop は numpy の数を受け取らず、TypeError で落ちる。
絵を描く部品は利用者の機械で取るたびに新しい版になるので、切り出しの前に、ここでふつうの数に直す。
"""
from __future__ import annotations

import functools


def install():
    from PIL import Image
    crop = Image.Image.crop
    if getattr(crop, "plain_numbers", False):
        return

    @functools.wraps(crop)
    def plain(self, box=None):
        return crop(self, None if box is None else tuple(v.item() if hasattr(v, "item") else v for v in box))
    plain.plain_numbers = True
    Image.Image.crop = plain
