"""他ツールのブラシ取り込み: Photoshop の .abr と Procreate の .brushset / .brush を、
AtelIer の素材（.atelier-material）に変換する。

- .abr: samp セクションの穂先画像（灰色の値がそのまま濃さ）を取り出し、desc セクションの
  プリセット名・間隔と対応づける。プリセットから参照されない穂先も落とさず取り込む。
  数式ブラシなどビットマップを持たないプリセットは変換できない（理由を添えて返す）。
  レガシー形式（バージョン 1 / 2）も Adobe 公式仕様のレイアウトで読む。
- .brushset / .brush: 中の Shape.png を穂先に、Grain.png を柄（タイル）にする。
  名前と間隔は Brush.archive から読む。
- .sut（Clip Studio）は形式が公開されていないため扱わない。

形式の参照: レガシー部は Adobe 公式の Photoshop ファイル形式仕様、モダン部は
abrkit（MIT、https://github.com/focale-editor/abrkit）の docs/ABR.md のレイアウトノートを
参照した。コードは参照せず、本リポジトリで書いた。

使い方（コマンドライン）:
    python -m atelier.paint.brush_import ブラシ.abr ブラシ.brushset -o 素材の置き場
"""
from __future__ import annotations

import argparse
import io
import plistlib
import struct
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from atelier.paint import materials


class BrushImportError(ValueError):
    """ブラシファイルが読めなかった（形式が違う・壊れている・対応外）"""


@dataclass
class ImportedBrush:
    """変換元のブラシ 1 本分。tip が None の物は素材にできなかった物で、skip_reason に理由が入る"""
    name: str
    tip: Image.Image | None = None        # 穂先（L。値がそのまま濃さ）
    grain: Image.Image | None = None      # 柄の元画像（あれば柄の素材も作る）
    params: dict = field(default_factory=dict)   # 素材の manifest に残す項目（spacing など）
    skip_reason: str | None = None


# ------------------------------------------------------------------ 共通の下読み

class _Cursor:
    """ビッグエンディアンの読み進め。範囲を越えたら BrushImportError にする"""

    def __init__(self, buf: bytes):
        self.b = buf
        self.p = 0

    def take(self, n: int) -> bytes:
        if n < 0 or self.p + n > len(self.b):
            raise BrushImportError("ファイルが途中で切れています")
        v = self.b[self.p:self.p + n]
        self.p += n
        return v

    def u8(self) -> int:
        return self.take(1)[0]

    def u16(self) -> int:
        return struct.unpack('>H', self.take(2))[0]

    def i16(self) -> int:
        return struct.unpack('>h', self.take(2))[0]

    def u32(self) -> int:
        return struct.unpack('>I', self.take(4))[0]

    def i32(self) -> int:
        return struct.unpack('>i', self.take(4))[0]

    def key(self) -> str:
        """ディスクリプタのキー: 長さ 0 なら 4 文字、それ以外はその長さの文字列"""
        n = self.u32()
        return self.take(4 if n == 0 else n).decode('latin1')

    def ustr(self) -> str:
        n = self.u32()
        return self.take(2 * n).decode('utf-16-be').rstrip('\x00')


def _packbits(buf: bytes, pos: int, nbytes: int, expected: int) -> tuple[bytes, int]:
    """PackBits を expected バイトまで解く。buf[pos:pos+nbytes] を消費する"""
    out = bytearray()
    end = pos + nbytes
    while pos < end:
        n = struct.unpack('b', buf[pos:pos + 1])[0]
        pos += 1
        if 0 <= n <= 127:
            out += buf[pos:pos + n + 1]
            pos += n + 1
        elif -127 <= n <= -1:
            out += buf[pos:pos + 1] * (1 - n)
            pos += 1
        # -128 は何もしない
    if len(out) != expected:
        raise BrushImportError(f"圧縮データの長さが合いません（{len(out)} != {expected}）")
    return bytes(out), pos


# ------------------------------------------------------------------ .abr（モダン）

def _abr_sections(data: bytes) -> dict[str, bytes]:
    """8BIM の見出しで区切られたセクションを集める（同じキーは最初の物を使う）"""
    out: dict[str, bytes] = {}
    off = 4
    while off + 12 <= len(data):
        if data[off:off + 4] != b'8BIM':
            break
        key = data[off + 4:off + 8].decode('latin1')
        ln = struct.unpack('>I', data[off + 8:off + 12])[0]
        out.setdefault(key, data[off + 12:off + 12 + ln])
        off += 12 + ln
        off = (off + 3) & ~3   # セクションは 4 バイト境界にそろえる
    return out


def _decode_sample_pixels(body: bytes, pos: int, w: int, h: int, depth: int, comp: int) -> Image.Image:
    """samp 項目の画素部分を読む。値は「濃さ」（255 で最も濃い）として返す"""
    if not (1 <= w <= 10000 and 1 <= h <= 10000) or w * h > 100_000_000:
        raise BrushImportError(f"穂先の大きさが異常です（{w}x{h}）")
    if depth == 8:
        if comp == 0:
            raw = body[pos:pos + w * h]
            if len(raw) < w * h:
                raise BrushImportError("ファイルが途中で切れています")
            arr = np.frombuffer(raw, np.uint8).reshape(h, w)
        elif comp == 1:
            cur = _Cursor(body)
            cur.p = pos
            counts = [cur.u16() for _ in range(h)]
            rows = []
            p = cur.p
            for c in counts:
                row, p = _packbits(body, p, c, w)
                rows.append(row)
            arr = np.frombuffer(b''.join(rows), np.uint8).reshape(h, w)
        else:
            raise BrushImportError(f"知らない圧縮形式です（{comp}）")
    elif depth == 16:
        nbytes = w * h * 2
        if comp == 0:
            raw = body[pos:pos + nbytes]
            if len(raw) < nbytes:
                raise BrushImportError("ファイルが途中で切れています")
        elif comp == 1:
            cur = _Cursor(body)
            cur.p = pos
            counts = [cur.u16() for _ in range(h)]
            rows = []
            p = cur.p
            for c in counts:
                row, p = _packbits(body, p, c, w * 2)
                rows.append(row)
            raw = b''.join(rows)
        else:
            raise BrushImportError(f"知らない圧縮形式です（{comp}）")
        arr16 = np.frombuffer(raw, '>u2').reshape(h, w)
        arr = (arr16 >> 8).astype(np.uint8)   # 16 ビットの濃さを 8 ビットに落とす
    elif depth == 1:
        rowbytes = (w + 7) // 8
        if comp == 0:
            raw = body[pos:pos + rowbytes * h]
            if len(raw) < rowbytes * h:
                raise BrushImportError("ファイルが途中で切れています")
        elif comp == 1:
            cur = _Cursor(body)
            cur.p = pos
            counts = [cur.u16() for _ in range(h)]
            rows = []
            p = cur.p
            for c in counts:
                row, p = _packbits(body, p, c, rowbytes)
                rows.append(row)
            raw = b''.join(rows)
        else:
            raise BrushImportError(f"知らない圧縮形式です（{comp}）")
        bits = np.unpackbits(np.frombuffer(raw, np.uint8).reshape(h, rowbytes), axis=1)[:, :w]
        arr = (bits * 255).astype(np.uint8)
    else:
        raise BrushImportError(f"知らない深さです（{depth}）")
    return Image.fromarray(arr, "L")


def _abr_samples(payload: bytes, subversion: int) -> tuple[list[tuple[str, Image.Image]], list[tuple[int, str]]]:
    """samp セクションから (ID, 穂先画像) の並びを取り出す。壊れた項目は全体を止めず、
    (何番目か, 理由) を skipped に入れて飛ばす（レガシー経路と同じ流儀。_packbits の
    struct.error のような素の例外が漏れて取り込み全体が落ちていた）"""
    preamble = 264 if subversion == 2 else 10
    out: list[tuple[str, Image.Image]] = []
    skipped: list[tuple[int, str]] = []
    pos = 0
    idx = 0
    while pos + 4 <= len(payload):
        idx += 1
        elen = struct.unpack('>I', payload[pos:pos + 4])[0]
        body = payload[pos + 4:pos + 4 + elen]
        if len(body) < elen:
            break   # 途中で切れたファイルは、読めた所までで止める
        try:
            cur = _Cursor(body)
            idlen = cur.u8()
            sid = cur.take(idlen).decode('latin1')
            cur.take(preamble)
            top, left, bottom, right = cur.i32(), cur.i32(), cur.i32(), cur.i32()
            depth = cur.u16()
            comp = cur.u8()
            img = _decode_sample_pixels(body, cur.p, right - left, bottom - top, depth, comp)
        except Exception as e:   # noqa: BLE001  壊れた項目だけを飛ばす
            skipped.append((idx, f"穂先の読みに失敗しました（{e}）"))
        else:
            out.append((sid, img))
        pos += 4 + elen
        pos = (pos + 3) & ~3
    return out, skipped


# ---- desc セクション（Action Descriptor）。名前と穂先への参照だけ拾えればよいが、
# ---- 途中の値を飛ばせない形式なので、値の種類ごとの読みを一通り実装する

def _desc_value(cur: _Cursor, ostype: str):
    if ostype in ('Objc', 'GlbO'):
        return _desc_object(cur)
    if ostype == 'ObjA':
        name = cur.ustr()
        cls = cur.key()
        items = {}
        for _ in range(cur.u32()):
            k = cur.key()
            t = cur.take(4).decode('latin1')
            items[k] = (t, _desc_value(cur, t))
        return {'name': name, 'class': cls, 'items': items}
    if ostype == 'VlLs':
        return [(lambda t: (t, _desc_value(cur, t)))(cur.take(4).decode('latin1'))
                for _ in range(cur.u32())]
    if ostype == 'doub':
        return struct.unpack('>d', cur.take(8))[0]
    if ostype == 'UntF':
        return ('unit', cur.take(4).decode('latin1'), struct.unpack('>d', cur.take(8))[0])
    if ostype == 'UnFl':
        return ('unit', cur.take(4).decode('latin1'), struct.unpack('>f', cur.take(4))[0])
    if ostype == 'TEXT':
        return cur.ustr()
    if ostype == 'enum':
        return ('enum', cur.key(), cur.key())
    if ostype == 'long':
        return cur.i32()
    if ostype == 'comp':
        return struct.unpack('>q', cur.take(8))[0]
    if ostype == 'bool':
        return bool(cur.u8())
    if ostype in ('type', 'GlbC'):
        return ('class', cur.ustr(), cur.key())
    if ostype == 'obj ':
        refs = []
        for _ in range(cur.u32()):
            t = cur.take(4).decode('latin1')
            if t == 'Clss':
                refs.append(('Clss', cur.ustr(), cur.key()))
            elif t == 'Enmr':
                refs.append(('Enmr', cur.ustr(), cur.key(), cur.key(), cur.key()))
            elif t == 'Idnt':
                refs.append(('Idnt', cur.ustr(), cur.key(), cur.key()))
            elif t == 'indx':
                refs.append(('indx', cur.ustr(), cur.key(), cur.u32()))
            elif t == 'name':
                refs.append(('name', cur.ustr(), cur.key(), cur.ustr()))
            elif t == 'prop':
                refs.append(('prop', cur.ustr(), cur.key(), cur.key()))
            elif t == 'rele':
                refs.append(('rele', cur.ustr(), cur.key(), cur.u32()))
            else:
                raise BrushImportError(f"知らない参照の種類です（{t}）")
        return refs
    if ostype in ('alis', 'tdta', 'Pth '):
        return cur.take(cur.u32())
    raise BrushImportError(f"知らない値の種類です（{ostype}）")


def _desc_object(cur: _Cursor) -> dict:
    name = cur.ustr()
    cls = cur.key()
    items = {}
    for _ in range(cur.u32()):
        k = cur.key()
        t = cur.take(4).decode('latin1')
        items[k] = (t, _desc_value(cur, t))
    return {'name': name, 'class': cls, 'items': items}


def _abr_presets(payload: bytes) -> list[dict]:
    """desc セクションからプリセット（名前・穂先の ID・間隔など）を拾う"""
    cur = _Cursor(payload)
    version = cur.u32()
    if version != 16:
        raise BrushImportError(f"ディスクリプタの版が違います（{version}）")
    root = _desc_object(cur)
    brsh = root['items'].get('Brsh')
    if brsh is None:
        return []
    presets = []
    for _t, preset in brsh[1]:
        items = preset['items']
        name = items.get('Nm  ', (None, ''))[1] or ''
        shape_t, shape = items.get('Brsh', (None, {'class': '', 'items': {}}))
        sitems = shape.get('items', {}) if isinstance(shape, dict) else {}

        def unit(key):
            v = sitems.get(key)
            if v and v[0] in ('UntF', 'UnFl'):
                return v[1][2]
            return None

        sampled = sitems.get('sampledData', (None, None))[1]
        presets.append({
            'name': name,
            'shape_class': shape.get('class', '') if isinstance(shape, dict) else '',
            'sampled_id': sampled if isinstance(sampled, str) else None,
            'spacing': (unit('Spcn') or 0) / 100.0 or None,
            'diameter': unit('Dmtr'),
            'angle': unit('Angl'),
            'roundness': unit('Rndn'),
        })
    return presets


def _read_abr_modern(data: bytes, subversion: int, stem: str) -> list[ImportedBrush]:
    sections = _abr_sections(data)
    if 'samp' not in sections:
        raise BrushImportError("穂先の画像（samp）が入っていません")
    samples, skipped_samples = _abr_samples(sections['samp'], subversion)
    by_id = dict(samples)
    presets: list[dict] = []
    if 'desc' in sections:
        try:
            presets = _abr_presets(sections['desc'])
        except Exception:   # noqa: BLE001  名前が読めなくても穂先だけは取り込む
            presets = []
    out: list[ImportedBrush] = []
    used: set[str] = set()
    for p in presets:
        params: dict = {}
        if p['spacing']:
            params['spacing'] = round(p['spacing'], 4)
        if p['diameter']:
            params['diameter_px'] = p['diameter']
        if p['angle']:
            params['angle_deg'] = p['angle']
        if p['roundness'] is not None and p['roundness'] != 100.0:
            params['roundness_pct'] = p['roundness']
        if p['sampled_id'] and p['sampled_id'] in by_id:
            used.add(p['sampled_id'])
            out.append(ImportedBrush(name=p['name'] or stem, tip=by_id[p['sampled_id']], params=params))
        else:
            reason = ("穂先の画像を持たないブラシです（数式ブラシなど）"
                      if p['shape_class'] != 'sampledBrush' or not p['sampled_id']
                      else "対応する穂先の画像がファイルにありません")
            out.append(ImportedBrush(name=p['name'] or stem, params=params, skip_reason=reason))
    for i, (sid, img) in enumerate(samples):
        if sid not in used:
            out.append(ImportedBrush(name=f"{stem}の穂先{i + 1}", tip=img))
    for idx, reason in skipped_samples:
        out.append(ImportedBrush(name=f"{stem}の穂先{idx}", skip_reason=reason))
    return out


# ------------------------------------------------------------------ .abr（レガシー 1 / 2）

def _read_abr_legacy(data: bytes, version: int) -> list[ImportedBrush]:
    """Adobe 公式仕様のレイアウト。実物での検証はできていないため、項目ごとに
    バイト数の整合を確かめ、合わない物は理由を付けて飛ばす"""
    cur = _Cursor(data)
    cur.take(2)   # 版
    count = cur.u16()
    out: list[ImportedBrush] = []
    for i in range(count):
        if cur.p + 6 > len(data):
            break
        btype = cur.u16()
        plen = cur.u32()
        payload = data[cur.p:cur.p + plen]
        cur.take(plen)
        if btype != 2:
            out.append(ImportedBrush(name=f"ブラシ{i + 1}",
                                     skip_reason="穂先の画像を持たないブラシです（数式ブラシ）"))
            continue
        try:
            pc = _Cursor(payload)
            pc.take(4)                    # 使われていない領域
            spacing = pc.i16()            # 間隔（直径に対する %）
            name = ''
            if version == 2:
                name = pc.ustr()
            pc.u8()                       # アンチエイリアス
            pc.take(8)                    # 短い境界（int16 x4）
            top, left, bottom, right = pc.i32(), pc.i32(), pc.i32(), pc.i32()
            depth = pc.u16()
            comp = pc.u8()
            img = _decode_sample_pixels(payload, pc.p, right - left, bottom - top, depth, comp)
        except Exception as e:   # noqa: BLE001
            out.append(ImportedBrush(name=f"ブラシ{i + 1}", skip_reason=f"レガシー形式の読みに失敗しました（{e}）"))
            continue
        params = {'spacing': round(spacing / 100.0, 4)} if spacing else {}
        out.append(ImportedBrush(name=name or f"ブラシ{i + 1}", tip=img, params=params))
    return out


def read_abr(path) -> list[ImportedBrush]:
    data = Path(path).read_bytes()
    if len(data) < 4:
        raise BrushImportError("ファイルが小さすぎます")
    version, sub = struct.unpack('>HH', data[:4])
    if version in (1, 2):
        return _read_abr_legacy(data, version)
    if version in (6, 7, 8, 9, 10):
        if sub not in (1, 2):
            raise BrushImportError(f"知らない .abr の副版です（{version}.{sub}）")
        return _read_abr_modern(data, sub, Path(path).stem)
    raise BrushImportError(f"知らない .abr の版です（{version}）")


# ------------------------------------------------------------------ .brushset / .brush

def _archive_scalars(data: bytes) -> dict:
    """Brush.archive（NSKeyedArchiver の plist）から、ルートのブラシの素の項目を読む"""
    try:
        arc = plistlib.loads(data)
        objs = arc['$objects']
        root = objs[arc['$top']['root'].data]
    except Exception as e:   # noqa: BLE001
        raise BrushImportError(f"Brush.archive が読めません（{e}）") from e

    def res(v):
        return objs[v.data] if isinstance(v, plistlib.UID) else v

    return {k: res(v) for k, v in root.items() if not k.startswith('$')}


def _shape_density(im: Image.Image) -> Image.Image:
    """Procreate の Shape を穂先の濃さにする。透明度がある絵は、濃さに透明度を掛ける"""
    if im.mode in ('RGBA', 'LA') or (im.mode == 'P' and 'transparency' in im.info):
        rgba = im.convert('RGBA')
        lum = np.asarray(rgba.convert('L')).astype(np.float32)
        alpha = np.asarray(rgba.getchannel('A')).astype(np.float32)
        return Image.fromarray(np.clip(lum * alpha / 255.0, 0, 255).astype(np.uint8), "L")
    return im.convert('L')


def read_procreate(path) -> list[ImportedBrush]:
    path = Path(path)
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise BrushImportError("zip として開けません") from e
    names = set(z.namelist())
    set_name = path.stem
    order: list[str] = []
    if 'brushset.plist' in names:
        try:
            pl = plistlib.loads(z.read('brushset.plist'))
            set_name = pl.get('name') or set_name
            order = [f"{u}/" for u in pl.get('brushes', [])]
        except Exception:   # noqa: BLE001  一覧が読めなくても中身は取り込む
            order = []
    folders = sorted({n[:-len('Brush.archive')] for n in names if n.endswith('Brush.archive')})
    folders.sort(key=lambda f: (order.index(f) if f in order else len(order), f))
    out: list[ImportedBrush] = []
    for folder in folders:
        try:
            scalars = _archive_scalars(z.read(f"{folder}Brush.archive"))
        except Exception as e:   # noqa: BLE001  壊れたブラシだけを飛ばし、他は取り込む
            out.append(ImportedBrush(name=f"{set_name}のブラシ",
                                     skip_reason=f"ブラシの設定（Brush.archive）が読めませんでした（{e}）"))
            continue
        name = scalars.get('name') or f"{set_name}のブラシ"
        params: dict = {}
        spacing = scalars.get('plotSpacing')
        if isinstance(spacing, (int, float)) and spacing:
            params['spacing'] = round(float(spacing), 4)
        if scalars.get('authorName'):
            params['author'] = str(scalars['authorName'])
        tip = None
        if f"{folder}Shape.png" in names:
            try:
                tip = _shape_density(Image.open(io.BytesIO(z.read(f"{folder}Shape.png"))))
                if scalars.get('shapeInverted'):
                    tip = Image.fromarray(255 - np.asarray(tip), "L")
            except Exception as e:   # noqa: BLE001  壊れた穂先はこのブラシだけ飛ばす
                out.append(ImportedBrush(name=name, params=params,
                                         skip_reason=f"穂先の画像（Shape.png）が読めませんでした（{e}）"))
                continue
        grain = None
        if f"{folder}Grain.png" in names:
            try:
                grain = Image.open(io.BytesIO(z.read(f"{folder}Grain.png"))).copy()
            except Exception:   # noqa: BLE001  柄が読めなくても穂先は取り込む
                grain = None
        if tip is None:
            out.append(ImportedBrush(name=name, params=params,
                                     skip_reason="穂先の画像（Shape.png）が入っていません（内蔵の形を使うブラシ）"))
        else:
            out.append(ImportedBrush(name=name, tip=tip, grain=grain, params=params))
    if not out:
        raise BrushImportError("ブラシが 1 つも入っていません")
    return out


# ------------------------------------------------------------------ 変換と入口

_READERS = {'.abr': ('abr', read_abr), '.brushset': ('brushset', read_procreate),
            '.brush': ('brushset', read_procreate)}


def read_brush_file(path) -> tuple[str, list[ImportedBrush]]:
    """(形式名, ブラシの並び) を返す。対応外の拡張子は BrushImportError"""
    suffix = Path(path).suffix.lower()
    if suffix == '.sut':
        raise BrushImportError(".sut（Clip Studio）は形式が公開されていないため取り込めません")
    if suffix not in _READERS:
        raise BrushImportError(f"対応していないファイルです（{suffix or '拡張子なし'}）")
    fmt, reader = _READERS[suffix]
    return fmt, reader(path)


_BAD_CHARS = '/\\:*?"<>|'


def _safe_stem(name: str) -> str:
    stem = ''.join('_' if c in _BAD_CHARS else c for c in name).strip() or 'ブラシ'
    return stem[:80]


def import_file(path, out_dir) -> dict:
    """ブラシファイル 1 つを素材に変換し、置き場に書く。結果の辞書を返す:
    {"source", "format", "created": [Path...], "converted": [名前...], "skipped": [(名前, 理由)...]}"""
    path = Path(path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fmt, brushes = read_brush_file(path)
    created: list[Path] = []
    converted: list[str] = []
    skipped: list[tuple[str, str]] = []

    def save(kind: str, name: str, **kw) -> None:
        stem = _safe_stem(name)
        cand = out_dir / f"{stem}{materials.MATERIAL_SUFFIX}"
        n = 2
        while cand.exists():
            cand = out_dir / f"{stem} ({n}){materials.MATERIAL_SUFFIX}"
            n += 1
        created.append(materials.save_material(cand, kind=kind, name=name, **kw))

    for b in brushes:
        if b.tip is None:
            skipped.append((b.name, b.skip_reason or "穂先の画像がありません"))
            continue
        params = dict(b.params)
        params['imported_from'] = fmt
        params['source_file'] = path.name
        save('brush', b.name, params=params, tip=b.tip)
        converted.append(b.name)
        if b.grain is not None:
            save('pattern', f"{b.name}の柄",
                 params={'imported_from': fmt, 'source_file': path.name, 'source_brush': b.name},
                 pattern=materials.pattern_from_image(b.grain))
            converted.append(f"{b.name}の柄")
    return {'source': str(path), 'format': fmt, 'created': created,
            'converted': converted, 'skipped': skipped}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="他のペイントツールのブラシを AtelIer の素材に変換する")
    ap.add_argument('files', nargs='+', help=".abr / .brushset / .brush ファイル")
    ap.add_argument('-o', '--out', default='materials', help="素材の置き場（既定: materials）")
    args = ap.parse_args(argv)
    ok = True
    for f in args.files:
        try:
            rep = import_file(f, args.out)
        except (BrushImportError, OSError) as e:
            print(f"{f}: 取り込めませんでした（{e}）")
            ok = False
            continue
        print(f"{f}: 素材 {len(rep['created'])} 件を作成（{', '.join(rep['converted'])}）")
        for name, reason in rep['skipped']:
            print(f"  飛ばしました: {name}（{reason}）")
        if not rep['created']:
            ok = False
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
