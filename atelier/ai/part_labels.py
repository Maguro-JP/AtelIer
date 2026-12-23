"""部位分け（tools/gen/edit.py の SegFormer）の番号の絵を、1 枚につき 1 回だけ測って渡す。自動選択・加工・検品が使う。

部位分けは 1 枚で数秒かかるので、同じ絵では測り直さない。模型が無いときは None を返す（測れなかったことを隠さない）。
"""
from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path


SIDE = 768             # 部位分けに渡す大きさ（模型は 512 で見るので、大きな絵を渡しても細かくならない）
_SEG: dict = {}


def _key(image) -> str:
    from PIL import Image
    return hashlib.md5(image.convert("RGB").resize((64, 64), Image.BOX).point(lambda v: v // 16).tobytes()).hexdigest()


_READY = False   # 一度そろったと分かったら引き直さない（そろっていないときは、あとで取るかもしれないので毎回見る）


def ready() -> bool:
    global _READY
    if _READY:
        return True
    try:
        from atelier.ai.finishers import _gen
        edit = _gen("edit")
        # 読み手（edit.parts）が模型を探す置き場と同じ所を見る。huggingface_hub の既定の置き場だけを見ていたので、
        # 検品の部品の置き場（paths.HUB）に模型があっても「そろっていない」と答え、別の検品が既定の置き場へ取り直すまで
        # 部位分けが黙って None になった（取りに行った行も落ちた行も出ない。帳簿 B-179）
        if edit.seg_cache_dir() is not None:
            _READY = True
            return True
        from huggingface_hub import try_to_load_from_cache
        _READY = isinstance(try_to_load_from_cache(edit.SEG_MODEL, "config.json"), str)
    except Exception:
        return False
    return _READY


def seg(image):
    """部位の番号の配列（image と同じ大きさ、uint8）。部位分けが使えないときは None。同じ絵は測り直さない"""
    import numpy as np
    from PIL import Image
    s = seg_small(image)
    if s is None:
        return None
    if s.size != image.size:
        s = s.resize(image.size, Image.NEAREST)
    return np.asarray(s)


def seg_small(image):
    """部位分けの番号の絵（L、長い辺 SIDE まで縮めた大きさ）。広げる・ぼかすはこの大きさで済ませる（大きな絵では重いので）"""
    from PIL import Image
    k = _key(image)
    if k in _SEG:
        s = _SEG[k]
    else:
        s = None
        if ready():
            try:
                from atelier.ai.finishers import _gen
                src = image.convert("RGB")
                f = min(1.0, SIDE / max(src.size))
                small = src.resize((max(1, round(src.width * f)), max(1, round(src.height * f))), Image.LANCZOS) if f < 1 else src
                with tempfile.TemporaryDirectory() as d:
                    p = Path(d) / "s.png"
                    small.save(p, compress_level=1)
                    s = _gen("edit").parts(str(p)).copy()
            except Exception:
                s = None
                global _READY
                _READY = False   # 読めなかったら、次は置き場を引き直す（模型を消したあとなど）
        # 読めなかった（None）ことは覚えない。覚えると、模型がまだ置き場に無い・1 度だけ落ちた時の None が、縮めた指紋の
        # 同じ絵（影を置かなかった絵、直しを戻した絵）にずっと返り、模型が動く今も影と透けが「部位分けが無い」になった（帳簿 B-179）
        if s is not None:
            if len(_SEG) > 16:
                _SEG.clear()
            _SEG[k] = s
    return s


def _largest(m):
    import numpy as np
    from scipy import ndimage
    lab, n = ndimage.label(m)
    if n == 0:
        return m
    return lab == (int(np.bincount(lab.ravel())[1:].argmax()) + 1)
