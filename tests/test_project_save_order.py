"""作業ファイルの保存は、後から押した保存が必ず勝つ（#454）。
裏で書く保存 A が書き始める前に止まっている間に、待つ保存 B が先に書き終えると、あとから A が書いて新しい編集を古い中身で上書きしていた"""
import json
import threading
import zipfile
from unittest.mock import patch

from tests.test_proposals import Flow


class SaveOrder(Flow):
    def names(self, path):
        with zipfile.ZipFile(path) as z:
            return [layer["name"] for layer in json.loads(z.read("manifest.json"))["layers"]]

    def test_later_waited_save_wins_over_earlier_background_save(self):
        from atelier.files import project_file as project
        path = self.d / "order.atelier"
        self.w.project_path = str(path)
        layer = self.w.canvas.layers[0]
        layer.name = "A"
        real = project.write
        gate = threading.Event()

        def slow(snap, dst):
            if snap["manifest"]["layers"][0]["name"] == "A":
                gate.wait(10)   # 古い保存 A は、書き始める前に止めておく
            real(snap, dst)

        with patch.object(project, "write", slow):
            self.assertTrue(self.w.save_project())          # A は裏の列へ
            layer.name = "B"
            threading.Timer(0.3, gate.set).start()          # B が待っている間に A を放す
            self.assertTrue(self.w.save_project(wait=True))  # B は後から押した保存
            self.assertFalse(self.w.dirty)
            gate.set()
            self.w.wait_io()
        self.settle()
        self.assertEqual(self.names(path)[0], "B")
        self.assertEqual(list(self.d.glob("*.part")) + list(self.d.glob(".*.part")), [])

    def test_failed_write_keeps_last_saved_file_and_stays_unsaved(self):
        from atelier.files import project_file as project
        path = self.d / "keep.atelier"
        self.w.project_path = str(path)
        layer = self.w.canvas.layers[0]
        layer.name = "A"
        self.assertTrue(self.w.save_project(wait=True))
        layer.name = "B"
        self.w.dirty = True
        with patch.object(project, "_png", side_effect=OSError("disk full")):   # 書いている途中で落ちる
            self.assertFalse(self.w.save_project(wait=True))
        self.settle()
        self.assertTrue(self.w.dirty)
        self.assertEqual(self.names(path)[0], "A")
        self.assertEqual(list(self.d.glob("*.part")), [])


if __name__ == "__main__":
    import unittest
    unittest.main()
