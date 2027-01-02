"""分野の部品（拡張）が入っていないときの答え。どれも「測れない・要らない」と答え、呼ぶ側は題材によらない描き方で続ける。

AtelIer は分野の部品を持たない（atelier/specialties.py）。描く工程は、部品が無くても止まらずに最後まで通る。検品は
「読めない」を返し、見ていない物を通ったことにしない。ここに、測る・描く・直す中身を書かない（書くと、拡張の側と 2 つになる）。
"""
from __future__ import annotations


def _none(*_a, **_k):
    return None


def _nothing(*_a, **_k):
    return []


def _false(*_a, **_k):
    return False


def _true(*_a, **_k):
    return True


def _same(first, *_a, **_k):
    return first


def _why(title: str) -> str:
    return f"{title} の拡張が入っていません"


def _missing(title: str):
    def missing(*_a, **_k):
        raise ImportError(_why(title))
    return missing


CD = "CharacterDesigner"
MD = "MechanicalDesigner"
ID = "InteriorDesigner"


def _no_body(*_a, **_k):
    return {"present": [], "unread": {}, "measured": {}, "skeleton": None, "mask": None}


def _mass(base, points=None, hands=None, mask=None):
    from atelier.ai import subject_shape
    return subject_shape.mass_frame(base, mask)


def _unread_hands(*_a, **_k):
    return {"readable": False, "bad": [], "hands": [], "feet": [], "faces": [], "reason": _why(CD)}


def _unread_body(*_a, **_k):
    return {"readable": False, "bad": [], "avoid": [], "reason": _why(CD)}


def _unread_wheels(*_a, **_k):
    return {"readable": False, "tires": [], "worst": None, "flaws": [], "reason": _why(MD)}


def _unread_room(*_a, **_k):
    return {"readable": False, "missing_part": True, "flaws": [], "reason": _why(ID)}


def _hands_line(_res):
    return f"手・足・顔の検品: していません（{_why(CD)}）"


def _body_line(_res):
    return f"検品（体の数と目）: していません（{_why(CD)}）"


def _no_gloss(reference, _labels):
    import numpy as np
    return np.zeros(np.asarray(reference).shape[:2], bool)


ANSWERS = {
    "atari_body": {"draw": _no_body},
    "bangs_lines": {"place": lambda _reference, paths, major, *_a, **_k: (paths, major)},
    "body_check": {"from_tags": _nothing},
    "body_frame": {"measure": _mass, "with_guess": lambda _base, frame, *_a, **_k: frame},
    "eye_fit": {"measure": _none, "_pair": _none, "_place": _none, "SHIFTS": (),   # 目の間の下限が無限なので、どの組も目とみない
                "LEAST_GAP": float("inf"), "SOME_SEEN": 1.0, "SOME_RIM": 1.0, "SOME_SIDE": 1.0,
                "SEEN_LEAST": 1.0, "RIM_LEAST": 1.0, "SIDE_LEAST": 1.0},
    "eye_strokes": {"find": _none, "for_ink": _none, "scale": _none, "iris_path": _nothing, "paint_roles": _none,
                    "_lum_sat": _none, "_shines": _nothing,
                    "cut_paths": lambda paths, major, *_a, **_k: (paths, major),
                    "reorder_groups": lambda key, seeds, order, _roles: (key, seeds, order),
                    "replace": lambda _paths, strokes, *_a, **_k: strokes},
    "face_features": {"keep": lambda _src, out, mask=None: (out, {"measured": False}), "note": lambda *_a: "",
                      "features": lambda *_a, **_k: {"measured": False}, "compare": lambda *_a: {}},
    "figure_details": {"lines": _nothing},
    "figure_guess": {"points": lambda *_a, **_k: {}},
    "hair_gloss": {"spots": _no_gloss, "without": _same},
    "hair_strokes": {"mask": _none, "crown": _none, "hair_paths": lambda paths, _hair: [False] * len(paths), "root_first": _same},
    "hand_check": {"FIX_WORDS": {}, "check": _unread_hands, "summary": _hands_line, "bad_regions": _nothing, "detail_regions": _nothing,
                   "find_hands": _nothing, "finger_points": _nothing, "raised_palm": _false, "ensure_models": _true,
                   "ensure_feet_model": _true, "_face": lambda *_a, **_k: {"box": None, "readable": False, "bad": [], "reason": _why(CD)},
                   "_hands": _missing(CD), "_keypoints": lambda *_a: {}, "parts_of": _missing(CD)},
    "hand_tools": {"clear_ghost_finger": lambda image, *_a, **_k: (image, None),
                   "repair_guide_ghosts": lambda image, report, *_a, **_k: (image, report, 0)},
    "head_fit": {}, "limb_check": {"broken": _nothing, "mask": _none, "settled": _false},
    "sanity": {"ARM_CHAINS": (), "LEG_CHAINS": (), "bone_ratio": _none, "bone_off": _false, "check": _unread_body,
               "summary": _body_line, "find_things": _nothing, "from_tags": _nothing, "legs_cut": _nothing},
    "garment_finish": {"requested": _false, "resolve": lambda *_a, **_k: (None, None), "correct": _same},
    "wheels": {"tires": _nothing, "check": _unread_wheels, "outline": _nothing,
               "count": lambda *_a, **_k: {"readable": False, "count": 0, "boxes": [], "missing_part": True, "reason": _why(MD)}},
    "rooms": {"check": _unread_room},
}
