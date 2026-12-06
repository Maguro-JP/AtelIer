"""Pro モードで土台を描くとき（土台は 1 回だけ描き、崩れでは描き直さない）、模型に渡す禁止ワード（painter.avoid）を利用者が書いた物のまま変えないことを確かめる。

利用者の決まりでは、模型に渡るのは頼みの訳と利用者が禁止ワードに書いた物だけで、土台は言葉を変えずに描く
（頼んでいない言葉を足さない・変えない・消さない。打ち消しは禁止ワードに書いた物だけ）。
前は、手・足・顔の崩れで土台を描き直すたびに、その土台で読めた頼んでいない物を禁止ワードに足していた。
思考の模型が「頼みの一部か」を判断できなかった物（制服のスカートなど）まで打ち消しに入り、頼んだ物を描かせなくなった"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests import test_finish_base as fb  # noqa: E402

PROMPT = "1girl, school uniform"
USER_AVOID = "lowres"


class AvoidPainter(fb.SeedPainter):
    """ゼロから描いた（土台の）絵ごとに、その時に渡された禁止ワードを覚える描き手"""

    def __init__(self):
        super().__init__()
        self.avoid = USER_AVOID
        self.avoids = []

    def paint(self, prompt, seed, on_step=None, **kw):
        if kw.get("base") is None:
            self.avoids.append(self.avoid)
        return super().paint(prompt, seed, on_step=on_step, **kw)


class BaseRedrawKeepsAvoidTest(unittest.TestCase):
    def run_draw(self, req):
        painter = AvoidPainter()
        C = fb.checks_with(painter, {fb.SEED})   # 最初の土台の手の指が 6 本（前の版では描き直しになった）
        C.request = staticmethod(lambda image, prompt: dict(req))
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            phases.draw(painter, PROMPT, fb.SEED, (64, 96), Path(d) / "k", checks=C, say=said.append)
        return painter, said

    def check_kept(self, painter, said):
        # Pro モードの土台は 1 回だけ描き、手の崩れでも描き直さない（崩れはアタリで直す）。描き直さない形でも、
        # 土台で読めた頼んでいない物を禁止ワードに足さないことを確かめる
        self.assertTrue(fb.scratch_paints(painter), painter.log)
        self.assertGreaterEqual(len(painter.avoids), 1, painter.avoids)
        self.assertEqual(set(painter.avoids), {USER_AVOID})   # どの土台も、利用者の禁止ワードのままで描く
        self.assertEqual(painter.avoid, USER_AVOID)
        self.assertEqual(set(painter.prompts), {PROMPT})   # 頼みの言葉も変えない
        self.assertFalse([s for s in said if "描かない物として渡す" in s], said)

    def test_unjudged_unasked_thing_is_not_added_to_avoid(self):
        """思考の模型が頼みの一部か判断できなかった物（judged が False）を、次の土台の打ち消しに入れない"""
        painter, said = self.run_draw({"readable": True, "missing": [], "extra": ["pleated skirt"], "judged": False,
                                       "people": [], "body": []})
        self.check_kept(painter, said)

    def test_unasked_and_duplicate_words_are_not_added_to_avoid(self):
        """頼んでいないと判断できた物や、物の重複のタグも、土台の描き直しでは打ち消しに足さない（種だけを替える）"""
        painter, said = self.run_draw({"readable": True, "missing": [], "extra": ["school bag"], "judged": True,
                                       "duplicates_avoid": ["dual wielding"], "people": [], "body": []})
        self.check_kept(painter, said)


if __name__ == "__main__":
    unittest.main()
