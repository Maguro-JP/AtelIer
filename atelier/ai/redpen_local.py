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
