"""手元の絵の模型を使っているときに、メニューから未取得の模型を選ぶと、その模型を取って設定に入れる試験（#498）。

メニューは準備の窓の select(image=...) を呼んで、すぐ取り始める。select が手元の模型（local）を外さなかったので、
chosen と to_fetch が手元の模型を優先し、選んだ模型を取らないまま「絵の模型を替えました」と出ていた。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class SelectOverLocalTest(unittest.TestCase):
    def _dialog(self, d, now_image):
        from PySide6.QtCore import QSettings
        from atelier.app.settings import Settings
        from atelier.models.first_setup import SetupDialog
        st = Settings(QSettings(str(Path(d) / "s.ini"), QSettings.IniFormat))
        st.store.setValue("setup_done", 1)
        st.set("image_model", now_image)
        return st, SetupDialog(st, first=False)

    def _local_file(self, d):
        p = Path(d) / "mine.safetensors"
        p.write_bytes(b"\0" * 16)
        return str(p)

    def test_menu_pick_replaces_local_model(self):
        from PySide6.QtWidgets import QApplication
        from atelier.models.catalog import all_images
        from atelier.models.first_setup import AUTO
        QApplication.instance() or QApplication([])
        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"ATELIER_HOME": d}):
            local = self._local_file(d)
            st, dlg = self._dialog(d, local)
            self.assertIsNotNone(dlg.local, "手元の模型が今の選択として読まれていない（試験の前提が崩れている）")
            listed = next(r for r in dlg.image_radios if r != AUTO)            # 一覧にある模型
            outside = next((m.repo for m in all_images() if m.repo not in dlg.image_radios), None)  # 一覧の外
            for repo in [listed] + ([outside] if outside else []):
                dlg.local = self._reload_local(local)
                dlg.select(image=repo)
                with mock.patch("atelier.models.first_setup.has_image", return_value=False):
                    image, _ = dlg.to_fetch()
                self.assertIsNotNone(image, f"{repo} を選んだのに、取る物が無い（手元の模型が残っている）")
                self.assertEqual(image.repo, repo)
                dlg.apply()
                self.assertEqual(st.get("image_model"), repo, "設定が手元の模型のまま")
            dlg.reject()

    def test_select_none_keeps_local_model(self):
        """選ばずに開いたとき（image=None）は、手元の模型をそのまま使う"""
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"ATELIER_HOME": d}):
            local = self._local_file(d)
            st, dlg = self._dialog(d, local)
            dlg.select(image=None)
            image, _ = dlg.chosen()
            self.assertEqual(image.repo, dlg.local.repo)
            dlg.reject()

    @staticmethod
    def _reload_local(path):
        from atelier.models.catalog import local_model
        return local_model(path)


if __name__ == "__main__":
    unittest.main()
