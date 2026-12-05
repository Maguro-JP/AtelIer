"""検品を一度通したあと（取らない設定 HF_HUB_OFFLINE が入ったあと）でも、LoRA の窓から Hugging Face の LoRA を足せる。

検品の台本（tools/gen/edit.py）を読むと huggingface_hub.constants.HF_HUB_OFFLINE が True になる。
取る関数を差し替えると、取らない設定を見る huggingface_hub の手前を通らず、直す前でも通ってしまう。
そこで huggingface_hub は本物のまま使い、通信の一番下（httpx の transport）だけを差し替えて、
取らない設定を見る hf_request_event_hook を本物と同じく通す（外へはつながない。取ってくるだけで、何も上げない）"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from tests.test_editing import app  # noqa: E402

REPO = "someone/cute-lora"
FILE = "pytorch_lora_weights.safetensors"
BODY = b"x" * 16
COMMIT = "0123456789abcdef0123456789abcdef01234567"


class LoraHfOnlineTest(unittest.TestCase):
    def setUp(self):
        import huggingface_hub.constants as c
        from huggingface_hub.utils import _http
        from atelier.files import paths
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.patches = [mock.patch.object(paths, "data_home", lambda: self.d / "data"),
                        mock.patch.object(paths, "LLM_HOME", self.d / "LLM"),
                        mock.patch.object(paths, "HOME", self.d / "home")]
        for p in self.patches:
            p.start()
        self.c, self.was = c, c.HF_HUB_OFFLINE
        c.HF_HUB_OFFLINE = True   # 検品の台本を読んだあとと同じ状態
        self.asked = []

        def answer(request):
            self.asked.append((request.method, request.url.path))
            path = request.url.path
            if path == f"/api/models/{REPO}/tree/main":
                return _http.httpx2.Response(200, json=[
                    {"type": "file", "path": "README.md", "oid": "a" * 40, "size": 3},
                    {"type": "file", "path": FILE, "oid": "b" * 40, "size": len(BODY)}])
            if path == f"/{REPO}/resolve/main/{FILE}":
                headers = {"X-Repo-Commit": COMMIT, "ETag": '"abc"', "Content-Length": str(len(BODY))}
                return _http.httpx2.Response(200, headers=headers, content=b"" if request.method == "HEAD" else BODY)
            return _http.httpx2.Response(404, json={"error": "not found"})

        def factory():
            # 本物の取らない設定の検査（hf_request_event_hook）は残し、外への通信だけを差し替える
            return _http.httpx2.Client(event_hooks={"request": [_http.hf_request_event_hook]},
                                       transport=_http.httpx2.MockTransport(answer), follow_redirects=True)
        _http.set_client_factory(factory)

    def tearDown(self):
        from huggingface_hub.utils import _http
        _http.set_client_factory(_http.default_client_factory)
        self.c.HF_HUB_OFFLINE = self.was
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def wait(self, cond, secs=20):
        end = time.time() + secs
        while time.time() < end and not cond():
            self.qapp.processEvents()
            time.sleep(0.01)
        self.assertTrue(cond())

    def test_dialog_fetches_hf_lora_after_offline_was_set(self):
        """取らない設定が入ったあとでも、窓に URL を入れて「取る」と、一覧に出る。取ったあとは取らない設定に戻す"""
        from atelier.ai import lora
        from atelier.panels.lora_dialog import LoraDialog
        dlg = LoraDialog(None, "sdxl")
        dlg.fetch(f"https://huggingface.co/{REPO}", wait=True)
        self.wait(lambda: not dlg.status.text().startswith("取っています"))
        self.assertTrue(dlg.status.text().startswith("取りました"), dlg.status.text())
        self.assertEqual(dlg.list.count(), 1)
        got = lora.loras()
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0].is_relative_to(self.d / "LLM" / "lora"))
        self.assertEqual(got[0].read_bytes(), BODY)
        self.assertEqual(lora.meta(got[0])["source"], f"hf:{REPO}")
        # 一覧の取得と、ファイルの取得の両方が、取らない設定で止まらずに通信まで届いた
        self.assertIn(("GET", f"/api/models/{REPO}/tree/main"), self.asked)
        self.assertIn(("GET", f"/{REPO}/resolve/main/{FILE}"), self.asked)
        # 描く処理が勝手に取りに行かないよう、取らない設定は元に戻っている
        self.assertTrue(self.c.HF_HUB_OFFLINE)


if __name__ == "__main__":
    unittest.main()
