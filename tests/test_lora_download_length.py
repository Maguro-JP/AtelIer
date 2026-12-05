"""LoRA の取得（atelier/ai/lora.py の _download）が、届いた長さを Content-Length と比べてから置くことを確かめる。

http.client の read(amt) は、Content-Length に届く前に相手が接続を閉じても例外を出さずに b"" を返す。
長さを比べないと、途中までのファイルが .safetensors として置き場に入り、一覧に出て、描くたびに読めずに外れる。
通信は手元（127.0.0.1）に立てた小さな相手だけで行い、外へは出ない。取る関数は差し替えず、本物の _download を通す。
"""
import http.server
import json
import os
import struct
import sys
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))


def _safetensors() -> bytes:
    """形の正しい小さな .safetensors（長さ 8 バイト + JSON の頭 + 重み 16 バイト）"""
    head = json.dumps({"lora_unet_down_blocks_0_attentions_0_proj_in.lora_down.weight":
                       {"dtype": "F32", "shape": [4], "data_offsets": [0, 16]}}).encode()
    return struct.pack("<Q", len(head)) + head + bytes(16)


BODY = _safetensors()


class _Peer(http.server.BaseHTTPRequestHandler):
    """/full は全部を送る。/cut は Content-Length を言ったあと、頭と重みの一部だけを送って閉じる。/tiny は 1000 のうち 10 バイトで閉じる"""

    def do_GET(self):
        if self.path == "/tiny":
            length, body = 1000, BODY[:10]
        elif self.path == "/cut":
            length, body = len(BODY), BODY[:len(BODY) - 8]
        else:
            length, body = len(BODY), BODY
        self.send_response(200)
        self.send_header("Content-Length", str(length))
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()
        self.close_connection = True

    def log_message(self, *a):
        pass


class LoraDownloadLengthTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        from atelier.files import paths
        self.patches = [mock.patch.object(paths, "data_home", lambda: self.d / "data"),
                        mock.patch.object(paths, "LLM_HOME", self.d / "LLM"),
                        mock.patch.object(paths, "HOME", self.d / "home")]
        for p in self.patches:
            p.start()
        self.server = http.server.HTTPServer(("127.0.0.1", 0), _Peer)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_truncated_body_is_not_placed(self):
        """1000 バイトと言って 10 バイトで切れたら、例外を出し、.safetensors も .part も置かない"""
        from atelier.ai import lora
        d = lora.lora_dir()
        d.mkdir(parents=True)
        dst = d / "x.safetensors"
        with self.assertRaises(Exception):
            lora._download(self.base + "/tiny", dst)
        self.assertFalse(dst.exists())
        self.assertEqual(sorted(p.name for p in d.iterdir()), [])
        self.assertEqual(lora.loras(), [])

    def test_full_body_is_placed(self):
        """全部届いたときは、届いたとおりのバイトで置く（長さの確かめで正しい取得を落とさない）"""
        from atelier.ai import lora
        d = lora.lora_dir()
        d.mkdir(parents=True)
        dst = d / "ok.safetensors"
        lora._download(self.base + "/full", dst)
        self.assertEqual(dst.read_bytes(), BODY)
        self.assertEqual(sorted(p.name for p in d.iterdir()), ["ok.safetensors"])

    def _get_json(self, url):
        return {"name": "Half", "type": "LORA", "modelVersions": [{
            "id": 7, "baseModel": "SDXL 1.0", "trainedWords": [],
            "files": [{"name": "half.safetensors", "primary": True, "downloadUrl": self.base + "/cut"}]}]}

    def test_add_civitai_does_not_list_truncated(self):
        """Civitai から取る経路（取る関数は本物）で切れたら、置き場の一覧に出さず、.json も残さない"""
        from atelier.ai import lora
        with self.assertRaises(Exception):
            lora.add_civitai("1", get_json=self._get_json)
        self.assertEqual(lora.loras(), [])
        self.assertFalse((lora.lora_dir() / "half.json").exists())

    def test_dialog_reports_failure_for_truncated(self):
        """LoRA の窓で「取る」を押して切れたら、「取りました」ではなく「取れませんでした」と出し、一覧に並べない"""
        from PySide6.QtWidgets import QApplication
        qapp = QApplication.instance() or QApplication([])
        from atelier.ai import lora
        from atelier.panels.lora_dialog import LoraDialog
        dlg = LoraDialog(None, "sdxl")
        dlg.fetch("https://civitai.com/models/1", wait=True, get_json=self._get_json)
        end = time.time() + 20
        while time.time() < end and not dlg.fetch_button.isEnabled():
            qapp.processEvents()
            time.sleep(0.01)
        self.assertTrue(dlg.status.text().startswith("取れませんでした"), dlg.status.text())
        self.assertEqual(dlg.list.count(), 0)
        self.assertEqual(lora.loras(), [])


if __name__ == "__main__":
    unittest.main()
