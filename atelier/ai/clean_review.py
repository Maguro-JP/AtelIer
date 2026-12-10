"""Pro pre-color review helpers. A reference localizes parts, never validates ink."""
def _boxes(records, size=None, require_visible=False):
    out = []
    for row in records or ():
        box = row.get("box")
        if (not row.get("seen", True) or len(box or ()) != 4
                or box[0] >= box[2] or box[1] >= box[3]):
            continue
        if (size and row.get("missed") and not require_visible and row.get("arm_share")==0
                and not row.get("measure") and max(0,size[1]-box[3])<=1):
            # A wrist estimation alone at the bottom crop, in cloth
            # with no visible hand evidence, must not add a new part.
            continue
        out.append((box, row))
    return out


def _iou(a, b):
    area = lambda r: (r[2] - r[0]) * (r[3] - r[1])
    overlap = (max(0, min(a[2], b[2]) - max(a[0], b[0]))
               * max(0, min(a[3], b[3]) - max(a[1], b[1])))
    return overlap / max(1, area(a) + area(b) - overlap)


def hands(reference, ink, *, size=None, require_visible=False):
    """Use visible regions as prompts for verification, not a presumed count."""
    before = _boxes(reference.get("hands"), size, require_visible)
    after = _boxes(ink.get("hands"), size, require_visible)
    failures = []
    used = set()
    for a, _ in before:
        best, overlap = max(((j, _iou(a, b)) for j, (b, _) in enumerate(after)
                             if j not in used), key=lambda p: p[1], default=(-1, 0))
        if overlap < .22:
            failures.append("清書の手の輪郭を確認できません")
            continue
        used.add(best)
        row = after[best][1]
        if row.get("bad"):
            failures.extend(row["bad"])
        elif row.get("unreadable") or not row.get("measure"):
            failures.append("清書の指の形を確認できません")
    for j, (_, row) in enumerate(after):
        if j not in used and row.get("bad"):
            failures.extend(row["bad"])
    return list(dict.fromkeys(failures))
