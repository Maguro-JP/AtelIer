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
    """赤ペンの直し（before から after）を、同じ構図の、地の色も同じ別の絵 picture（塗りの工程の直しなら、元の絵や工程の入り口の絵）にも入れる。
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
    change = moved(before, after) & marked
    old = change & (np.abs(p - a).sum(axis=2) < np.abs(p - b).sum(axis=2))
    # picture に無い物の直しでは、色がたまたま近い画素を置き換えない。塊の半分より多くが直す前の色に近いか、直す前とほぼ同じ色の画素だけにする
    lab, count = ndimage.label(change, structure=np.ones((3, 3), bool))
    share = np.bincount(lab[old], minlength=count + 1) / np.maximum(np.bincount(lab.ravel(), minlength=count + 1), 1)
    old &= (share[lab] > 0.5) | (np.abs(p - a).max(axis=2) <= FAR)
    if not old.any():
        return picture
    # にじみは、消した色のほうへ外れた画素だけ。直した絵に残る別の荒れ（塗り残しの白や線の黒）を、picture へ写さない
    oy, ox = ndimage.distance_transform_edt(~old, return_distances=False, return_indices=True)
    edge = marked & (np.abs(p - b).max(axis=2) > FAR) & (((p - b).astype(np.int64) * (a - b)[oy, ox]).sum(axis=2) > 0)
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


def carry_fill(picture, before, after, selection):
    """塗り残しを埋めた直しを、同じ塗り残しのある別の塗りの絵 picture にも入れる。変えるのは、直した画素のうち picture でも直す前と同じ色の所だけ。
    まわりへ広げないのは、道具が埋めきれなかった紙の白と線の黒がすぐ隣に残り、carry のようににじみまで直すと、それが塗り残しの無い絵へ写るため（B-839）。
    直す所が無ければ picture そのものを返す"""
    import numpy as np

    if picture is None or selection is None or not before.size == after.size == selection.size == picture.size:
        return picture
    p, a, b = (np.asarray(im.convert("RGB"), np.int16) for im in (picture, before, after))
    area = moved(before, after) & (np.asarray(selection.convert("L")) >= 128) & (np.abs(p - a).max(axis=2) <= FAR)
    if not area.any():
        return picture
    return Image.fromarray(np.where(area[..., None], b, p).astype(np.uint8), "RGB")


SAME = 0.6   # carry_source: 直した塊の画素のうち、この割合以上が相手の絵でも同じ物（1 画素のずれは許す）なら、相手の絵にもある物とみる（私の推測）


def carry_source(picture, before, after, selection, sheet=None):
    """赤ペンの直しを、地の色の違う絵 picture に入れる。線の工程（清書まで）の直しは色の付いた元の絵へ、塗りの工程の直しは線画・清書へ。
    線の絵の紙は白く、色の絵とは地の色が違うので、色どうしを比べる carry では、髪や影の暗い色を消した黒い点と読み違えて紙の白を置き、
    逆の向きでは線の上に肌や服の色を置いた。ここでは、picture のすぐ外の色から見て、直す前と同じ向きに外れた塊だけを、picture にもある物とみる
    （下の「元の絵」は picture のこと）。
    まわりへ続く物は、元の絵の髪や線なので触らない。置くのは、元の絵のすぐ外の色（直しが足した色があれば、その差も足す）。元の絵に無い物の直しでは picture そのものを返す。
    sheet（紙の色）は、picture が線画・清書のとき渡す。すぐ外の色を流し込むと、隣の線の黒が広がって塊になるので、消した所には紙の色だけを置き、
    まわりへ続く線は消さない"""
    import numpy as np
    from scipy import ndimage

    if picture is None or selection is None or not before.size == after.size == selection.size:
        return picture
    if picture.size != before.size:
        before, after, selection = (im.resize(picture.size, Image.Resampling.NEAREST) for im in (before, after, selection))
    p, a, b = (np.asarray(im.convert("RGB"), np.int16) for im in (picture, before, after))
    marked = np.asarray(selection.convert("L")) >= 128
    change = moved(before, after) & marked
    if sheet is None:   # 線の絵の直しは、紙に戻した画素だけを見る。点が線に触れていると、残った線の黒を「直した色」と読んで元の絵へ置いた
        change &= b.min(axis=2) > np.maximum(a.min(axis=2), 200)
    square = np.ones((3, 3), bool)
    # 輪郭だけが線になった物は、中も同じ物として見る。すぐ外の色は、縁のにじみの外から取る
    reach = ndimage.binary_dilation(ndimage.binary_fill_holes(change), structure=square, iterations=HALO)
    if not change.any() or reach.all():
        return picture

    def outside(area, pic):
        ys, xs = ndimage.distance_transform_edt(area, return_distances=False, return_indices=True)
        return pic[ys, xs]

    ground, paper = outside(reach, p), np.full_like(b, 255) if sheet is None else outside(change, b)
    # 直しが置いた色の差は、直した所の外では、直した所のいちばん近い画素の物を使う（線は元の絵の物と 1 画素ほどずれる）
    put = outside(~change, b - paper)
    gone, kept = np.clip(ground + outside(~change, a - paper), 0, 255), np.clip(ground + put, 0, 255)
    like = reach & (np.abs(p - gone).sum(axis=2) < np.abs(p - kept).sum(axis=2))
    # まわりへ続いている物は、元の絵の髪や影や線で、消した物ではない。端まで届くか、同じ色のまま外へ続くかで見る
    lab, count = ndimage.label(like, structure=square)
    on = np.zeros(like.shape, bool)   # まわりへ続く物
    wide = ndimage.binary_dilation(reach, structure=square, iterations=2)
    edge, rim = (m & ~ndimage.binary_erosion(m, structure=square, border_value=1) for m in (reach, wide))
    for k in range(1, count + 1):
        blob = lab == k
        alike = wide & (blob | (np.abs(p - np.median(p[blob], axis=0)).max(axis=2) <= FAR))
        if (blob & edge).any() or (ndimage.binary_propagation(blob, structure=square, mask=alike) & rim).any():
            like &= ~blob
            on |= blob
    if sheet is not None:   # すぐ横を通る線も残す。消す物の 1 画素外のにじみは、その線の縁に掛かる
        strokes, _ = ndimage.label(p.min(axis=2) < 200, structure=square)
        on |= np.isin(strokes, np.unique(strokes[~wide])[1:]) & ~like
    near = ndimage.binary_dilation(like, structure=square)
    # 小さい点は、線の絵では太った線になる。直した塊にほぼ収まる点は、線の太りの分（1 画素）だけ余分に広げて比べる
    dots, many = ndimage.label(like, structure=square)
    held = np.bincount(dots[ndimage.binary_dilation(ndimage.binary_fill_holes(change), structure=square)], minlength=many + 1)
    whole = held >= SAME * np.maximum(np.bincount(dots.ravel(), minlength=many + 1), 1)
    whole[0] = False
    near |= ndimage.binary_dilation(whole[dots], structure=square, iterations=2)
    lab, count = ndimage.label(ndimage.binary_fill_holes(change), structure=square)
    area = np.zeros(change.shape, bool)
    for k in range(1, count + 1):
        blob = lab == k
        if (near & change & blob).sum() < SAME * (change & blob).sum():
            continue
        # 消すのは、いちばんその物らしい画素と同じ色でつながる塊と、その 1 画素外のにじみだけ。色の境目の上にある物で、境目まで消さない
        there = like & ndimage.binary_dilation(blob, structure=square)
        core = np.unravel_index(np.where(there, np.abs(p - gone).sum(axis=2), np.iinfo(np.int64).max).argmin(), there.shape)
        seed = np.zeros(there.shape, bool)
        seed[core] = True
        thing = ndimage.binary_propagation(seed, structure=square, mask=reach & (np.abs(p - p[core]).max(axis=2) <= FAR))
        if sheet is not None:
            thing &= ~on
        else:   # 色の境目の上では、元の絵の輪郭の切れ端をゴミと読みやすい。まわりが 1 色でない所では、消した点と同じくらいの色の物だけを消す
            rim = ndimage.binary_dilation(thing, structure=square, iterations=HALO) & ~ndimage.binary_dilation(thing, structure=square)
            low, high = np.percentile(p[rim], (10, 90), axis=0)
            if (high - low).max() > 2 * FAR and np.abs(np.median(p[thing], axis=0) - np.median(a[change & blob], axis=0)).max() > 2 * FAR:
                continue
        area |= ndimage.binary_dilation(ndimage.binary_fill_holes(thing), structure=square)
    if not (area & marked).any():
        return picture
    fixed = np.clip(outside(area, p) + put, 0, 255) if sheet is None else np.broadcast_to(np.asarray(sheet, np.int16), p.shape)
    area &= marked if sheet is None else marked & ~on
    out = p.copy()
    out[area] = fixed[area]
    return Image.fromarray(out.astype(np.uint8), "RGB")
