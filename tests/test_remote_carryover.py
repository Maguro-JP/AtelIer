"""スマホアプリ（AtelIer-Remote）を入れ直しても、打ち直さずに PC へつなぎ直せること（B-428）。

Android の自動バックアップは署名が同じ APK にしか戻らず、版ごとに署名が変わる今の APK では引き継げない。
そこで PC の mDNS の口が DNS-SD（_atelier-remote._tcp）で受け口を知らせ、アプリが NsdManager で探してつなぐ。
合言葉は知らせに入れず、PC の利用者が「つなぐ」を押したときだけ /pair で渡す。
PC の側は本物の口（UDP と HTTP）で送って受けて確かめ、Android の側は Java の元の文で配線を確かめる（APK は Actions で組む）。
"""
import json
import os
import socket
import struct
import sys
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.app import phone_link  # noqa: E402
from atelier.app.phone_server import MAX_PAIRS  # noqa: E402
from atelier.app.phone_server import PhoneServer  # noqa: E402

JAVA_DIR = ROOT / "android/app/src/main/java/jp/maguro/atelier/remote"


def call(method: str, url: str, data: bytes | None = None):
    req = urllib.request.Request(url, data=data, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def read_records(buf: bytes) -> list[tuple[str, int, bytes, int]]:
    """答えの包みの全部の記録 [(名前, 種類, 中身, 中身の始まり)]。中身の名前は phone_link._read_name で読む"""
    qd, an, ns, ar = struct.unpack("!HHHH", buf[4:12])
    pos = 12
    for _ in range(qd):
        _, pos = phone_link._read_name(buf, pos)
        pos += 4
    out = []
    for _ in range(an + ns + ar):
        name, pos = phone_link._read_name(buf, pos)
        rtype, _cls, _ttl, size = struct.unpack("!HHIH", buf[pos:pos + 10])
        pos += 10
        out.append((name, rtype, buf[pos:pos + size], pos))
        pos += size
    return out


class ServiceDiscoveryTest(unittest.TestCase):
    """PC の mDNS の口が、スマホアプリの NsdManager の問い（PTR → SRV・TXT → A）に答えること"""

    def setUp(self):
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.bind(("127.0.0.1", 0))
        self.port = probe.getsockname()[1]
        probe.close()
        self.mdns = phone_link.MdnsResponder("atelier-ab12", "192.168.1.23", port=self.port, group=None,
                                             service_port=lambda: 8771)
        self.assertTrue(self.mdns.start())
        self.addCleanup(self.mdns.stop)
        self.q = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.q.settimeout(3)
        self.addCleanup(self.q.close)

    def ask(self, name: str, qtype: int, qid: int = 9) -> bytes:
        self.q.sendto(struct.pack("!HHHHHH", qid, 0, 1, 0, 0, 0) + phone_link._name_bytes(name) + struct.pack("!HH", qtype, 1),
                      ("127.0.0.1", self.port))
        data, _ = self.q.recvfrom(2048)
        self.assertEqual(struct.unpack("!H", data[:2])[0], qid)
        return data

    def test_browse_finds_the_service_with_port_name_and_address(self):
        data = self.ask(phone_link.SERVICE_TYPE, phone_link.TYPE_PTR)
        recs = read_records(data)
        by_type = {t: (n, d, p) for n, t, d, p in recs}
        inst = "atelier-ab12." + phone_link.SERVICE_TYPE
        ptr_name, _, ptr_pos = by_type[phone_link.TYPE_PTR]
        self.assertEqual(ptr_name, phone_link.SERVICE_TYPE)
        self.assertEqual(phone_link._read_name(data, ptr_pos)[0], inst)
        srv_name, srv, srv_pos = by_type[phone_link.TYPE_SRV]
        self.assertEqual(srv_name, inst)
        self.assertEqual(struct.unpack("!HHH", srv[:6])[2], 8771)   # 受け口の番号
        self.assertEqual(phone_link._read_name(data, srv_pos + 6)[0], "atelier-ab12.local")
        self.assertIn(b"app=AtelIer-Remote", by_type[phone_link.TYPE_TXT][1])
        self.assertEqual(socket.inet_ntoa(by_type[phone_link.TYPE_A][1]), "192.168.1.23")

    def test_resolve_answers_srv_and_txt_of_the_instance(self):
        inst = "atelier-ab12." + phone_link.SERVICE_TYPE
        srv = {t: d for _, t, d, _ in read_records(self.ask(inst, phone_link.TYPE_SRV, qid=10))}
        self.assertEqual(struct.unpack("!HHH", srv[phone_link.TYPE_SRV][:6])[2], 8771)
        self.assertIn(phone_link.TYPE_A, srv)
        txt = {t: d for _, t, d, _ in read_records(self.ask(inst, phone_link.TYPE_TXT, qid=11))}
        self.assertIn(b"app=AtelIer-Remote", txt[phone_link.TYPE_TXT])

    def test_token_is_never_in_the_announcement(self):
        rec = phone_link.service_records("atelier-ab12.local", "192.168.1.23", 8771)
        self.assertNotIn(b"k=", b"".join(v for v in rec.values()))

    def test_without_service_port_only_the_name_is_answered(self):
        plain = phone_link.MdnsResponder("atelier-cd34", "192.168.1.5", port=0, group=None)
        self.assertIsNone(plain.service_answer(phone_link.SERVICE_TYPE, phone_link.TYPE_PTR))


class PairTest(unittest.TestCase):
    """合言葉を知らないスマホの「つなぐ」は、PC で認めたときだけ合言葉を受け取れること"""

    def setUp(self):
        self.asked = []
        self.server = PhoneServer(lambda t: None, "pair-token", port=0, on_pair=lambda pid, label: self.asked.append((pid, label)))
        self.server.start()
        self.addCleanup(self.server.stop)
        self.base = f"http://127.0.0.1:{self.server.port}/"

    def pair(self):
        code, body = call("POST", self.base + "pair", b"pair")
        self.assertEqual(code, 202)
        return json.loads(body)["id"]

    def state(self, pid):
        return json.loads(call("GET", self.base + "pair?id=" + pid)[1])

    def test_token_is_given_only_after_the_pc_approves_and_only_once(self):
        pid = self.pair()
        self.assertEqual(len(self.asked), 1)   # PC の窓へ知らせた
        self.assertEqual(self.state(pid), {"state": "wait"})
        self.assertNotIn(b"pair-token", call("GET", self.base + "pair?id=" + pid)[1])
        self.server.approve_pair(pid, True)
        got = self.state(pid)
        self.assertEqual((got["state"], got["k"], got["port"]), ("ok", "pair-token", self.server.port))
        self.assertEqual(self.state(pid), {"state": "gone"})   # 2 度は渡さない
        # 受け取った合言葉で、ページが開ける
        self.assertEqual(call("GET", self.base + "status?k=" + got["k"])[0], 200)

    def test_denied_and_unknown_ids_get_no_token(self):
        pid = self.pair()
        self.server.approve_pair(pid, False)
        self.assertEqual(self.state(pid), {"state": "no"})
        self.assertEqual(self.state("made-up"), {"state": "gone"})

    def test_same_phone_does_not_open_two_windows_and_waiting_has_a_limit(self):
        first = self.pair()
        self.assertEqual(self.pair(), first)
        self.assertEqual(len(self.asked), 1)
        for i in range(MAX_PAIRS - 1):
            self.assertIsNotNone(self.server.request_pair(f"192.168.1.{50 + i}", "Android"))
        self.assertIsNone(self.server.request_pair("192.168.1.99", "Android"))

    def test_server_without_a_window_refuses_pair(self):
        server = PhoneServer(lambda t: None, "x", port=0)
        server.start()
        self.addCleanup(server.stop)
        self.assertEqual(call("POST", f"http://127.0.0.1:{server.port}/pair", b"pair")[0], 409)


class PairWindowTest(unittest.TestCase):
    """PC の窓の「つなぐ」を押すと、待っているスマホに合言葉が渡ること（本物の QMessageBox を押す）"""

    def test_pressing_connect_on_the_pc_approves(self):
        from PySide6.QtWidgets import QApplication, QMessageBox, QWidget
        from atelier.app.window.phone import PhoneMixin
        app = QApplication.instance() or QApplication([])

        class Host(QWidget, PhoneMixin):
            pass

        host = Host()
        self.addCleanup(host.deleteLater)
        host._phone = PhoneServer(lambda t: None, "win-token", port=0, on_pair=lambda *_: None)
        for button_text, want in (("つなぐ", "ok"), ("断る", "no")):
            pid = host._phone.request_pair("192.168.1.7", "Android")
            host._phone_pair(pid, "Android")
            box = host._phone_pair_box
            self.assertIsInstance(box, QMessageBox)
            self.assertIn("Android", box.text())
            [b for b in box.buttons() if b.text() == button_text][0].click()
            app.processEvents()
            self.assertEqual(host._phone.pair_state(pid, "192.168.1.7")["state"], want)


class AndroidWiringTest(unittest.TestCase):
    """アプリが、保存が無い・つながらないときに NsdManager で探し、見つけた PC につないで保存すること（Java の元の文で見る）"""

    main = (JAVA_DIR / "MainActivity.java").read_text(encoding="utf-8")
    finder = (JAVA_DIR / "PcFinder.java").read_text(encoding="utf-8")
    link = (JAVA_DIR / "PcLink.java").read_text(encoding="utf-8")

    def test_finder_looks_for_the_same_service_type_as_the_pc(self):
        self.assertIn(f'SERVICE_TYPE = "{phone_link.SERVICE_TYPE[:-len(".local")]}"', self.finder)
        self.assertIn("discoverServices(SERVICE_TYPE, NsdManager.PROTOCOL_DNS_SD, discovery)", self.finder)
        self.assertIn("resolveService(", self.finder)
        self.assertIn("listener.onPcFound(name, host, port)", self.finder)

    def test_finding_starts_when_nothing_is_saved_or_the_page_does_not_load(self):
        create = self.main[self.main.index("protected void onCreate("):self.main.index("protected void onPause(")]
        self.assertRegex(create, r'if \(url\.isEmpty\(\)\) \{\s*showSetup\(""\);\s*startFinding\(\);')
        err = self.main[self.main.index("public void onReceivedError("):]
        self.assertIn("request.isForMainFrame()", err[:400])
        self.assertIn("startFinding()", err[:400])

    def test_found_pc_is_connected_and_saved(self):
        found = self.main[self.main.index("private void onPcFound("):self.main.index("private void addFoundButton(")]
        self.assertIn("PcLink.tokenWorks(pcHost, port, token)", found)   # 覚えた合言葉が使えれば、そのままつなぎ直す
        self.assertIn("connect(PcLink.pageUrl(pcHost, port, token), name)", found)
        self.assertIn("pair(name, pcHost, port)", found)   # 合言葉が無ければ PC に「つなぐ」を頼む
        connect = self.main[self.main.index("private void connect("):self.main.index("private void onPcFound(")]
        self.assertIn("putString(KEY_URL, url)", connect)
        self.assertIn("showPage(url)", connect)
        pair = self.main[self.main.index("private void pair("):self.main.index("/** URL を打つ画面")]
        self.assertIn("PcLink.requestPair(pcHost, port)", pair)
        self.assertIn("PcLink.pollPair(pcHost, port, id)", pair)
        self.assertIn("connect(PcLink.pageUrl(pcHost, port, k), name)", pair)

    def test_link_uses_the_pc_endpoints(self):
        self.assertIn('"status?k="', self.link)
        self.assertIn('request("POST", base(host, port) + "pair"', self.link)
        self.assertIn('"pair?id="', self.link)

    def test_discovery_stops_in_background(self):
        self.assertIn("finder.stop()", self.main[self.main.index("protected void onPause("):self.main.index("protected void onResume(")])


if __name__ == "__main__":
    unittest.main()
