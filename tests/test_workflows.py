"""GitHub Actions の workflow のファイルが壊れていないかを止める。正規表現で書き換えたとき、組と手順まで消して
YAML が壊れ、push した run がジョブ 0 個のまま落ちた（run 46239155464）"""
import unittest
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


class WorkflowFilesTest(unittest.TestCase):
    def test_every_workflow_is_valid_yaml_with_steps(self):
        files = sorted(WORKFLOWS.glob("*.yml"))
        self.assertTrue(files)
        for f in files:
            with self.subTest(f.name):
                d = yaml.safe_load(f.read_text(encoding="utf-8"))
                self.assertIsInstance(d, dict, f.name)
                jobs = d.get("jobs") or {}
                self.assertTrue(jobs, f"{f.name}: ジョブが無い")
                for name, job in jobs.items():
                    if "uses" in job:   # 別の workflow を呼ぶジョブは、手順を持たない
                        continue
                    self.assertTrue(job.get("steps"), f"{f.name} の {name}: 手順（steps）が無い")

    def test_precise_fast_matrix_names(self):
        d = yaml.safe_load((WORKFLOWS / "precise-fast.yml").read_text(encoding="utf-8"))
        names = [m["name"] for m in d["jobs"]["precise-fast"]["strategy"]["matrix"]["include"]]
        self.assertEqual(names, ["small", "handqc", "same", "atarigen"])
        # アタリの手を切り出す組は重いので、only で名指ししたときだけ動く（既定の回では手順を飛ばす）
        picked = d["jobs"]["precise-fast"]["env"]["PICKED"]
        self.assertIn("matrix.name != 'atarigen'", picked)

    def test_precise_fast_can_draw_the_strokes(self):
        """ラフ画とアタリの見せる絵はアプリの筆の部品（PySide6）で描く。部品が無いと、土台から抜いた線と下描きを保存していた"""
        text = (WORKFLOWS / "precise-fast.yml").read_text(encoding="utf-8")
        d = yaml.safe_load(text)
        steps = d["jobs"]["precise-fast"]["steps"]
        self.assertTrue(any("PySide6" in str(s.get("run", "")) and "libegl1" in str(s.get("run", "")) for s in steps))
        # 思考の模型を選ぶ・入れる段も phase_bench を呼ぶので、描く段（fast-out へ書き出す段）を名指しで見る
        bench = [s for s in steps if "atelier.bench.phase_bench fast-out" in str(s.get("run", ""))]
        self.assertEqual(len(bench), 1)
        self.assertEqual(bench[0]["env"]["QT_QPA_PLATFORM"], "offscreen")

    def test_precise_fast_steps_skip_unpicked(self):
        """選ばれていない組（既定の atarigen）は checkout をしないので、python を呼ぶ段も同じく飛ばす。飛ばさないと
        置き場の無いまま phase_bench を呼んで、その組が落ちる"""
        d = yaml.safe_load((WORKFLOWS / "precise-fast.yml").read_text(encoding="utf-8"))
        for s in d["jobs"]["precise-fast"]["steps"]:
            if "python" in str(s.get("run", "")) or "actions/cache" in str(s.get("uses", "")):
                self.assertIn("env.PICKED == 'true'", str(s.get("if", "")), s.get("name") or s.get("uses"))


if __name__ == "__main__":
    unittest.main()
