"""メニューからまだ取っていない言葉の模型を選ぶと、その模型を取って設定に入れる試験（B-320）。

switch_model は言葉の模型でも準備の窓の select(words=...) を呼んでいたが、select は絵の模型しか受けず、TypeError で落ちていた。
また、言葉の模型は性能でいちばん点の高い物を自動で取るので、選んだ物を覚えないと、別の模型を取って「替えました」と出る。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class SelectWordsTest(unittest.TestCase):
    def test_menu_pick_fetches_and_sets_chosen_words(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        from atelier.app.settings import Settings
        from atelier.models.catalog import WORDS, offered_words
        from atelier.models.first_setup import SetupDialog, words_path
        QApplication.instance() or QApplication([])
        best = offered_words()[0] if offered_words() else None
        pick = next(m for m in WORDS if m is not best)   # 自動で選ばれない物を選ぶ
        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"ATELIER_HOME": d}):
            st = Settings(QSettings(str(Path(d) / "s.ini"), QSettings.IniFormat))
            st.store.setValue("setup_done", 1)
            st.store.setValue("words_chosen", 1)   # 前に利用者が別の言葉の模型を選んでいても、メニューで選んだ物に替える
            st.set("words_model", "old.gguf")
            dlg = SetupDialog(st, first=False)
            dlg.select_words(pick.file)
            with mock.patch("atelier.models.first_setup.has_words", return_value=False):
                _, words = dlg.to_fetch()
            self.assertIs(words, pick, "選んだ言葉の模型を取らない")
            dlg.apply()
            self.assertEqual(st.get("words_model"), str(words_path(pick)))
            self.assertEqual(int(st.store.value("words_chosen", 0)), 1)

    def test_switch_model_words_does_not_raise(self):
        """メニューの道（switch_model）を通し、取って閉じたら通知が「言葉の模型を替えました」になる"""
        from PySide6.QtWidgets import QApplication
        from atelier.app.window.models import ModelsMixin
        import inspect
        from atelier.models.catalog import WORDS
        from atelier.models.first_setup import SetupDialog
        QApplication.instance() or QApplication([])
        real = {n: inspect.signature(getattr(SetupDialog, n)) for n in ("select", "select_words") if hasattr(SetupDialog, n)}   # 差し替える前の本物
        pick = WORDS[0]
        calls = {}

        class FakeDialog:
            def __init__(self, *a, **k):
                pass

            def select(self, *a, **kw):
                real["select"].bind(None, *a, **kw)   # 本物の select が受けない引数なら TypeError
                calls["select"] = (a, kw)

            def select_words(self, *a, **kw):
                real["select_words"].bind(None, *a, **kw)
                calls["select_words"] = (a, kw)

            def start(self, update=False):
                calls["start"] = update

            def exec(self):
                return 1

        win = mock.MagicMock()
        del win.lora_pick   # LoRA の欄は無い窓として通す
        with mock.patch("atelier.models.first_setup.SetupDialog", FakeDialog), \
                mock.patch("atelier.models.first_setup.has_words", return_value=False):
            ModelsMixin.switch_model(win, "言葉の模型", pick.file)
        self.assertEqual(calls.get("select_words"), ((pick.file,), {}))
        self.assertNotIn("select", calls)
        win.notify.assert_called_with("言葉の模型を替えました", "ok")


if __name__ == "__main__":
    unittest.main()
