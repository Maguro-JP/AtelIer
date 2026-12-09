"""A failure found after the last scheduled phase must leave a usable continuation."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from atelier.ai import phases, phase_dirt, phase_tools as pt
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec


class ProFinalRecoveryTest(TestCase):
    def test_final_line_failure_can_resume_from_accepted_work(self):
        marker = (169, 19, 131)
        calls = []

        class Painter(Rec):
            def paint(self, *args, **kwargs):
                calls.append(1)
                return super().paint(*args, **kwargs)

        def restore(source, after):
            result = after.copy()
            result.putpixel((0, 0), marker)
            return result, 1

        def line_check(im):
            bad = im.getpixel((0, 0)) == marker
            return {"readable": True, "gap": .90 if bad else .03, "max_gap": .90 if bad else .01}

        with TemporaryDirectory() as work, patch.object(pause_keep, "ROOT", Path(work) / "paused"), \
                patch.object(pt, "restore_missing_lines", side_effect=restore), \
                patch.object(pt, "lines", side_effect=line_check), \
                patch.object(phase_dirt, "admit", side_effect=lambda before, after, **_: (after, [], {})):
            args = Painter(), "1girl, manga, red scarf", 7, (64, 96), Path(work) / "work"
            kwargs = {"checks": Clean, "prefer_quality": True, "pause_key": "final-gap"}
            got = phases.draw(*args, **kwargs)
            self.assertFalse(got["complete"])
            self.assertTrue(got["final_check"]["flaws"])
            self.assertIsNotNone(got["asked"], "the user cannot resume this incomplete drawing")
            saved = pause_keep.state("final-gap")
            self.assertTrue(saved)
            self.assertLess(saved["plan"]["pos"], len(saved["plan"]["steps"]))
            self.assertEqual(got["asked"]["retry_from"], "清書")
            previous = len(calls)
            next_got = phases.draw(*args, **kwargs, resume=True, answer="retry_final")
            self.assertFalse(next_got["complete"])
            self.assertEqual(len(calls), previous, "retry must not regenerate the reference")
            self.assertEqual(next_got["asked"]["remaining_retries"], 1)
            last = phases.draw(*args, **kwargs, resume=True, answer="retry_final")
            self.assertFalse(last["complete"])
            self.assertEqual(last["asked"]["remaining_retries"], 0)
            self.assertNotIn("前の工程からやり直す", last["asked"]["choices"])
            saved = pause_keep.state("final-gap")
            self.assertTrue(saved)
            stored = last["image"].tobytes()
            reopened = phases.draw(*args, **kwargs, resume=True)
            self.assertFalse(reopened["complete"])
            self.assertEqual(reopened["image"].tobytes(), stored)
            finish = phases.draw(*args, **kwargs, resume=True, answer=phases.GO_ON)
            self.assertEqual(finish["image"].tobytes(), stored)
            self.assertFalse(finish["complete"])
            self.assertIsNone(finish["asked"])
            self.assertIsNone(pause_keep.state("final-gap"))

    def test_terminal_review_buttons_keep_retry_and_save_separate(self):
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
               "choices": ["前の工程からやり直す", "未完成のまま保存"], "left": ["線の途切れ"]}
        dialog = panel.offer_phase_ways(ask)
        buttons = {b.text(): b for b in dialog.findChildren(QPushButton)}
        self.assertEqual(set(buttons), set(ask["choices"]))
        buttons["前の工程からやり直す"].click()
        with patch.object(pause_keep, "clear") as clear:
            buttons["未完成のまま保存"].click()
        clear.assert_called_once_with("pending")
        self.assertEqual(received, [("pending", phases.RETRY_FINAL)])
        dialog.close()
        panel.close()
        app.processEvents()
