"""初めの窓（はじめに）の絵の模型の札に、利用者に要らない細目を出さない試験。

札に出すのは、評価の数 1 つ・大きさ・商用の可否の要点だけにする。世代の名前（SDXL など）と、ライセンスの符号（括弧の中）は
模型の管理の行と同じく出さない。初めて見る窓だけが型番の細目を出していた。商用の可否の要点は、符号を外しても札に残す。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class FirstSetupCardTest(unittest.TestCase):
    def test_card_shows_no_family_and_no_license_code(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication, QLabel
        from atelier.app.settings import Settings
        from atelier.models.catalog import FAMILIES, all_images
        from atelier.models.first_setup import AUTO, SetupDialog
        from atelier.models.manager import license_gist
        from atelier.models.ratings import rating_text
        QApplication.instance() or QApplication([])
        families = {f.name for f in FAMILIES.values()}
        models = {m.repo: m for m in all_images()}
        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"ATELIER_HOME": d}):
            st = Settings(QSettings(str(Path(d) / "s.ini"), QSettings.IniFormat))
            dlg = SetupDialog(st, first=True)
            metas = {}
            for repo, radio in dlg.image_radios.items():
                if repo == AUTO:
                    continue
                label = radio.parentWidget().findChild(QLabel, "cardMeta")
                metas[repo] = label.text() if label else ""
            dlg.reject()
            out = os.environ.get("ATELIER_SNAP_DIR")
            if out:   # 窓の写しを撮って目で確かめるとき
                dlg.resize(820, 620)
                dlg.grab().save(str(Path(out) / "first_setup_cards.png"))
        self.assertTrue(metas, "絵の模型の札が 1 枚も無い")
        with_license = [repo for repo in metas if models[repo].commercial]
        self.assertTrue(with_license, "商用の可否のある模型の札が 1 枚も無く、要点が残るかを見られない")
        for repo, meta in metas.items():
            parts = meta.split("・")
            self.assertFalse(families & set(parts), f"札に世代の名前が出ている: {meta}")
            self.assertNotIn("（", meta, f"札にライセンスの符号が出ている: {meta}")
            self.assertEqual(parts[0], rating_text(models[repo]), f"札の初めは評価の数 1 つにする: {meta}")
        for repo in with_license:
            # 商用の禁止・条件は札に出す決め（2026-10-26）なので、符号を外しても要点（括弧の前）は札の最後に残す
            gist = license_gist(models[repo])
            self.assertTrue(gist, f"{repo} の商用の可否の要点が空")
            self.assertEqual(metas[repo].split("・")[-1], gist, f"札に商用の可否の要点が無い: {metas[repo]}")


if __name__ == "__main__":
    unittest.main()
