"""絵の模型を一度も選んでいないときの既定の試験。

既定は、動かして確かめ点の届いた推奨のいちばん上（初めの窓の「おすすめ」）にする。初めの窓を「あとで」で閉じても、
AI の欄の模型のボタンと AI のメニューの印が同じ模型を指すことを見る。確かめていない模型（点 0）が既定だと、
ボタンにはその名前が出るのに、メニューの一覧には無く、どの項目にも印が付かなかった。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _settings(d):
    """一度も選んでいない（空の）設定"""
    from PySide6.QtCore import QSettings
    from atelier.app.settings import Settings
    return Settings(QSettings(str(Path(d) / "s.ini"), QSettings.IniFormat))


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class DefaultImageModelTest(unittest.TestCase):
    def test_default_is_recommended_and_reached_the_pass_score(self):
        """既定の模型は、点の届いた推奨（AI のメニューに出る「推奨（確かめ済み）」）のいちばん上"""
        from atelier.models.catalog import PASS, catalog_images, image_model, pick, verified_images
        if os.environ.get("ATELIER_IMAGE_MODEL"):
            self.skipTest("ATELIER_IMAGE_MODEL で既定を替えているときは見ない")
        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"ATELIER_HOME": d}):
            key = _settings(d).get("image_model")
            m = image_model(key)
            self.assertGreaterEqual(m.score, PASS, f"既定の {m.name} は点が届いていない（{m.score} 点）")
            self.assertIn(key, [x.repo for x in pick(catalog_images(), "推奨（確かめ済み）")])
            self.assertEqual(key, verified_images()[0].repo)

    def test_later_keeps_the_same_model_as_the_first_window_recommends(self):
        """初めの窓で選んである「おすすめ」と、「あとで」で閉じたときに残る既定が同じ模型"""
        from atelier.models.first_setup import SetupDialog
        if os.environ.get("ATELIER_IMAGE_MODEL"):
            self.skipTest("ATELIER_IMAGE_MODEL で既定を替えているときは見ない")
        _app()
        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"ATELIER_HOME": d}):
            st = _settings(d)
            dlg = SetupDialog(st, first=True)
            picked = [k for k, r in dlg.image_radios.items() if r.isChecked()]
            dlg.reject()   # 「あとで」と同じ。設定は書き換えない
            self.assertEqual(picked, [st.get("image_model")])

    def test_button_and_menu_point_to_the_same_model(self):
        """新しい置き場（手元に模型が無い）で、模型のボタンの名前と AI のメニューの印が同じ模型を指す"""
        from tests.test_aitabs import window
        if os.environ.get("ATELIER_IMAGE_MODEL"):
            self.skipTest("ATELIER_IMAGE_MODEL で既定を替えているときは見ない")
        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"ATELIER_HOME": d}):
            w = window(d)
            w.settings = _settings(d)
            w.installed_images = lambda models: set()
            w._show_model()
            w._fill_ai_menu()
            name = w.model_label.text()
            marked = [a.text() for a in w.ai_menu.actions() if a.isCheckable() and a.isChecked()]
            self.assertEqual(len(marked), 1, f"印の付いた項目: {marked}（ボタンは {name}）")
            self.assertTrue(marked[0].startswith(name), f"ボタンは {name}、メニューの印は {marked[0]}")
            w.close()


if __name__ == "__main__":
    unittest.main()
