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


if __name__ == "__main__":
    unittest.main()
