"""スマホアプリ（AtelIer-Remote）の WebView で「スマホに受け取る」を押したとき、絵が端末に残るかを Java の元で見る（B-428）。

WebView は setDownloadListener が無いと添付のリンクを押しても何もしない。手元では APK を組めない（組むのは Actions の apk の段）ので、
受け口の配線、Android 10 以上の MediaStore、権限を足していないこと、平文の http（PC の受け口）を止めていないことを元の文で止める。
ANDROID_JAR に android.jar（Robolectric の android-all でもよい）の置き場を渡すと、javac で文法と API の名前も確かめる。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.test_android_keep_screen_on import body

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "android/app/src/main/java/jp/maguro/atelier/remote"
JAVA = SRC / "MainActivity.java"
MANIFEST = ROOT / "android/app/src/main/AndroidManifest.xml"


class AndroidDownloadTest(unittest.TestCase):
    src = JAVA.read_text(encoding="utf-8")
    manifest = MANIFEST.read_text(encoding="utf-8")

    def test_webview_hands_downloads_to_the_app(self):
        page = body(self.src, "private void showPage(")
        self.assertIn("web.setDownloadListener(", page)
        self.assertIn("saveDownload(dlUrl, disposition, mimetype)", page)

    def test_only_the_pc_pictures_are_saved_with_the_url_as_given(self):
        save = body(self.src, "private void saveDownload(")
        self.assertIn("!pcHosts.contains(u.getHost())", save)   # PC の住所（覚えた住所・.local・見つけた住所）の外の URL は落とさない
        self.assertIn("writePicture(dlUrl, name, mime)", save)   # 合言葉の付いた URL をそのまま使う
        self.assertIn("Toast.makeText(", save)
        self.assertIn("保存しました", save)
        self.assertIn("new Thread(", save)   # 画面の糸で通信しない（NetworkOnMainThreadException）

    def test_android10_uses_mediastore_and_older_uses_app_folder(self):
        w = body(self.src, "private String writePicture(")
        self.assertIn("Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q", w)
        self.assertIn("MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES", w)
        self.assertIn("MediaStore.Images.Media.IS_PENDING, 1", w)
        self.assertIn("MediaStore.Images.Media.IS_PENDING, 0", w)
        self.assertIn("getExternalFilesDir(Environment.DIRECTORY_PICTURES)", w)   # 9 以下は権限の要らない置き場

    def test_no_storage_permission_and_cleartext_stays_allowed(self):
        self.assertNotIn("WRITE_EXTERNAL_STORAGE", self.manifest)
        self.assertNotIn("READ_EXTERNAL_STORAGE", self.manifest)
        self.assertNotIn("READ_MEDIA_IMAGES", self.manifest)
        # PC の受け口は同じ Wi-Fi の http。targetSdk 28 以上は平文が既定で止まるので、明示で通す。
        # networkSecurityConfig を置くと usesCleartextTraffic は無視されるので、置くなら平文を通す設定にする
        self.assertIn('android:usesCleartextTraffic="true"', self.manifest)
        self.assertNotIn("networkSecurityConfig", self.manifest)

    def test_page_download_link_is_same_origin_with_the_token(self):
        from atelier.app.phone_page import PAGE
        self.assertIn('a.href = "/image/0" + q + "&id="', PAGE)   # 同じ住所の http（混在コンテンツにならない）、合言葉付き
        self.assertIn('fetch("/do" + q', PAGE)

    @unittest.skipUnless(os.environ.get("ANDROID_JAR") and shutil.which("javac"), "ANDROID_JAR と javac がありません")
    def test_compiles_against_android(self):
        with tempfile.TemporaryDirectory() as out:
            r = subprocess.run(["javac", "-nowarn", "-encoding", "UTF-8", "-cp", os.environ["ANDROID_JAR"], "-d", out,
                                *map(str, sorted(SRC.glob("*.java")))], capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])


if __name__ == "__main__":
    unittest.main()
