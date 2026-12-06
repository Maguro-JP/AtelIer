"""頼んだ通りに描けたかを測る台の、前の版と後の版の比べ（model-verify.yml を前の版を書いて起動する）で、学びの並べ替え
（atelier/words/learning.py の adjust）を変えた版の差を測れるかを見る。

学びの並べ替えは、作業の置き場（ATELIER_HOME）の学びの記録（draw_log.jsonl）で描かれにくいタグを、描く言葉の前に出す。
Actions の機械の置き場は空なので、記録を置かずに比べると、並べ替えを止めた版と効かせた版で模型に渡る言葉が 30 本とも同じになり、
表は差なしと出る（並べ替えの無力化を解除した変更を、比べても見分けられなかった）。比べでは、前の版と後の版の両方に
同じ試しの記録を置いてから描く。
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

REPO = "cagliostrolab/animagine-xl-4.0"   # タグで頼む模型（比べの既定の模型）
WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


class FakePainter:
    """模型を読まずに、Painter.paint に渡った描く言葉と禁止ワードを覚える"""
    sent: list = []
    stop = False

    def __init__(self, model=REPO, steps=24, size=(832, 1216), guidance=5.0):
        self.model, self.steps, self.size, self.guidance = model, steps, size, guidance
        self.avoid = ""

    def paint(self, prompt, seed, **kw):
        FakePainter.sent.append((prompt, self.avoid))
        from PIL import Image
        return Image.new("RGB", (8, 8))


def _adjust_before(prompt, model="", rng=None):
    """並べ替えを止めていた版（学びの早い return があった版）の adjust"""
    return prompt, [], True


class AdherenceBenchLearning(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        self.home.mkdir()
        env = mock.patch.dict(os.environ, {"ATELIER_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)

    def _draw(self, name: str, before: bool) -> list[tuple[str, str, dict]]:
        """30 本を台の AI モードで描き、(描く言葉, 禁止ワード, 絵の記録) を頼みの順に返す"""
        from atelier.bench import adherence_bench as ab
        from atelier.words import learning
        out = Path(self.tmp.name) / name
        FakePainter.sent = []
        patches = [mock.patch("atelier.ai.engine.Painter", FakePainter)]
        if before:
            patches.append(mock.patch.object(learning, "adjust", _adjust_before))
        for p in patches:
            p.start()
        try:
            ab.draw(out, REPO, 0, 1, 7, way="ai")
        finally:
            for p in reversed(patches):
                p.stop()
        metas = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(out.glob("*-s7.json"))]
        self.assertEqual(len(metas), len(FakePainter.sent))
        return [(p, n, m) for (p, n), m in zip(FakePainter.sent, metas)]

    def test_trial_record_tells_the_reorder_apart(self):
        from atelier.bench import adherence_bench as ab
        # 記録の無い置き場では、並べ替えを止めた版と効かせた版の言葉が同じになる（この試験が見分けたい差が、記録で初めて出る）
        empty_before, empty_after = self._draw("empty-before", True), self._draw("empty-after", False)
        self.assertEqual([r[:2] for r in empty_before], [r[:2] for r in empty_after])
        ab.learn_log(REPO)
        self.assertTrue((self.home / "draw_log.jsonl").exists(), "試しの記録を作業の置き場に書いていない")
        before, after = self._draw("trial-before", True), self._draw("trial-after", False)
        self.assertEqual(len(before), len(ab.sentences()))
        changed = [i for i, (b, a) in enumerate(zip(before, after)) if b[0] != a[0]]
        moved = [i for i, (_p, _n, meta) in enumerate(after) if meta.get("moved")]
        # 言葉が変わったのは、学びがタグを前に出した頼みだけ（台の記録の moved で、どの頼みに学びが効いたかを数えられる）。
        # 前に出すタグが人数のタグ（1girl など）の頼みは、並べ替え（engine.emphasize）が人数のタグを動かさないので、並びが変わらない
        self.assertLessEqual(set(changed), set(moved))
        self.assertGreaterEqual(len(changed), len(before) // 2, "試しの記録で並べ替えの効く頼みが半分に届かない")
        for i in changed:
            b, a = before[i], after[i]
            # 並べ替えだけで、語の足し引きと禁止ワードの違いは無い（頼みの語を 1 つも落とさない）
            self.assertEqual(sorted(t.strip() for t in b[0].split(",")), sorted(t.strip() for t in a[0].split(",")))
            self.assertEqual(b[1], a[1])
        # 前の版の組と後の版の組は、別のジョブでそれぞれ記録を書く。書くたびに同じ記録になる（足し重ねない、時刻で揺れない）
        first = (self.home / "draw_log.jsonl").read_text(encoding="utf-8")
        ab.learn_log(REPO)
        self.assertEqual((self.home / "draw_log.jsonl").read_text(encoding="utf-8"), first)

    def test_workflow_puts_the_same_trial_record_on_both_sides_before_drawing(self):
        d = yaml.safe_load((WORKFLOWS / "model-verify.yml").read_text(encoding="utf-8"))
        on = d.get("on", d.get(True)) or {}   # PyYAML は on: を真偽値の True として読む
        inputs = (on.get("workflow_dispatch") or {}).get("inputs") or {}
        self.assertIn("learn", inputs, "学びの記録を置くかを起動のときに選べない")
        self.assertEqual(sorted(inputs["learn"].get("options", [])), ["none", "trial"])
        job = next(j for j in d["jobs"].values()
                   if any("adherence_bench draw" in str(s.get("run", "")) for s in j.get("steps", [])))
        steps = job["steps"]
        draw_at = next(i for i, s in enumerate(steps) if "adherence_bench draw" in str(s.get("run", "")))
        put_at = next((i for i, s in enumerate(steps) if "adherence_bench learnlog" in str(s.get("run", ""))), None)
        self.assertIsNotNone(put_at, "比べで学びの試しの記録を置く手順が無い")
        put, draw = steps[put_at], steps[draw_at]
        self.assertLess(put_at, draw_at, "試しの記録を描いたあとに置いている")
        self.assertIn("inputs.learn", str(put.get("if", "")))
        self.assertIn("trial", str(put.get("if", "")))
        self.assertIn("timeout-minutes", put, "試しの記録を書く手順に時間の上限が無い（止まると 6 時間の枠を食う）")
        # 描く手順と同じ作業の置き場・同じ模型の頼み方で書く（置き場が違うと、描くときに記録を読まない）
        self.assertEqual(put.get("env", {}).get("ATELIER_HOME"), draw.get("env", {}).get("ATELIER_HOME"))
        self.assertEqual(put.get("env", {}).get("MODEL"), draw.get("env", {}).get("MODEL"))
        self.assertIn("$MODEL", str(put.get("run", "")))
        # 前と後に同じ記録を置く: 描く版の木（前と後で違う）ではなく、台と同じ起動した版で書き、組（side）を見ない
        self.assertNotIn("tree", str(put.get("working-directory", "")))
        self.assertNotIn("matrix.side", str(put))


if __name__ == "__main__":
    unittest.main()
