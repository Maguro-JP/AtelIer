"""スマホ（AtelIer-Remote）から PC の AtelIer を操作する口（/do）。前のスマホ版は絵を見る以外に何もできなかった（B-428）。
1. 受け口の試験: 操作の口は、合言葉なし・合言葉違い・同じ Wi-Fi の外からは断り、窓の操作を呼ばない。合言葉があれば窓の操作を呼んで答えを返す
2. 本物の窓の試験: 窓のメニューから受け口を開き、HTTP で操作を送って、窓の描き方の欄・キャンバスの元に戻す・保存が本当に動くかを見る
3. ページの試験: スマホの大きさの Chrome でボタンを押し、PC の窓が動いて、結果の文がスマホに返るかを見る"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.app import phone_server  # noqa: E402
from atelier.app.phone_server import DO_OPS, PhoneServer  # noqa: E402
from tests.test_phone_request import get, local  # noqa: E402


def do(url: str, op: str, value: str = ""):
    """/do に操作を送る。url は合言葉の付いた（または付いていない）ページの URL"""
    body = json.dumps({"op": op, "value": value}).encode()
    req = urllib.request.Request(url.replace("/?", "/do?") if "/?" in url else url.rstrip("/") + "/do", data=body,
                                 method="POST", headers={"Content-Type": "application/json"})
    return get(req)


class RemoteControlServerTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.server = PhoneServer(lambda _t: None, "secret-token", port=0,
                                  on_command=lambda op, v: (self.calls.append((op, v)) or {"ok": True, "message": "した"}))
        self.url = local(self.server.start())
        self.addCleanup(self.server.stop)

    def test_every_op_is_refused_without_the_token(self):
        bare = self.url.split("?")[0]
        for op in sorted(DO_OPS):
            self.assertEqual(do(bare, op)[0], 403, op)
            self.assertEqual(do(bare + "?k=wrong", op)[0], 403, op)
        self.assertEqual(self.calls, [])   # 断った操作で、窓の操作を呼ばない

    def test_every_op_reaches_the_window_with_the_token(self):
        for op in sorted(DO_OPS):
            code, body = do(self.url, op, "v")
            self.assertEqual(code, 200, op)
            self.assertEqual(json.loads(body)["message"], "した")
        self.assertEqual(sorted(self.calls), sorted((op, "v") for op in DO_OPS))

    def test_outside_the_wifi_is_refused_even_with_the_token(self):
        with mock.patch.object(phone_server, "private_client", return_value=False):
            for op in sorted(DO_OPS):
                self.assertEqual(do(self.url, op)[0], 403, op)
        self.assertEqual(self.calls, [])

    def test_unknown_op_and_failure_and_no_control(self):
        self.assertEqual(do(self.url, "delete_everything")[0], 404)
        self.assertEqual(self.calls, [])
        self.server.on_command = lambda op, v: {"ok": False, "message": "戻せる操作がありません"}
        code, body = do(self.url, "undo")
        self.assertEqual((code, json.loads(body)["message"]), (409, "戻せる操作がありません"))
        self.server.on_command = None   # 見るだけの受け口（Company の口など）は操作を受けない
        self.assertEqual(do(self.url, "undo")[0], 409)
        self.assertFalse(json.loads(get(self.url.replace("/?", "/status?"))[1])["control"])

    def test_status_carries_the_window_state(self):
        self.server.put_status("", "", False, [], extra={"ways": [{"value": "a", "label": "A", "tip": ""}], "way": "a",
                                                         "history": [{"text": "海", "fav": False}], "can_undo": True})
        s = json.loads(get(self.url.replace("/?", "/status?"))[1])
        self.assertEqual((s["way"], s["history"][0]["text"], s["can_undo"], s["control"]), ("a", "海", True, True))


def pump_until(pred, seconds: float = 20):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.01)
    return False


def call(fn):
    """HTTP を裏の糸で送り、その間は画面の糸で知らせを回す（窓の操作は画面の糸で行うので、待つだけだと答えが来ない）"""
    box = {}
    t = threading.Thread(target=lambda: box.setdefault("r", fn()), daemon=True)
    t.start()
    pump_until(lambda: not t.is_alive(), 40)
    return box["r"]


class WindowBase(unittest.TestCase):
    """本物の窓（試験の模型）で受け口を立てる。試験は下の 2 つの組が持つ"""

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        patcher = mock.patch.dict(os.environ, {"ATELIER_HOME": self.home})
        patcher.start()
        self.addCleanup(patcher.stop)
        from tests.test_brushtools import window
        from tests.test_layertools import menu_action
        self.w = w = window()
        w.settings.set("output_dir", str(Path(self.home) / "out"))
        self.action = menu_action(w, "ファイル", "スマホから頼む")
        w.show_phone_url = lambda url: None   # QR の窓は出さない（受け口だけを立てる）
        self.action.trigger()
        self.assertTrue(w.phone_on())
        self.url = local(w._phone.url())
        self.addCleanup(self.close)

    def close(self):
        if self.w.phone_on():
            self.action.trigger()
        self.w.dirty = False
        self.w.close()

    def status(self) -> dict:
        self.w._phone_status()
        return json.loads(get(self.url.replace("/?", "/status?"))[1])


class RemoteControlWindowTest(WindowBase):
    def test_ways_on_the_phone_are_the_window_ways(self):
        s = self.status()
        pick = self.w.way_pick
        self.assertEqual([(x["value"], x["label"]) for x in s["ways"]],
                         [(pick.itemData(i), pick.itemText(i)) for i in range(pick.count())])
        other = next(x for x in s["ways"] if x["value"] != pick.currentData())
        code, body = call(lambda: do(self.url, "way", other["value"]))
        self.assertEqual(code, 200, body)
        self.assertEqual(pick.currentData(), other["value"])   # PC の窓の描き方の欄が替わる
        self.assertEqual(self.w.settings.get("draw_way"), other["value"])
        self.assertIn(other["label"], json.loads(body)["message"])
        self.assertEqual(call(lambda: do(self.url, "way", "無い描き方"))[0], 409)

    def test_undo_redo_move_the_canvas(self):
        c = self.w.canvas
        self.assertEqual(call(lambda: do(self.url, "undo"))[0], 409)   # 戻すものが無いときは、そう返す
        c.add_layer()
        depth = len(c.undo_stack)
        n = len(c.layers)
        self.assertTrue(self.status()["can_undo"])
        code, body = call(lambda: do(self.url, "undo"))
        self.assertEqual(code, 200, body)
        self.assertEqual((len(c.undo_stack), len(c.layers)), (depth - 1, n - 1))
        self.assertTrue(json.loads(body)["message"].startswith("元に戻しました"))
        self.assertTrue(self.status()["can_redo"])
        code, body = call(lambda: do(self.url, "redo"))
        self.assertEqual(code, 200, body)
        self.assertEqual((len(c.undo_stack), len(c.layers)), (depth, n))

    def test_save_writes_the_canvas_and_the_phone_can_receive_it(self):
        code, body = call(lambda: do(self.url, "save"))
        self.assertEqual(code, 200, body)
        got = json.loads(body)
        files = list((Path(self.home) / "out").rglob("*-remote.png"))
        self.assertEqual([f.name for f in files], [got["name"]])
        self.assertIn(got["id"], self.status()["ids"])   # 出来た絵の一覧にすぐ載る
        code, png = get(self.url.replace("/?", "/image/0?") + "&id=" + got["id"] + "&dl=1")
        self.assertEqual(code, 200)
        self.assertEqual(png, files[0].read_bytes())

    def test_history_is_the_window_prompt_history(self):
        self.w._remember_prompt("夕暮れの街")
        hist = self.status()["history"]
        self.assertIn({"text": "夕暮れの街", "fav": False}, hist)


CHROME = next((c for c in ("google-chrome", "chromium", "chromium-browser") if shutil.which(c)), None)
HAVE_PW = CHROME is not None and importlib.util.find_spec("playwright") is not None


@unittest.skipUnless(HAVE_PW, "Playwright と Chrome がありません")
class RemoteControlPageTest(WindowBase):
    """スマホの大きさのページでボタンを押し、PC の窓が動き、結果の文がページに返るかを見る"""

    def press(self, steps):
        out = {}

        def run():
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                b = p.chromium.launch(executable_path=shutil.which(CHROME), args=["--no-sandbox"])
                pg = b.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
                pg.goto(self.url)
                pg.wait_for_selector("#ops:not([hidden])", timeout=15000)
                steps(pg, out)
                b.close()
        t = threading.Thread(target=run, daemon=True)
        t.start()
        pump_until(lambda: not t.is_alive(), 90)
        return out

    def test_buttons_move_the_pc(self):
        c = self.w.canvas
        c.add_layer()
        n = len(c.layers)
        self.w._remember_prompt("夕暮れの街")
        self.w._phone_status()
        sent = []
        self.w.send = lambda once=None: sent.append(once)

        def steps(pg, out):
            pg.click("#undo")
            pg.wait_for_function("document.getElementById('msg').textContent.startsWith('元に戻しました')", timeout=15000)
            out["undo"] = pg.inner_text("#msg")
            pg.wait_for_selector("#redo:not([disabled])", timeout=15000)
            pg.click("#redo")
            pg.wait_for_function("document.getElementById('msg').textContent.startsWith('やり直しました')", timeout=15000)
            pg.click("#save")
            pg.wait_for_selector("#got a", timeout=15000)
            out["got"] = pg.get_attribute("#got a", "href")
            pg.wait_for_selector("#hist li .again", timeout=15000)
            pg.click("#hist li .again")
            pg.wait_for_function("document.getElementById('msg').textContent.startsWith('受けました')", timeout=15000)
            opts = pg.eval_on_selector_all("#way option", "els => els.map(e => [e.value, e.textContent])")
            out["opts"] = opts
            target = next(v for v, _l in opts if v != pg.input_value("#way"))
            pg.select_option("#way", target)
            pg.wait_for_function("document.getElementById('msg').textContent.startsWith('描き方を')", timeout=15000)
            out["way"] = target
        out = self.press(steps)
        self.assertIn("undo", out, out)
        self.assertEqual(len(c.layers), n)   # 戻してやり直したので、レイヤーの数は元のまま
        self.assertIn("&dl=1", out["got"])
        self.assertEqual(len(list((Path(self.home) / "out").rglob("*-remote.png"))), 1)
        self.assertEqual(sent, ["夕暮れの街"])   # 履歴の「もう一度描く」が窓の描く入口に届く
        pick = self.w.way_pick
        self.assertEqual(out["opts"], [[pick.itemData(i), pick.itemText(i)] for i in range(pick.count())])
        self.assertEqual(pick.currentData(), out["way"])


if __name__ == "__main__":
    unittest.main()
