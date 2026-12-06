"""改悪しない決まり（描く言葉・打ち消し・既定・検品に触る変更は、前の版と同じ頼み・同じ種で、頼んだ通りに描けたかの点を
比べる）を流す口が、GitHub Actions にあるかを見る。

比べは、前の版と後の版をそれぞれ置いて同じ模型・同じ種で描き（draw）、同じ読み方で数え（score）、並べる（table）。
重い（SDXL を CPU で 1 枚 10 分ほど、工程を重ねる描き方は 1 枚に数時間）ので手元では流さず、Actions で流す。
この口が無くなると、言葉を変える変更が比べずに入る（前に比べのワークフローが消え、描く言葉・Pro モードの土台選び・
2 段の手の直しを変えた版が、点を取らずに入った）。
"""
import unittest
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


def _runs(job: dict) -> str:
    return "\n".join(str(s.get("run", "")) for s in job.get("steps", []))


def _env(job: dict) -> str:
    return "\n".join(str(v) for s in job.get("steps", []) for v in (s.get("env") or {}).values())


class AdherenceBenchWorkflow(unittest.TestCase):
    def _find(self):
        for f in sorted(WORKFLOWS.glob("*.yml")):
            d = yaml.safe_load(f.read_text(encoding="utf-8"))
            jobs = d.get("jobs") or {}
            draw = [j for j in jobs.values() if "adherence_bench draw" in _runs(j)]
            score = [j for j in jobs.values() if "adherence_bench score" in _runs(j) and "adherence_bench table" in _runs(j)]
            if draw and score:
                # PyYAML は on: を真偽値の True として読む
                return f.name, d.get("on", d.get(True)) or {}, draw[0], score[0]
        self.fail("前の版と後の版を描いて並べる口（adherence_bench の draw・score・table）が、どの workflow にもありません")

    def test_before_and_after_are_drawn_with_the_same_model_and_seed_and_put_side_by_side(self):
        name, on, draw, score = self._find()
        sides = draw.get("strategy", {}).get("matrix", {}).get("side")
        self.assertEqual(sides, ["before", "after"], f"{name}: 前の版と後の版の両方を描いていない")
        # 描く版は組（side）で決め、模型・種・描き方は両方で同じ物を渡す（描く手順の中で side を見ない）
        draw_step = next(s for s in draw["steps"] if "adherence_bench draw" in str(s.get("run", "")))
        self.assertNotIn("matrix.side", str(draw_step), f"{name}: 前と後で描く条件が変わる")
        self.assertIn("matrix.side", _runs(draw) + _env(draw), f"{name}: 描く版を前と後で置き替えていない")
        # 前の版は起動のときに選べる（すでに main に入った変更も、その前の版と比べられるように）
        inputs = (on.get("workflow_dispatch") or {}).get("inputs") or {}
        self.assertIn("before", inputs, f"{name}: 前の版を選ぶ入力が無い")
        self.assertIn("after", inputs, f"{name}: 後の版を選ぶ入力が無い")
        # 描き方は、台の描けるもの全部を選べる（AI モードだけでなく、Pro モード・2 段・おまかせも比べられる）
        from atelier.bench import adherence_bench as ab
        self.assertEqual(sorted(inputs.get("way", {}).get("options", [])), sorted(ab.WAYS), f"{name}: 選べる描き方が台と違う")
        for job in (draw, score):
            self.assertIn("timeout-minutes", job, f"{name}: 時間の上限の無いジョブがある")
        self.assertIn("GITHUB_STEP_SUMMARY", _runs(score), f"{name}: 並べた表を実行の画面に出していない")


if __name__ == "__main__":
    unittest.main()
