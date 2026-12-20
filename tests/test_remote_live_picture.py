"""AtelIer-Remote（スマホのページ）の「今描いている絵」が、描いている間に PC の画面と一緒に進むこと（B-395）。

前は、スマホに渡す絵をタイムラプスの記録の最新のコマから取っていた。Pro・Plus の記録は工程を描き終えたときだけ足すので
（筆の途中のコマは記録に入れない）、筆が動いている間（1 工程で数十秒〜数分）スマホの絵は前の工程のまま止まって見えた。
ここでは本物の窓で、記録には前の工程の絵だけがあり、キャンバスの筆は先へ進んでいる形を作り、スマホの口から取る絵が
キャンバスの見え方に付いてくるかを見る。
"""
import json
import os
import sys
import time
import unittest
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from tests.test_phone_request import get, local  # noqa: E402


def mean_rgb(data: bytes) -> tuple:
    with Image.open(BytesIO(data)) as im:
        px = im.convert("RGB").resize((1, 1), Image.BOX).getpixel((0, 0))
    return px


class RemoteLivePicture(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication
        from tests.test_brushtools import window
        self.app = QApplication.instance() or QApplication([])
        self.w = w = window()
        w.drawing = lambda: True
        w.last_text = "海の絵"
        w.recorder.frames[:] = [Image.new("RGB", (200, 200), (255, 255, 255))]   # 前の工程を描き終えたときの記録（白）
        w._phone_info = {"token": "t", "phones": [], "name": "", "port": 0}
        w.phone_save = lambda: None
        self.url = local(w.start_phone())
        self.addCleanup(self._close)

    def _close(self):
        self.w.stop_phone()
        self.w.dirty = False
        self.w.close()

    def _paint(self, rgb):
        """筆が進んだ形: 描いているレイヤーの画素だけを書き換える（記録には足さない）"""
        from PySide6.QtGui import QColor, QPainter
        layer = self.w.canvas.layers[self.w.canvas.current]
        p = QPainter(layer.image)
        p.fillRect(0, 0, 200, 200, QColor(*rgb))
        p.end()
        self.w.canvas.items[self.w.canvas.current].update()

    def _sync(self):
        self.w._phone_status()
        writer = getattr(self.w, "_phone_now_writer", None)
        if writer is not None:
            writer.wait(10)
        self.w._phone_status()

    def test_now_picture_follows_the_canvas_while_drawing(self):
        self._paint((220, 30, 30))
        self._sync()
        code, data = get(self.url.replace("/?", "/now?"))
        self.assertEqual(code, 200)
        r, g, b = mean_rgb(data)
        self.assertGreater(r, 180, (r, g, b))
        self.assertLess(g, 80, (r, g, b))   # 記録の白ではなく、筆が進んだキャンバスの赤
        # 筆がさらに進むと、スマホの絵もそれに付いてくる
        self._paint((30, 30, 220))
        self._sync()
        r, g, b = mean_rgb(get(self.url.replace("/?", "/now?"))[1])
        self.assertGreater(b, 180, (r, g, b))

    def test_status_tells_when_the_picture_changed(self):
        """スマホは絵が替わったときだけ読み直す。替わったかは /status の now_rev で分かる"""
        self._paint((220, 30, 30))
        self._sync()
        first = json.loads(get(self.url.replace("/?", "/status?"))[1])
        self.assertTrue(first["now"])
        self._sync()   # 筆が進んでいなければ同じ印
        self.assertEqual(json.loads(get(self.url.replace("/?", "/status?"))[1])["now_rev"], first["now_rev"])
        time.sleep(0.01)
        self._paint((30, 220, 30))
        self._sync()
        self.assertNotEqual(json.loads(get(self.url.replace("/?", "/status?"))[1])["now_rev"], first["now_rev"])

    def test_pc_refreshes_faster_while_drawing(self):
        """描いている間は PC 側の写しの間隔を詰め、描いていないときは前の間隔に戻す"""
        from atelier.app.window import phone
        self.w._phone_status()
        self.assertEqual(self.w._phone_timer.interval(), phone.STATUS_BUSY_MS)
        self.w.drawing = lambda: False
        self.w._phone_status()
        self.assertEqual(self.w._phone_timer.interval(), phone.STATUS_IDLE_MS)
        self.assertLess(phone.STATUS_BUSY_MS, phone.STATUS_IDLE_MS)


if __name__ == "__main__":
    unittest.main()
