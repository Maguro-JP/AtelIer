"""スマホアプリ（AtelIer-Remote）の WebView が、PC の名前（atelier-xxxx.local）への開き直しを外のブラウザーに渡さないか（B-428）。

ページは IP で開いたあと、PC の名前で開き直す（atelier/app/phone_page.py の HOST）。前の shouldOverrideUrlLoading は覚えた住所の 1 つとしか
比べず、開き直しを外のブラウザーに渡して、アプリから出ていた。住所の一覧（PcHosts.java）は Android に依らない Java なので、
javac と java があれば実際に動かして確かめる。配線（どこで足し、どこで比べるか）は元の文で見る。
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.test_android_keep_screen_on import body

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "android/app/src/main/java/jp/maguro/atelier/remote"

PROBE = """package jp.maguro.atelier.remote;
public class Probe {
    public static void main(String[] a) {
        PcHosts h = new PcHosts();
        h.add("192.168.0.10");
        h.addName("atelier-1a2b");
        h.add("[fe80::1]");
        String[] q = {"192.168.0.10", "ATELIER-1A2B.local", "atelier-1a2b.local.", "fe80::1", "atelier-1a2b",
                      "example.com", "192.168.0.11", "", null};
        StringBuilder out = new StringBuilder();
        for (String s : q) out.append(h.contains(s) ? "1" : "0");
        System.out.print(out);
    }
}
"""


class PcHostsTest(unittest.TestCase):
    src = (SRC / "MainActivity.java").read_text(encoding="utf-8")

    def test_links_inside_the_pc_open_in_the_app(self):
        page = body(self.src, "private void showPage(")
        self.assertIn("pcHosts.add(host)", page)                                # 覚えた URL の住所
        self.assertIn('pcHosts.addName(prefs().getString(KEY_PC, ""))', page)   # 覚えた PC の名前（.local）
        self.assertIn("PcLink.helloName(", page)                               # QR で入れた URL は PC に名前を聞く
        self.assertIn("if (pcHosts.contains(u.getHost()))", page)
        self.assertNotIn("host.equals(u.getHost())", page)                     # 1 つの住所としか比べない形に戻さない
        found = body(self.src, "private void onPcFound(")
        self.assertIn("pcHosts.add(pcHost)", found)                            # PcFinder が見つけた住所
        self.assertIn("pcHosts.addName(name)", found)
        self.assertIn("pcHosts.contains(u.getHost())", body(self.src, "private void saveDownload("))

    def test_hello_name_reads_the_pc_name(self):
        link = (SRC / "PcLink.java").read_text(encoding="utf-8")
        hello = body(link, "static String helloName(")
        self.assertIn('base(host, port) + "hello"', hello)
        self.assertIn('"AtelIer-Remote".equals(o.optString("app"))', hello)   # PC の AtelIer の答えだけを使う

    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "javac と java がありません")
    def test_hosts_match_ip_local_name_and_nothing_else(self):
        with tempfile.TemporaryDirectory() as d:
            pkg = Path(d) / "src/jp/maguro/atelier/remote"
            pkg.mkdir(parents=True)
            shutil.copy(SRC / "PcHosts.java", pkg / "PcHosts.java")
            (pkg / "Probe.java").write_text(PROBE, encoding="utf-8")
            out = Path(d) / "out"
            r = subprocess.run(["javac", "-encoding", "UTF-8", "-d", str(out), str(pkg / "PcHosts.java"), str(pkg / "Probe.java")],
                               capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            r = subprocess.run(["java", "-cp", str(out), "jp.maguro.atelier.remote.Probe"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        # IP・.local の名前（大文字小文字と末尾の点は問わない）・IPv6 は中で開く。.local の無い名前・ほかの住所・空は外へ渡す
        self.assertEqual(r.stdout.strip(), "111100000")


if __name__ == "__main__":
    unittest.main()
