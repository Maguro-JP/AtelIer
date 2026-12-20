"""スマホのアプリ（AtelIer-Remote）の接続の設定が、入れ直しや機種の引っ越しで消えないことを確かめる（B-426）。

接続の設定（PC の URL と合言葉）は SharedPreferences の "remote" に 1 か所だけ持つ。前は android:allowBackup="false" で、
アプリを消して入れ直すと Android の自動バックアップから戻らず、毎回 URL を打ち直すことになっていた。
ここでは、バックアップを許し、戻す物の決まり（Android 11 以前の fullBackupContent と 12 以降の dataExtractionRules）の
両方に、MainActivity が使う設定のファイルが入っていることを見る。
"""
from __future__ import annotations

import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "android" / "app" / "src" / "main"
NS = "{http://schemas.android.com/apk/res/android}"


def prefs_name() -> str:
    src = (MAIN / "java" / "jp" / "maguro" / "atelier" / "remote" / "MainActivity.java").read_text(encoding="utf-8")
    m = re.search(r'String PREFS = "([^"]+)"', src)
    assert m, "MainActivity に PREFS が無い"
    return m.group(1)


def xml_res(ref: str) -> ET.Element:
    assert ref and ref.startswith("@xml/"), f"@xml/ の参照ではない: {ref!r}"
    path = MAIN / "res" / "xml" / (ref[len("@xml/"):] + ".xml")
    assert path.is_file(), f"{path} が無い"
    return ET.parse(path).getroot()


def includes_prefs(elements, name: str) -> bool:
    return any(e.tag == "include" and e.get("domain") == "sharedpref" and e.get("path") == f"{name}.xml"
               for e in elements)


class RemoteSettingsBackup(unittest.TestCase):
    def setUp(self):
        self.app = ET.parse(MAIN / "AndroidManifest.xml").getroot().find("application")
        self.name = prefs_name()

    def test_backup_allowed(self):
        self.assertEqual(self.app.get(NS + "allowBackup"), "true")
        # 消すときにデータを残す選びは、署名の違う版を上から入れられなくするので使わない
        self.assertIsNone(self.app.get(NS + "hasFragileUserData"))

    def test_android11_and_older_rules_keep_connection(self):
        root = xml_res(self.app.get(NS + "fullBackupContent"))
        self.assertEqual(root.tag, "full-backup-content")
        self.assertTrue(includes_prefs(list(root), self.name))

    def test_android12_and_newer_rules_keep_connection(self):
        root = xml_res(self.app.get(NS + "dataExtractionRules"))
        self.assertEqual(root.tag, "data-extraction-rules")
        for part in ("cloud-backup", "device-transfer"):
            node = root.find(part)
            self.assertIsNotNone(node, f"{part} が無い")
            self.assertTrue(includes_prefs(list(node), self.name), f"{part} に {self.name}.xml が無い")


if __name__ == "__main__":
    unittest.main()
