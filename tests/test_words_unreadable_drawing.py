"""A missing optional translator must not prevent drawing a known Japanese subject."""
from unittest.mock import Mock, patch

from PIL import Image

from atelier.ai.engine import Words
from atelier.app.settings import PRECISE
from atelier.app.window.ai_drawing import AiDrawingMixin
from tests.test_proposals import Flow, choose


class OptionalTranslator(Flow):
    def test_unreadable_translator_uses_dictionary_and_reaches_pro_worker(self):
        choose(self.w, PRECISE)
        self.w.feature_tour = lambda *_: None
        size = (80, 108)
        self.w.size_pick.addItem("test", size)
        self.w.size_pick.setCurrentIndex(self.w.size_pick.count() - 1)
        self.w.check_ai = AiDrawingMixin.check_ai.__get__(self.w)
        self.w.studio.words_auto = False
        self.w.studio.words = Words(self.d / "test-translator.gguf")
        path = Mock(wraps=self.w.studio.words.path)
        path.is_file.side_effect = PermissionError("translator unreadable")
        self.w.studio.words.path = path
        art = Image.new("RGB", size, "#315c68")
        phases = {"image": art, "phases": [{"phase": "目的"}],
                  "checked": True, "complete": True, "left": [], "history": []}
        with patch.object(self.painter, "ready", return_value=True, create=True), \
                patch("importlib.util.find_spec", return_value=object()), \
                patch("atelier.ai.phases.draw", return_value=phases) as run, \
                patch("sys.excepthook") as hook:
            self.draw("猫の絵を描いて")
        self.assertFalse(hook.called, repr(hook.call_args))
        self.assertEqual(len(getattr(self.w, "batch", [])), 1, self.said)
        self.assertIn("cat", run.call_args.args[1].split(", "))
        self.assertGreaterEqual(path.is_file.call_count, 2)
