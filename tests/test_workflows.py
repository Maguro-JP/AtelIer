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

    def test_regression_runs_when_only_tests_or_scripts_change(self):
        # 試験と、試験を流す台本だけを変えた push でも回帰の試験を流す。paths に無いと、試験だけを直した・足した commit は
        # Actions のどこでも確かめられないままマージできた（試験の直しが正しいかを見る所が無かった）
        d = yaml.safe_load((WORKFLOWS / "atelier-e2e.yml").read_text(encoding="utf-8"))
        on = d.get("on") or d.get(True)   # YAML 1.1 は on を真偽値として読む
        paths = on["push"]["paths"]
        for need in ("atelier/**", "tests/**", "scripts/**"):
            self.assertIn(need, paths, f"atelier-e2e.yml の push の paths に {need} が無い")

    def test_pull_request_runs_only_the_picture_comparison(self):
        # 作業ブランチの push が同じ試験を流すので、PR の回で組み立てと回帰の試験を 2 度流さない。見比べは PR でだけ流し、
        # 工程のコードを変えた PR では必ず起きる
        d = yaml.safe_load((WORKFLOWS / "atelier-e2e.yml").read_text(encoding="utf-8"))
        paths = (d.get("on") or d.get(True))["pull_request"]["paths"]
        for need in ("atelier/ai/**", "atelier/paint/**", "atelier/qc/**", "atelier/assets/extensions.json"):
            self.assertIn(need, paths)
        for name in ("regression", "build", "apk"):
            self.assertEqual(d["jobs"][name]["if"], "github.event_name != 'pull_request'", name)
        job = d["jobs"]["no-worse"]
        self.assertEqual(job["if"], "github.event_name == 'pull_request'")
        self.assertLessEqual(job["timeout-minutes"], 15)
        run = next(s for s in job["steps"] if "no_worse.py" in s.get("run", ""))
        self.assertFalse({"if", "continue-on-error"} & set(run) or "continue-on-error" in job or "||" in run["run"])
        shards = job["strategy"]["matrix"]["shard"]
        self.assertEqual(shards, [f"{i}/{len(shards)}" for i in range(1, len(shards) + 1)])   # 流さない組があると、その絵を見ずに通る

    def test_release_waits_for_every_test(self):
        # regression を待たずに Release していた間は、試験が落ちて知らせていた不具合がそのまま配られた。
        # 待つ相手か条件のどちらかが欠けても、落ちた版が出る（always() が付いているので、needs だけでは止まらない）
        job = yaml.safe_load((WORKFLOWS / "atelier-e2e.yml").read_text(encoding="utf-8"))["jobs"]["release"]
        needs = ("regression", "windows", "windows-gui", "apk")
        self.assertEqual(set(job["needs"]), set(needs))
        terms = [t.strip() for t in job["if"].split("&&")]
        self.assertNotIn("||", job["if"], "どれか 1 つで通る抜け道がある")
        for name in needs:
            self.assertIn(f"needs.{name}.result == 'success'", terms, f"{name} の成功を条件にしていない")

    def test_regression_cannot_pass_while_failing(self):
        # 試験が落ちても regression が成功と数えられる書き方（continue-on-error）があると、Release の条件が意味を失う
        job = yaml.safe_load((WORKFLOWS / "atelier-e2e.yml").read_text(encoding="utf-8"))["jobs"]["regression"]
        self.assertNotIn("continue-on-error", job)
        for step in job["steps"]:
            self.assertNotIn("continue-on-error", step, step.get("name"))
        shards = job["strategy"]["matrix"]["shard"]
        self.assertEqual(shards, [f"{i}/{len(shards)}" for i in range(1, len(shards) + 1)])   # 流さない組があると、その試験を見ずに通る

    def test_apk_is_signed_with_the_same_key_every_release(self):
        # build.gradle は APK_KEYSTORE_FILE などの環境変数があればその鍵で署名する。workflow が secrets を渡していなかったので
        # 組むたびに debug の鍵で署名され、Release ごとに証明書が変わり、スマホでは古いアプリを消さないと入れられなかった
        gradle = (WORKFLOWS.parents[1] / "android" / "app" / "build.gradle").read_text(encoding="utf-8")
        steps = yaml.safe_load((WORKFLOWS / "atelier-e2e.yml").read_text(encoding="utf-8"))["jobs"]["apk"]["steps"]
        build = next(s for s in steps if "assembleRelease" in s.get("run", ""))
        key = next(s for s in steps if "APK_KEYSTORE_BASE64" in (s.get("env") or {}))
        self.assertLess(steps.index(key), steps.index(build), "鍵を置く手順が組む手順より後にある")
        self.assertIn("APK_KEYSTORE_FILE=", key["run"])
        for name in ("APK_KEYSTORE_FILE", "APK_KEYSTORE_PASSWORD", "APK_KEY_ALIAS", "APK_KEY_PASSWORD"):
            self.assertIn(f'System.getenv("{name}")', gradle)
        for name in ("APK_KEYSTORE_PASSWORD", "APK_KEY_ALIAS", "APK_KEY_PASSWORD"):
            self.assertEqual(build["env"][name], "${{ secrets.%s }}" % name)
        self.assertTrue(any("apk_signer.py" in s.get("run", "") for s in steps[steps.index(build):]),
                        "組んだ APK を前の Release と比べる手順が無い")

    def test_precise_fast_matrix_names(self):
        d = yaml.safe_load((WORKFLOWS / "precise-fast.yml").read_text(encoding="utf-8"))
        names = [m["name"] for m in d["jobs"]["precise-fast"]["strategy"]["matrix"]["include"]]
        self.assertEqual(names, ["small", "handqc", "same"])

    def test_precise_fast_can_draw_the_strokes(self):
        """ラフ画とアタリの見せる絵はアプリの筆の部品（PySide6）で描く。部品が無いと、土台から抜いた線と下描きを保存していた"""
        text = (WORKFLOWS / "precise-fast.yml").read_text(encoding="utf-8")
        d = yaml.safe_load(text)
        steps = d["jobs"]["precise-fast"]["steps"]
        self.assertTrue(any("PySide6" in str(s.get("run", "")) and "libegl1" in str(s.get("run", "")) for s in steps))
        bench = [s for s in steps if "atelier.bench.phase_bench" in str(s.get("run", ""))][0]
        self.assertEqual(bench["env"]["QT_QPA_PLATFORM"], "offscreen")


if __name__ == "__main__":
    unittest.main()
