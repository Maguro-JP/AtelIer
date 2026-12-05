"""Company から頼む口の受け付けの確かめ: 本文の型（Content-Type）は媒体の型そのもので比べ、ブラウザから来た頼みは受けない。
Company の McpClient は Origin を付けずに application/json で送るので、それだけを通し、頼みが on_ask に届かないことを見る"""
import json
import os
import sys
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.app import company_link  # noqa: E402

DRAW = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "draw", "arguments": {"request": "夕焼けの丘"}}}


def post(url: str, headers: dict) -> int:
    req = urllib.request.Request(url, data=json.dumps(DRAW).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            r.read()
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


class CompanyLinkRequestTypeTest(unittest.TestCase):
    def setUp(self):
        self.asked = []
        self.link = company_link.CompanyLink(self.asked.append, port=0)
        self.mcp = self.link.start() + "/mcp"
        self.addCleanup(self.link.stop)

    def test_only_the_json_media_type_is_accepted(self):
        for ct in ("text/plain;x=application/json", "text/plain; charset=application/json",
                   "application/json, text/plain", "application/jsonx", "multipart/form-data; boundary=application/json"):
            with self.subTest(ct=ct):
                self.assertEqual(post(self.mcp, {"Content-Type": ct}), 415)
        self.assertEqual(self.asked, [])

    def test_requests_from_web_pages_are_refused(self):
        for origin in ("https://evil.example", "null", "http://127.0.0.1:1"):
            with self.subTest(origin=origin):
                self.assertEqual(post(self.mcp, {"Content-Type": "application/json", "Origin": origin}), 403)
        self.assertEqual(self.asked, [])

    def test_company_style_json_is_still_accepted(self):
        for ct in ("application/json", "application/json; charset=utf-8", "Application/JSON"):
            with self.subTest(ct=ct):
                self.assertEqual(post(self.mcp, {"Content-Type": ct, "Accept": "application/json, text/event-stream"}), 200)
        self.assertEqual(self.asked, ["夕焼けの丘"] * 3)


if __name__ == "__main__":
    unittest.main()
