"""仕上げの筆が絵を崩しても、仕上げの初めへ戻って描き直さず、元の絵の色で上から塗り重ねて描き終わること。

前は崩した出力を捨てて仕上げの初めへ戻り、控えめな筆で描き直した。直し方を使い切ると、筆の入っていない絵で終わった（B-680、B-832）"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import ImageDraw

from atelier.ai import finish_recipes, phase_dirt, phases
from atelier.files import pause_keep
from tests import pro_stop
from tests.test_phase_tools import Clean, Rec

BROKEN = (124, 17, 1)


class ProductionRecoveryTest(unittest.TestCase):
    def draw_job(self, always=False):
        """仕上げの筆が絵の一部を別の色で潰す。always なら、検品は塗り重ねた後の絵にも同じ崩れを読み続ける（元の絵には読まない）。
        返すのは (結果, 仕上げの筆を掛けた回数, 知らせ)"""
        seen, said, base = [], [], []

        class Checks(Clean):
            @staticmethod
            def request(image, prompt):
                base.append(image) if not base else None
                lost = image.convert("RGB").getpixel((16, 20)) == BROKEN or (always and bool(seen) and image is not base[0])
                return {"readable": True, "missing": ["apple"] if lost else [], "extra": [], "read": {}}

        def finish(op, image, source, **kw):
            if op.key != "edges":
                return image, [], "not needed"
            seen.append(kw.get("conservative", 0))
            if len(seen) > 12:
                raise AssertionError("仕上げを繰り返しています")
            out = image.copy()
            ImageDraw.Draw(out).rectangle((12, 15, 21, 25), fill=BROKEN)
            return out, [object()], None

        def allow(before, after, **kw):
            return after if after is not None else before, [], {}

        with TemporaryDirectory() as d, patch.object(finish_recipes, "render_pass", side_effect=finish), \
                patch.object(phase_dirt, "admit", side_effect=allow), patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            got = pro_stop.draw(Rec(), "red apple, oil painting", 7, (64, 96), Path(d) / "stage", say=said.append,
                                checks=Checks, prefer_quality=True, pause_key="pro-recovery")
        self.assertFalse([r for r in got["history"] if r["phase"] == "仕上げ" and ("recovery" in r or "shape_back" in r)])
        self.assertEqual(seen, [0], "仕上げの初めへ戻って、筆を描き直した")
        return got, said

    def test_a_ruined_finish_is_painted_over_in_place(self):
        got, said = self.draw_job()
        self.assertTrue(any("塗り重ねました" in m for m in said), said[-10:])
        self.assertNotEqual(got["image"].convert("RGB").getpixel((16, 20)), BROKEN)
        self.assertFalse([f for f in got["left"] if "apple" in str(f)], got["left"])

    def test_a_flaw_that_never_clears_ends_and_is_reported(self):
        """同じ崩れを読み続けても、終わりなく直さず、黙って「完成」にもしない"""
        got, _said = self.draw_job(always=True)
        self.assertFalse(got["complete"])
        self.assertTrue([f for f in got["left"] if "apple" in str(f)], got["left"])

    def test_engine_describes_blocked_underpaint_as_unfinished(self):
        from atelier.ai.engine import Studio
        from atelier.bench.phase_bench import Words

        with TemporaryDirectory() as d:
            studio = Studio(Words(), Rec(), Path(d))
            messages = []
            result = {
                "phases": [], "history": [], "total": 11, "checked": True,
                "left": ["斑点が残っています"], "complete": False, "image": None,
                "asked": {"phase": "下塗り", "item": "斑点"},
            }
            from atelier.files.pause_keep import Paused
            with patch.object(phases, "draw", return_value=result), \
                    patch.object(studio, "_save") as save, \
                    patch.object(studio, "_inspect"), self.assertRaises(Paused):
                studio._draw_phases("red apple", 7, "", (64, 96), messages.append, None, None)
            self.assertTrue(any("下塗り" in m and "未完成" in m for m in messages), messages)
            self.assertFalse(any("最後の工程まで描きました" in m for m in messages), messages)
            self.assertFalse(studio.last_passed)
            save.assert_not_called()
