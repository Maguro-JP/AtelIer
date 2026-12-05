"""CharacterDesigner から引き継いだあとも、選んでいた言葉の模型を使えるかの試験。

引き継ぎは .gguf を共通の置き場へ移す（写さない）。画面の設定は値をそのまま写すので、言葉の模型の設定 words_model が
CharacterDesigner の置き場の元の道を指したまま残り、次の描画から選んだ模型が「無い」扱いになって言葉の模型を使わなかった。
窓（ImportDialog.run）と同じ経路で引き継ぎ、思考の模型が読む値（thinker._chosen_words）まで確かめる。
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

APP = QApplication.instance() or QApplication([])


class WordsModelAfterImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        self.cd, self.home, self.gguf = root / "cd-home", root / "home", root / "LLM" / "gguf"
        (self.cd / "llm").mkdir(parents=True)
        self.env = mock.patch.dict(os.environ, {"ATELIER_HOME": str(self.home), "CD_HOME": str(self.cd)})
        self.env.start()
        # 利用者の本物の設定に触らないよう、設定の置き場を試験の中へ向ける
        QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, str(root / "config"))
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(root / "config"))

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _cd_settings(self, words_model: str):
        old = QSettings("CharacterDesigner", "chatdraw-settings")
        old.setValue("words_model", words_model)
        old.setValue("words_chosen", 1)
        old.sync()

    def _import(self, kinds=("settings", "gguf")):
        from atelier.app.migrate_dialog import ImportDialog
        dlg = ImportDialog(None, self.cd, self.home, self.gguf)
        for kind, box in dlg.boxes.items():
            box.setChecked(kind in kinds)
        dlg.run()
        return dlg

    def _words_model(self) -> str:
        return str(QSettings("AtelIer", "atelier-settings").value("words_model", ""))

    def test_moved_model_is_the_chosen_model(self):
        model = self.cd / "llm" / "old.gguf"
        model.write_bytes(b"GGUF")
        self._cd_settings(str(model))
        self._import()
        self.assertFalse(model.exists())                       # 写さずに移した
        self.assertTrue((self.gguf / "old.gguf").is_file())
        self.assertEqual(Path(self._words_model()), self.gguf / "old.gguf")
        from atelier.ai.thinker import _chosen_words
        chosen, value = _chosen_words()
        self.assertTrue(chosen)
        self.assertTrue(Path(value).is_file(), value)

    def test_model_already_in_the_shared_place(self):
        """同じ名前が共通の置き場に既にあって移さなかったときも、共通の置き場の物を指す（Windows の道で書かれた値でも）"""
        (self.cd / "llm" / "old.gguf").write_bytes(b"GGUF")
        self.gguf.mkdir(parents=True)
        (self.gguf / "old.gguf").write_bytes(b"GGUF")
        self._cd_settings("C:\\ProgramData\\CharacterDesigner\\llm\\old.gguf")
        self._import()
        self.assertEqual(Path(self._words_model()), self.gguf / "old.gguf")

    def test_other_values_are_copied_as_they_are(self):
        """移していない模型の道と「使わない」（空）は、そのまま写す"""
        elsewhere = Path(self.tmp.name) / "mine" / "own.gguf"
        self._cd_settings(str(elsewhere))
        self._import(("settings",))
        self.assertEqual(self._words_model(), str(elsewhere))

    def test_atelier_choice_is_not_overwritten(self):
        (self.cd / "llm" / "old.gguf").write_bytes(b"GGUF")
        self._cd_settings(str(self.cd / "llm" / "old.gguf"))
        mine = QSettings("AtelIer", "atelier-settings")
        mine.setValue("words_model", "")
        mine.sync()
        self._import()
        self.assertEqual(self._words_model(), "")


if __name__ == "__main__":
    unittest.main()
