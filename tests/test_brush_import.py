"""他ツールのブラシ取り込みの試験（atelier/paint/brush_import.py）。

実物のファイルで検証した結果は別にある（Photoshop 2026 書き出しの .abr 2 件、
CC0 の .abr セット 148 本、Procreate の .brushset 25 本）。ここでは形式の骨格を
自前で組み立てた小さなファイルで、読み取り・変換・描画までのつながりを確かめる。

- .abr（モダン）: samp の穂先（無圧縮と PackBits）と desc の名前・間隔が対応づく。
  数式ブラシは理由つきで飛ばす。
- .abr（レガシー 2）: Adobe 公式仕様のレイアウトで名前と穂先が読める。
- .brushset: Shape.png が穂先、Grain.png が柄になり、名前と間隔が Brush.archive から来る。
  Shape.png の無いブラシは理由つきで飛ばす。
- .sut と知らない拡張子は、理由を言って断る。
"""
import io
import os
import plistlib
import struct
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np   # noqa: E402
from PIL import Image, ImageDraw   # noqa: E402

from atelier.ai import draw_tools as dt   # noqa: E402
from atelier.paint import brush_import as bi   # noqa: E402
from atelier.paint import materials as mt   # noqa: E402


# ------------------------------------------------------------------ .abr を組み立てる

def _key(k: str) -> bytes:
    return struct.pack('>I', 0) + k.encode('latin1') if len(k) == 4 \
        else struct.pack('>I', len(k)) + k.encode('latin1')


def _ustr(s: str) -> bytes:
    return struct.pack('>I', len(s)) + s.encode('utf-16-be')


def _descriptor(cls: str, items: list[tuple[str, str, bytes]]) -> bytes:
    out = [_ustr(''), _key(cls), struct.pack('>I', len(items))]
    for k, t, v in items:
        out += [_key(k), t.encode('latin1'), v]
    return b''.join(out)


def _unit(unit: str, value: float) -> bytes:
    return unit.encode('latin1') + struct.pack('>d', value)


def _packbits_literal(raw: bytes) -> bytes:
    """一番単純な PackBits（リテラルだけ）で符号化する"""
    out = bytearray()
    for i in range(0, len(raw), 128):
        chunk = raw[i:i + 128]
        out.append(len(chunk) - 1)
        out += chunk
    return bytes(out)


def _samp_entry(sid: str, img: Image.Image, rle: bool) -> bytes:
    arr = np.asarray(img.convert('L'), np.uint8)
    h, w = arr.shape
    body = bytearray()
    body.append(len(sid))
    body += sid.encode('latin1')
    body += bytes(264)                       # 副版 2 の前置き
    body += struct.pack('>iiii', 0, 0, h, w)
    body += struct.pack('>H', 8)             # 深さ 8
    if rle:
        body.append(1)
        rows = [_packbits_literal(arr[y].tobytes()) for y in range(h)]
        body += b''.join(struct.pack('>H', len(r)) for r in rows)
        body += b''.join(rows)
    else:
        body.append(0)
        body += arr.tobytes()
    body += bytes(8)                         # Photoshop が付ける末尾
    return struct.pack('>I', len(body)) + bytes(body)


def _section(key: str, payload: bytes) -> bytes:
    out = b'8BIM' + key.encode('latin1') + struct.pack('>I', len(payload)) + payload
    return out + bytes((-len(out)) % 4)


def make_abr(path: Path) -> Image.Image:
    """サンプルブラシ 2 本（無圧縮・RLE）と数式ブラシ 1 本の .abr（6.2）を書く。穂先を返す"""
    tip = Image.new('L', (10, 8), 0)
    ImageDraw.Draw(tip).ellipse([1, 1, 8, 6], fill=255)
    tip2 = Image.new('L', (6, 6), 90)
    e1 = _samp_entry('sample-id-1', tip, rle=False)
    e2 = _samp_entry('sample-id-2', tip2, rle=True)
    samp = e1 + bytes((-len(e1)) % 4) + e2 + bytes((-len(e2)) % 4)   # 項目ごとに 4 バイト揃え
    sampled_shape = _descriptor('sampledBrush', [
        ('sampledData', 'TEXT', _ustr('sample-id-1')),
        ('Spcn', 'UntF', _unit('#Prc', 25.0)),
        ('Dmtr', 'UntF', _unit('#Pxl', 10.0)),
    ])
    sampled2_shape = _descriptor('sampledBrush', [
        ('sampledData', 'TEXT', _ustr('sample-id-2')),
    ])
    computed_shape = _descriptor('computedBrush', [
        ('Dmtr', 'UntF', _unit('#Pxl', 20.0)),
        ('Hrdn', 'UntF', _unit('#Prc', 80.0)),
    ])
    # VlLs の中身はプリセット 3 件（Objc + ディスクリプタ）の並び
    brsh_list = struct.pack('>I', 3) + b''.join(
        b'Objc' + p for p in _split_presets(sampled_shape, sampled2_shape, computed_shape))
    root = _descriptor('null', [('Brsh', 'VlLs', brsh_list)])
    desc = struct.pack('>I', 16) + root
    data = struct.pack('>HH', 6, 2) + _section('samp', samp) + _section('desc', desc)
    path.write_bytes(data)
    return tip


def _split_presets(sampled_shape, sampled2_shape, computed_shape):
    return [
        _descriptor('brushPreset', [('Nm  ', 'TEXT', _ustr('丸い筆')), ('Brsh', 'Objc', sampled_shape)]),
        _descriptor('brushPreset', [('Nm  ', 'TEXT', _ustr('灰色の筆')), ('Brsh', 'Objc', sampled2_shape)]),
        _descriptor('brushPreset', [('Nm  ', 'TEXT', _ustr('数式の筆')), ('Brsh', 'Objc', computed_shape)]),
    ]


def make_abr_legacy(path: Path) -> Image.Image:
    """レガシー版 2 の sampled ブラシ 1 本を書く"""
    tip = Image.new('L', (5, 4), 0)
    ImageDraw.Draw(tip).rectangle([1, 1, 3, 2], fill=200)
    payload = bytearray()
    payload += struct.pack('>i', 0)          # 使われていない領域
    payload += struct.pack('>h', 30)         # 間隔 30%
    payload += _ustr('昔の筆')
    payload.append(1)                        # アンチエイリアス
    payload += bytes(8)                      # 短い境界
    payload += struct.pack('>iiii', 0, 0, 4, 5)
    payload += struct.pack('>H', 8)
    payload.append(0)                        # 無圧縮
    payload += np.asarray(tip, np.uint8).tobytes()
    record = struct.pack('>HI', 2, len(payload)) + bytes(payload)
    path.write_bytes(struct.pack('>HH', 2, 1) + record)
    return tip


# ------------------------------------------------------------------ .brushset を組み立てる

def _archive(name: str, spacing: float = 0.25) -> bytes:
    root = {'$class': plistlib.UID(2), 'name': name, 'plotSpacing': spacing,
            'shapeInverted': False, 'authorName': '試験作者'}
    arc = {'$version': 100000, '$archiver': 'NSKeyedArchiver',
           '$top': {'root': plistlib.UID(1)},
           '$objects': ['$null', root, {'$classes': ['SilicaBrush', 'NSObject'],
                                        '$classname': 'SilicaBrush'}]}
    return plistlib.dumps(arc, fmt=plistlib.FMT_BINARY)


def make_brushset(path: Path, with_shape: bool = True) -> tuple[Image.Image, Image.Image]:
    shape = Image.new('L', (16, 16), 0)
    ImageDraw.Draw(shape).ellipse([2, 2, 13, 13], fill=255)
    grain = Image.new('L', (8, 8), 0)
    for y in range(8):
        for x in range(8):
            grain.putpixel((x, y), 255 if (x + y) % 2 else 40)
    uid = '11111111-2222-3333-4444-555555555555'
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('brushset.plist', plistlib.dumps({'name': '試験セット', 'brushes': [uid]}))
        z.writestr(f'{uid}/Brush.archive', _archive('格子の筆'))
        if with_shape:
            buf = io.BytesIO()
            shape.save(buf, 'PNG')
            z.writestr(f'{uid}/Shape.png', buf.getvalue())
        buf = io.BytesIO()
        grain.save(buf, 'PNG')
        z.writestr(f'{uid}/Grain.png', buf.getvalue())
    return shape, grain


# ------------------------------------------------------------------ 試験

class AbrModernTest(unittest.TestCase):
    def test_names_spacing_and_tips_come_through(self):
        with TemporaryDirectory() as d:
            p = Path(d) / 'test.abr'
            tip = make_abr(p)
            brushes = bi.read_abr(p)
        by_name = {b.name: b for b in brushes}
        self.assertEqual(by_name['丸い筆'].params['spacing'], 0.25)
        self.assertEqual(by_name['丸い筆'].params['diameter_px'], 10.0)
        self.assertTrue(np.array_equal(np.asarray(by_name['丸い筆'].tip), np.asarray(tip)))
        self.assertEqual(int(np.asarray(by_name['灰色の筆'].tip).mean()), 90)   # RLE の穂先
        self.assertIsNone(by_name['数式の筆'].tip)
        self.assertIn('数式ブラシ', by_name['数式の筆'].skip_reason)

    def test_import_creates_a_drawing_material(self):
        with TemporaryDirectory() as d:
            src = Path(d) / 'test.abr'
            make_abr(src)
            rep = bi.import_file(src, Path(d) / 'out')
            self.assertEqual(len(rep['created']), 2)
            self.assertEqual(len(rep['skipped']), 1)
            m = mt.load_material(rep['created'][0])
            self.assertEqual(m['kind'], 'brush')
            self.assertEqual(m['params']['imported_from'], 'abr')
            out = dt.stroke(Image.new('RGB', (120, 90), 'white'), [(10, 45), (110, 45)],
                            color=(0, 0, 0), width=26, kind='pen', material=m)
            self.assertLess(int(np.asarray(out.convert('L'))[45, 60]), 60)   # 穂先で線が引ける


class AbrLegacyTest(unittest.TestCase):
    def test_legacy_sampled_brush(self):
        with TemporaryDirectory() as d:
            p = Path(d) / 'old.abr'
            tip = make_abr_legacy(p)
            brushes = bi.read_abr(p)
        self.assertEqual(len(brushes), 1)
        self.assertEqual(brushes[0].name, '昔の筆')
        self.assertEqual(brushes[0].params['spacing'], 0.3)
        self.assertTrue(np.array_equal(np.asarray(brushes[0].tip), np.asarray(tip)))


class BrushsetTest(unittest.TestCase):
    def test_shape_becomes_tip_and_grain_becomes_pattern(self):
        with TemporaryDirectory() as d:
            src = Path(d) / 'test.brushset'
            shape, _grain = make_brushset(src)
            rep = bi.import_file(src, Path(d) / 'out')
            self.assertEqual(len(rep['created']), 2)
            mats = [mt.load_material(p) for p in rep['created']]
            brush = next(m for m in mats if m['kind'] == 'brush')
            pattern = next(m for m in mats if m['kind'] == 'pattern')
            self.assertEqual(brush['name'], '格子の筆')
            self.assertEqual(brush['params']['spacing'], 0.25)
            self.assertEqual(brush['params']['author'], '試験作者')
            self.assertTrue(np.array_equal(np.asarray(brush['tip']), np.asarray(shape)))
            self.assertEqual(pattern['name'], '格子の筆の柄')
            mask = Image.new('L', (64, 64), 255)
            out = dt.pattern_image_fill(Image.new('RGB', (64, 64), 'white'), mask, material=pattern)
            self.assertGreater(len(np.unique(np.asarray(out).reshape(-1, 3), axis=0)), 1)   # 柄で塗れる

    def test_brush_without_shape_is_skipped_with_reason(self):
        with TemporaryDirectory() as d:
            src = Path(d) / 'test.brushset'
            make_brushset(src, with_shape=False)
            fmt, brushes = bi.read_brush_file(src)
        self.assertEqual(fmt, 'brushset')
        self.assertIsNone(brushes[0].tip)
        self.assertIn('Shape.png', brushes[0].skip_reason)

    def test_single_brush_file(self):
        with TemporaryDirectory() as d:
            src = Path(d) / 'one.brush'
            shape = Image.new('L', (8, 8), 128)
            with zipfile.ZipFile(src, 'w') as z:
                z.writestr('Brush.archive', _archive('一本の筆'))
                buf = io.BytesIO()
                shape.save(buf, 'PNG')
                z.writestr('Shape.png', buf.getvalue())
            _fmt, brushes = bi.read_brush_file(src)
        self.assertEqual(brushes[0].name, '一本の筆')
        self.assertIsNotNone(brushes[0].tip)


class RefusalTest(unittest.TestCase):
    def test_sut_is_refused_with_the_reason(self):
        with self.assertRaises(bi.BrushImportError) as ctx:
            bi.read_brush_file('something.sut')
        self.assertIn('公開されていない', str(ctx.exception))

    def test_unknown_suffix_and_bad_abr(self):
        with self.assertRaises(bi.BrushImportError):
            bi.read_brush_file('something.kpp')
        with TemporaryDirectory() as d:
            p = Path(d) / 'bad.abr'
            p.write_bytes(struct.pack('>HH', 42, 0) + bytes(32))
            with self.assertRaises(bi.BrushImportError):
                bi.read_abr(p)


def _samp_entry_broken_rle(sid: str) -> bytes:
    """RLE の行ごとのバイト数が実データより巨大な、壊れた samp 項目。
    _packbits がバッファの外を読んで struct.error を漏らしていた（バグ捜し 2026-12-02 の AtelIer #2）"""
    body = bytearray()
    body.append(len(sid))
    body += sid.encode('latin1')
    body += bytes(264)                       # 副版 2 の前置き
    body += struct.pack('>iiii', 0, 0, 6, 6)
    body += struct.pack('>H', 8)             # 深さ 8
    body.append(1)                           # RLE
    body += b''.join(struct.pack('>H', 0xFFFF) for _ in range(6))
    body += bytes(4)                         # 実データは少しだけ
    return struct.pack('>I', len(body)) + bytes(body)


class AbrCorruptEntryTest(unittest.TestCase):
    def test_broken_sample_is_skipped_and_the_rest_imported(self):
        """壊れた穂先は理由つきで飛ばし、読める穂先は取り込む（レガシー経路と同じ流儀）"""
        with TemporaryDirectory() as d:
            p = Path(d) / 'mixed.abr'
            tip = Image.new('L', (10, 8), 0)
            ImageDraw.Draw(tip).ellipse([1, 1, 8, 6], fill=255)
            e1 = _samp_entry('good-id', tip, rle=False)
            e2 = _samp_entry_broken_rle('bad-id')
            samp = e1 + bytes((-len(e1)) % 4) + e2 + bytes((-len(e2)) % 4)
            p.write_bytes(struct.pack('>HH', 6, 2) + _section('samp', samp))
            brushes = bi.read_abr(p)
        tips = [b for b in brushes if b.tip is not None]
        skips = [b for b in brushes if b.tip is None]
        self.assertEqual(len(tips), 1)
        self.assertTrue(np.array_equal(np.asarray(tips[0].tip), np.asarray(tip)))
        self.assertEqual(len(skips), 1)
        self.assertTrue(skips[0].skip_reason)


class BrushsetCorruptShapeTest(unittest.TestCase):
    def test_broken_shape_is_skipped_and_the_rest_imported(self):
        """Shape.png が壊れたブラシだけを飛ばし、他のブラシは取り込む"""
        with TemporaryDirectory() as d:
            src = Path(d) / 'mixed.brushset'
            good = '11111111-2222-3333-4444-555555555555'
            bad = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
            shape = Image.new('L', (16, 16), 0)
            ImageDraw.Draw(shape).ellipse([2, 2, 13, 13], fill=255)
            with zipfile.ZipFile(src, 'w') as z:
                z.writestr('brushset.plist', plistlib.dumps(
                    {'name': '混ぜたセット', 'brushes': [good, bad]}))
                z.writestr(f'{good}/Brush.archive', _archive('良い筆'))
                buf = io.BytesIO()
                shape.save(buf, 'PNG')
                z.writestr(f'{good}/Shape.png', buf.getvalue())
                z.writestr(f'{bad}/Brush.archive', _archive('壊れた筆'))
                z.writestr(f'{bad}/Shape.png', 'これは PNG ではない'.encode('utf-8'))
            _fmt, brushes = bi.read_brush_file(src)
        by_name = {b.name: b for b in brushes}
        self.assertIsNotNone(by_name['良い筆'].tip)
        self.assertIsNone(by_name['壊れた筆'].tip)
        self.assertIn('Shape.png', by_name['壊れた筆'].skip_reason)


if __name__ == '__main__':
    unittest.main()
