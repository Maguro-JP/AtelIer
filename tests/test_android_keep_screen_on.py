"""スマホアプリの常時表示モード（画面をスリープさせない）が配線されているかを、Java の元で見る。

手元では APK を組めない（組むのは Actions の apk の段）ので、切り替えが窓の flag を付け外しすること、
状態を覚えて起動したときに戻すこと、WakeLock の権限を足していないことを、元の文で止める。
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / "android/app/src/main/java/jp/maguro/atelier/remote/MainActivity.java"
MANIFEST = ROOT / "android/app/src/main/AndroidManifest.xml"


def body(src: str, head: str) -> str:
    """head で始まるメソッドの { } の中身"""
    i = src.index(head)
    i = src.index("{", i)
    depth = 0
    for j in range(i, len(src)):
        depth += {"{": 1, "}": -1}.get(src[j], 0)
        if depth == 0:
            return src[i:j + 1]
    raise AssertionError(f"{head} の終わりが無い")


class KeepScreenOnTest(unittest.TestCase):
    src = JAVA.read_text(encoding="utf-8")

    def test_switch_adds_and_clears_the_window_flag(self):
        apply = body(self.src, "private void applyKeepOn(")
        self.assertIn("getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)", apply)
        self.assertIn("getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)", apply)
        sw = body(self.src, "private Switch keepOnSwitch(")
        self.assertIn("putBoolean(KEY_KEEP_ON, on)", sw)   # 切り替えたら覚える
        self.assertIn("applyKeepOn(on)", sw)              # 切り替えたらすぐ効かせる
        self.assertIn("setTooltipText(", sw)

    def test_state_is_restored_on_start(self):
        create = body(self.src, "protected void onCreate(")
        self.assertRegex(create, r"applyKeepOn\(prefs\(\)\.getBoolean\(KEY_KEEP_ON, false\)\)")

    def test_switch_is_available_on_both_screens_through_settings(self):
        setup = body(self.src, "private void showSetup(")
        page = body(self.src, "private void showPage(")
        settings = body(self.src, "private void showRemoteSettings(")
        self.assertIn("showRemoteSettings()", setup)
        self.assertNotIn("showRemoteSettings()", page)
        self.assertNotIn("keepOnSwitch()", setup)
        self.assertNotIn("keepOnSwitch()", page)
        self.assertIn("keepOnSwitch()", settings)
        self.assertIn("接続先 URL を変更", settings)
        self.assertIn("現在の接続先", settings)
        self.assertIn('prefs().getString(KEY_URL, "")', settings)
        bridge = body(self.src, "private final class RemoteDeviceInfoBridge")
        self.assertIn("public void openSettings()", bridge)
        self.assertIn("showRemoteSettings()", bridge)

    def test_android_device_info_uses_native_measured_apis(self):
        self.assertIn('addJavascriptInterface(new RemoteDeviceInfoBridge(), "AtelIerRemoteDevice")', self.src)
        bridge = body(self.src, "private final class RemoteDeviceInfoBridge")
        for field in ("Build.MANUFACTURER", "Build.MODEL", "Build.VERSION.RELEASE",
                      "Build.SUPPORTED_ABIS", "Runtime.getRuntime().availableProcessors()",
                      "memory.totalMem", "memory.availMem", "storage.getTotalBytes()", "storage.getAvailableBytes()"):
            self.assertIn(field, bridge)
        self.assertNotIn("GPU", bridge)  # GPU は取得していない値を表示しない

    def test_no_wake_lock_permission(self):
        self.assertNotIn("WAKE_LOCK", MANIFEST.read_text(encoding="utf-8"))
        self.assertIsNone(re.search(r"newWakeLock|PowerManager", self.src))


if __name__ == "__main__":
    unittest.main()
