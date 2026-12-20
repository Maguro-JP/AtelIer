"""画素の数で決めた閾値を、絵の大きさに比例させる。

閾値の多くは、試験の小さな絵（短い辺 64〜256 画素）で決めた。利用者の絵は AI の欄の既定で 832×1216、キャンバスは
1200×1600 なので、線の太さ・塊の大きさ・縁のぼけは 3〜6 倍になる。画素の数のままの閾値は、大きな絵では効き方が変わり、
小さな絵で消えていたゴミの点が大きな絵では残った。決めた大きさ（BASE_SIDE）より大きな絵でだけ比例して大きくし、
小さな絵では前と同じ値を返す（試験の小さな絵の結果を変えない）。
"""
from __future__ import annotations

BASE_SIDE = 256   # 閾値を決めた絵の短い辺（試験の絵 256×384。phase_tools の DUST_* などを決めた大きさ）


def short_side(shape) -> int:
    """(高さ, 幅) か (幅, 高さ) の短い辺。numpy の shape と PIL の size のどちらでもよい"""
    return int(min(shape[0], shape[1]))


def length(value: float, shape, base: int = BASE_SIDE) -> float:
    """長さ（半径・距離・幅）の閾値。短い辺に比例させ、決めた値より小さくしない"""
    return max(float(value), float(value) * short_side(shape) / base)


def area(value: float, shape, base: int = BASE_SIDE) -> float:
    """面積（塊の画素の数）の閾値。短い辺の 2 乗に比例させ、決めた値より小さくしない"""
    return max(float(value), float(value) * (short_side(shape) / base) ** 2)
