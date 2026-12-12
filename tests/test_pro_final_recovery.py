"""最終検品で利用者に見せる窓（赤ペン・作業を保留）の答えの渡し方。

最後の検品で崩れが残ったときに描き終えず続けることは tests/test_no_step_cap.py が確かめる
（前はここで、最終検品の描き直しを 2 回で打ち切って未完成で返す動きを確かめていた）"""
from unittest import TestCase
from unittest.mock import patch

from atelier.files import pause_keep


class ProFinalRecoveryTest(TestCase):
    def test_terminal_review_buttons_keep_red_pen_and_hold_separate(self):
        from PySide6.QtWidgets import QApplication, QPushButton, QWidget
        from atelier.app.window.ai_results import AiResultsMixin

        app = QApplication.instance() or QApplication([])
        received = []

        class ReviewPanel(QWidget, AiResultsMixin):
            def _resume_phase(self, key, answer):
                received.append((key, answer))
                return True

            def say(self, _message):
                pass

            def offer_paused(self):
                pass

        panel = ReviewPanel()
        ask = {"phase": "仕上げ", "key": "pending", "retry_from": "清書", "terminal_review": True,
               "choices": ["赤ペンで囲んで直す", "作業を保留"], "left": ["線の途切れ"]}
        dialog = panel.offer_phase_ways(ask)
        buttons = {b.text(): b for b in dialog.findChildren(QPushButton)}
        self.assertEqual(set(buttons), set(ask["choices"]))
        buttons["赤ペンで囲んで直す"].click()
        self.assertEqual(panel._phase_pen, ask)
        with patch.object(pause_keep, "clear") as clear:
            buttons["作業を保留"].click()
        clear.assert_not_called()
        self.assertEqual(received, [])
        dialog.close()
        panel.close()
        app.processEvents()
