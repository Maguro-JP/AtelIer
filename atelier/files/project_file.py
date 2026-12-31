"""作業ファイル（.atelier）の保存と読み込み、PSD の書き出し、自動保存。

作業ファイルは zip の中に、レイヤーごとの PNG と並び（manifest.json）を入れる。赤ペンの印と指示も残すので、
直しの途中で閉じても続きから頼める。PSD は他の作画ソフトへ渡すための書き出しで、レイヤーの名前・表示・不透明度を保つ。
"""
from __future__ import annotations

import json
import struct
import zipfile
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF
from PySide6.QtGui import QImage

VERSION = 1
APP = "AtelIer"
SUFFIX = ".atelier"
# CharacterDesigner の作業ファイル（.cdproj）は中身の形が同じなので開ける。保存は .atelier だけ
LEGACY_APPS = ("Character" + "Designer",)
LEGACY_SUFFIXES = (".cd" + "proj",)
READABLE = (SUFFIX, *LEGACY_SUFFIXES)


def _png(img: QImage) -> bytes:
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data)


def _path_points(path) -> list | None:
    """丸・四角などの形の印を点の並びにする。残さないと、開き直したとき形の印が 1 点の印になり、囲みが消えていた"""
    if path is None:
        return None
    return [[[p.x(), p.y()] for p in poly] for poly in path.toSubpathPolygons()]


def _points_path(polys):
    from PySide6.QtGui import QPainterPath, QPolygonF
    if not polys:
        return None
    path = QPainterPath()
    for poly in polys:
        path.addPolygon(QPolygonF([QPointF(x, y) for x, y in poly]))
        path.closeSubpath()
    return path


def snapshot(canvas, extra: dict | None = None) -> dict:
    """保存する中身を写し取る（画面の糸で呼ぶ。画素は写しなので、このあと描き続けても保存の中身は変わらない）。
    PNG に縮めて書くのは write で、裏の糸で回せる"""
    w, h = canvas.size_px()
    pen = canvas.redpen
    manifest = {"version": VERSION, "app": APP, "size": [w, h], "current": canvas.current,
                "layers": [], "marks": [[[p.x(), p.y()] for p in pts] for pts in pen.marks], "notes": list(pen.texts),
                "hidden": [bool(pen.hidden[i]) if i < len(pen.hidden) else False for i in range(len(pen.marks))],
                "shapes": [_path_points(pen.shape_of(i + 1)) for i in range(len(pen.marks))],
                **(extra or {})}
    images = []
    for i, layer in enumerate(canvas.layers):
        name = f"layers/{i:03d}.png"
        images.append((name, layer.image.copy()))
        # ロックと赤ペンの直しの印も残す（snapshot_of と同じ）。前は落としていて、開き直すとロックが外れていた
        manifest["layers"].append({"name": layer.name, "visible": layer.visible, "opacity": layer.opacity, "file": name,
                                   "locked": bool(layer.locked), "redpen": bool(getattr(layer, "redpen", False)),
                                   **_tone_row(layer), **_group_row(layer), **_mask_row(layer, i, images)})
    return {"manifest": manifest, "images": images}


def _tone_row(layer) -> dict:
    """トーンのレイヤーの模様・配置量・置く場所（atelier/paint/tone_layer.py）。変えていないレイヤーは何も書かない"""
    from atelier.paint import tone_layer
    row = tone_layer.to_row(getattr(layer, "tone", None))
    return {"tone": row} if row else {}


def _group_row(layer) -> dict:
    """入っているグループ（atelier/paint/layer_groups.py）。グループの外のレイヤーは何も書かない（前の版と同じ行のまま）"""
    from atelier.paint import layer_groups
    row = layer_groups.to_row(getattr(layer, "group", None))
    return {"group": row} if row else {}


def _mask_row(layer, i: int, images: list) -> dict:
    """レイヤーマスク（atelier/paint/layer_mask.py）。白が見せる・黒が隠す濃淡の PNG を足し、その名前と有効かを書く。
    マスクの無いレイヤーは何も書かない（前の版と同じ行のまま。前の版の AtelIer で開いても絵は読める）"""
    mask = getattr(layer, "mask", None)
    if mask is None:
        return {}
    from atelier.paint import layer_mask
    name = f"layers/{i:03d}.mask.png"
    images.append((name, layer_mask.to_gray(mask)))
    return {"mask": name, "mask_on": bool(getattr(layer, "mask_on", True))}


class Part(tuple):
    """read が返す 1 枚（名前, 絵, 表示, 不透明度）。4 つに分けて受け取る今までの呼び手をそのまま使えるよう、組のままにし、
    マスク（白黒の濃淡の絵。無ければ None）は属性で持つ"""
    mask: QImage | None = None


def _part(row: tuple, mask: QImage | None) -> Part:
    p = Part(row)
    p.mask = mask
    return p


def write(snap: dict, path: str | Path):
    """snapshot の中身を path に書く。途中で落ちても前のファイルを壊さないよう、別名に書いてから替える"""
    def fill(f):
        with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
            for name, img in snap["images"]:
                z.writestr(name, _png(img))
            z.writestr("manifest.json", json.dumps(snap["manifest"], ensure_ascii=False, indent=1))
    _write_replacing(path, fill)


def _write_replacing(path: str | Path, fill):
    """fill(f) で同じフォルダーの書きかけに書き切ってから path と入れ替える。失敗したら書きかけを消し、前のファイルは触らない"""
    import os
    import uuid
    path = Path(path)
    # 書くたびに別の名前にする（同じ .part を 2 つの書き込みが取り合って、書きかけが混ざらないように）。
    # 置き換える前にディスクへ書き切る。落ちたときは書きかけを消し、前のファイルをそのまま残す
    part = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.part")
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o666)   # 権限は普通のファイルと同じ（umask に従う）
    try:
        with os.fdopen(fd, "wb") as f:
            fill(f)
            f.flush()
            os.fsync(f.fileno())
        part.replace(path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def save(canvas, path: str | Path, extra: dict | None = None):
    """canvas のレイヤー・今のレイヤー・赤ペンの印を path に保存する"""
    write(snapshot(canvas, extra), path)


def read(path: str | Path) -> tuple[dict, list]:
    """作業ファイルを読んで、manifest と（名前, 絵, 表示, 不透明度）の並びを返す。画面に触らないので裏の糸で回せる。
    形の違うファイル（壊れた、もっと新しい版が書いた）は、中の鍵の名前（KeyError）でなく、利用者に見せられる文の ValueError にする"""
    try:
        return _read(path)
    except (KeyError, TypeError, AttributeError, zipfile.BadZipFile, json.JSONDecodeError) as e:
        raise ValueError("この作業ファイルは開けません。壊れているか、もっと新しい版の AtelIer で作られています") from e


def _read(path: str | Path) -> tuple[dict, list]:
    with zipfile.ZipFile(path) as z:
        manifest = json.loads(z.read("manifest.json"))
        if manifest.get("app") not in (APP, *LEGACY_APPS):
            raise ValueError("AtelIer の作業ファイルではありません")
        layers = []
        for info in manifest["layers"]:
            img = QImage.fromData(z.read(info["file"]), "PNG").convertToFormat(QImage.Format_ARGB32_Premultiplied)
            # Qt は大きすぎる絵（既定で 256MB 超）や壊れた PNG を null で返す。null のまま置くと 0×0 のキャンバスになり、
            # 保存先もこのファイルになるので、続けて保存すると空の PNG で元の作業ファイルを上書きして絵を失う。開く前に止める。
            # 知らせには zip の中の道を出さない（利用者に見せる画面には要る情報だけを出す。通じるのはレイヤーの名前）
            if img.isNull():
                raise ValueError(f"レイヤー「{info['name']}」の絵を読めません（絵が大きすぎるか、壊れています）")
            mask = None
            if info.get("mask"):
                mask = QImage.fromData(z.read(info["mask"]), "PNG")
                if mask.isNull():
                    raise ValueError(f"レイヤー「{info['name']}」のマスクを読めません（壊れています）")
            layers.append(_part((info["name"], img, bool(info.get("visible", True)), float(info.get("opacity", 1.0))), mask))
    _pen_rows(manifest)   # 赤ペンの印も裏で確かめる。読めない印は画面の糸でキャンバスを替えたあとに落ちていた（#527）
    return manifest, layers


def _pen_rows(manifest: dict) -> list:
    """manifest の赤ペンの印を（点, 言葉, 隠す, 形）の並びにする。座標が壊れていれば ValueError。
    apply はキャンバスを替える前にこれを通す。前は替えたあとに変換して落ち、キャンバスだけが新しい絵になり、
    保存先は前の作業ファイルのまま残ったので、続けて保存すると前の作業ファイルを別の絵で上書きした"""
    try:
        marks = list(manifest.get("marks") or [])
        notes, hidden, shapes = (list(manifest.get(k) or []) for k in ("notes", "hidden", "shapes"))
        # 前の版の作業ファイルには隠す・形が無いので、足りない分は「見せる・手で描いた印」とする（zip で短い方に合わせると印が消えた）
        return [([QPointF(float(x), float(y)) for x, y in pts], notes[i] if i < len(notes) else "",
                 bool(hidden[i]) if i < len(hidden) else False,
                 _points_path([[(float(x), float(y)) for x, y in poly] for poly in shapes[i]] if shapes[i] else None)
                 if i < len(shapes) else None)
                for i, pts in enumerate(marks)]
    except (TypeError, ValueError) as e:
        raise ValueError(f"赤ペンの印を読めません（作業ファイルが壊れています）: {e}") from e


def apply(canvas, got: tuple[dict, list]) -> dict:
    """read の結果を canvas に置く（画面の糸で呼ぶ）。
    前の絵は赤ペンの印と窓の保存先ごと 1 手として積み、「元に戻す」で戻せる（画像を開く Canvas.show_image と同じ）。
    前は元に戻すの記録ごと消していたので、開くだけで保存していない絵が確かめも無く捨てられ、戻せなかった。
    保存先は窓が置き換える前に積む（呼び手は apply のあとで保存先を開いた作業ファイルにする）"""
    manifest, _parts = got
    layers = work_state(got)["layers"]   # ロックと赤ペンの直しの印も戻す（無い前の版の作業ファイルは外したまま）
    rows = _pen_rows(manifest)   # キャンバスを替える前に変換する（壊れていたら今の絵に触らずに止める）
    keep = bool(canvas.layers)
    if keep:
        canvas.snapshot_all(whole=True)
    canvas._reset(layers, min(int(manifest.get("current", 0)), len(layers) - 1), keep_undo=keep)
    pen = canvas.redpen
    for pts, text, hide, shape in rows:
        pen.marks.append(pts)
        pen.texts.append(text)
        pen.hidden.append(hide)
        pen.shapes.append(shape)
    pen.update()
    pen._changed()   # レイヤーの欄に「赤ペン」を出す。update だけでは欄に出ず、隠す・消すができなかった
    return manifest


def load(canvas, path: str | Path) -> dict:
    """path の作業ファイルを canvas に開く。返すのは manifest（作業ファイルに残した設定）"""
    return apply(canvas, read(path))


# ---- ライブラリーの作品のレイヤー ----
# ライブラリーの一覧と縮小の絵は合成した PNG のまま使い、レイヤーは同じ名前の作業ファイル（a.png なら a.atelier）に残す。
# 名前を「絵の名前.」で始めるので、ごみ箱へ移すときも付属のファイルとして絵と一緒に動く（atelier/files/trash.py の companions）。
# 前は絵ごとの作業（work_keep）を絵を替えたときにしか書かず、ライブラリーから開くと合成の PNG だけが出て、
# 描いたレイヤーに戻れなかった
def beside(image: str | Path) -> Path:
    """絵の隣に置く、その絵のレイヤーの作業ファイル"""
    p = Path(image)
    return p if p.suffix.lower() == SUFFIX else p.with_suffix(SUFFIX)


def snapshot_of(state: dict) -> dict:
    """絵ごとの作業（work_keep.capture か work_keep.read の中身）を、作業ファイルに書く形にする。画素は写さずに共有する"""
    info = state["info"]
    manifest = {"version": VERSION, "app": APP, "size": list(info.get("size") or [0, 0]),
                "current": int(info.get("current", 0)), "layers": [],
                "marks": list(info.get("marks") or []), "notes": list(info.get("notes") or []),
                "hidden": list(info.get("hidden") or []), "shapes": list(info.get("shapes") or [])}
    images = []
    for i, layer in enumerate(state["layers"]):
        name = f"layers/{i:03d}.png"
        images.append((name, layer.image))
        manifest["layers"].append({"name": layer.name, "visible": layer.visible, "opacity": layer.opacity, "file": name,
                                   "locked": bool(layer.locked), "redpen": bool(getattr(layer, "redpen", False)),
                                   **_tone_row(layer), **_group_row(layer), **_mask_row(layer, i, images)})
    return {"manifest": manifest, "images": images}


def work_state(got: tuple[dict, list]) -> dict:
    """read の結果を、絵ごとの作業（work_keep.apply に渡せる形）にする。ロックと赤ペンの直しの印も戻す"""
    from atelier.paint import layer_groups, layer_mask, tone_layer
    from atelier.paint.canvas import Layer
    manifest, parts = got
    rows = manifest.get("layers") or []
    layers = []
    for i, part in enumerate(parts):
        name, img, visible, opacity = part
        row = rows[i] if i < len(rows) and isinstance(rows[i], dict) else {}
        gray = getattr(part, "mask", None)
        layers.append(Layer(name, img, visible, opacity, bool(row.get("locked", False)), bool(row.get("redpen", False)),
                            tone=tone_layer.from_row(row.get("tone")), group=layer_groups.from_row(row.get("group")),
                            mask=layer_mask.from_gray(gray) if gray is not None else None,
                            mask_on=bool(row.get("mask_on", True))))
    layer_groups.link(layers)   # 同じ id のグループを 1 つの物にする（行ごとに読んだ写しのままだと、1 つを変えても残りが変わらない）
    info = {k: manifest.get(k) for k in ("size", "current", "marks", "notes", "hidden", "shapes")}
    info["current"] = int(info.get("current") or 0)
    for k in ("marks", "notes", "hidden", "shapes"):
        info[k] = list(info.get(k) or [])
    return {"layers": layers, "info": info}


def preview(path: str | Path) -> QImage:
    """作業ファイルの見えているレイヤーを重ねた絵（絵の PNG が無い作業ファイルの縮小の絵に使う）。読めなければ null の絵"""
    from PySide6.QtGui import QPainter
    try:
        manifest, parts = read(path)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        return QImage()
    w, h = (manifest.get("size") or [0, 0])[:2]
    if not parts or w <= 0 or h <= 0:
        return QImage()
    out = QImage(int(w), int(h), QImage.Format_ARGB32_Premultiplied)
    out.fill(0)
    from atelier.paint import layer_groups
    rows = manifest.get("layers") or []
    qp = QPainter(out)
    from atelier.paint import layer_mask
    for i, part in enumerate(parts):
        _name, img, visible, opacity = part
        row = rows[i] if i < len(rows) and isinstance(rows[i], dict) else {}
        g = layer_groups.from_row(row.get("group"))
        if visible and (g is None or g.visible):   # グループを隠した・薄めた分も、画面の合成（Canvas.flatten）と同じに掛ける
            qp.setOpacity(opacity * (g.opacity if g is not None else 1.0))
            gray = getattr(part, "mask", None)
            if gray is not None and row.get("mask_on", True):   # マスクで隠した所も、画面と同じに削る
                img = layer_mask.cut(img.copy(), layer_mask.from_gray(gray))
            qp.drawImage(0, 0, img)
    qp.end()
    return out


# ---- PSD ----
def _pascal(name: str) -> bytes:
    """レイヤーの名前（4 バイトの区切りまで埋める）。PSD の名前は 1 バイトの文字だけなので、日本語の名前は別の場所に入れる"""
    raw = name.encode("ascii", "replace")[:255]
    b = bytes([len(raw)]) + raw
    return b + b"\0" * (-len(b) % 4)


def _unicode_name(name: str) -> bytes:
    """日本語のままの名前（luni）。これが無いと、作画ソフトでレイヤーの名前が「?」になる。
    長さは UTF-16 の 16 ビットの数。絵文字は 1 文字で 2 つ分を使うので、文字の数で書くと名前の末尾が欠けた（#648）"""
    raw = name.encode("utf-16-be")
    body = struct.pack(">I", len(raw) // 2) + raw
    body += b"\0" * (-len(body) % 4)
    return b"8BIMluni" + struct.pack(">I", len(body)) + body


def _planes(img: QImage) -> list[bytes]:
    """QImage を R・G・B・透明度の 4 枚の板（1 画素 1 バイト）にする。透明度は掛け合わせない値で渡す"""
    a = img.convertToFormat(QImage.Format_RGBA8888)
    w, h = a.width(), a.height()
    raw = bytes(a.constBits())
    stride = a.bytesPerLine()
    rows = b"".join(raw[y * stride:y * stride + w * 4] for y in range(h))
    return [rows[c::4] for c in (0, 1, 2, 3)]


def export_psd(canvas, path: str | Path):
    """レイヤーを分けたまま PSD に書き出す（圧縮なし）。下のレイヤーから順に並べる"""
    write_psd(psd_snapshot(canvas), path)


def psd_snapshot(canvas) -> dict:
    """PSD に書く中身の写し（画面の糸で呼ぶ）。書くのは write_psd で、裏の糸で回せる"""
    from types import SimpleNamespace
    w, h = canvas.size_px()
    from atelier.paint import layer_groups
    # PSD にはグループを書かないので、グループの表示と不透明度を掛けた値で書く（作画ソフトで開いても同じ見え方にする）
    # マスクも書かないので、マスクを画素に焼き込んだ絵で書く（隠した所は透明。見え方は画面と同じ）
    from atelier.paint import layer_mask
    layers = [SimpleNamespace(name=l.name, visible=layer_groups.shown(l), opacity=layer_groups.alpha(l),
                              image=layer_mask.baked(l).copy())
              for l in canvas.layers]
    return {"size": (w, h), "layers": layers, "merged": canvas.flatten().copy()}


def _merged_planes(img: QImage) -> list[bytes]:
    """重ねた 1 枚の板。透明な所があれば R・G・B・透明度の 4 枚、全部が不透明なら R・G・B の 3 枚。
    透明な所があるときの色は、PSD の作法どおり白を敷いた値にする（読む側は透明度を使って白を引く。敷かずに書くと半透明の色が
    ずれる）。透明度を読まないソフトでも、透明な背景が黒ではなく白に見える"""
    from PySide6.QtGui import QPainter
    r, g, b, a = _planes(img)
    if a.count(255) == len(a):
        return [r, g, b]
    flat = QImage(img.size(), QImage.Format_RGB32)
    flat.fill(0xFFFFFFFF)
    qp = QPainter(flat)
    qp.drawImage(0, 0, img)
    qp.end()
    return _planes(flat)[:3] + [a]


def write_psd(snap: dict, path: str | Path):
    w, h = snap["size"]
    records, data = b"", b""
    for layer in snap["layers"]:
        r, g, b, a = _planes(layer.image)
        size = len(r) + 2
        # 絵のある所だけのレイヤーは left・top に置き場を持つ（キャラクターシートの区画。全面の透明を書かないので小さくなる）
        x, y = getattr(layer, "left", 0), getattr(layer, "top", 0)
        records += struct.pack(">iiiiH", y, x, y + layer.image.height(), x + layer.image.width(), 4)
        for cid in (-1, 0, 1, 2):
            records += struct.pack(">hI", cid, size)
        flags = 0 if layer.visible else 2
        extra = struct.pack(">I", 0) + struct.pack(">I", 0) + _pascal(layer.name) + _unicode_name(layer.name)
        records += b"8BIMnorm" + struct.pack(">BBBB", round(layer.opacity * 255), 0, flags, 0)
        records += struct.pack(">I", len(extra)) + extra
        for plane in (a, r, g, b):
            data += struct.pack(">H", 0) + plane
    merged = _merged_planes(snap["merged"])
    # 数を負で書くのは、重ねた 1 枚の 4 枚目の板が透明度だという印。書かないと、レイヤーを読まないソフトで透明な背景が
    # 不透明になった（#589）
    count = len(snap["layers"]) * (-1 if len(merged) == 4 else 1)
    info = struct.pack(">h", count) + records + data
    info += b"\0" * (len(info) % 2)
    layer_info = struct.pack(">I", len(info)) + info
    section = layer_info + struct.pack(">I", 0)
    # 既にある PSD の上書きで、途中で空き容量が尽きても前の PSD を切り詰めないよう、書きかけに書いてから替える（#495）
    def fill(f):
        f.write(b"8BPS" + struct.pack(">H6xHIIHH", 1, len(merged), h, w, 8, 3))
        f.write(struct.pack(">I", 0))              # 色の表（RGB では空）
        f.write(struct.pack(">I", 0))              # 画像の資源（無し）
        f.write(struct.pack(">I", len(section)) + section)
        f.write(struct.pack(">H", 0) + b"".join(merged))  # 重ねた 1 枚（読み込むだけのソフト向け）
    _write_replacing(path, fill)


def autosave_path() -> Path:
    from atelier.files.paths import HOME
    return HOME / "autosave" / ("autosave" + SUFFIX)
