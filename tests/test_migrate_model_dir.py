"""CharacterDesigner から引き継いでも、CharacterDesigner で選んだ模型の置き場（places.json の model_dir）は写さない試験。

AtelIer は CharacterDesigner の模型の置き場の選びを使わず、言葉の模型は共通の置き場（C:\\LLM\\gguf）へ移して、そこから読む。
places.json を写すと、次の起動から AtelIer の模型の置き場が CharacterDesigner の選んだ所に変わり、
共通の置き場へ移したばかりの言葉の模型が見えなくなった。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


class MigrateModelDirTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        self.cd, self.home, self.llm = root / "cd-home", root / "atelier-home", root / "LLM"
        self.chosen = root / "D-Models"   # CharacterDesigner で利用者が選んでいた模型の置き場
        (self.cd / "llm").mkdir(parents=True)
        (self.cd / "cd").mkdir()
        (self.cd / "places.json").write_text(json.dumps({"model_dir": str(self.chosen)}), encoding="utf-8")
        (self.cd / "cd" / "places.json").write_text(json.dumps({"model_dir": str(self.chosen)}), encoding="utf-8")
        (self.cd / "words.json").write_text(json.dumps({"favorites": ["red hair"]}), encoding="utf-8")
        (self.cd / "llm" / "talk.gguf").write_bytes(b"GGUF" + b"\0" * 64)

    def tearDown(self):
        self.tmp.cleanup()

    def _next_start(self) -> dict:
        """次の起動と同じく、新しい処理で AtelIer の置き場の決まりを読み直す（paths は読み込みの最初に置き場を決めるため）"""
        code = ("import json; from atelier.files import paths; "
                "f = paths.find_gguf('talk.gguf'); "
                "print(json.dumps({'chosen': paths.chosen_model_dir(), 'gguf': str(f) if f else None}))")
        env = {**os.environ, "ATELIER_HOME": str(self.home), "LLM_HOME": str(self.llm)}
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_model_dir_choice_is_not_copied(self):
        from atelier.app import migrate
        gguf = self.llm / "gguf"
        listed = migrate.survey(self.cd)["settings"][0]
        counts = migrate.integrate_files(self.cd, self.home, gguf, ("settings", "gguf"))
        self.assertTrue((gguf / "talk.gguf").is_file())                     # 言葉の模型は共通の置き場へ移す
        self.assertTrue((self.home / "words.json").is_file())               # ほかの設定のファイルは引き継ぐ
        self.assertFalse((self.home / "places.json").exists())              # 模型の置き場の選びは写さない
        self.assertEqual(counts["settings"], listed)                        # 窓に出す件数と写す件数が合う
        start = self._next_start()
        self.assertEqual(start["chosen"], "")                               # CharacterDesigner の選んだ置き場を使わない
        self.assertEqual(start["gguf"], str(gguf / "talk.gguf"))            # 移した言葉の模型が次の起動で見える


if __name__ == "__main__":
    unittest.main()
