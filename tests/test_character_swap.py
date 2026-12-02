"""人物の禁止ワードが、おまかせで替えた絵の模型に残らないか。

人物の禁止ワードは、描く 1 回のあいだだけ描き手に入れて、終わったら戻す（engine.Studio.draw）。
おまかせが頼みに合う模型へ替えると、新しい描き手は前の描き手の禁止ワード（人物の分を足した物）を引き継ぐのに、
戻すのは前の描き手だけだったので、人物の禁止ワードが新しい描き手に残り、次の頼みから毎回模型に渡った"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from atelier.ai import engine  # noqa: E402
from atelier.ai.engine import Studio  # noqa: E402
from test_draw import FakePainter, FakeWords  # noqa: E402


class Painter(FakePainter):
    def __init__(self, model="fake", *a, **k):
        super().__init__()
        self.model, self.avoid, self.lora = model, "base", ""


class CharacterSwapTest(unittest.TestCase):
    def test_character_negative_does_not_stay_on_swapped_painter(self):
        from atelier.models.catalog import all_images, style
        anime = [m for m in all_images() if style(m) == "anime"][:2]
        with TemporaryDirectory() as d:
            s = Studio(FakeWords(), Painter(anime[0].repo), Path(d))
            s.way, s.image_auto = "one", True
            s.character = {"negative": "ch_neg"}
            with mock.patch("atelier.ai.choose.installed_images", lambda: anime), \
                    mock.patch("atelier.ai.choose.choose_image", lambda *a, **k: (anime[1], "試し")), \
                    mock.patch.object(engine, "Painter", lambda repo, steps, guidance=None: Painter(repo)):
                s.draw("女の子", 1)
            self.assertEqual(s.painter.model, anime[1].repo)   # おまかせで替わった
            self.assertEqual(s.painter.avoid, "base")


if __name__ == "__main__":
    unittest.main()
