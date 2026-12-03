"""描き直し・直しを、回数ではなく「進みが止まったか」で止める見張り。

回数の上限で切ると、崩れが減り続けている（進んでいる）直しまで途中で止めて、崩れの残った絵を渡していた。
代わりに、崩れの重さがそれまでの一番軽い所より min_drop 以上下がった回だけを「進んだ」と数え、
進まなかった回（同じ崩れが同じ形で続く、絵が変わらない、崩れが増えた）が patience 回続いたら、
替える手が無くなったとして止める。重さは 0 より下がらず、進んだと数えるたびに min_drop ずつ下がるので、
回数の上限が無くても必ず終わる（回る回数は 最初の重さ / min_drop × patience を超えない）。
"""
from __future__ import annotations

import math

PATIENCE = 3     # 続けて進まなかった回の数。直しの強さを上げる・種を変える、の手を替える数（私の推測の値）
MIN_DROP = 0.5   # 進んだと数える、崩れの重さの下がり幅


def resample_weight(count: float) -> float:
    """種を替えて描き直す見張り（土台・サムネイル・アタリからの戻り）に渡す重さ。

    描き直しは、同じ絵を直す直しと違い、新しい標本を引くこと。崩れが 1 つ減っただけなら、
    直しが効いたのではなく標本のばらつきでも普通に起こる。それを「進んだ」と数えて辛抱を
    数え直すと、8→7→6→…と少しずつ減る（消えはしない）相手で何枚でも描き直し続け、
    サムネイルの工程だけで何十枚も描いて先へ進まなかった（実機の報告、2026-12-03）。
    そこで重さを対数で数える。進んだと数えるには一番軽い所から MIN_DROP 下がる必要があり、
    対数では「残りが約 3 割減る」幅になる。少しずつ減るだけの描き直しは進んだうちに入らず
    見張りが早く諦めて先へ進み、本当に半分ずつ減る描き直しは進んだと数え続ける
    （回数の上限ではない。諦めたあとの崩れは、次の工程で確かめる物に入れて直す）"""
    return math.log2(1.0 + max(0.0, float(count)))


class Stall:
    def __init__(self, patience: int = PATIENCE, min_drop: float = MIN_DROP):
        self.patience, self.min_drop = max(1, int(patience)), float(min_drop)
        self.best: float | None = None
        self.idle = 0       # 続けて進まなかった回の数
        self.rounds = 0     # 見た回の数（記録と表示のためだけ。止める理由には使わない）

    def step(self, weight: float, changed: bool = True) -> bool:
        """この回の崩れの重さを渡す。まだ続けてよければ True、手を替え尽くしたら False。
        changed が偽（絵が変わらなかった）回は、重さにかかわらず進まなかった回として数える"""
        self.rounds += 1
        weight = max(0.0, float(weight))
        if self.best is None:
            self.best = weight
            return weight > 0
        if changed and weight <= self.best - self.min_drop:
            self.best, self.idle = weight, 0
        else:
            self.idle += 1
        return weight > 0 and self.idle < self.patience

    @property
    def exhausted(self) -> bool:
        return self.idle >= self.patience
