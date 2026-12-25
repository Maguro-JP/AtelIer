"""書き出した PSD を、書いた側の関数を使わずに Adobe の仕様どおりに読み返し、中身が元と同じかを見る。

- レイヤーの名前（luni）: 長さは UTF-16 の 16 ビットの数。文字の数で書くと、絵文字のある名前の末尾が欠けた（#648）
- 重ねた 1 枚: レイヤーを読まないソフトは、これだけを見る。透明度を書かないと、透明な背景が黒い不透明になった（#589）
"""
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from atelier.files import project_file


def read_psd(data: bytes) -> dict:
    """仕様の順に読む。レイヤーは数の符号と名前だけ、重ねた 1 枚は板ごとの画素を返す"""
    sig, version, channels, h, w, depth, mode = struct.unpack(">4sH6xHIIHH", data[:26])
    assert (sig, version, depth, mode) == (b"8BPS", 1, 8, 3)
    p = 26
    for _ in range(2):   # 色の表と画像の資源
        p += 4 + struct.unpack_from(">I", data, p)[0]
    end = p + 4 + struct.unpack_from(">I", data, p)[0]
    count, = struct.unpack_from(">h", data, p + 8)
    q, names = p + 10, []
    for _ in range(abs(count)):
        n, = struct.unpack_from(">H", data, q + 16)
        q += 18 + 6 * n + 12
        size, = struct.unpack_from(">I", data, q)
        q, stop = q + 4, q + 4 + size
        q += 4 + struct.unpack_from(">I", data, q)[0]   # マスク
        q += 4 + struct.unpack_from(">I", data, q)[0]   # 合成の範囲
        q += (1 + data[q] + 3) // 4 * 4                 # 1 バイトの文字の名前
        while q < stop:
            assert data[q:q + 4] == b"8BIM"
            key, (length,) = data[q + 4:q + 8], struct.unpack_from(">I", data, q + 8)
            if key == b"luni":
                units, = struct.unpack_from(">I", data, q + 12)
                assert 4 + units * 2 <= length
                names.append(data[q + 16:q + 16 + units * 2].decode("utf-16-be"))
            q += 12 + length
        assert q == stop
    assert struct.unpack_from(">H", data, end)[0] == 0   # 圧縮なし
    planes = [data[end + 2 + i * w * h:end + 2 + (i + 1) * w * h] for i in range(channels)]
    assert end + 2 + channels * w * h == len(data)
    return {"count": count, "names": names, "planes": planes}


class PsdReadBack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def write(self, names, merged) -> dict:
        layers = [SimpleNamespace(name=n, visible=True, opacity=1.0, image=merged) for n in names]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.psd"
            project_file.write_psd({"size": (merged.width(), merged.height()), "layers": layers, "merged": merged}, path)
            return read_psd(path.read_bytes())

    def picture(self, *colors):
        img = QImage(len(colors), 1, QImage.Format_ARGB32_Premultiplied)
        for x, c in enumerate(colors):
            img.setPixelColor(x, 0, QColor(*c))
        return img

    def test_layer_names_come_back_whole(self):
        names = ["🐟線画", "線🐟画", "🐟", "線画", "e\u0301", "ab", "👩‍🎨の線"]
        self.assertEqual(self.write(names, self.picture((9, 9, 9, 255)))["names"], names)

    def test_merged_picture_keeps_its_transparency(self):
        """透明・半透明・不透明の 3 画素。色は白を敷いて書くのが PSD の作法で、読む側が透明度を使って白を引く"""
        got = self.write(["下", "上"], self.picture((0, 0, 0, 0), (200, 40, 0, 128), (10, 200, 30, 255)))
        self.assertEqual(got["count"], -2)   # 負の数は「重ねた 1 枚の 4 枚目が透明度」の印
        self.assertEqual(len(got["planes"]), 4)
        r, g, b, a = got["planes"]
        self.assertEqual(list(a), [0, 128, 255])
        self.assertEqual((r[0], g[0], b[0]), (255, 255, 255))   # 透明度を読まないソフトでも、黒ではなく白い背景に見える
        self.assertEqual((r[2], g[2], b[2]), (10, 200, 30))
        back = [round((c[1] - (255 - 128)) * 255 / 128) for c in (r, g, b)]
        for have, want in zip(back, (200, 40, 0)):
            self.assertLessEqual(abs(have - want), 3, back)

    def test_opaque_picture_is_written_as_before(self):
        got = self.write(["下"], self.picture((10, 200, 30, 255), (0, 0, 0, 255)))
        self.assertEqual((got["count"], len(got["planes"])), (1, 3))
        self.assertEqual([list(c) for c in got["planes"]], [[10, 0], [200, 0], [30, 0]])


if __name__ == "__main__":
    unittest.main()
