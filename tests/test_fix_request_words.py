"""修正依頼の一覧から選んだ直しで、絵の模型に渡る言葉。
渡す言葉は、依頼の言葉（指示の訳）と元の絵の言葉を合わせた物にする。前は依頼の言葉と画風だけを渡していて、
囲みの中が元の絵（人物・服・小物）と関係なく描かれた。自由に書いた指示（Studio.fix_words）と同じ合わせ方にする。
偽の描き手に渡った言葉を見る（本物と同じ Studio.fix の経路）"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from atelier.ai import fix_requests  # noqa: E402
from atelier.ai.engine import Studio, has_japanese  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402

SOURCE = "1girl, red scarf, school uniform"


def mask(size=(64, 96)):
    m = Image.new("L", size, 0)
    m.paste(255, (16, 16, 48, 48))
    return m


class FixRequestWordsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.old_home = os.environ.get("ATELIER_HOME")
        os.environ["ATELIER_HOME"] = str(Path(self.tmp.name) / "home")   # 利用者の足した修正依頼を読まない
        self.painter = FakePainter()
        self.studio = Studio(FakeWords(), self.painter, Path(self.tmp.name) / "out")
        self.image = Image.new("RGB", (64, 96), (200, 180, 160))

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop("ATELIER_HOME", None)
        else:
            os.environ["ATELIER_HOME"] = self.old_home
        self.tmp.cleanup()

    def passed(self, note, source=SOURCE):
        """赤ペンの指示の欄に note を書いて直したとき、初めに絵の模型へ渡った言葉の並び"""
        said = []
        self.painter.calls.clear()
        self.studio.fix(self.image, [(mask(), note)], 1, on_status=said.append, source=source)
        first = next(c for c in self.painter.calls if c[0] == "redraw")
        return [t.strip() for t in first[1].split(",") if t.strip()], said

    def test_request_words_and_source_words_reach_the_model(self):
        req = fix_requests.lookup("指を 5 本に")
        want = [t.strip() for t in req["prompt"].split(",")]
        tags, _said = self.passed("指を 5 本に")
        self.assertEqual(tags[:len(want)], want, f"依頼の言葉を前に置く: {tags}")
        for keep in ("1girl", "red scarf", "school uniform"):
            self.assertIn(keep, tags, f"元の絵の言葉が渡っていない: {tags}")
        self.assertFalse(any(has_japanese(t) for t in tags), f"日本語を模型にそのまま渡さない: {tags}")

    def test_every_request_keeps_the_source(self):
        # 模型を使う修正依頼（prompt のある物）は、どれも元の絵の言葉と合わせて渡す
        for req in fix_requests.builtin():
            if not req.get("prompt") or req.get("tool"):
                continue
            with self.subTest(name=req["name"]):
                tags, _said = self.passed(req["name"])
                self.assertIn("1girl", tags, f"{req['name']}: {tags}")
                self.assertIn("school uniform", tags, f"{req['name']}: {tags}")

    def test_same_word_is_not_passed_twice(self):
        # 依頼の言葉と元の絵の言葉に同じ語があれば 1 回だけ渡す（自由に書いた指示と同じ合わせ方）
        tags, _said = self.passed("笑顔にする", source="1girl, smile, school uniform")
        self.assertEqual(tags.count("smile"), 1, tags)
        self.assertIn("school uniform", tags)


if __name__ == "__main__":
    unittest.main()
