"""「別ファイルで開く」で AtelIer が 2 つ動いているとき、閉じた方の口だけが登録簿から消え、動いている方の口が残るか。

2 つ目の AtelIer も起動のたびに登録簿の "atelier" を自分の口と pid で書き直す。前は 2 つ目を閉じると項目ごと消え、
動いている 1 つ目に Company から頼めなくなっていた。処理の番号は本物の動いている処理（この試験と子の処理）と
終わった処理の番号を使い、動いているかの見分けも本物の経路で確かめる"""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.app import company_link  # noqa: E402


class SecondWindowRegistryTest(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.reg = Path(d.name) / "services.json"
        self.me = os.getpid()

    def live_pid(self) -> int:
        """ほかの AtelIer の代わりに、動いたままの子の処理を 1 つ立てる（試験の終わりに止める）"""
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p.pid

    def dead_pid(self) -> int:
        """落ちて閉じる処理を通らなかった AtelIer の代わりに、終わった子の処理の番号を使う"""
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        return p.pid

    def register(self, pid: int, url: str):
        with mock.patch("os.getpid", return_value=pid):
            self.assertEqual(company_link.register(url, self.reg), "")

    def unregister(self, pid: int):
        with mock.patch("os.getpid", return_value=pid):
            company_link.unregister(self.reg)

    def atelier(self) -> dict | None:
        return json.loads(self.reg.read_text(encoding="utf-8")).get("atelier")

    def holder(self) -> tuple | None:
        """登録簿の口を持っている AtelIer（pid と MCP の URL）。項目が無ければ None"""
        entry = self.atelier()
        return None if entry is None else (entry["pid"], entry["mcp"]["url"])

    def test_closing_the_second_window_keeps_the_first_windows_link(self):
        first, second = self.me, self.live_pid()
        self.register(first, "http://127.0.0.1:8772")
        self.register(second, "http://127.0.0.1:40001")   # 8772 が埋まっていたので別の番号で開いた 2 つ目
        self.assertEqual(self.atelier()["pid"], second)
        self.unregister(second)
        entry = self.atelier()
        self.assertIsNotNone(entry, "2 つ目を閉じたら、動いている 1 つ目の口まで登録簿から消えた")
        self.assertEqual((entry["pid"], entry["mcp"]["url"], entry["http"]["probe"]),
                         (first, "http://127.0.0.1:8772/mcp", "/api/state"))
        self.unregister(first)
        self.assertIsNone(self.atelier())   # 最後の 1 つを閉じたら項目は残さない

    def test_three_windows_fall_back_to_the_newest_one_still_running(self):
        a, b, c = self.me, self.live_pid(), self.live_pid()
        self.register(a, "http://127.0.0.1:8772")
        self.register(b, "http://127.0.0.1:40001")
        self.register(c, "http://127.0.0.1:40002")
        self.unregister(c)
        self.assertEqual(self.holder(), (b, "http://127.0.0.1:40001/mcp"))
        self.unregister(b)
        self.assertEqual(self.holder(), (a, "http://127.0.0.1:8772/mcp"))

    def test_closed_or_crashed_windows_are_not_brought_back(self):
        # 1 つ目を先に閉じたら、2 つ目を閉じたときに 1 つ目の口を戻さない
        first, second = self.live_pid(), self.me
        self.register(first, "http://127.0.0.1:8772")
        self.register(second, "http://127.0.0.1:40001")
        self.unregister(first)
        self.assertEqual(self.atelier()["pid"], second)   # 書き直した 2 つ目の口はそのまま
        self.unregister(second)
        self.assertIsNone(self.atelier())
        # 閉じる処理を通らずに終わった AtelIer の口も戻さない（Company に届かない口を見せない）
        self.register(self.dead_pid(), "http://127.0.0.1:8772")
        self.register(self.me, "http://127.0.0.1:40001")
        self.unregister(self.me)
        self.assertIsNone(self.atelier())


if __name__ == "__main__":
    unittest.main()
