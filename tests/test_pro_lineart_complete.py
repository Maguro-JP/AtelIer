"""Pro の線画は、線の太さと色のほかはほぼ完成した絵（利用者の設計）。形・数の崩れは線画で直しきり、清書は形を変えない。

前は線画では手を測るだけで直さず、6 本指の手を清書で模型に描き直させていた。清書が線画の形を変えても、清書の出口は
線の絵の手を数えずに通していた。確かめること:
- 線画の線の絵に 6 本指の手があると、線画の工程の中で手の囲みだけを模型で描き直し、確かめ直しで崩れが消える。清書では
  模型で描き直さない（清書に届くまでに手の崩れが無い）
- 清書が線画の手の形を変えたら、清書の出口（と清書の確かめ）で手の囲みを線画の形へ戻し、模型では描き直さない
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import Clean, Rec  # noqa: E402
from tests.test_phases import CLEAN_HAND, HAND  # noqa: E402

BOX = (10, 10, 30, 30)   # HAND の手の囲み


def stage_of(said):
    """今の工程の名前（最後の「工程 i/N「名前／…」」の知らせから）"""
    for s in reversed(said):
        if s.startswith("工程 ") and "「" in s:
            return s.split("「", 1)[1].split("／", 1)[0].split("」", 1)[0]
    return ""


def hand_redraw(mask):
    box = mask.getbbox() if mask is not None else None
    return bool(box and box[0] <= 30 and box[2] >= 10 and box[1] <= 30 and box[3] >= 10)


class ProLineartCompleteTest(unittest.TestCase):
    def test_six_finger_line_art_is_fixed_in_the_line_art_stage(self):
        said = []
        state = {"fixed": False, "at": []}

        class Painter(Rec):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                if hand_redraw(mask) and pt.line_like(image):
                    state["at"].append(stage_of(said))
                    state["fixed"] = True
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                return dict(HAND) if pt.line_like(image) and not state["fixed"] else dict(CLEAN_HAND)

        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            got = pro_stop.draw(Painter(), "1girl, waving, red scarf", 7, (64, 96), Path(d) / "s", checks=Checks,
                                prefer_quality=True, pause_key="lineart-complete", say=said.append)
        self.assertTrue(state["at"], [s for s in said if "手" in s and not s.startswith("工程 ")])
        self.assertEqual(set(state["at"]), {"線画"}, state["at"])   # 線の絵の手は線画で描き直す。清書では描き直さない
        self.assertTrue(any(s.startswith("「線画／確かめ直す 手」") and "崩れは見つかりませんでした" in s for s in said),
                        [s for s in said if "線画" in s and "手" in s])
        self.assertFalse([s for s in said if s.startswith("「清書／") and "手" in s and "崩れ " in s])
        self.assertFalse([f for f in got.get("left") or [] if "指" in str(f)], got.get("left"))

    def test_clean_up_that_changes_the_hand_goes_back_to_the_line_art_shape(self):
        said = []
        line_boxes = []
        model_at = []

        def crop(image):
            return np.asarray(image.convert("L").crop(BOX), np.int16)

        class Painter(Rec):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                if hand_redraw(mask) and pt.line_like(image):
                    model_at.append(stage_of(said))
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                if not pt.line_like(image):
                    return dict(CLEAN_HAND)
                if stage_of(said) == "線画":
                    line_boxes.append(crop(image))   # 線画の手の形（線画では崩れていない）
                    return dict(CLEAN_HAND)
                now = crop(image)
                same = any(np.abs(now - b).max() <= pt.REF_FAR for b in line_boxes)
                return dict(CLEAN_HAND) if same else dict(HAND)   # 清書が線画の手の形を変えた

        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            got = pro_stop.draw(Painter(), "1girl, waving, red scarf", 7, (64, 96), Path(d) / "s", checks=Checks,
                                prefer_quality=True, pause_key="cleanup-shape", say=said.append)
        self.assertTrue(line_boxes)
        self.assertNotIn("清書", model_at, model_at)   # 清書は模型で形を描き直さない
        self.assertTrue(any("線画の形へ戻" in s for s in said), [s for s in said if "清書" in s and "手" in s])
        self.assertFalse([f for f in got.get("left") or [] if "指" in str(f)], got.get("left"))


if __name__ == "__main__":
    unittest.main()
