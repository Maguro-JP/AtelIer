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


def post_empty(url: str):
    req = urllib.request.Request(url, data=b"", method="POST")
    return get(req)


def get_full(url: str):
    """見出しも要る確かめ（保存の添付指定など）に使う"""
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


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

    def test_no_token_page_explains_why(self):
        # 合言葉なし・違いでページを開いたら、なぜ使えないかと、どうすればよいかが出る
        for url in (self.base, self.base + "?k=wrong"):
            code, body = get(url)
            page = body.decode()
            self.assertEqual(code, 403)
            self.assertIn("AtelIer-Remote", page)
            self.assertIn("合言葉", page)
            self.assertIn("スマホから頼む", page)   # PC 側で何をすればよいかまで書いてある

    def test_page_status_and_images(self):
        with TemporaryDirectory() as d:
            from PIL import Image
            pic = Path(d) / "a.png"
            Image.new("RGB", (8, 8), "red").save(pic)
            self.server.put_status("工程 2/5 線画", "線を描いています", True, [str(pic), str(Path(d) / "secret.txt")])
            code, body = get(self.base + "?k=secret-token")
            self.assertEqual(code, 200)
            page = body.decode()
            self.assertIn("描く", page)
            # 名前は AtelIer-Remote に統一（題と、ホーム画面の名前）
            self.assertIn("<title>AtelIer-Remote</title>", page)
            self.assertIn('apple-mobile-web-app-title" content="AtelIer-Remote"', page)
            self.assertIn("er-Remote</h1>", page)   # 見出し（A と I は色付けのタグが入る）
            # 使い易さの部品: 大きく見る画面（前後・保存・戻る）、止める、テーマの切り替え、描きかけの絵の置き場
            for mark in ('id="viewer"', 'id="vprev"', 'id="vnext"', 'id="vsave"', 'id="vclose"',
                         'id="stop"', 'id="theme"', 'id="now"', 'id="queue"', "atelier-remote-theme"):
                self.assertIn(mark, page)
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
        self.assertEqual((m["name"], m["short_name"]), ("AtelIer-Remote", "AtelIer-Remote"))   # ホーム画面の名前も統一
        self.assertEqual(get(self.base + "manifest.webmanifest")[0], 403)   # 合言葉の入った manifest は合言葉が無いと渡さない

    def test_ask_is_passed_as_written_and_queued_while_drawing(self):
        self.assertEqual(post(self.base + "ask?k=secret-token", "海辺で麦わら帽子の女の子")[0], 202)
        self.assertEqual(self.asked, ["海辺で麦わら帽子の女の子"])   # 言葉を足さず・変えずに渡す
        self.server.put_status("", "", True, [])
        # 描いている間の頼みは断らず、並べておく（すぐには渡さない）。状態にも待ちとして出る
        code, body = post(self.base + "ask?k=secret-token", "もう 1 枚")
        self.assertEqual(code, 202)
        self.assertIn("並べました", body.decode())
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.server.queued(), ["もう 1 枚"])
        s = json.loads(get(self.base + "status?k=secret-token")[1])
        self.assertEqual(s["queue"], ["もう 1 枚"])
        # 取り出すと先頭から順に出る
        self.assertEqual(self.server.pop_queued(), "もう 1 枚")
        self.assertIsNone(self.server.pop_queued())
        # 空の頼みは、描いている間でも並べずに断る
        self.assertEqual(post(self.base + "ask?k=secret-token", " ")[0], 400)
        self.assertEqual(self.server.queued(), [])

    def test_queue_has_a_limit(self):
        self.server.put_status("", "", True, [])
        for i in range(5):
            self.assertEqual(post(self.base + "ask?k=secret-token", f"頼み {i}")[0], 202)
        self.assertEqual(post(self.base + "ask?k=secret-token", "頼み 6")[0], 409)   # 際限なく溜めない
        self.assertEqual(len(self.server.queued()), 5)

    def test_stop_passes_to_the_window_and_clears_the_queue(self):
        stopped = []
        server = PhoneServer(self.asked.append, "secret-token", port=0, on_stop=lambda: stopped.append(1))
        self.addCleanup(server.stop)
        base = local(server.start()).split("?", 1)[0]
        self.assertEqual(post_empty(base + "stop?k=secret-token")[0], 409)   # 描いていなければ止める物がない
        server.put_status("", "", True, [])
        self.assertEqual(post(base + "ask?k=secret-token", "並べる頼み")[0], 202)
        code, body = post_empty(base + "stop?k=secret-token")
        self.assertEqual(code, 202)
        self.assertIn("止めます", body.decode())
        self.assertEqual(stopped, [1])   # 窓への橋が呼ばれた
        self.assertEqual(server.queued(), [])   # 並べた頼みも取り消される
        self.assertEqual(post_empty(base + "stop?k=wrong")[0], 403)

    def test_now_image_and_current_ask_are_in_status(self):
        with TemporaryDirectory() as d:
            from PIL import Image
            pic = Path(d) / "now.png"
            Image.new("RGB", (8, 8), "blue").save(pic)
            self.server.put_status("工程 1/5", "描いています", True, [], now=str(pic), current="海の絵")
            s = json.loads(get(self.base + "status?k=secret-token")[1])
            self.assertTrue(s["now"])
            self.assertEqual(s["current"], "海の絵")   # 今の頼みがスマホでも追える
            code, body = get(self.base + "now?k=secret-token")
            self.assertEqual((code, body), (200, pic.read_bytes()))   # 描いている最中の絵そのものが届く
            self.server.put_status("", "", False, [])
            s = json.loads(get(self.base + "status?k=secret-token")[1])
            self.assertFalse(s["now"])
            self.assertEqual(get(self.base + "now?k=secret-token")[0], 404)

    def test_image_download_is_an_attachment_only_when_asked(self):
        with TemporaryDirectory() as d:
            from PIL import Image
            pic = Path(d) / "a.png"
            Image.new("RGB", (8, 8), "red").save(pic)
            self.server.put_status("", "", False, [str(pic)])
            code, headers, _ = get_full(self.base + "image/0?k=secret-token&dl=1")
            self.assertEqual(code, 200)
            self.assertIn("attachment", headers.get("Content-Disposition", ""))   # 「保存」では端末に残る形で返す
            self.assertIn("a.png", headers.get("Content-Disposition", ""))
            code, headers, _ = get_full(self.base + "image/0?k=secret-token")
            self.assertEqual(code, 200)
            self.assertNotIn("Content-Disposition", headers)   # 普段の表示は今までどおり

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

    def test_queued_ask_is_drawn_when_idle_and_stop_reaches_the_window(self):
        from PySide6.QtWidgets import QApplication, QMessageBox
        from unittest import mock
        from tests.test_brushtools import window
        from tests.test_layertools import menu_action
        app = QApplication.instance() or QApplication([])
        w = window()
        sent = []
        w.send = lambda once=None: sent.append(once)
        stopped = []
        w.stop = lambda: stopped.append(1)
        action = menu_action(w, "ファイル", "スマホから頼む")
        with mock.patch.object(QMessageBox, "exec", lambda self: 0):
            action.trigger()
        self.assertTrue(w.phone_on())
        url = local(w._phone.url())
        # 描いている間（写しが busy の間）に頼むと並び、すぐには描き始めない
        w._phone.put_status("", "", True, [])
        self.assertEqual(post(url.replace("/?", "/ask?"), "夕日の山")[0], 202)
        self.assertEqual(sent, [])
        # 窓が空いたときの状態更新（1 秒のタイマーと同じ口）で、並んだ頼みが描く入口へ渡る
        w._phone_status()
        self.assertEqual(sent, ["夕日の山"])
        # スマホの「止める」が、窓の stop に届く
        w._phone.put_status("", "", True, [])
        self.assertEqual(post_empty(url.replace("/?", "/stop?"))[0], 202)
        for _ in range(100):
            app.processEvents()
            if stopped:
                break
            time.sleep(0.02)
        self.assertEqual(stopped, [1])
        action.trigger()   # 切ると受け口を閉じる
        self.assertFalse(w.phone_on())
        w.dirty = False
        w.close()
        self.assertEqual(phone_threads(), [])


if __name__ == "__main__":
    unittest.main()
