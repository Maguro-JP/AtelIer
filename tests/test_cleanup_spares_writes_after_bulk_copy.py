"""前の版が写した物の片付けで、丸ごと写した印より後に書かれた物を候補に出さない試験。

片付けるのは 0.1.1〜0.1.4 が丸ごと写した物（印 imported-from-CharacterDesigner.txt）だけで、AtelIer と拡張が今使っている物は
一覧に出さず消さない。CharacterDesigner の拡張は AtelIer の置き場の bible に設定資料を書く（拡張の chara_design.py の
slug・bible が paths.HOME/bible/characters に書く）。AtelIer の本体は拡張の中身（名前）を知らない形なので、名前では外せない。
丸ごと写した物は写した時（印を書く前）より新しくならず（0.1.1〜0.1.4 は shutil.copy2 で元の時刻のまま写し、最後に印を書いた）、
印より後に書かれた物は、拡張や AtelIer が写したあとに使っている物になる。印の無い置き場には、丸ごと写した物は無い。
"""
from __future__ import annotations

import os
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

MARK = "imported-from-CharacterDesigner.txt"
DAY = 24 * 3600


class CleanupSparesWritesAfterBulkCopyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home, self.cd = root / "atelier-home", root / "cd-home"
        now = time.time()
        # CharacterDesigner の置き場にあり、0.1.1〜0.1.4 が丸ごと写した物（元の時刻のまま）
        copied = ("bible/characters/old-chara.json", "app/llm.json", "fonts/noto-sans-jp-400.woff2", "cd/places.json")
        for base in (self.cd, self.home):
            for rel in copied:
                f = base / rel
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b"{}")
                os.utime(f, (now - 3 * DAY, now - 3 * DAY))
        mark = self.home / MARK   # 写し終えたあとに書いた印
        mark.write_text("", encoding="utf-8")
        os.utime(mark, (now - 2 * DAY, now - 2 * DAY))
        # 写したあとで、拡張が AtelIer の置き場に書いた設定資料
        self.alice = self.home / "bible" / "characters" / "alice.json"
        self.alice.write_text("{}", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _offered(self, src) -> set[str]:
        from atelier.app import migrate
        return {p.name for p, _size, _why in migrate.cleanup_candidates(self.home, src)}

    def test_written_after_the_mark_is_not_offered(self):
        for src in (self.cd, None):   # CharacterDesigner を外した機械（src が無い）でも同じ
            offered = self._offered(src)
            self.assertNotIn("bible", offered, f"拡張が写したあとに書いた設定資料が片付けの候補に出た（src={src}）")
            # 片付けそのものは弱めない: 丸ごと写したまま誰も書いていない物と、cd の置き場は候補に出す
            self.assertIn("app", offered)
            self.assertIn("fonts", offered)
            self.assertIn("cd", offered)

    def test_window_keeps_what_was_written_after_the_mark(self):
        """窓を既定の印のまま「ごみ箱へ移す」と押しても、拡張が書いた設定資料は置き場に残る"""
        from PySide6.QtWidgets import QApplication
        from atelier.app import migrate_dialog
        from atelier.files.trash import Trash
        QApplication.instance() or QApplication([])
        dialog = migrate_dialog.CleanupDialog(None, self.home, Trash(self.home / "trash"), self.cd)
        listed = {dialog.tree.topLevelItem(i).text(0) for i in range(dialog.tree.topLevelItemCount())}
        self.assertEqual(listed, {"app", "fonts", "cd"})
        with mock.patch.object(migrate_dialog.QMessageBox, "information"):
            dialog.run()
        self.assertTrue(self.alice.is_file())
        self.assertTrue((self.home / "bible" / "characters" / "old-chara.json").is_file())
        self.assertFalse((self.home / "app").exists())
        dialog.deleteLater()

    def test_without_the_mark_nothing_is_offered_as_copied(self):
        """丸ごと写した印の無い置き場（0.1.5 からの人が「ヘルプ」から開いたとき）では、写した物として出す物は無い"""
        (self.home / MARK).unlink()
        for src in (self.cd, None):
            offered = self._offered(src)
            self.assertFalse(offered & {"bible", "app", "fonts"}, f"印が無いのに写した物として出した: {offered}（src={src}）")


if __name__ == "__main__":
    unittest.main()
