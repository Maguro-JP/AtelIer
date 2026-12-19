"""配置の読み込みに失敗しても、今の配置（別ウィンドウの欄、まとめた窓）を崩さない（#521）。

前は入力を確かめる前に欄を全部くっつけ直していたので、壊れた配置ファイルを選ぶだけで
別ウィンドウにした欄が主の窓へ戻り、state が null なら TypeError で落ちていた。
"""
import base64
import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDockWidget, QLabel, QMainWindow  # noqa: E402

from atelier.ui import layouts as L  # noqa: E402


class _Win(QMainWindow):
    """欄 2 つ（1 つは別ウィンドウ）と、まとめた窓の口だけを持つ窓"""

    def __init__(self):
        super().__init__()
        self.setCentralWidget(QLabel("絵"))
        self.panels = {}
        for key in ("color", "layers"):
            d = QDockWidget(key, self)
            d.setObjectName(key)
            d.setWidget(QLabel(key))
            self.addDockWidget(L.L, d)
            self.panels[key] = (d, None)
        self.returned = 0
        self.groups_applied = []
        self.geometries = []

    def restoreGeometry(self, geometry):
        self.geometries.append(bytes(geometry))
        return super().restoreGeometry(geometry)

    def return_all(self):
        self.returned += 1

    def groups_snapshot(self):
        return [["いまの窓"]]

    def groups_restore(self, groups):
        self.groups_applied.append(groups)


class LayoutImportRollbackTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.w = _Win()
        self.w.resize(900, 600)
        self.w.show()
        self.app.processEvents()
        self.floating = self.w.panels["color"][0]
        self.floating.setFloating(True)
        self.app.processEvents()
        self.dir = tempfile.TemporaryDirectory(dir="/dev/shm")
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(self.w.deleteLater)

    def _import(self, data):
        p = Path(self.dir.name) / "layout.json"
        p.write_text(json.dumps(data), encoding="utf-8")
        return L.import_(self.w, str(p))

    def test_null_state_fails_without_touching_the_layout(self):
        self.assertIsNone(self._import({"app": "AtelIer", "state": None}))   # 前は TypeError で落ちた
        self.assertTrue(self.floating.isFloating())
        self.assertEqual(self.w.returned, 0)
        self.assertEqual(self.w.groups_applied, [])

    def test_bad_shapes_fail_before_reset(self):
        for data in ({"app": "AtelIer", "state": "@@not base64@@"},
                     {"app": "AtelIer", "state": 12},
                     {"app": "AtelIer", "state": "", "geometry": "@@"},
                     {"app": "AtelIer", "state": "", "groups": "x"},
                     [1, 2]):
            self.assertIsNone(self._import(data), data)
            self.assertTrue(self.floating.isFloating(), data)
            self.assertEqual(self.w.returned, 0, data)

    def test_qt_refusing_the_state_rolls_back_and_skips_the_rest(self):
        junk = base64.b64encode(b"\x00\x01not a qt state").decode()
        self.assertIsNone(self._import({"app": "AtelIer", "state": junk, "geometry": junk,
                                        "groups": [["読み込んだ窓"]], "fullscreen": {}}))
        self.app.processEvents()
        self.assertTrue(self.floating.isFloating())            # 前の配置に戻す
        self.assertNotIn([["読み込んだ窓"]], self.w.groups_applied)   # 失敗した配置の窓を作らない
        self.assertEqual(self.w.groups_applied[-1:], [[["いまの窓"]]])  # まとめた窓も前の形に戻す
        self.assertNotIn(b"\x00\x01not a qt state", self.w.geometries)   # 失敗した配置の窓の大きさを当てない

    def test_good_file_still_applies(self):
        good = L.snapshot(self.w)
        self.floating.setFloating(False)
        self.app.processEvents()
        good["name"] = "いつもの"
        self.assertEqual(self._import(good), "いつもの")
        self.app.processEvents()
        self.assertTrue(self.floating.isFloating())


if __name__ == "__main__":
    unittest.main()
