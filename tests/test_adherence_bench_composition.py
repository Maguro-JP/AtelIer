"""頼んだ通りに描けたかを測る台の、前の版と後の版の比べ（model-verify.yml を前の版を書いて起動する）で、構図の言葉
（atelier/ai/composition.py の add）を変えた版の差を測れるかを見る。

構図の言葉は、頼みに意図の言葉（迫力、静か など）が書かれているときだけ足す（user-requests.md の R11）。頼み 30 本
（tests/test_words.py の SENTENCES）には意図の言葉が無いので、構図の言葉を止めた版と足す版で模型に渡る言葉が 30 本とも同じになり、
構図を変えた版を比べても表は差なしと出る。構図を変えた版は、意図の言葉のある頼み（台の INTENT_SENTENCES）で比べる。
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
    """模型を読まずに、Painter.paint に渡った描く言葉を覚える"""
    sent: list = []
    stop = False

    def __init__(self, model=REPO, steps=24, size=(832, 1216), guidance=5.0):
        self.model, self.steps, self.size, self.guidance = model, steps, size, guidance
        self.avoid = ""

    def paint(self, prompt, seed, **kw):
        FakePainter.sent.append(prompt)
        from PIL import Image
        return Image.new("RGB", (8, 8))


def _no_composition(text, prompt, tags=True):
    """構図の言葉を足さない版の composition.add"""
    return prompt, ""


class AdherenceBenchComposition(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"ATELIER_HOME": str(Path(self.tmp.name) / "home")})
        env.start()
        self.addCleanup(env.stop)

    def _draw(self, name: str, texts: str, composition_on: bool) -> list[str]:
        from atelier.ai import composition
        from atelier.bench import adherence_bench as ab
        FakePainter.sent = []
        patches = [mock.patch("atelier.ai.engine.Painter", FakePainter)]
        if not composition_on:
            patches.append(mock.patch.object(composition, "add", _no_composition))
        for p in patches:
            p.start()
        try:
            ab.draw(Path(self.tmp.name) / name, REPO, 0, 1, 7, way="ai", texts=texts)
        finally:
            for p in reversed(patches):
                p.stop()
        metas = [json.loads(f.read_text(encoding="utf-8")) for f in sorted((Path(self.tmp.name) / name).glob("*-s7.json"))]
        self.assertEqual([m["prompt"] for m in metas], FakePainter.sent)
        return list(FakePainter.sent)

    def test_intent_sentences_tell_a_composition_change_apart(self):
        from atelier.ai import composition
        from atelier.bench import adherence_bench as ab
        # 意図の言葉の頼みは、構図の表の意図を 1 つずつ全部通る（どの意図の構図を変えても、どれかの頼みの言葉が変わる）
        picked = {c.name for t in ab.sentences("intent") for _w, c in composition.pick(t)}
        self.assertEqual(picked, {c.name for _ja, _en, c in composition.TABLE}, "意図の言葉の頼みが、構図の表の意図を全部通っていない")
        # 頼み 30 本では、構図の言葉を止めた版と足す版の言葉が同じ（この差が、意図の言葉の頼みで初めて出る）
        self.assertEqual(self._draw("words-off", "words", False), self._draw("words-on", "words", True))
        off, on = self._draw("intent-off", "intent", False), self._draw("intent-on", "intent", True)
        self.assertEqual(len(on), len(ab.sentences("intent")))
        self.assertTrue(all(a != b for a, b in zip(off, on)), "構図の言葉を止めた版と足す版で、言葉が同じ頼みがある")
        for a, b in zip(off, on):   # 足すのは構図の言葉だけで、頼みの語は 1 つも落とさない
            self.assertTrue({t.strip() for t in a.split(",")} <= {t.strip() for t in b.split(",")})

    def test_workflow_lets_the_comparison_use_the_intent_sentences(self):
        from atelier.bench import adherence_bench as ab
        d = yaml.safe_load((WORKFLOWS / "model-verify.yml").read_text(encoding="utf-8"))
        on = d.get("on", d.get(True)) or {}   # PyYAML は on: を真偽値の True として読む
        inputs = (on.get("workflow_dispatch") or {}).get("inputs") or {}
        self.assertIn("texts", inputs, "比べの頼みを起動のときに選べない")
        self.assertEqual(sorted(inputs["texts"].get("options", [])), sorted(ab.TEXTS))
        steps = [s for j in d["jobs"].values() for s in j.get("steps", [])]
        for cmd in ("adherence_bench draw", "adherence_bench learnlog"):
            step = next(s for s in steps if cmd in str(s.get("run", "")))
            self.assertIn("inputs.texts", str(step.get("env", {})), f"{cmd} に比べの頼みを渡していない")
            self.assertIn("$TEXTS", str(step.get("run", "")), f"{cmd} に比べの頼みを渡していない")
        # 組の数は頼みの数を超えない（超えた組は描く物が無く、機械を空で使う）
        plan = next(s for s in steps if "count=" in str(s.get("run", "")))
        self.assertIn("inputs.texts", str(plan.get("env", {})))


if __name__ == "__main__":
    unittest.main()
