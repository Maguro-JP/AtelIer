"""スマホから頼む: 同じ Wi-Fi のスマホのブラウザから頼みを送ると、PC の AtelIer がチャットの頼みと同じ入口で描く。
本物と同じ経路で、窓のメニューから受け口を開き、HTTP で頼みを送って、窓の描く入口に同じ言葉が届くかを見る。
合言葉の違う頼みを断ること、閉じたあとに糸が残らないこと（前に糸を待たずに閉じて落ちた）も確かめる"""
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

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.app.phone_server import PhoneServer  # noqa: E402


def local(url: str) -> str:
    """試験の中では、LAN の住所の代わりに自分の機械へ送る"""
    rest = url.split("://", 1)[1].split("/", 1)[1]
    port = url.split("://", 1)[1].split("/", 1)[0].rsplit(":", 1)[1]
    return f"http://127.0.0.1:{port}/{rest}"


def get(url: str):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def post(url: str, text: str):
    req = urllib.request.Request(url, data=text.encode("utf-8"), method="POST", headers={"Content-Type": "text/plain; charset=utf-8"})
    return get(req)


def phone_threads() -> list:
    return [t for t in threading.enumerate() if t.name == "phone-server" and t.is_alive()]


class PhoneServerTest(unittest.TestCase):
    def setUp(self):
        self.asked = []
        self.server = PhoneServer(self.asked.append, "secret-token", port=0)
        self.base = local(self.server.start()).split("?", 1)[0]
        self.addCleanup(self.server.stop)

    def test_wrong_token_is_refused(self):
        self.assertEqual(get(self.base + "?k=wrong")[0], 403)
        self.assertEqual(get(self.base + "status")[0], 403)
        self.assertEqual(post(self.base + "ask?k=wrong", "海")[0], 403)
        self.assertEqual(self.asked, [])

    def test_page_status_and_images(self):
        with TemporaryDirectory() as d:
            from PIL import Image
            pic = Path(d) / "a.png"
            Image.new("RGB", (8, 8), "red").save(pic)
            self.server.put_status("工程 2/5 線画", "線を描いています", True, [str(pic), str(Path(d) / "secret.txt")])
            code, body = get(self.base + "?k=secret-token")
            self.assertEqual(code, 200)
            self.assertIn("描く", body.decode())
            code, body = get(self.base + "status?k=secret-token")
            s = json.loads(body)
            self.assertEqual((s["title"], s["busy"], s["names"][0]), ("工程 2/5 線画", True, "a.png"))
            code, body = get(self.base + "image/0?k=secret-token")
            self.assertEqual((code, body), (200, pic.read_bytes()))
            self.assertEqual(get(self.base + "image/1?k=secret-token")[0], 404)   # 絵でないファイルは渡さない
            self.assertEqual(get(self.base + "image/9?k=secret-token")[0], 404)

    def test_home_screen_icon_and_manifest(self):
        code, body = get(self.base + "?k=secret-token")
        page = body.decode()
        self.assertIn('rel="apple-touch-icon" href="/icon-180.png"', page)   # iPhone のホーム画面のアイコン
        self.assertIn("/manifest.webmanifest?k=secret-token", page)
        for n in (180, 192, 512):
            code, png = get(self.base + f"icon-{n}.png")   # アイコンは合言葉が無くても渡す
            self.assertEqual((code, png[:4]), (200, b"\x89PNG"))
        m = json.loads(get(self.base + "manifest.webmanifest?k=secret-token")[1])
        self.assertEqual((m["start_url"], m["display"]), ("/?k=secret-token", "standalone"))
        self.assertEqual(get(self.base + "manifest.webmanifest")[0], 403)   # 合言葉の入った manifest は合言葉が無いと渡さない

    def test_ask_is_passed_as_written_and_refused_while_drawing(self):
        self.assertEqual(post(self.base + "ask?k=secret-token", "海辺で麦わら帽子の女の子")[0], 202)
        self.assertEqual(self.asked, ["海辺で麦わら帽子の女の子"])   # 言葉を足さず・変えずに渡す
        self.server.put_status("", "", True, [])
        self.assertEqual(post(self.base + "ask?k=secret-token", "もう 1 枚")[0], 409)
        self.assertEqual(post(self.base + "ask?k=secret-token", " ")[0], 400)
        self.assertEqual(len(self.asked), 1)

    def test_stop_leaves_no_thread(self):
        self.server.stop()
        self.assertEqual(phone_threads(), [])
        self.assertFalse(self.server.running())


class PhoneWindowTest(unittest.TestCase):
    def test_menu_opens_server_and_ask_reaches_the_chat_entry(self):
        from PySide6.QtWidgets import QApplication, QMessageBox
        from unittest import mock
        from tests.test_brushtools import window
        from tests.test_layertools import menu_action
        app = QApplication.instance() or QApplication([])
        w = window()
        sent = []
        w.send = lambda once=None: sent.append(once)
        action = menu_action(w, "ファイル", "スマホから頼む")
        self.assertIsNotNone(action)
        self.assertFalse(action.isChecked())   # 既定は切ってある
        with mock.patch.object(QMessageBox, "exec", lambda self: 0):
            action.trigger()
        self.assertTrue(w.phone_on())
        url = local(w._phone.url())
        self.assertIn("k=" + w.phone_token(), url)
        code, _ = post(url.replace("/?", "/ask?"), "雪の城の前の騎士")
        self.assertEqual(code, 202)
        for _ in range(100):
            app.processEvents()
            if sent:
                break
            time.sleep(0.02)
        self.assertEqual(sent, ["雪の城の前の騎士"])
        s = json.loads(get(url.replace("/?", "/status?"))[1])
        self.assertIn("busy", s)
        action.trigger()   # 切ると受け口を閉じる
        self.assertFalse(w.phone_on())
        self.assertEqual(phone_threads(), [])
        with mock.patch.object(QMessageBox, "exec", lambda self: 0):
            action.trigger()
        w.dirty = False   # 保存を聞く窓を出さずに閉じる
        w.close()   # 閉じるときも受け口を閉じ、糸を残さない
        self.assertEqual(phone_threads(), [])


if __name__ == "__main__":
    unittest.main()
