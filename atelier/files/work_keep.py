"""絵ごとの作業の情報（レイヤー、赤ペンの印と指示、選んだレイヤー、表示の倍率と回転、元に戻すの記録）を残して戻す。

履歴やライブラリーから別の絵へ移ると、キャンバスは新しい絵に置き換わる。前は置き換えた時点でレイヤーと赤ペンの印が消え、
同じ絵へ戻っても絵 1 枚だけに戻っていた。ここでは絵の置き場ごとに作業を残す。
- レイヤーの画素・名前・不透明度・表示は ORA（この下の write_ora。Krita などでも開ける）に書く
- ORA に入らない物（ロック、赤ペンの直しの印、赤ペンの印と指示、選んだレイヤー、表示）は隣の .work.json に書く
- 元に戻すの記録はファイルに書かず、アプリを開いている間だけ覚える（画素の写しが大きく、ディスクを食うため）
どちらも別名に書いてから置き換えるので、書いている途中で落ちても前の作業は壊れない。
置き場は絵の隣。書けない場所（読み取りだけのフォルダー）の絵は、利用者のデータの置き場（paths.HOME / work）に書く。
"""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

from PySide6.QtCore import QPointF
from PySide6.QtGui import QImage

ORA = ".layers.ora"
INFO = ".work.json"
VERSION = 1
KEEP_UNDO = 4   # 元に戻すの記録を覚えておく絵の数（古い物から忘れる。レイヤーと印はファイルに残る）


def _fallback(key: str) -> Path:
    from atelier.files.paths import HOME
    return HOME / "work" / hashlib.sha1(str(Path(key).resolve()).encode("utf-8")).hexdigest()[:16]


def places(key: str) -> list[tuple[Path, Path]]:
    """作業を書く場所の候補（隣、書けなければ利用者のデータの置き場）"""
    p = Path(key)
    near = (p.with_name(p.name + ORA), p.with_name(p.name + INFO))
    far = _fallback(key)
    return [near, (far.with_name(far.name + ORA), far.with_name(far.name + INFO))]


class _Unreadable(ValueError):
    """作業のファイルはあるのに読めない。知らせの文はそのまま利用者に見せられる形にする"""


def is_work_file(path: str | Path) -> bool:
    name = Path(path).name
    return name.endswith(ORA) or name.endswith(INFO)


from atelier.files.redpen_clean import is_redpen_result, old_redpen_files  # noqa: E402
_OLD_NAMES = (is_redpen_result, old_redpen_files)   # 前の版の呼び名を残す（tests/test_layerkeep.py などがここから読む）


def capture(canvas) -> dict:
    """今の作業を写す（画面の糸で呼ぶ。画素は写しなので、このあと描き続けても中身は変わらない）"""
    from atelier.paint import layer_groups, tone_layer
    from atelier.paint.canvas import Layer
    pen = canvas.redpen
    sel = canvas.selection
    return {
        "layers": [Layer(l.name, l.image.copy(), l.visible, l.opacity, l.locked, getattr(l, "redpen", False),
                         tone=getattr(l, "tone", None), group=l.group.copy() if getattr(l, "group", None) else None,
                         mask=l.mask.copy() if getattr(l, "mask", None) is not None else None,
                         mask_on=bool(getattr(l, "mask_on", True)))
                   for l in canvas.layers],
        "info": {
            "version": VERSION, "app": "AtelIer", "size": list(canvas.size_px()), "current": canvas.current,
            "layers": [{"name": l.name, "locked": l.locked, "redpen": getattr(l, "redpen", False),
                        **({"tone": tone_layer.to_row(l.tone)} if getattr(l, "tone", None) else {}),
                        **({"group": layer_groups.to_row(l.group)} if getattr(l, "group", None) else {}),
                        **({"mask": _mask_src(i), "mask_on": bool(l.mask_on)} if getattr(l, "mask", None) is not None else {})}
                       for i, l in enumerate(canvas.layers)],
            "marks": [[[p.x(), p.y()] for p in pts] for pts in pen.marks], "notes": list(pen.texts), "hidden": list(pen.hidden),
            "shapes": [_path_rows(pen.shape_of(n)) for n in range(1, len(pen.marks) + 1)],
            "selection": [sel.x(), sel.y(), sel.width(), sel.height()] if sel is not None else None,
            "view": {"zoom": canvas.zoom(), "angle": getattr(canvas, "angle", 0.0), "flipped": bool(getattr(canvas, "flipped", False)),
                     "fit": bool(getattr(canvas, "auto_fit", True))},
        },
        "merged": canvas.flatten().copy(),
    }


def write(state: dict, key: str) -> Path:
    """capture の中身を書く（裏の糸で呼べる）。隣に書けなければ利用者のデータの置き場に書く。書いた ORA の場所を返す"""
    from types import SimpleNamespace
    snap = {"size": tuple(state["info"]["size"]), "merged": state["merged"],
            "layers": [SimpleNamespace(name=l.name, visible=l.visible, opacity=l.opacity, image=l.image,
                                       mask=getattr(l, "mask", None)) for l in state["layers"]]}
    last = None
    for ora, info in places(key):
        try:
            ora.parent.mkdir(parents=True, exist_ok=True)
            write_ora(snap, ora)
            part = info.with_name(info.name + ".part")
            part.write_text(json.dumps({**state["info"], "image": str(key), "pair": _print_of(ora)}, ensure_ascii=False, indent=1), encoding="utf-8")
            part.replace(info)
            return ora
        except OSError as e:
            last = e
    raise last or OSError("作業を書けませんでした")


def _print_of(ora: Path) -> str:
    """ORA の中身の指紋。印や設定のファイルに書いておき、同じ回に書いた組かを読むときに見分ける"""
    with open(ora, "rb") as f:
        return hashlib.file_digest(f, "sha1").hexdigest()


def _whole_first(found: list[tuple[Path, Path]]) -> list[tuple[Path, Path]]:
    """最初の置き場の組が別々の回に書いた物なら、その ORA より後に書いた、そろった組を先にする。
    隣に ORA だけ書けて、残りを次の置き場へ逃がした回は、隣に「新しい ORA と古い印」が残り、そちらを戻していた。
    指紋の無い前の版の組と、ほかのソフトで直した ORA（後に書いた組が無い）は、今までどおり最初の組を使う"""
    def whole(pair):
        try:
            mark = json.loads(pair[1].read_text(encoding="utf-8")).get("pair")
            return None if not mark else mark == _print_of(pair[0])
        except (OSError, ValueError, AttributeError):
            return None
    if len(found) < 2 or whole(found[0]) is not False:
        return found
    at = found[0][0].stat().st_mtime_ns
    better = [p for p in found[1:] if whole(p) and p[0].stat().st_mtime_ns >= at]
    return better + [p for p in found if p not in better]


def read(key: str) -> dict | None:
    """書いた作業を読む（裏の糸で呼べる）。無ければ None。
    あるのに読めない（壊れている、レイヤーの絵が大きすぎる）ときは ValueError。無いと同じ None にすると、窓は絵だけを出し、
    次に絵を替えるときの保存（work_save）が、開いただけの絵と見て作業のファイルを消すか、読めなかったレイヤーを透明にして上書きした"""
    from atelier.paint import layer_groups, tone_layer
    from atelier.paint.canvas import Layer
    for ora, info in _whole_first([p for p in places(key) if p[0].is_file() and p[1].is_file()]):
        try:
            data = json.loads(info.read_text(encoding="utf-8"))
            _meta, parts = read_ora(ora)
        except _Unreadable:
            raise
        except (OSError, ValueError, KeyError) as e:
            # 次の置き場へ進むと、そこから戻した作業を保存するときに、読めなかったこの置き場（隣が先）へ上書きする
            raise _Unreadable("作業のファイルが壊れています") from e
        rows = data.get("layers", [])
        try:
            masks = _read_masks(ora, rows)
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as e:
            raise _Unreadable("作業のファイルのマスクが壊れています") from e
        layers = []
        for i, (name, img, visible, opacity) in enumerate(parts):
            row = rows[i] if i < len(rows) else {}
            layers.append(Layer(name, img.convertToFormat(QImage.Format_ARGB32_Premultiplied), visible, opacity,
                                bool(row.get("locked", False)), bool(row.get("redpen", False)),
                                tone=tone_layer.from_row(row.get("tone")) if isinstance(row, dict) else None,
                                group=layer_groups.from_row(row.get("group")) if isinstance(row, dict) else None,
                                mask=masks.get(i),
                                mask_on=bool(row.get("mask_on", True)) if isinstance(row, dict) else True))
        layer_groups.link(layers)
        return {"layers": layers, "info": data}
    return None


def _mask_src(i: int) -> str:
    """ORA の中のマスクの置き場（write_ora が書き、_read_masks が読む）。ORA を読むほかのソフトは知らないファイルとして読み飛ばす"""
    return f"data/{i:03d}.mask.png"


def _read_masks(ora, rows: list) -> dict:
    """行に書いたマスクを読む（レイヤーの番号 → マスク）。前の版の作業はマスクの行が無いので空"""
    from atelier.paint import layer_mask
    want = {i: r["mask"] for i, r in enumerate(rows) if isinstance(r, dict) and r.get("mask")}
    if not want:
        return {}
    out = {}
    with zipfile.ZipFile(ora) as z:
        for i, src in want.items():
            out[i] = layer_mask.from_gray(QImage.fromData(z.read(src)))
    return out


def plain(state: dict, original) -> bool:
    """開いただけの絵か（絵 1 枚と空のレイヤーだけで、赤ペンの印も無く、絵の画素が開いたときに置いた絵 original のまま）。
    それなら作業のファイルは置かない。
    AI の絵を置くと選ばれるのは AI の絵のレイヤーで、そこへじかに描いた線・消した所・塗った所は、レイヤーの枚数・名前・
    画素のあるレイヤーの数では見分けられない。見分けずに作業のファイルを消すと、覚えておく数（KEEP_UNDO）を超えるか
    開き直したときに線が消えるので、開いたときに置いた絵と画素で比べる。それが分からない（None。作業のファイルから戻した絵など）
    ときは、変わっていないとは言えないので残す側に倒す。
    絵のファイルは読み直さない。読むと、アプリの外で消した・書き換えた絵や、ごみ箱へ移している途中の絵で見分けを誤り
    （絵の無い場所に作業のファイルを作る、古い画素を作業として書いて次に開くと今のファイルより前に出す）、
    絵を替えるたびに読む分だけ画面の糸が止まる"""
    from PySide6.QtGui import QImage
    info = state["info"]
    if original is None or original.isNull():
        return False
    if info.get("marks") or len(state["layers"]) > 2 or any(l.locked or l.opacity < 1 or not l.visible or getattr(l, "mask", None) is not None
                                                            for l in state["layers"]):
        return False
    filled = [l.image for l in state["layers"] if _has_pixels(l.image)]
    names = [l.name for l in state["layers"]]
    if len(filled) > 1 or "レイヤー 1" not in names:
        return False
    if not filled:   # 全部消した: 元の絵も透明なときだけ開いただけ
        return not _has_pixels(original)
    fmt = QImage.Format_ARGB32_Premultiplied   # キャンバスが読み込むときと同じ形にそろえて比べる（canvas._load）
    return filled[0].convertToFormat(fmt) == original.convertToFormat(fmt)


def same(a: dict, b: dict) -> bool:
    """capture した 2 つの作業が同じか（レイヤーの画素・名前・表示・不透明度・ロックと、赤ペンの印と指示）。
    表示の倍率・回転と選択範囲は描いた物ではないので見ない"""
    la, lb = a["layers"], b["layers"]
    if len(la) != len(lb):
        return False
    for x, y in zip(la, lb):
        if (x.name, x.visible, x.opacity, x.locked, getattr(x, "redpen", False)) != \
                (y.name, y.visible, y.opacity, y.locked, getattr(y, "redpen", False)) or x.image != y.image:
            return False
        mx, my = getattr(x, "mask", None), getattr(y, "mask", None)
        if (mx is None) != (my is None) or (mx is not None and (mx != my or x.mask_on != y.mask_on)):
            return False
    return all(a["info"].get(k) == b["info"].get(k) for k in ("marks", "notes", "hidden", "shapes"))


def _has_pixels(img) -> bool:
    from PySide6.QtGui import QImage
    a = img.convertToFormat(QImage.Format_Alpha8)   # 名前で持つ（一時の絵の constBits は、読む前に絵が消えて別の中身を指す）
    return bool(bytes(a.constBits()).strip(b"\0"))


def remove(key: str):
    for ora, info in places(key):
        ora.unlink(missing_ok=True)
        info.unlink(missing_ok=True)


def apply(canvas, state: dict, undo: tuple | None = None):
    """read か capture の中身をキャンバスに置く（画面の糸で呼ぶ）。undo は覚えておいた元に戻すの記録"""
    from PySide6.QtCore import QRect
    info = state["info"]
    layers = [l.copy() for l in state["layers"]]
    canvas._reset(layers, max(0, min(int(info.get("current", 0)), len(layers) - 1)))
    pen = canvas.redpen
    hidden = info.get("hidden", [])
    shapes = info.get("shapes", [])
    for i, (pts, note) in enumerate(zip(info.get("marks", []), info.get("notes", []))):
        pen.marks.append([QPointF(x, y) for x, y in pts])
        pen.texts.append(note)
        pen.hidden.append(bool(hidden[i]) if i < len(hidden) else False)
        pen.shapes.append(_rows_path(shapes[i]) if i < len(shapes) else None)
    pen.update()
    pen._changed()
    sel = info.get("selection")
    if sel:
        canvas.set_selection(QRect(*[int(v) for v in sel]))
    view = info.get("view") or {}
    if not view.get("fit", True) and view.get("zoom"):
        canvas.set_zoom(float(view["zoom"]))
    if view.get("flipped"):
        canvas.flip_view(True)
    if view.get("angle"):
        canvas.set_angle(float(view["angle"]))
    if undo is not None:
        u, un, r, rn = undo
        canvas.undo_stack[:], canvas.undo_names[:] = list(u), list(un)
        canvas.redo_stack[:], canvas.redo_names[:] = list(r), list(rn)
        canvas.history_changed.emit()


def undo_of(canvas) -> tuple:
    return (list(canvas.undo_stack), list(canvas.undo_names), list(canvas.redo_stack), list(canvas.redo_names))


def _path_rows(path):
    """形の印を JSON に書ける形（角の並びの並び）にする。手で描いた印（None）は None"""
    if path is None:
        return None
    return [[[round(p.x(), 2), round(p.y(), 2)] for p in poly] for poly in path.toSubpathPolygons()]


def _rows_path(rows):
    if not rows:
        return None
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPainterPath, QPolygonF
    path = QPainterPath()
    path.setFillRule(Qt.OddEvenFill)   # 穴（自動選択で選んだ物の中の抜け）を穴のまま戻す
    for poly in rows:
        path.addPolygon(QPolygonF([QPointF(x, y) for x, y in poly]))
        path.closeSubpath()
    return path


# ---- ORA（OpenRaster。Krita などでも開ける）。作業を絵ごとに残すためだけに使う ----
def _place(img: QImage, w: int, h: int, x: int, y: int) -> QImage:
    """レイヤーの絵を、キャンバスの大きさの透明な絵の (x, y) に置く（位置を保つ）"""
    from PySide6.QtGui import QPainter
    out = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    out.fill(0)
    if not img.isNull() and img.width() and img.height():
        p = QPainter(out)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.drawImage(x, y, img)
        p.end()
    return out


def write_ora(snap: dict, path: str | Path):
    """OpenRaster の決まりで書く: 先頭に縮めない mimetype、stack.xml（上のレイヤーから）、レイヤーごとの PNG、
    重ねた 1 枚（mergedimage.png）と小さな見本。途中で落ちても前のファイルを壊さないよう別名に書いてから替える"""
    from xml.sax.saxutils import quoteattr
    from PySide6.QtCore import Qt
    w, h = snap["size"]
    path = Path(path)
    part = path.with_name(path.name + ".part")
    rows = []
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "image/openraster", compress_type=zipfile.ZIP_STORED)
        for i, layer in enumerate(snap["layers"]):
            src = f"data/{i:03d}.png"
            z.writestr(src, _png_bytes(layer.image))
            if getattr(layer, "mask", None) is not None:
                from atelier.paint import layer_mask
                z.writestr(_mask_src(i), _png_bytes(layer_mask.to_gray(layer.mask)))
            rows.append(f'  <layer name={quoteattr(layer.name)} src="{src}" x="0" y="0" '
                        f'opacity="{layer.opacity:.4f}" visibility="{"visible" if layer.visible else "hidden"}"/>')
        z.writestr("stack.xml", f'<?xml version="1.0" encoding="UTF-8"?>\n<image version="0.0.5" w="{w}" h="{h}">\n <stack>\n'
                   + "\n".join(reversed(rows)) + "\n </stack>\n</image>\n")
        z.writestr("mergedimage.png", _png_bytes(snap["merged"]))
        z.writestr("Thumbnails/thumbnail.png", _png_bytes(snap["merged"].scaled(256, 256, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
    part.replace(path)


def read_ora(path: str | Path) -> tuple[dict, list]:
    """ORA を読んで read と同じ形で返す。入れ子の stack は中のレイヤーを順に並べ、隠した stack の中は隠す"""
    import xml.etree.ElementTree as ET
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("stack.xml"))
        w, h = int(root.get("w")), int(root.get("h"))
        top_first = []

        def walk(node, shown, alpha):
            for child in node:
                vis = shown and child.get("visibility", "visible") != "hidden"
                op = alpha * float(child.get("opacity", 1.0))
                if child.tag == "stack":
                    walk(child, vis, op)
                elif child.tag == "layer" and child.get("src"):
                    img = _qimage_from(z.read(child.get("src")))
                    # Qt は大きすぎる絵（既定で 256MB 超）や壊れた PNG を null で返す。透明なレイヤーにして返すと、
                    # 次の保存がその透明なレイヤーで作業を上書きして絵を失う。知らせには zip の中の道を出さず、レイヤーの名前を出す
                    if img.isNull():
                        raise _Unreadable(f"レイヤー「{child.get('name', '')}」の絵を読めません（絵が大きすぎるか、壊れています）")
                    x, y = int(float(child.get("x", 0))), int(float(child.get("y", 0)))
                    top_first.append((child.get("name", ""), _place(img, w, h, x, y), vis, op))
        stack = root.find("stack")
        walk(stack if stack is not None else root, True, 1.0)
    if not top_first:
        raise ValueError("レイヤーの無い ORA です")
    layers = list(reversed(top_first))
    return {"app": "ORA", "size": [w, h], "current": len(layers) - 1}, layers



def _png_bytes(img):
    from atelier.files.project_file import _png
    return _png(img)


def _qimage_from(data):
    from PySide6.QtGui import QImage
    return QImage.fromData(data)
