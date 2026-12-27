"""下ろした手を、正しい形で描き直す。言葉と種を替えるだけでは、下ろした手の指は何度描いても崩れた。

形は、力を抜いて下ろした手（hand_form.py）で決める。大きさと向きは、その絵の腕と袖口に合わせ、肌・陰・線の色と太さは、その絵の手から測る。
描く模型は使わない。この手の上から模型に描かせても、指が付いたり短くなったりし、塗りにはむらが付いた。"""
from __future__ import annotations

from dataclasses import dataclass

LINE = 0.03       # 元の手に線が無いときの、指の間の線の太さ（手のひらの長さに対する割合）


@dataclass
class Rough:
    image: object         # 正しい形の手を置いた絵
    whole: object         # 手の画素
    old: object           # 古い手を消した所
    sleeve: object        # 触らない袖の濃さ（0〜1）
    put: object           # 手の座標を絵へ移す関数
    length: float
    big: object = None    # 広げただけの絵
    back: object = None   # 手の後ろの地（RGB の配列）
    cuff: object = None   # 袖口の形（hand_cuff.Cuff）
    ink: object = None    # 元の手の縁の線（hand_cuff.Ink）
    form: object = None   # 手の形（hand_form.Form）
    colors: tuple = ()    # 肌、陰、線の色

    def joints(self):
        """手の関節 21 点（並びは hand_shape と同じ）"""
        from atelier.dev import hand_form
        return hand_form.joints(self.put)

    def changed(self):
        """描き変えた所。古い手を消した所と、新しい手"""
        return (self.old | (self.form.depth > -1)) & (self.sleeve < 1)

    def finished(self):
        """手を納めた絵"""
        import numpy as np
        from PIL import Image
        light, dim, dark = self.colors
        pen = self.pen()
        d = np.clip(self.cuff.down, 0, len(self.cuff.shades) - 1.001)
        i, f = np.floor(d).astype(int), (d % 1)[..., None]
        near = np.clip(1 - self.cuff.down / (len(self.cuff.shades) - 1), 0, 1)[..., None]      # 袖口の下の陰
        shadow = self.cuff.shades[i] * (1 - f) + self.cuff.shades[np.minimum(i + 1, len(self.cuff.shades) - 1)] * f - light
        skin = light + shadow * np.minimum(near * 3, 1)
        skin = skin + (dim - light) * self.form.shade[..., None]
        line = self.form.line
        if self.ink.lined:
            line = np.maximum(line, np.clip(pen - self.form.depth + 0.5, 0, 1))
        skin = skin + (np.minimum(dark, skin) - skin) * line[..., None]
        was = np.asarray(self.big.convert("RGB"), np.float32)
        done = self.back + (skin - self.back) * np.clip(self.form.depth + 0.5, 0, 1)[..., None]
        done = was + (done - was) * (1 - self.sleeve)[..., None]
        done = np.where(self.changed()[..., None], done, was)
        return Image.fromarray(np.uint8(np.clip(np.rint(done), 0, 255)))

    def pen(self) -> float:
        return max(1.0, self.ink.width) if self.ink.lined else max(1.0, LINE * self.length)


GAPS = ((1.20, 1.32, 1.44), (-0.285, -0.065, 0.185))      # 指の間を確かめる所。指の途中を横に切る 3 本と、その上の指の間の位置（人差し指の側が +）


def follows(image, put, length: float, whole) -> dict:
    """描いた手が、下描きの形に沿っているか。cover は下描きの手の中の肌の割合、gaps は横に切った 3 本ごとの、見つかった指の間の線の数（3 が正しい）、
    lines は 4 本の指の幅の中に見える線の数の最大。曲げた手や下ろした手は、見た目の点と指の数えでは測れないので、形の分かっている所を直に見る"""
    import numpy as np
    from scipy import ndimage
    from skimage.color import rgb2lab
    p = put(np.array([[0.0, 0.6]]))[0]
    r = int(1.8 * length)
    y0, x0 = max(0, int(p[1]) - r), max(0, int(p[0]) - r)
    at = (slice(y0, int(p[1]) + r), slice(x0, int(p[0]) + r))
    lab, inner = rgb2lab(np.asarray(image.convert("RGB"))[at]), ndimage.binary_erosion(whole[at], iterations=max(1, round(0.05 * length)))
    skin = np.median(lab[inner], 0)
    like = np.linalg.norm((lab - skin) * (0.35, 1, 1), axis=2) < 16
    light = ndimage.gaussian_filter(lab[..., 0], 0.012 * length)
    seen, extra = [], 0
    for y in GAPS[0]:
        xs = np.linspace(-0.46, 0.37, 120)
        q = put(np.stack([xs, y + 0.12 * xs], 1)) - (x0, y0)
        row = ndimage.map_coordinates(light, [q[:, 1], q[:, 0]], order=1)
        fall = ndimage.percentile_filter(row, 80, 41) - row
        peaks = [i for i in range(3, 117) if fall[i] > 5 and fall[i] == fall[i - 3:i + 4].max()]
        peaks = [i for n, i in enumerate(peaks) if n == 0 or i - peaks[n - 1] > 5]
        mid = [xs[i] for i in peaks if -0.42 < xs[i] < 0.32]
        seen.append(sum(any(abs(x - g) < 0.09 for x in mid) for g in GAPS[1]))
        extra = max(extra, len(mid))
    return {"cover": round(float(like[inner].mean()), 2), "gaps": seen, "lines": extra}


def colors(image, mine):
    """その絵の手の、明るい所・影・線の色"""
    import numpy as np
    a = np.asarray(image.convert("RGB"), np.float32)[mine]
    y = a @ (0.3, 0.59, 0.11)
    lo, mid, hi = np.percentile(y, (4, 30, 75))
    light, dark = np.median(a[y >= np.percentile(y, 50)], 0), a[y <= lo].mean(0)
    shade = np.median(a[(y > (lo + mid) / 2) & (y <= mid)], 0) if hi - lo > 12 else light * 0.88
    if (light - dark) @ (0.3, 0.59, 0.11) < 60:      # 線の無い塊では、線の色が肌と同じになる。指の間が見えるだけ暗くする
        dark = light * (0.6, 0.5, 0.5)
    # 影は、明るい所より少しだけ暗くする。崩れた手の影は濃すぎる物がある
    drop = np.clip(shade - light, -45, -12)
    if drop[0] < 0.75 * drop[1:].mean():      # 地や線と混ざった色を影と読むと、灰色の指先になる。肌の影は、赤みを残して暗くする
        drop = drop.mean() * np.array([0.6, 1.15, 1.25], np.float32)
    return light, light + drop, dark


LONG = 1.25, 1.6      # 手首から中指の付け根までの長さの、腕の太さに対する割合の範囲。もう片方の手が大きく描かれていても、細い腕に大きな手を付けない（私の推測）


def lay(big, mine, arm, length: float, thumb: int, cloth, tail=None):
    """広げた絵の古い手を周りの地で埋め、正しい形の手を置いた物。
    mine は古い手、arm は肘から手首への向き、thumb は親指の側、cloth は服の画素、tail は手から外れた指の切れ端。置けなければ None"""
    import numpy as np
    from scipy import ndimage
    from atelier.dev import hand_cuff, hand_form, hand_ground
    cuff = hand_cuff.measure(big, mine, arm, cloth)
    if cuff is None:
        return None
    length = float(np.clip(length, LONG[0] * cuff.thick, LONG[1] * cuff.thick))
    ink = hand_cuff.ink(big, cuff.skin, cuff.down < 4)
    arm = np.asarray(arm, float)

    def edge(v):
        """袖口の縁の、横の位置が v の点"""
        at = np.argmin(np.where(np.abs(cuff.across - v) < 1, np.abs(cuff.down), np.inf))
        return np.array(np.unravel_index(at, mine.shape)[::-1], float)
    way = arm + (0, 0.35)      # 力を抜いた手は、腕の向きより少し下へ垂れる
    way /= np.linalg.norm(way) or 1.0
    put = hand_form.place(edge((cuff.left + cuff.right) / 2) + 0.30 * length * way, way, length, thumb)
    half = max(1.0, ink.width) / 2 if ink.lined else 0.0
    ends = [edge(cuff.left) - half * _side(arm), edge(cuff.right) + half * _side(arm)]
    if (put(np.array([1.0, 0.0])) - put(np.zeros(2))) @ _side(arm) < 0:
        ends.reverse()
    light, dim, dark = colors(big, mine)
    done = Rough(None, None, None, np.where(cuff.aside, 0, 1 - np.clip(cuff.down, 0, 1)), put, length, big, None, cuff, ink, None, (light, dim, ink.color if ink.lined else light * (0.72, 0.6, 0.6)))
    done.form = hand_form.draw(big.size, put, length, done.pen(), ends, arm)
    free = done.sleeve < 1      # 袖口の縁の線から上は、元の絵のまま
    old = mine | cuff.skin | cuff.aside
    if tail is not None:
        old = old | tail
    # 袖口のまわりは地ではない。地の続きを読むのに使わない
    middle = (cuff.left + cuff.right) / 2
    sleeve = (cuff.down < 3) & (np.abs(cuff.across - middle) < (cuff.right - cuff.left) / 2 + 0.6 * cuff.thick) & ~cuff.earth & ~cuff.aside
    # 袖口のすぐ下で古い手から続いていた線（手首の縁や腕輪）は、手だけを消すと、短い切れ端になって縁に残る
    off = np.abs(cuff.across - middle) - (cuff.right - cuff.left) / 2
    stub = (cuff.down > 0.5) & (cuff.down < 0.3 * cuff.thick) & (off > 0) & (off < 0.4 * cuff.thick) & ~cuff.earth & ~ndimage.binary_erosion(cloth, iterations=2)
    part, _n = ndimage.label(stub | old, np.ones((3, 3)))
    old = old | stub & np.isin(part, np.unique(part[old]))
    done.back, done.old = hand_ground.without(big, old & free, sleeve, free, length)
    if done.back is None:
        return None
    done.whole = (done.form.depth > 0) & (cuff.down > 0.5)
    done.image = done.finished()
    return done


def _side(arm):
    """hand_cuff の across が増える向き"""
    import numpy as np
    return np.array([-arm[1], arm[0]]) / (np.linalg.norm(arm) or 1.0)
