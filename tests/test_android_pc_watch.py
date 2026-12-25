"""スマホアプリ（AtelIer-Remote）を開いたまま PC の住所・ポートが替わっても、同じ Wi-Fi の PC を探し直してつなぎ直すか（#636）。

前は、探し直すのがページそのものを開けなかったときだけで、開いたままのページは届かない住所へ聞き続けていた。
いつ探すかの数え方（PcWatch.java）は Android に依らない Java なので、javac と java があれば実際に動かして確かめる。
配線（いつ始め、いつ止め、見つけたらどうするか）は元の文で見る。実機では確かめていない。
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

# 引数の 1 は届いた、0 は届かなかった、n はページを開いた。答えは . が何もしない、S が探す、B が元の住所に戻った
PROBE = """package jp.maguro.atelier.remote;
public class Probe {
    public static void main(String[] a) {
        for (String line : a) {
            PcWatch w = new PcWatch();
            StringBuilder out = new StringBuilder();
            for (char c : line.toCharArray()) {
                if (c == 'n') { w.opened(); continue; }
                out.append(".SB".charAt(w.step(c == '1')));
            }
            System.out.println(out);
        }
    }
}
"""


class PcWatchTest(unittest.TestCase):
    src = (SRC / "MainActivity.java").read_text(encoding="utf-8")

    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "javac と java がありません")
    def test_search_starts_only_after_the_open_page_is_really_lost(self):
        want = {
            "n1000": "...S",                  # 開けていた PC に続けて 3 回届かない → 探す
            "n1001": "....",                  # 2 回の途切れは探さない
            "n10010010": "........",          # とぎれとぎれでも、続けて 3 回でなければ探さない
            "n1000000000": "...S.....S",      # 見つからない間は 6 回ごとに探し直す（毎回は探さない）
            "n10001000": "...SB..S",          # 戻ったら探すのをやめ、次に切れたらまた探す
            "n000000": "......",              # 1 度も届いていないページ（Company など）は探さない
            "n10n000": ".....",               # 開き直したら数を持ち越さない
        }
        with tempfile.TemporaryDirectory() as d:
            pkg = Path(d) / "src/jp/maguro/atelier/remote"
            pkg.mkdir(parents=True)
            shutil.copy(SRC / "PcWatch.java", pkg / "PcWatch.java")
            (pkg / "Probe.java").write_text(PROBE, encoding="utf-8")
            out = Path(d) / "out"
            r = subprocess.run(["javac", "-encoding", "UTF-8", "-d", str(out), str(pkg / "PcWatch.java"), str(pkg / "Probe.java")],
                               capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            r = subprocess.run(["java", "-cp", str(out), "jp.maguro.atelier.remote.Probe", *want],
                               capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertEqual(dict(zip(want, r.stdout.split())), want)

    def test_open_page_is_watched_while_it_is_on_screen(self):
        page = body(self.src, "private void showPage(")
        self.assertRegex(page, r"watch\.opened\(\);\s*watching = true;\s*restartWatch\(\);")
        self.assertIn("if (onScreen && watching)", body(self.src, "private void restartWatch("))
        self.assertRegex(body(self.src, "protected void onPause("), r"onScreen = false;\s*restartWatch\(\);")
        self.assertRegex(body(self.src, "protected void onResume("), r"onScreen = true;\s*restartWatch\(\);")
        self.assertRegex(body(self.src, "private void showSetup("), r"watching = false;[\s\S]*?restartWatch\(\);")

    def test_lost_page_searches_and_a_returned_pc_does_not_reload_it(self):
        check = body(self.src, "private void checkPage(")
        self.assertRegex(check, r"next == PcWatch\.SEARCH\) \{\s*finder\.stop\(\);\s*startFinding\(\);\s*lostOpen = true;")
        self.assertRegex(check, r"next == PcWatch\.BACK && lostOpen\) \{\s*stopFinding\(\);")
        self.assertIn("turn != beatTurn", check)   # 前のページの遅れた答えを使わない
        found = body(self.src, "private void onPcFound(")
        # 元の住所に戻ったとき・ほかの PC が見つかったときは、開いたままのページを替えない。新しい住所なら前からの道でつなぎ直す
        self.assertRegex(found, r"if \(pageBack\) \{\s*stopFinding\(\);[^\n]*\s*return;")
        self.assertRegex(found, r"if \(!works && !samePcAnswers\) \{\s*return;")
        self.assertLess(found.index("if (!works && !samePcAnswers)"), found.index("connect(PcLink.pageUrl(pcHost, port, token), name)"))


if __name__ == "__main__":
    unittest.main()
