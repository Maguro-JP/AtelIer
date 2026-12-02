"""精度優先の工程が使う測り方（atelier/ai/phase_tools.py）を速くしても、数値と判定が変わらないことと、速くなったことを確かめる。
直す前の測り方を、ここに同じ形で残して比べる（直す前と後で結果が同じことを、試験で止める）"""
import time
import unittest

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import phase_tools as pt


def _old_blotch_mask(image):
    """直す前の blotch_mask。塊ごとに絵全体の配列を作り直していた（832x1216 の粒の多い絵で 37 秒）"""
    from scipy import ndimage
    flat = image.convert("RGB").filter(__import__("PIL.ImageFilter", fromlist=["x"]).ModeFilter(9))
    a = np.asarray(flat, np.int16)
    b = np.asarray(image.convert("RGB"), np.int16)
    cand = np.abs(a - b).max(axis=2) > 36
    lab, n = ndimage.label(cand)
    if not n:
        return None, 0
    lum = pt.luminance(image)
    keep = np.zeros(cand.shape, bool)
    count = 0
    for k in range(1, n + 1):
        comp = lab == k
        filled = ndimage.binary_fill_holes(comp)
        area = int(filled.sum())
        if area < 9 or area > 1024:
            continue
        if ndimage.distance_transform_edt(filled).max() < 3:
            continue
        px = b[filled]
        if px.min(axis=1).mean() > 240:
            continue
        if lum[filled].mean() < 50:
            continue
        keep |= filled
        count += 1
    if not count:
        return None, 0
    return Image.fromarray((keep * 255).astype("uint8")), count


def _spotted(w, h, noise, spots, seed):
    """下塗りの面に、塗った丸・輪・白・黒の斑点と、絵の端に掛かる斑点と、線を置いた絵"""
    rng = np.random.default_rng(seed)
    a = np.full((h, w, 3), (200, 180, 160), np.int16) + rng.integers(-noise, noise + 1, (h, w, 1))
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    for i in range(spots):
        x, y = int(rng.integers(0, w)), int(rng.integers(0, h))
        r = int(rng.integers(2, 14))
        c = (250, 250, 250) if i % 7 == 0 else (20, 20, 20) if i % 11 == 0 else tuple(int(v) for v in rng.integers(0, 256, 3))
        if i % 3:
            d.ellipse((x - r, y - r, x + r, y + r), fill=c)
        else:
            d.ellipse((x - r, y - r, x + r, y + r), outline=c, width=2)   # 輪（穴を埋めて測る形）
    d.ellipse((-6, -6, 6, 6), fill=(90, 40, 40))   # 絵の角に掛かる斑点（端では枠を広げない）
    d.line((0, 0, w, h), fill=(10, 10, 10), width=3)
    return im


class BlotchMaskSameTest(unittest.TestCase):
    def test_same_mask_and_count_as_before(self):
        for w, h, noise, spots, seed in ((64, 64, 20, 5, 1), (200, 150, 30, 40, 2), (160, 160, 40, 80, 3), (150, 90, 0, 30, 4)):
            im = _spotted(w, h, noise, spots, seed)
            m0, c0 = _old_blotch_mask(im)
            m1, c1 = pt.blotch_mask(im)
            self.assertEqual(c0, c1, (w, h))
            self.assertGreater(c1, 0)
            self.assertTrue(np.array_equal(np.asarray(m0), np.asarray(m1)), (w, h))

    def test_empty_tiny_and_clear_pictures(self):
        for im in (Image.new("RGB", (1, 1), "white"), Image.new("RGB", (5, 5)), Image.new("RGBA", (50, 50), (0, 0, 0, 0)),
                   Image.new("L", (30, 30), 128)):
            self.assertEqual(pt.blotch_mask(im), (None, 0))

    def test_faster_than_before(self):
        im = _spotted(160, 160, 40, 80, 3)
        t = time.perf_counter()
        _old_blotch_mask(im)
        old = time.perf_counter() - t
        t = time.perf_counter()
        pt.blotch_mask(im)
        new = time.perf_counter() - t
        # 160x160 で、直す前は約 1 秒、直したあとは約 0.05 秒（手元の値）
        self.assertLess(new, old / 5, (old, new))


def _old_dark_blobs(image, lum_max=50):
    """直す前の _dark_blobs（タイヤの丸みと左右対称が使う）。塊ごとに絵全体の配列を作り直していた"""
    from scipy import ndimage
    L = pt.luminance(image)
    h, w = L.shape
    lower = np.zeros((h, w), bool)
    lower[h // 3:, :] = True
    lab, n = ndimage.label((L < lum_max) & lower)
    out = []
    for k in range(1, n + 1):
        comp = ndimage.binary_fill_holes(lab == k)
        area = int(comp.sum())
        if area < 50 or area > h * w * 0.15:
            continue
        ys, xs = np.nonzero(comp)
        cy, cx = ys.mean(), xs.mean()
        er = ndimage.binary_erosion(comp)
        by, bx = np.nonzero(comp & ~er)
        if len(bx) < 8:
            continue
        r = np.hypot(bx - cx, by - cy)
        cv = float(r.std() / max(r.mean(), 1))
        out.append({"area": area, "cv": round(cv, 3), "box": (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)})
    return out


def _wheels(w, h, seed):
    """輪のタイヤ（中に穴）、潰れたタイヤ、絵の下の端と右の端に掛かる塊、線の欠片の多い絵"""
    rng = np.random.default_rng(seed)
    im = Image.new("RGB", (w, h), (230, 230, 225))
    d = ImageDraw.Draw(im)
    d.ellipse((20, h - 70, 80, h - 10), fill=(15, 15, 15))
    d.ellipse((38, h - 52, 62, h - 28), fill=(180, 180, 180))   # ハブ（穴）
    d.ellipse((w - 90, h - 60, w - 10, h - 25), fill=(20, 20, 20))   # 潰れたタイヤ
    d.rectangle((w // 2, h - 12, w // 2 + 30, h + 5), fill=(10, 10, 10))   # 下の端に掛かる塊
    d.rectangle((w - 8, h // 2, w + 5, h // 2 + 30), fill=(10, 10, 10))   # 右の端に掛かる塊
    for _ in range(120):
        x, y = int(rng.integers(0, w)), int(rng.integers(h // 3, h))
        d.line((x, y, x + int(rng.integers(-15, 16)), y + int(rng.integers(-15, 16))), fill=(25, 25, 25), width=int(rng.integers(1, 5)))
    return im


class DarkBlobsSameTest(unittest.TestCase):
    def test_same_tires_as_before(self):
        for w, h, seed in ((200, 160, 1), (320, 240, 2), (90, 120, 3)):
            im = _wheels(w, h, seed)
            old = _old_dark_blobs(im)
            self.assertTrue(old)
            self.assertEqual(pt._dark_blobs(im), old, (w, h))
            self.assertEqual(pt.tire_roundness(im)["worst"], max(t["cv"] for t in old))

    def test_faster_than_before(self):
        im = _wheels(320, 240, 2)
        t = time.perf_counter()
        _old_dark_blobs(im)
        old = time.perf_counter() - t
        t = time.perf_counter()
        pt._dark_blobs(im)
        new = time.perf_counter() - t
        self.assertLess(new, old, (old, new))


# 直す前の strip_own_lines・edge_leftovers・line_pixels・bleed（塊ごとに絵全体の配列を作っていた）。直したあとと比べる
def _old_strip_own_lines(color, line):
    """色の絵が自分で描いた線を消し、周りの色で埋めた絵を返す。

    下塗りの描き重ね（img2img）は色だけでなく線も描き直す。その線は清書の線より
    太く・ずれていることが多く、線レイヤーを乗算で乗せる合成（over_lines）は色の
    暗さを消せないので、結果の線は色の線と清書の線が合わさった太さになって壊れる
    （利用者の目撃、2026-11-27: 下塗りの描く工程で線が太くなる）。
    消すのは、線レイヤーに無い暗い細い線だけ。線レイヤーにもある暗さ（清書の線の
    位置）と、太い暗い塊（髪の束のような色の面）は、色の一部として残す"""
    import numpy as np
    from PIL import Image
    if color.size != line.size:
        line = line.convert("RGB").resize(color.size)
    dark_c = pt.luminance(color) < 128
    if not dark_c.any():
        return color
    dark_l = pt.luminance(line) < 128
    near = pt._dilate(dark_l, 2)   # 清書の線と、その周りの滲み・わずかなずれは残す
    stray = dark_c & ~near
    if not stray.any():
        return color
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001  scipy が無ければ、線の切り分けができないのでそのまま返す
        return color
    lab, n = ndimage.label(stray)
    if not n:
        return color
    dist = ndimage.distance_transform_edt(stray)
    maxd = ndimage.maximum(dist, lab, range(1, n + 1))
    filled_l = pt._filled_silhouette(line)
    near2 = pt._dilate(near, 2)
    thin = []
    for k in range(n):
        if maxd[k] > 3:
            continue   # 一番太い所でも線らしい細さの塊だけ
        comp = lab == k + 1
        # 消すのは、描き直された線らしい物だけ: 清書の線に接しているか、主役の輪郭の
        # 内側にある物。背景に離れてある暗い点はゴミで、清書よりあとでは消さない
        # （ゴミ取りは清書だけ、という利用者の規則）。数えるだけにする
        if (comp & near2).any() or (comp & filled_l).sum() > comp.sum() / 2:
            thin.append(k + 1)
    if not thin:
        return color
    # 埋めるのは、はみ出した線に、清書の線の周りにある色自身の暗部も加えた範囲。
    # 周りの暗部を種に残すと、その暗い色が横に写って線が残る。清書の線の位置の
    # 色は、線レイヤーを乗せれば黒くなるので要らない
    keep = np.isin(lab, thin) | (dark_c & near)
    return pt.erase_fill(color, Image.fromarray((keep * 255).astype("uint8")))


def _old_edge_leftovers(before, after, mask):
    """消して描き直す直しの後始末: 囲みの縁の外に残った、消した物の欠片の囲み（L の絵）を返す。
    欠片 = 直す前の絵で囲みに掛かっていた物の成分が、直した絵でも囲みの外にだけ残り、
    囲みの中の新しい絵につながっていない小さな塊。線が縁を越えて続いている物は、
    囲みの中につながっているので欠片にしない。無ければ None"""
    import numpy as np
    if before is None or after is None or mask is None or before.size != after.size:
        return None
    got_b = pt._components(before)
    got_a = pt._components(after)
    if got_b is None or got_a is None:
        return None
    lab_b, sizes_b, big_b = got_b
    lab_a, sizes_a, big_a = got_a
    if big_a == 0 or len(sizes_a) == 0:
        return None
    from scipy import ndimage
    m = np.asarray(mask.convert("L")) > 0
    if not m.any():
        return None
    ring = ndimage.binary_dilation(m, iterations=3) & ~m
    out = np.zeros(lab_a.shape, bool)
    n = 0
    for k, sl in enumerate(ndimage.find_objects(lab_a), 1):
        if sl is None or sizes_a[k - 1] > pt.DUST_MAX_PIXELS:
            continue
        comp_full = lab_a == k
        if comp_full[m].any():
            continue   # 囲みの中の新しい絵につながっている（線の続き）ので残す
        if not comp_full[ring].any():
            continue   # 縁の近くにある物だけを見る
        comp = lab_a[sl] == k
        prev = lab_b[sl][comp]
        hit = False
        for pk in np.unique(prev):
            if pk and (lab_b == pk)[m].any():
                hit = True
                break
        if not hit:
            continue   # 直す前から囲みと無関係だった物は、直しの残りではない
        out |= comp_full
        n += 1
    if not n:
        return None
    from PIL import Image
    return Image.fromarray((out * 255).astype("uint8"))


def _old_line_pixels(image):
    """絵の中の「線らしい」暗い画素（線の芯、lum < 40）。線のレイヤーにも、線でない
    暗い塊（崩れの印や塗りの塊）が混ざることがある。塊は後の直しで正しく消える物
    なので、線の残りを数える参照からは外す（塊: 辺が太く、枠の中をほぼ埋めている成分）。
    線の縁（薄い画素）は描き重ねで明るくなってよいので、参照は芯だけにする"""
    import numpy as np
    from scipy import ndimage
    dark = pt.luminance(image) < 40
    if not dark.any():
        return dark
    lab, n = ndimage.label(dark)
    if n == 0:
        return dark
    edt = ndimage.distance_transform_edt(dark)
    keep = np.ones(n + 1, dtype=bool)
    objs = ndimage.find_objects(lab)
    for idx, sl in enumerate(objs, 1):
        comp = lab[sl] == idx
        area = int(comp.sum())
        if area < 16:
            continue
        bbox_area = comp.size
        if area / bbox_area > 0.7 and float(edt[lab == idx].max()) >= 3:
            keep[idx] = False   # 枠を埋める太い塊は線ではない
    keep[0] = False
    return keep[lab]


def _old_bleed(image) -> dict:
    """色のにじみ: 主役から離れた所に、彩度の高い色の小さな塊がある所（色が紙にはみ出している）。
    主役の近くの小さな色の塊だけを数える（遠くの赤い花など、別の物をにじみとしない）。主役が無ければ読めない。
    返すのは {"readable", "boxes", "count", "share"}"""
    import numpy as np
    a = np.asarray(image.convert("RGB"), dtype=np.float32)
    mx = a.max(axis=2)
    mn = a.min(axis=2)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1) * 255, 0)
    got = pt._components(image)
    if got is None:
        return {"readable": False, "boxes": [], "count": 0, "share": 0.0}
    lab, sizes, big = got
    if big == 0 or len(sizes) == 0:
        return {"readable": False, "boxes": [], "count": 0, "share": 0.0}
    h, w = lab.shape
    from scipy import ndimage
    big_sl = ndimage.find_objects(lab)[big - 1]
    bx0, bx1 = big_sl[1].start, big_sl[1].stop
    by0, by1 = big_sl[0].start, big_sl[0].stop
    near = min(h, w) * pt.DETACH_MOST
    boxes = []
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        if k == big or sl is None:
            continue
        # その塊の中に、彩度の高い画素があるか
        part_sat = sat[lab == k]
        if part_sat.size == 0 or (part_sat > pt.BLEED_SAT).mean() < 0.5:
            continue
        if sizes[k - 1] > 200:   # 大きな色の塊は別の物（花など）で、にじみではない
            continue
        box = (sl[1].start, sl[0].start, sl[1].stop, sl[0].stop)
        dx = max(bx0 - box[2], box[0] - bx1, 0)
        dy = max(by0 - box[3], box[1] - by1, 0)
        if max(dx, dy) <= near:
            boxes.append(box)
    share = 0.0
    if boxes:
        m = np.zeros_like(lab, dtype=bool)
        for (x0, y0, x1, y1) in boxes:
            m[y0:y1, x0:x1] |= (lab[y0:y1, x0:x1] > 0) & (lab[y0:y1, x0:x1] != big)
        share = float((m & (sat > pt.BLEED_SAT)).sum()) / max(h * w, 1)
    return {"readable": True, "boxes": boxes, "count": len(boxes), "share": round(share, 4)}


def _scribbles(w, h, seed, colors=False):
    """主役（大きな塊）と、その周りに線の欠片・粒・色の点を散らした絵"""
    rng = np.random.default_rng(seed)
    im = Image.new("RGB", (w, h), (245, 243, 238))
    d = ImageDraw.Draw(im)
    d.ellipse((w // 4, h // 6, 3 * w // 4, 5 * h // 6), fill=(200, 170, 150), outline=(10, 10, 10), width=3)
    for i in range(160):
        x, y = int(rng.integers(0, w)), int(rng.integers(0, h))
        if colors and i % 2:
            r = int(rng.integers(1, 5))
            d.ellipse((x - r, y - r, x + r, y + r), fill=(230, 30, 40))
        else:
            d.line((x, y, x + int(rng.integers(-12, 13)), y + int(rng.integers(-12, 13))), fill=(20, 20, 20), width=int(rng.integers(1, 3)))
    d.rectangle((5, 5, 30, 30), fill=(0, 0, 0))   # 枠を埋める太い塊（線ではない）
    return im


class ComponentLoopsSameTest(unittest.TestCase):
    """塊ごとの処理を塊の枠の中だけにしても、結果が前と画素まで同じこと"""

    def test_strip_own_lines(self):
        for seed in (1, 2):
            color = _scribbles(200, 260, seed)
            line = _scribbles(200, 260, seed + 10)
            a, b = _old_strip_own_lines(color, line), pt.strip_own_lines(color, line)
            self.assertTrue(np.array_equal(np.asarray(a), np.asarray(b)), seed)
            self.assertFalse(np.array_equal(np.asarray(b), np.asarray(color)))   # 消した線がある（比べる意味がある）

    def test_edge_leftovers(self):
        before = _scribbles(200, 260, 3)
        after = before.copy()
        ImageDraw.Draw(after).rectangle((60, 60, 140, 140), fill=(200, 170, 150))
        mask = Image.new("L", before.size, 0)
        ImageDraw.Draw(mask).rectangle((60, 60, 140, 140), fill=255)
        for b, a in ((before, after), (_scribbles(200, 260, 4), _scribbles(200, 260, 5))):
            old, new = _old_edge_leftovers(b, a, mask), pt.edge_leftovers(b, a, mask)
            self.assertEqual(old is None, new is None)
            if old is not None:
                self.assertTrue(np.array_equal(np.asarray(old), np.asarray(new)))

    def test_line_pixels(self):
        for seed in (6, 7):
            im = _scribbles(220, 180, seed)
            got = pt.line_pixels(im)
            self.assertTrue(np.array_equal(_old_line_pixels(im), got))
        clean = Image.new("RGB", (80, 80), "white")
        ImageDraw.Draw(clean).rectangle((5, 5, 30, 30), fill=(0, 0, 0))
        ImageDraw.Draw(clean).line((40, 10, 75, 70), fill=(0, 0, 0), width=2)
        got = pt.line_pixels(clean)
        self.assertFalse(got[15, 15])   # 枠を埋める太い塊は線ではない
        self.assertTrue(got.any())      # 線は残る

    def test_bleed(self):
        for seed in (8, 9):
            im = _scribbles(240, 240, seed, colors=True)
            self.assertEqual(_old_bleed(im), pt.bleed(im))
        self.assertTrue(pt.bleed(_scribbles(240, 240, 8, colors=True))["count"])


class TinyPictureTest(unittest.TestCase):
    """小さすぎる絵で落ちて、工程ごと止まらない"""

    def test_horizon_on_one_row(self):
        self.assertEqual(pt.horizon(Image.new("RGB", (1, 1))), {"readable": False})
        self.assertEqual(pt.horizon(Image.new("RGB", (40, 1))), {"readable": False})

    def test_restore_border_wider_than_picture(self):
        im, ref = Image.new("RGB", (3, 3), "white"), Image.new("RGB", (3, 3), "red")
        out = pt.restore_border(im, ref, 2)
        self.assertEqual(out.getpixel((1, 1)), (255, 0, 0))   # 全部が縁なので前の絵に戻る
        big = pt.restore_border(Image.new("RGB", (64, 64), "white"), Image.new("RGB", (64, 64), "red"), 2)
        self.assertEqual(big.getpixel((32, 32)), (255, 255, 255))   # 内側は今の絵のまま（前と同じ）


if __name__ == "__main__":
    unittest.main()
