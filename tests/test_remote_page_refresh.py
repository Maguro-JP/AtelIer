"""AtelIer-Remote のページを本物のブラウザ（headless の Chrome）で開き、取り直しの間隔と「更新」の入口を見る（B-395）。

- 描いている間は 1 秒ごと、描いていない間は 3 秒ごとに /status を取り直す（前はいつも 3 秒）
- 今の絵は読み終えてから差し替える（読みかけで次の読み込みに打ち切られない）。替わったときだけ読み直す
- 「更新」のボタンがあり、説明はボタンの中ではなくツールチップ（title）にある
Chrome の無い機械では飛ばす。時間は Chrome の仮の時計（--virtual-time-budget）で進める。
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from atelier.app.phone_server import PhoneServer  # noqa: E402
from tests.test_phone_request import local  # noqa: E402

CHROME = next((c for c in ("google-chrome", "chromium", "chromium-browser") if shutil.which(c)), None)


@unittest.skipIf(CHROME is None, "Chrome がありません")
class RemotePageRefresh(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pic = Path(self.tmp.name) / "now.png"
        Image.new("RGB", (64, 64), (200, 0, 0)).save(self.pic)
        self.server = PhoneServer(lambda _t: None, "tok", port=0)
        self.url = local(self.server.start())
        self.addCleanup(self.server.stop)
        self.hits = {"status": 0, "now": 0}
        snapshot, now_path = self.server._snapshot, self.server._now_path

        def counted_snapshot():
            self.hits["status"] += 1
            return snapshot()

        def counted_now():
            self.hits["now"] += 1
            return now_path()
        self.server._snapshot, self.server._now_path = counted_snapshot, counted_now

    def dom(self, seconds: int) -> str:
        args = [CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={self.tmp.name}/chrome",
                f"--virtual-time-budget={seconds * 1000}", "--dump-dom", self.url]
        return subprocess.run(args, capture_output=True, text=True, timeout=120).stdout

    def test_busy_polls_every_second_and_shows_the_picture_once(self):
        self.server.put_status("描いています", "", True, [], now=str(self.pic), current="海", now_rev=1)
        d = self.dom(10)
        self.assertGreaterEqual(self.hits["status"], 8, self.hits)   # 10 秒で 10 回ほど（前は 4 回）
        self.assertRegex(d, r'<img id="now"[^>]*src="/now\?k=tok&amp;rev=1')
        self.assertEqual(self.hits["now"], 1, self.hits)   # 絵が替わっていなければ読み直さない（前は取り直しのたびに読んだ）
        self.assertIn('id="updated">最終更新', d)

    def test_idle_polls_slowly(self):
        self.server.put_status("", "", False, [])
        self.dom(10)
        self.assertLessEqual(self.hits["status"], 5, self.hits)

    def test_refresh_button_has_its_help_in_the_tooltip(self):
        self.server.put_status("", "", False, [])
        d = self.dom(1)
        m = re.search(r'<button id="refresh"[^>]*title="([^"]+)"[^>]*>([^<]*)<', d)
        self.assertIsNotNone(m, d[:2000])
        self.assertEqual(m.group(2), "更新")
        self.assertIn("下に引いても", m.group(1))

    def test_next_work_does_not_show_the_previous_picture(self):
        """A を描く → 待つ → B を描き始めたが B の絵が読めない間、A を「今描いている絵」に出さない（#582）。"""
        b_pic = Path(self.tmp.name) / "b.png"
        steps = {"n": 0}
        snapshot = self.server._snapshot

        def scripted():
            steps["n"] += 1
            n = steps["n"]
            if n <= 3:
                self.server.put_status("描いています", "", True, [], now=str(self.pic), current="A", now_rev=1)
            elif n <= 6:
                self.server.put_status("", "", False, [])
            else:
                self.server.put_status("描いています", "", True, [], now=str(b_pic), current="B", now_rev=2)
            return snapshot()
        self.server._snapshot = scripted
        # B の絵は置いていないので、B の読み込みは失敗し続ける
        self.server._now_path = lambda: b_pic if steps["n"] > 6 else self.pic
        d = self.dom(14)
        self.assertGreater(steps["n"], 7, steps)
        m = re.search(r'<img id="now"[^>]*>', d)
        self.assertIsNotNone(m, d[:2000])
        tag = m.group(0)
        self.assertTrue("hidden" in tag or "rev=1" not in tag, tag)   # 前の作品 A の絵を出さない

if __name__ == "__main__":
    unittest.main()
