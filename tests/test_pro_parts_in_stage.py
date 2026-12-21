"""Pro の色の工程で見つけた手・足・顔の崩れ（6 本指の手など）を、その工程の中で囲みだけ描き直して直す（B-456）。

前はパーツをアタリと仕上げでしか直さず、Pro のアタリには模型の描き直しが無く、仕上げの直しは囲みを土台の画素へ戻すだけだった。
土台からある 6 本指の手は、清書から仕上げまで「確かめるだけ」で通り、最後に残った崩れになった（hires-bench の上げた手。
本物の検品は下塗りの手本で「指が多い（親指の外に 5 本。4 本のはず）」を返していた）。

偽の検品は、色の絵の手に 6 本指を返し、手の囲みが描き直されたら通す。確かめること:
- 下塗りの確かめで手の崩れを見つけ、その工程の中で模型の囲みの描き直しを呼ぶ
- 描き直したあと、同じ工程の確かめ直しで崩れが消え、残った崩れに手が無い
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import Clean, Rec  # noqa: E402
from tests.test_phases import CLEAN_HAND, HAND  # noqa: E402


class ProPartsInStageTest(unittest.TestCase):
    def test_six_finger_hand_is_redrawn_in_the_underpaint(self):
        state = {"fixed": False}

        class Painter(Rec):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                box = mask.getbbox() if mask is not None else None
                if box and box[0] <= 30 and box[2] >= 10 and box[1] <= 30 and box[3] >= 10:
                    state["fixed"] = True   # 手の囲み（HAND の box）を描き直した
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                color = not pt.line_like(image)
                return dict(HAND) if color and not state["fixed"] else dict(CLEAN_HAND)

        said = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            painter = Painter()
            got = pro_stop.draw(painter, "1girl, waving, red scarf", 7, (64, 96), Path(d) / "s", checks=Checks,
                                prefer_quality=True, pause_key="parts-in-stage", say=said.append)
        self.assertTrue(state["fixed"], [s for s in said if "手" in s and not s.startswith("工程 ")])
        self.assertTrue(any(s.startswith("「下塗り／確かめ直す 手」") and "崩れは見つかりませんでした" in s for s in said),
                        [s for s in said if "下塗り" in s and "手" in s])
        self.assertFalse([f for f in got.get("left") or [] if "指" in str(f)], got.get("left"))

    def test_six_finger_hand_in_the_line_art_is_redrawn_in_the_line_stage(self):
        """線画・清書の線の絵の手も数える（B-456 の残り）。前は線の工程の項目に手が無く、線の絵の 6 本指は確かめるだけで通った"""
        state = {"fixed": False, "line_redraws": 0}

        class Painter(Rec):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                box = mask.getbbox() if mask is not None else None
                if box and box[0] <= 30 and box[2] >= 10 and box[1] <= 30 and box[3] >= 10 and pt.line_like(image):
                    state["fixed"] = True   # 線の絵の手の囲み（HAND の box）を描き直した
                    state["line_redraws"] += 1
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                return dict(HAND) if pt.line_like(image) and not state["fixed"] else dict(CLEAN_HAND)

        said = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            got = pro_stop.draw(Painter(), "1girl, waving, red scarf", 7, (64, 96), Path(d) / "s", checks=Checks,
                                prefer_quality=True, pause_key="parts-in-line", say=said.append)
        self.assertTrue(state["fixed"], [s for s in said if "手" in s and not s.startswith("工程 ")])
        self.assertTrue(any(s.startswith(("「線画／確かめ直す 手」", "「清書／確かめ直す 手」")) and "崩れは見つかりませんでした" in s
                            for s in said), [s for s in said if ("線画" in s or "清書" in s) and "手" in s])
        self.assertFalse([f for f in got.get("left") or [] if "指" in str(f)], got.get("left"))


if __name__ == "__main__":
    unittest.main()
