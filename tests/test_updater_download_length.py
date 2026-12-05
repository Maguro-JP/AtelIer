"""更新の取得（atelier/app/updater.py の download）が、届いた長さを Content-Length と比べてから置くことを確かめる。

http.client の read(amt) は、Content-Length に届く前に相手が接続を閉じても例外を出さずに b"" を返す。
長さを比べないと、途中までの Setup.exe が更新の置き場に入り、窓が「新しい版を取りました」と出して壊れた物を開かせる。
通信は手元（127.0.0.1）に立てた小さな相手だけで行い、外へは出ない。取る関数は差し替えず、本物の download を通す。
"""
import http.server
import os
import sys
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

BODY = bytes(range(256)) * 8


class _Peer(http.server.BaseHTTPRequestHandler):
    """/full は全部を送る。/cut は Content-Length を言ったあと、一部だけを送って閉じる。/nolen は長さを言わずに送って閉じる"""

    def do_GET(self):
        body = BODY[:100] if self.path.startswith("/cut") else BODY
        self.send_response(200)
        if not self.path.startswith("/nolen"):
            self.send_header("Content-Length", str(len(BODY)))
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()
        self.close_connection = True

    def log_message(self, *a):
        pass


class UpdaterDownloadLengthTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.home = Path(self.tmp.name)
        from atelier.app import updater
        self.updater = updater
        self.patch = mock.patch.object(updater, "HOME", self.home)
        self.patch.start()
        self.server = http.server.HTTPServer(("127.0.0.1", 0), _Peer)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.patch.stop()
        self.tmp.cleanup()

    def _names(self):
        d = self.home / "updates"
        return sorted(p.name for p in d.iterdir()) if d.exists() else []

    def test_truncated_body_is_not_placed(self):
        """届いた長さが足りないときは、例外を出し、Setup.exe も .part も置かない"""
        with self.assertRaises(ConnectionError):
            self.updater.download(self.base + "/cut/Setup.exe")
        self.assertEqual(self._names(), [])

    def test_full_body_is_placed(self):
        """全部届いたときは、届いたとおりのバイトで置く"""
        dest = self.updater.download(self.base + "/full/Setup.exe")
        self.assertEqual(dest.read_bytes(), BODY)
        self.assertEqual(self._names(), ["Setup.exe"])

    def test_without_content_length_is_placed_as_before(self):
        """Content-Length の無い応答は、今までどおり届いた分を置く（比べる相手が無いので動きを変えない）"""
        dest = self.updater.download(self.base + "/nolen/Setup.exe")
        self.assertEqual(dest.read_bytes(), BODY)


if __name__ == "__main__":
    unittest.main()
