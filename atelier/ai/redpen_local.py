"""Bounded Pro repair: a red selection narrows a detected defect, never resets."""
from PIL import Image, ImageChops


def repair(image, selection, *, reference=None, defects=()):
    from atelier.ai import phase_tools as pt

    if selection is None or image is None or selection.size != image.size:
        return image, None
    marked = selection.convert("L").point(lambda v: 255 if v >= 128 else 0)
    if not marked.getbbox():
        return image, None
    scoped = " ".join(map(str, defects))
    choices = []
    if "ゴミ" in scoped or "汚れ" in scoped:
        choices.append(("ゴミ", pt.dust_mask(image, base=reference), pt.erase_fill))
    if "塗り残し" in scoped:
        mask, _ = pt.coverage_mask(image, reference)
        choices.append(("塗り残し", mask, pt.area_fill))
    for label, defect, action in choices:
        if defect is None:
            continue
        area=ImageChops.multiply(marked,defect.convert("L"))
        if not area.getbbox():
            continue
        canvas=image.convert("RGB")
        edit=action(canvas,area)
        limited=Image.composite(edit,canvas,area)
        if limited.tobytes()!=canvas.tobytes():
            return limited,label
    return image,None


HALO = 3   # carry: 消した物のまわりで、直した絵と違う縁のにじみを一緒に直す幅（画素。私の推測）
FAR = 24   # carry: 縁のにじみとみる、直した絵との色の差（RGB のどれか。base_paint.FAR_ALL と同じ）


def moved(before, after):
    """直しが変えた画素（真偽の配列）"""
    import numpy as np

    return (np.asarray(before.convert("RGB")) != np.asarray(after.convert("RGB"))).any(axis=2)


def carry(picture, before, after, selection):
    """赤ペンの直し（before から after）を、同じ構図の別の絵 picture（元の絵、清書の線、工程の入り口の絵）にも入れる。
    塗りの工程は元の絵の色へ寄せ、やり直しは入り口の絵から始まるので、直した絵だけを持つと、直す前の物が戻った（B-839）。
    変えるのは、直した画素のうち picture がまだ直す前の色に近い所と、その縁のにじみだけで、囲み（selection）の外は 1 画素も変えない。
    置く色は、直した色に、すぐ外の picture と直した絵の差を足した色。影や光の付いた絵では、その影や光も乗る。
    直す所が無ければ picture そのものを返す"""
    import numpy as np
    from scipy import ndimage

    if picture is None or selection is None or not before.size == after.size == selection.size:
        return picture
    if picture.size != before.size:   # 大きさの違う元の絵にも、同じ所に入れる
        before, after, selection = (im.resize(picture.size, Image.Resampling.NEAREST) for im in (before, after, selection))
    p, a, b = (np.asarray(im.convert("RGB"), np.int16) for im in (picture, before, after))
    marked = np.asarray(selection.convert("L")) >= 128
    old = moved(before, after) & marked & (np.abs(p - a).sum(axis=2) < np.abs(p - b).sum(axis=2))
    if not old.any():
        return picture
    edge = marked & (np.abs(p - b).max(axis=2) > FAR)
    area = ndimage.binary_dilation(old, structure=np.ones((3, 3), bool), iterations=HALO, mask=edge | old)
    if area.all():
        return picture
    near = ndimage.distance_transform_edt(area, return_distances=False, return_indices=True)
    ys, xs = near[0][area], near[1][area]
    fixed = np.clip(b[area] + p[ys, xs] - b[ys, xs], 0, 255)
    # 足した差で直す前の色のほうへ戻る画素には、直した色をそのまま置く
    back = np.abs(fixed - a[area]).sum(axis=1) < np.abs(fixed - b[area]).sum(axis=1)
    out = p.copy()
    out[area] = np.where((back & old[area])[:, None], b[area], fixed)
    return Image.fromarray(out.astype(np.uint8), "RGB")
