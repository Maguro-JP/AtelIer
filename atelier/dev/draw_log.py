"""Dev 限定の作画ログ（#328）。利用者が「記録を開始」を押したときだけ、選んだフォルダーに書く。

1 回の筆ごとに、同じ作品の局所の前（NNNN-before.png）と後（NNNN-after.png）と、筆の操作（NNNN.json）を書く。
局所は選択範囲。選択範囲が無ければ、変わった画素を囲む四角に少し余白を足した所。
書くのは手元のフォルダーだけで、外へは送らない。完成作品の自動保存とは分ける（別のフォルダーを利用者が選ぶ）。
書けなかったときは理由を返すだけで、例外を外へ出さない（記録のせいで描く・元に戻す・保存を止めないため）。
Dev がオフになっていたら書かない（設定を書くたびに確かめる）。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

PAD = 8


def changed_box(before, after):
    """2 枚の絵（同じ大きさの QImage）で変わった画素を囲む (x, y, w, h)。変わっていなければ None"""
    import numpy as np
    if before.size() != after.size():
        return (0, 0, after.width(), after.height())
    a = _array(before)
    b = _array(after)
    diff = np.any(a != b, axis=2)
    ys, xs = np.nonzero(diff)
    if not len(xs):
        return None
    x0, y0 = max(0, int(xs.min()) - PAD), max(0, int(ys.min()) - PAD)
    x1, y1 = min(after.width(), int(xs.max()) + 1 + PAD), min(after.height(), int(ys.max()) + 1 + PAD)
    return (x0, y0, x1 - x0, y1 - y0)


def _array(image):
    import numpy as np
    from PySide6.QtGui import QImage
    img = image.convertToFormat(QImage.Format_ARGB32)
    arr = np.frombuffer(bytes(img.constBits()), np.uint8).reshape(img.height(), img.bytesPerLine())
    return arr[:, : img.width() * 4].reshape(img.height(), img.width(), 4)


class DrawLog:
    def __init__(self, enabled):
        self.enabled = enabled         # 書く直前に Dev がオンかを返す関数
        self.folder: Path | None = None
        self.count = 0

    @property
    def active(self) -> bool:
        return self.folder is not None

    def start(self, parent: str) -> str:
        """記録を始める。parent の下に、始めた時刻の名前のフォルダーを作る。だめなら理由を返す"""
        if not self.enabled():
            return "AtelIer Dev がオフなので記録しません"
        try:
            folder = Path(parent) / time.strftime("atelier-dev-log-%Y%m%d-%H%M%S")
            folder.mkdir(parents=True, exist_ok=False)
        except OSError as e:
            return f"記録のフォルダーを作れません: {e}"
        self.folder, self.count = folder, 0
        return ""

    def stop(self):
        self.folder = None

    def record(self, op: dict, before, after, region=None) -> str:
        """1 回の筆を書く。region が無ければ変わった所を囲む。書いたら空、書かなかったら理由を返す"""
        if self.folder is None:
            return "記録していません"
        try:
            if not self.enabled():
                self.stop()
                return "AtelIer Dev がオフになったので記録を止めました"
            box = tuple(region) if region else changed_box(before, after)
            if box is None:
                return "絵が変わっていないので書きませんでした"
            from PySide6.QtCore import QRect
            rect = QRect(*box)
            self.count += 1
            stem = self.folder / f"{self.count:04d}"
            if not before.copy(rect).save(f"{stem}-before.png") or not after.copy(rect).save(f"{stem}-after.png"):
                raise OSError("PNG を書けませんでした")
            entry = dict(op, region=list(box), time=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                         before=f"{stem.name}-before.png", after=f"{stem.name}-after.png")
            Path(f"{stem}.json").write_text(json.dumps(entry, ensure_ascii=False, indent=1), encoding="utf-8")
            return ""
        except Exception as e:   # noqa: BLE001  記録の失敗で描く・元に戻す・保存を止めない
            return f"記録を書けませんでした: {e}"
