"""Company から頼む: AtelIer が 127.0.0.1 に MCP の口を開き、共有の登録簿（services.json）に自分の口を書く。
Company はその口を読み、`atelier__draw` で頼む。本物と同じ経路で、窓のメニューから口を開き、
Company と同じ形の JSON-RPC（initialize → tools/list → tools/call）を送って、窓の描く入口に同じ言葉が届くかを見る"""
import json
import os
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.app import company_link  # noqa: E402


def rpc(url: str, method: str, params: dict | None = None, mid=1, headers: dict | None = None):
    """Company の McpClient と同じ形で送る（Content-Type と Accept も同じ）"""
    msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if mid is not None:
        msg["id"] = mid
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **(headers or {})}
    req = urllib.request.Request(url, data=json.dumps(msg).encode(), headers=h, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            body = r.read()
            return r.status, (json.loads(body) if body else None)
    except urllib.error.HTTPError as e:
        return e.code, None


def link_threads() -> list:
    return [t for t in threading.enumerate() if t.name == "company-link" and t.is_alive()]


class CompanyLinkTest(unittest.TestCase):
    def setUp(self):
        self.asked = []
        self.link = company_link.CompanyLink(self.asked.append, port=0)
        self.mcp = self.link.start() + "/mcp"
        self.addCleanup(self.link.stop)

    def test_company_style_session_draws_with_the_words_as_written(self):
        code, init = rpc(self.mcp, "initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "company"}})
        self.assertEqual((code, init["result"]["serverInfo"]["name"]), (200, "atelier"))
        self.assertEqual(rpc(self.mcp, "notifications/initialized", mid=None)[0], 202)
        tools = {t["name"] for t in rpc(self.mcp, "tools/list")[1]["result"]["tools"]}
        self.assertEqual(tools, {"draw", "status"})
        out = rpc(self.mcp, "tools/call", {"name": "draw", "arguments": {"request": "海辺で麦わら帽子の女の子"}})[1]["result"]
        self.assertFalse(out["isError"], out)
        self.assertEqual(self.asked, ["海辺で麦わら帽子の女の子"])   # 言葉を足さず・変えずに渡す

    def test_busy_and_empty_requests_are_refused_and_status_is_returned(self):
        self.link.put_status("工程 2/5 線画", "", True, ["/a.png"])
        out = rpc(self.mcp, "tools/call", {"name": "draw", "arguments": {"request": "もう 1 枚"}})[1]["result"]
        self.assertTrue(out["isError"])
        out = rpc(self.mcp, "tools/call", {"name": "draw", "arguments": {"request": " "}})[1]["result"]
        self.assertTrue(out["isError"])
        self.assertEqual(self.asked, [])
        st = json.loads(rpc(self.mcp, "tools/call", {"name": "status", "arguments": {}})[1]["result"]["content"][0]["text"])
        self.assertEqual((st["title"], st["busy"], st["images"]), ("工程 2/5 線画", True, ["/a.png"]))

    def test_only_local_pages_can_reach_it(self):
        self.assertEqual(rpc(self.mcp, "tools/list", headers={"Host": "evil.example:80"})[0], 403)   # DNS の付け替えで届いた外のページ
        req = urllib.request.Request(self.mcp, data=b"x=1", headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(e.exception.code, 415)   # フォームの送信では届かない
        self.assertEqual(self.link._httpd.server_address[0], "127.0.0.1")

    def test_registry_keeps_other_tools_and_removes_only_itself(self):
        with TemporaryDirectory() as d:
            reg = Path(d) / "services.json"
            reg.write_text(json.dumps({"company": {"name": "Company", "mcp": {"url": "http://127.0.0.1:8765/mcp"}}}), encoding="utf-8")
            self.assertEqual(company_link.register("http://127.0.0.1:8772", reg), "")
            data = json.loads(reg.read_text(encoding="utf-8"))
            self.assertEqual(data["atelier"]["mcp"]["url"], "http://127.0.0.1:8772/mcp")
            self.assertEqual(data["atelier"]["http"]["probe"], "/api/state")
            self.assertIn("company", data)
            company_link.unregister(reg)
            self.assertEqual(set(json.loads(reg.read_text(encoding="utf-8"))), {"company"})

    def test_registry_path_matches_company(self):
        self.assertEqual(company_link.registry_path({"MAGURO_SERVICES": "/x/s.json"}), Path("/x/s.json"))
        if os.name != "nt":
            self.assertEqual(company_link.registry_path({"XDG_DATA_HOME": "/d"}), Path("/d/maguro/services.json"))


class CompanyWindowTest(unittest.TestCase):
    def test_menu_opens_link_registers_and_ask_reaches_the_chat_entry(self):
        from PySide6.QtWidgets import QApplication
        from tests.test_brushtools import window
        from tests.test_layertools import menu_action
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"MAGURO_SERVICES": str(Path(d) / "services.json")}):
            w = window()
            self.assertFalse(w.company_on())   # 画面の無い試験では自動で開かない
            sent = []
            w.send = lambda once=None: sent.append(once)
            action = menu_action(w, "ファイル", "Company から頼めるようにする")
            self.assertIsNotNone(action)
            action.setChecked(False)
            action.setChecked(True)
            self.assertTrue(w.company_on())
            reg = json.loads((Path(d) / "services.json").read_text(encoding="utf-8"))
            mcp = reg["atelier"]["mcp"]["url"]
            out = rpc(mcp, "tools/call", {"name": "draw", "arguments": {"request": "雪の城の前の騎士"}})[1]["result"]
            self.assertFalse(out["isError"])
            for _ in range(100):
                app.processEvents()
                if sent:
                    break
                time.sleep(0.02)
            self.assertEqual(sent, ["雪の城の前の騎士"])
            w.dirty = False
            w.close()   # 閉じると口を閉じ、登録簿から自分の口を消す
            self.assertEqual(link_threads(), [])
            self.assertNotIn("atelier", json.loads((Path(d) / "services.json").read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
