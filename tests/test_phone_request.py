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

    def test_english_page_and_replies(self):
        """PC の画面が英語なら、スマホのページ・返事・進み具合も英語にする（前はスマホの画面だけ日本語のままだった）。
        利用者の頼みの言葉と、送り返す描き方の名前（value）は換えない"""
        import re

        from atelier.app import phone_words
        from atelier.ui import i18n
        server = PhoneServer(self.asked.append, "secret-token", port=0, lang="English")
        url = local(server.start())
        self.addCleanup(server.stop)
        for address in (url, url.split("?")[0]):   # 合言葉のあるページと、無いときの説明のページ
            html = get(address)[1].decode("utf-8")
            html = re.sub(r"/\*.*?\*/|<!--.*?-->", "", html, flags=re.S)
            shown = "\n".join(re.sub(r"(^|\s)//\s.*", "", line) for line in html.split("\n"))
            self.assertEqual([x for x in shown.split("\n") if i18n._JAPANESE.search(x)], [])
        self.assertEqual(post(url.replace("/?", "/ask?"), "")[1].decode("utf-8"), "The request is empty or too long")
        got = phone_words.state({"title": "工程 3/11 線画　累計 5 工程", "current": "影", "queue": ["手"],
                                 "ways": [{"value": "Pro モード", "label": "Pro モード", "tip": ""}]}, "English")
        self.assertEqual(got["title"], "Stage 3/11 Line Art · 5 stages so far")
        self.assertEqual((got["current"], got["queue"]), ("影", ["手"]))
        self.assertEqual((got["ways"][0]["value"], got["ways"][0]["label"]), ("Pro モード", "Pro Mode"))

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

    def test_open_picture_stays_the_same_after_the_list_shifts(self):
        """#497: 一覧が 1 枚ずれても、開いていた絵の識別子で同じ絵を返し、外れた絵は別の絵で代えない"""
        with TemporaryDirectory() as d:
            from PIL import Image
            pics = []
            for i, color in enumerate(["red", "green", "blue"]):
                p = Path(d) / f"{i}.png"
                Image.new("RGB", (8, 8), color).save(p)
                pics.append(str(p))
            self.server.put_status("", "", False, pics[:2])   # 古い順に A, B
            s = json.loads(get(self.base + "status?k=secret-token")[1])
            ids = s["ids"]
            self.assertEqual(len(set(ids)), 2)
            a_id, b_id = ids
            self.server.put_status("", "", False, pics[1:])   # A が枠から外れ、番号 0 を B が使う
            code, _ = get(self.base + f"image/0?k=secret-token&id={a_id}")
            self.assertEqual(code, 410)   # 外れた A の代わりに B を返さない
            code, _, _ = get_full(self.base + f"image/0?k=secret-token&id={a_id}&dl=1")
            self.assertEqual(code, 410)   # 古い保存リンクも B を保存させない
            code, body = get(self.base + f"image/0?k=secret-token&id={b_id}")   # 古い番号でも識別子で B を引く
            self.assertEqual(code, 200)
            self.assertEqual(body, Path(pics[1]).read_bytes())
            code, body = get(self.base + f"image/9?k=secret-token&id={b_id}")
            self.assertEqual(body, Path(pics[1]).read_bytes())

    def test_page_opens_pictures_by_id(self):
        """#497: ページは閲覧・保存・更新で絵を識別子で指し、一覧から外れたら別の絵を見せずに知らせる"""
        from atelier.app.phone_page import PAGE
        self.assertIn("&id=", PAGE)
        self.assertIn("s.ids", PAGE)
        self.assertIn("一覧から外れました", PAGE)

    def test_list_refresh_keeps_zoom_on_same_picture(self):
        """#551: 一覧の更新で開いている絵が同じなら倍率と位置を保ち、前後・閉じる・外れたときは戻す"""
        from atelier.app.phone_page import PAGE
        self.assertIn("if (!viewer.hidden && cur) showCur(true);", PAGE)
        self.assertIn("if (!(keepZoom && pos >= 0)) resetZoom();", PAGE)
        self.assertIn("cur = order[p - 1]; showCur(); }", PAGE)
        self.assertIn("function closeViewer() { viewer.hidden = true; resetZoom(); }", PAGE)

    def test_stop_leaves_no_thread(self):
        self.server.stop()
        self.assertEqual(phone_threads(), [])
        self.assertFalse(self.server.running())


class PhoneWindowTest(unittest.TestCase):
    def setUp(self):
        # 控え（phone.json）は試験ごとの置き場に書く（利用者の控えを書き換えない）。つなぐ窓は開いたらすぐ閉じたことにする
        from unittest import mock
        from atelier.app.window.phone import PhoneDialog
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name) / "phone.json"
        for target, value in (("atelier.app.phone_link.store_file", lambda: self.store),):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(PhoneDialog, "exec", lambda self: 0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_menu_opens_server_and_ask_reaches_the_chat_entry(self):
        from PySide6.QtWidgets import QApplication
        from tests.test_brushtools import window
        from tests.test_layertools import menu_action
        app = QApplication.instance() or QApplication([])
        w = window()
        sent = []
        w.send = lambda once=None: sent.append(once)
        action = menu_action(w, "ファイル", "スマホから頼む")
        self.assertIsNotNone(action)
        self.assertFalse(action.isChecked())   # 既定は切ってある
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
        action.trigger()
        w.dirty = False   # 保存を聞く窓を出さずに閉じる
        w.close()   # 閉じるときも受け口を閉じ、糸を残さない
        self.assertEqual(phone_threads(), [])

    def test_queued_ask_is_drawn_when_idle_and_stop_reaches_the_window(self):
        from PySide6.QtWidgets import QApplication
        from tests.test_brushtools import window
        from tests.test_layertools import menu_action
        app = QApplication.instance() or QApplication([])
        w = window()
        sent = []
        w.send = lambda once=None: sent.append(once)
        stopped = []
        w.stop = lambda: stopped.append(1)
        action = menu_action(w, "ファイル", "スマホから頼む")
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

    def test_one_button_shows_qr_and_saved_token_survives_reinstall(self):
        """メニュー 1 つで受け口が立ち、窓に QR が出る。合言葉と番号は phone.json に残り、窓を作り直しても（入れ直しても）同じ"""
        from PySide6.QtWidgets import QApplication
        from tests.test_brushtools import window
        from tests.test_layertools import menu_action
        from atelier.app.window.phone import PhoneDialog
        QApplication.instance() or QApplication([])
        w = window()
        w.settings.store.setValue("phone/token", "old-version-token")   # 前の版の控え（QSettings）を引き継ぐ
        menu_action(w, "ファイル", "スマホから頼む").trigger()
        self.assertTrue(w.phone_on())
        self.assertEqual(w.phone_token(), "old-version-token")
        dlg = w._phone_dialog
        self.assertIsInstance(dlg, PhoneDialog)
        self.assertFalse(dlg.qr.pixmap().isNull())   # QR が絵として出ている
        self.assertGreaterEqual(dlg.qr.pixmap().width(), 250)   # 大きく出す
        url = w._phone.url()
        port = w._phone.port
        # スマホがページを開くと、つないだスマホとして控えに残り、次の起動で自動で立てる側になる
        get_ua(local(url), "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)")
        w._phone_status()
        saved = json.loads(self.store.read_text(encoding="utf-8"))
        self.assertEqual(saved["token"], "old-version-token")
        self.assertEqual(saved["port"], port)
        self.assertTrue(saved["used"])
        self.assertEqual(saved["phones"][0]["label"], "iPhone")
        w.stop_phone()
        w.dirty = False
        w.close()
        # 入れ直し: QSettings が消えても、phone.json から同じ合言葉と番号で立ち、保存した合言葉でつながる
        w2 = window()
        w2.settings.store.remove("phone/token")
        w2.phone_autostart()   # 既定（前につないだことがあれば自動）なので、窓を出さずに立つ
        self.assertTrue(w2.phone_on())
        self.assertTrue(w2.phone_action.isChecked())
        self.assertEqual(w2.phone_token(), "old-version-token")
        self.assertEqual(w2._phone.port, port)
        self.assertEqual(get(local(w2._phone.url()).replace("/?", "/status?"))[0], 200)
        # 取り消すと、前の合言葉は断られ、新しい合言葉だけが通る
        new_url = w2.phone_revoke()
        self.assertNotIn("old-version-token", new_url)
        self.assertEqual(get(local(url).replace("/?", "/status?"))[0], 403)
        self.assertEqual(get(local(new_url).replace("/?", "/status?"))[0], 200)
        saved = json.loads(self.store.read_text(encoding="utf-8"))
        self.assertFalse(saved["used"])
        self.assertEqual(saved["phones"], [])
        w2.stop_phone()
        w2.dirty = False
        w2.close()
        self.assertEqual(phone_threads(), [])


def get_ua(url: str, ua: str):
    return get(urllib.request.Request(url, headers={"User-Agent": ua}))


class PhoneLinkTest(unittest.TestCase):
    def test_qr_holds_the_url_with_token_and_lan_address(self):
        from atelier.app import phone_link
        from atelier.app.phone_server import lan_address
        from urllib.parse import parse_qs, urlparse
        server = PhoneServer(lambda t: None, "qr-token", port=0)
        url = server.start()
        self.addCleanup(server.stop)
        u = urlparse(url)
        self.assertEqual(u.hostname, lan_address())
        self.assertEqual(u.port, server.port)
        self.assertEqual(parse_qs(u.query)["k"], ["qr-token"])
        rows = phone_link.qr_rows(url)
        self.assertIsNotNone(rows, "QR を作る部品（segno）が入っていない")
        try:
            import zxingcpp   # 読み取りの部品は試験の機械にあるときだけ使う（配る物には入れない）
            from PIL import Image
        except ImportError:
            return
        n = len(rows)
        img = Image.new("L", (n, n))
        img.putdata([0 if v else 255 for row in rows for v in row])
        found = zxingcpp.read_barcodes(img.resize((n * 8, n * 8), Image.NEAREST))
        self.assertEqual([r.text for r in found], [url])

    def test_saved_token_is_kept_until_revoked(self):
        from atelier.app import phone_link
        with TemporaryDirectory() as d:
            path = Path(d) / "phone.json"
            first = phone_link.load(path)
            again = phone_link.load(path)   # 次の起動・入れ直し
            self.assertEqual(first["token"], again["token"])
            self.assertEqual(first["name"], again["name"])
            self.assertEqual(again["auto"], "used")
            self.assertFalse(phone_link.should_autostart(again))   # まだつないでいない人は、自動で立てない
            phone_link.note_phone(again, "Android")
            self.assertTrue(phone_link.should_autostart(again))
            again["auto"] = "never"
            self.assertFalse(phone_link.should_autostart(again))
            again["auto"] = "always"
            self.assertTrue(phone_link.should_autostart(phone_link.revoke(again)))
            self.assertNotEqual(again["token"], first["token"])
            # 前の版の合言葉（QSettings にあった物）は、控えが無いときだけ引き継ぐ
            path.unlink()
            self.assertEqual(phone_link.load(path, old_token="legacy")["token"], "legacy")
            self.assertEqual(phone_link.load(path, old_token="other")["token"], "legacy")

    def test_outside_addresses_are_refused(self):
        from unittest import mock
        from atelier.app import phone_link
        for ok in ("192.168.1.20", "10.0.0.5", "172.16.3.4", "127.0.0.1", "::1", "fe80::1%eth0", "fd00::5", "::ffff:192.168.0.9"):
            self.assertTrue(phone_link.private_client(ok), ok)
        for ng in ("8.8.8.8", "1.1.1.1", "100.64.0.1", "2001:4860::8888", "0.0.0.0", "224.0.0.251", "::ffff:8.8.8.8", "x"):
            self.assertFalse(phone_link.private_client(ng), ng)
        # 合言葉が合っていても、外の相手（ここではすべての相手を外と見なす）の頼みは断る
        asked = []
        server = PhoneServer(asked.append, "tok", port=0)
        base = local(server.start()).split("?", 1)[0]
        self.addCleanup(server.stop)
        with mock.patch("atelier.app.phone_server.private_client", lambda a: False):
            self.assertEqual(get(base + "?k=tok")[0], 403)
            self.assertEqual(get(base + "status?k=tok")[0], 403)
            self.assertEqual(post(base + "ask?k=tok", "海")[0], 403)
            self.assertEqual(get(base + "hello")[0], 403)
        self.assertEqual(asked, [])
        self.assertEqual(get(base + "status?k=tok")[0], 200)

    def test_mdns_answers_the_name_with_the_lan_address(self):
        import socket
        import struct
        from atelier.app import phone_link
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        mdns = phone_link.MdnsResponder("atelier-ab12", "192.168.1.23", port=port, group=None)
        self.assertTrue(mdns.start())
        self.addCleanup(mdns.stop)
        q = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        q.settimeout(3)
        self.addCleanup(q.close)
        q.sendto(struct.pack("!HHHHHH", 7, 0, 1, 0, 0, 0) + phone_link._name_bytes("Atelier-AB12.local") + struct.pack("!HH", 1, 1),
                 ("127.0.0.1", port))
        data, _ = q.recvfrom(512)
        qid, flags, qd, an = struct.unpack("!HHHH", data[:8])
        self.assertEqual((qid, an), (7, 1))
        self.assertTrue(flags & 0x8000)
        self.assertEqual(socket.inet_ntoa(data[-4:]), "192.168.1.23")
        # ほかの名前には答えない
        q.sendto(struct.pack("!HHHHHH", 8, 0, 1, 0, 0, 0) + phone_link._name_bytes("other.local") + struct.pack("!HH", 1, 1),
                 ("127.0.0.1", port))
        with self.assertRaises(socket.timeout):
            q.settimeout(0.8)
            q.recvfrom(512)

    def test_page_remembers_the_token_and_hello_has_no_secret(self):
        server = PhoneServer(lambda t: None, "page-token", port=0, name="atelier-ab12")
        base = local(server.start()).split("?", 1)[0]
        self.addCleanup(server.stop)
        page = get(base + "?k=page-token")[1].decode()
        self.assertIn('localStorage.setItem("atelier-remote-k", k)', page)
        self.assertIn(f'const HOST = "atelier-ab12.local:{server.port}"', page)
        code, headers, body = get_full(base + "hello")
        self.assertEqual(code, 200)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "*")
        self.assertNotIn("page-token", body.decode())
        # 合言葉なしで開いたら、端末に覚えた合言葉で開き直す説明のページ
        self.assertIn("atelier-remote-k", get(base)[1].decode())


if __name__ == "__main__":
    unittest.main()
