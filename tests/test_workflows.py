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

    def test_release_attaches_apk_only_when_signed_with_the_fixed_key(self):
        # secrets の鍵が無いと build.gradle は debug の鍵（ランナーごとに違う）で署名する。その APK を Release に付けていたので、
        # 版ごとに証明書が変わり、スマホでは前の版を消さないと入らなかった（B-182 の続き、B-425）。
        # 決まった鍵で署名した APK だけを付け、debug の鍵の APK は付けない（入っているアプリと設定はそのまま残る）
        jobs = yaml.safe_load((WORKFLOWS / "atelier-e2e.yml").read_text(encoding="utf-8"))["jobs"]
        steps = jobs["apk"]["steps"]
        key = next(s for s in steps if "APK_KEYSTORE_BASE64" in (s.get("env") or {}))
        self.assertIn("signed", jobs["apk"].get("outputs", {}), "apk の段が鍵で署名したかを出していない")
        self.assertIn(key.get("id", "?"), jobs["apk"]["outputs"]["signed"])
        self.assertIn("signed=true", key["run"])
        self.assertIn("signed=false", key["run"])
        publish = next(s for s in jobs["release"]["steps"] if "publish-verified-release.sh" in s.get("run", ""))
        self.assertIn("needs.apk.outputs.signed", str(publish.get("env", {})))
        self.assertIn('apk=""', publish["run"])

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
