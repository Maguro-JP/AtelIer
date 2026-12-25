"""A rejected stage does not turn into a finished Pro result."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import ImageDraw

from atelier.ai import finish_recipes, phase_dirt, phases
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec


class ProductionRecoveryTest(unittest.TestCase):
    def draw_job(self, bad_attempts, lighter=False, limit=None):
        """仕上げの筆が bad_attempts 回だけ絵を崩す。lighter なら崩れ（描かれていない物の数）が回ごとに 1 つずつ減る。
        limit は、終わらなかったときに試験を止めるための回数（届いたら「止める」を押す）"""
        lost = ["apple", "leaf", "stem", "table", "plate", "cloth"]
        seen = []

        class Checks(Clean):
            @staticmethod
            def request(image, prompt):
                r, g, count = image.getpixel((16, 20))
                missing = lost[:count] if (r, g) == (124, 17) else []
                return {"readable": True, "missing": missing, "extra": [], "read": {}}

        def finish(op, image, source, **kw):
            if op.key != "edges":
                return image, [], "not needed"
            seen.append(kw.get("conservative", 0))
            if limit is not None and len(seen) >= limit:
                painter.stop = True
            if len(seen) > bad_attempts:
                return image, [], "not needed"
            out = image.copy()
            ImageDraw.Draw(out).rectangle((12, 15, 21, 25), fill=(124, 17, len(lost) - len(seen) + 1 if lighter else 1))
            return out, [object()], None

        def allow(before, after, **kw):
            return after if after is not None else before, [], {}

        painter = Rec()
        painter.stop = False

        def say(message):
            # 偽の模型の絵は、ほかの検品（色の散り・線の途切れ）を通らない。全部の工程が済んで直しの工程を足し始めたら、
            # 利用者が「止める」を押す（止めのボタンのほかに描き終える道は無い。tests/test_no_step_cap.py）
            if "直しの工程を足して続けます" in message and limit is None:
                painter.stop = True

        with TemporaryDirectory() as d, patch.object(finish_recipes, "render_pass", side_effect=finish), \
                patch.object(phase_dirt, "admit", side_effect=allow), patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            try:
                got = phases.draw(painter, "red apple, oil painting", 7, (64, 96), Path(d) / "stage", say=say,
                                  checks=Checks, prefer_quality=True, pause_key="pro-recovery")
            except Exception as e:   # noqa: BLE001
                self.assertEqual(type(e).__name__, "Stopped", e)
                self.assertTrue(limit is None or len(seen) < limit, "終わらずに、試験の止めで止まった")
                got = json.loads((Path(d) / "stage" / "phases.json").read_text(encoding="utf-8"))
            saved = pause_keep.state("pro-recovery")
        return got, seen, saved

    def test_bad_detail_returns_to_detail_instead_of_starting_final_check(self):
        got, seen, _saved = self.draw_job(2)
        self.assertEqual(seen[:3], [0, 1, 2])
        rows = [row for row in got["history"] if row["phase"] == "仕上げ"]
        self.assertEqual([r["recovery"]["target"] for r in rows if "recovery" in r],
                         ["仕上げ", "仕上げ"])
        # 仕上げの手法の崩れは仕上げへ戻って直す。#453 で影の前へ移った細部まで戻って、影・明暗・ハイライトを描き直さない
        after = [r["phase"] for r in got["history"][got["history"].index(rows[0]):got["history"].index(rows[2])]]
        self.assertEqual(set(after), {"仕上げ"}, after)

    def test_recovery_does_not_stop_when_the_methods_run_out(self):
        """崩れが軽くなっている間は、用意した直し方（2 つ）を使い切っても打ち切らず、直し方を回して仕上げへ戻り続け、
        崩れが消えたら先へ進む。前は 2 回で止めて利用者に聞き、未完成で返した"""
        got, seen, _saved = self.draw_job(5, lighter=True)
        self.assertEqual(seen[:6], [0, 1, 2, 3, 4, 5])
        self.assertFalse(got.get("asked"))
        methods = [r["recovery"]["method"] for r in got["history"] if r["phase"] == "仕上げ" and "recovery" in r]
        self.assertEqual(len(methods), 5)
        self.assertEqual(methods[2], methods[0])   # 使い切ったら初めの直し方に戻る
        self.assertTrue(any(r["phase"] == "仕上げ" for r in got["history"]))   # 崩れが消えたあと、先の工程へ進んだ

    def test_finish_does_not_repeat_the_same_broken_output_forever(self):
        """仕上げの筆が毎回同じ所を同じに崩すなら、仕上げの初めへ戻り続けず、崩れる前の絵で先へ進む（B-680）。
        前はここに止める条件が無く、仕上げの頭から同じ筆と同じ直しを終わりなく繰り返した"""
        limit = 12
        got, seen, _saved = self.draw_job(10 ** 6, limit=limit)
        self.assertLess(len(seen), limit, "同じ崩れのまま仕上げへ戻り続けた")
        self.assertIsNotNone(got.get("image"))
        self.assertEqual(seen[:3], [0, 1, 2])   # 控えめにする直し方は全部試す
        rows = [r for r in got["history"] if r["phase"] == "仕上げ"]
        self.assertTrue(rows)
        # 仕上げの筆が入っていないことを、残った崩れとして出す（黙って「完成」にしない）
        self.assertFalse(got.get("complete"))
        self.assertTrue(any("描いた物が入っていません" in f for f in got["left"]), got["left"])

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
