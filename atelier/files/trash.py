"""アプリのごみ箱。消した絵をすぐには消さず、ここへ移して戻せるようにする。

OS のごみ箱へ送ると、アプリから戻す道が無い（Windows のごみ箱を外から開いて元の場所へ戻す API は無い）。
そこで消した絵はアプリのデータの置き場の trash へ、消した 1 回ごとに 1 つのディレクトリとして移し、
元の場所とライブラリーの記録を manifest.json に残す。「戻す」で元の場所と一覧へ戻し、「空にする」で初めて本当に消す。

絵と一緒に置いた付属のファイル（頼みと設定の .json、部位分けの .parts.png など、同じ名前で始まる物）も一緒に動かす。
絵だけを動かすと、戻したときに「この設定で描き直す」が使えなくなる。
アプリのデータの置き場に持つ絵の記録（検品の結果など、atelier/ai/finishers.py の record_dir）も、絵と一緒にごみ箱へ移して戻す。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path


def _move(src: Path, dst: Path):
    """shutil.move と同じく移す。途中で落ちたら、写しかけの物を片付けてから例外を上へ出す。
    shutil.move は移せないと写してから元を消すので、写す途中か元を消す途中で止まると、同じ物が 2 か所に残る"""
    try:
        shutil.move(str(src), dst)
    except BaseException:
        if os.path.lexists(src) and os.path.lexists(dst):
            _drop_copy(dst, src)
        raise


def _drop_copy(copy: Path, original: Path):
    """元が残っているときの写しを消す。ディレクトリは写し終えてから元を消す途中で止まると、元から消えた分が写しにしか
    無いので、元に無い物を元へ戻してから写しを消す（写す途中で止まったときは、写しの物は全部元にもある）"""
    if copy.is_dir() and not copy.is_symlink():
        for top, dirs, names in os.walk(copy):
            for n in names + [d for d in dirs if os.path.islink(os.path.join(top, d))]:
                q = Path(top) / n
                to = Path(original) / q.relative_to(copy)
                if not os.path.lexists(to):
                    to.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(q), to)
        shutil.rmtree(copy)
    else:
        os.unlink(copy)


def companions(path: str | Path) -> list[Path]:
    """絵と、その付属のファイル。名前が「絵の名前.」で始まる物を付属とみなす（a.png と a.json、a.parts.png）。
    a1.png は a.png の付属にしない（点の前までが同じ名前の物だけ）"""
    p = Path(path)
    if not p.parent.is_dir():
        return [p] if p.exists() else []
    found = [p] if p.exists() else []
    for q in sorted(p.parent.iterdir()):
        if q != p and q.is_file() and q.name.startswith(p.stem + "."):
            found.append(q)
    return found


def _with_tag(p: Path, tag: str) -> Path:
    head, dot, rest = p.name.partition(".")
    return p.with_name(head + tag + dot + rest)


def _free_tag(dst: Path, box: Path, m: dict, record_dir) -> str:
    """元の名前が使われているときの戻し先。「-戻し」「-戻し2」…から、同じ箱で同じ名前の付属（a.png と a.json）の
    どれの戻し先も、その記録のディレクトリも空いている物を選ぶ。固定の「-戻し」は既にある別の作品を上書きした"""
    head = dst.name.partition(".")[0]
    group = [Path(f["from"]) for f in m["files"] if Path(f["from"]).parent == dst.parent
             and Path(f["from"]).name.partition(".")[0] == head and (box / f["stored"]).exists()] or [dst]
    images = {str(Path(r["image"])) for r in m.get("records", [])}
    n = 1
    while True:
        tag = "-戻し" + ("" if n == 1 else str(n))
        if not any(os.path.lexists(_with_tag(g, tag)) or (str(g) in images and record_dir(_with_tag(g, tag)).exists())
                   for g in group):
            return tag
        n += 1


class Trash:
    def __init__(self, root: Path):
        self.root = Path(root)

    def put(self, paths: list[str], library_items: list[dict] | None = None, label: str = "",
            with_companions: bool = True) -> str | None:
        """絵（と付属のファイル）をごみ箱へ移す。移した 1 回分の名前を返す。移す物が無ければ None。
        with_companions を外すと、渡した物だけを移す（置き場の片付けでは、名前が「消す物.」で始まるだけの
        AtelIer の設定（refsets.json など）を付属と取り違えて一緒に移していた）"""
        files = []
        for p in paths:
            for f in (companions(p) if with_companions else ([Path(p)] if Path(p).exists() else [])):
                if f not in files:
                    files.append(f)
        from atelier.ai.finishers import record_dir
        records = [(p, record_dir(p)) for p in paths if record_dir(p).is_dir()]
        if not files and not library_items and not records:
            return None
        key = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        box = self.root / key
        box.mkdir(parents=True, exist_ok=True)
        title = label or (Path(paths[0]).name if paths else "")
        steps = [(f, box / f"{i:03d}-{f.name}", {"from": str(f), "stored": f"{i:03d}-{f.name}"}) for i, f in enumerate(files)]
        steps += [(rd, box / f"records-{i:03d}", {"image": str(p), "stored": f"records-{i:03d}"}) for i, (p, rd) in enumerate(records)]
        try:
            # 目録は移す前に書く。前は全部移してから書き、目録だけ書けない（空き容量が足りないなど）と、絵が目録の無い箱に
            # 残って元の場所にもごみ箱の画面にも出なくなった。先に書けば、書けないときは何も動かしていない
            self._write_manifest(box, paths, title, steps, library_items or [])
        except BaseException:
            shutil.rmtree(box, ignore_errors=True)
            raise
        done = []
        try:
            for step in steps:
                _move(step[0], step[1])
                done.append(step)
        except BaseException:
            # 1 つでも移せない（Windows でほかのアプリが開いている絵など）と、先に移した物が manifest の無い箱に残り、
            # ごみ箱の画面にも元の場所にも出なくなった。呼び手はライブラリーの記録を戻して「閉じてからもう一度消して」と
            # 知らせるので、移した物を元の場所へ戻してから例外を上へ出す
            failed = steps[len(done)]
            if not os.path.lexists(failed[0]) and os.path.lexists(failed[1]):
                done.append(failed)   # 移し終えてから落ちた
            for step in reversed(done):
                if os.path.lexists(step[0]):
                    continue   # 元の場所に同じ名前の物が出来ていれば上書きしない（箱に残し、下で manifest に書く）
                try:
                    _move(step[1], step[0])
                except OSError:
                    pass   # 戻せなかった物は箱に残り、下で manifest に書くのでごみ箱の画面から戻せる
            left = [s for s in steps if os.path.lexists(s[1])]
            if left:
                # 戻せなかった物は、ごみ箱の画面から戻せるように残す。ライブラリーの記録は呼び手が戻したので持たない
                self._write_manifest(box, [p for p in paths if any(s[0] == Path(p) for s in left)], title, left, [])
            else:
                shutil.rmtree(box, ignore_errors=True)
            raise
        return key

    @staticmethod
    def _write_manifest(box: Path, images: list, label: str, steps: list, library_items: list):
        moved = [s[2] for s in steps if "from" in s[2]]
        kept = [s[2] for s in steps if "image" in s[2]]
        manifest = {"records": kept, "when": time.strftime("%Y-%m-%d %H:%M"), "label": label,
                    "images": [str(p) for p in images], "files": moved, "library": library_items}
        # .part に書いてから置き換える。途中で落ちても、前の目録か目録の無い状態のどちらかで、壊れた目録を残さない
        part = box / "manifest.json.part"
        try:
            part.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(part, box / "manifest.json")
        except BaseException:
            try:
                part.unlink()
            except OSError:
                pass
            raise

    def entries(self) -> list[dict]:
        """ごみ箱の中身（新しい順）。1 件は消した 1 回分"""
        out = []
        if not self.root.is_dir():
            return out
        for box in sorted(self.root.iterdir(), reverse=True):
            m = self._manifest(box)
            if m is None:
                continue
            m["key"] = box.name
            out.append(m)
        return out

    def _manifest(self, box: Path) -> dict | None:
        """箱の目録。目録が無い・壊れている箱は、残っているファイルから作り直す（前は黙って飛ばし、中の絵が元の場所にも
        ごみ箱の画面にも出なかった）。元の場所は分からないので、保存先の既定の「ごみ箱から戻した絵」へ戻す"""
        try:
            m = json.loads((box / "manifest.json").read_text(encoding="utf-8"))
            if isinstance(m, dict) and all(isinstance(m.get(k), list) for k in ("files", "images")) and "when" in m and "label" in m:
                return m
        except (OSError, ValueError):
            pass
        try:
            left = sorted(f for f in box.iterdir() if f.is_file() and not f.name.startswith("manifest.json"))
            made = time.localtime(box.stat().st_mtime)
        except OSError:
            return None
        if not left:
            return None
        from atelier.files import storage
        home = storage.default_dir() / "ごみ箱から戻した絵"
        files = [{"from": str(home / re.sub(r"^\d{3}-", "", f.name)), "stored": f.name} for f in left]
        return {"records": [], "when": time.strftime("%Y-%m-%d %H:%M", made), "label": left[0].name, "library": [], "files": files,
                "images": [f["from"] for f in files if f["from"].lower().endswith(storage.IMAGES)]}

    def restore(self, key: str) -> dict | None:
        """元の場所へ戻す。元の場所に同じ名前の物が既にあれば上書きせず、名前に「-戻し」を付けて戻す。
        戻した記録（manifest。images は戻した先の場所、missing は実物が箱に無くて戻せなかった物の元の場所）を返す。
        戻せなかった絵の記録はライブラリーへ返さず、手がかりとして箱に残す"""
        box = self.root / key
        m = self._manifest(box)
        if m is None:
            return None
        from atelier.ai.finishers import record_dir
        renamed, tags, missing = {}, {}, []
        for f in m["files"]:
            src, dst = box / f["stored"], Path(f["from"])
            if not src.exists():
                missing.append(f)
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            if os.path.lexists(dst):
                group = (dst.parent, dst.name.partition(".")[0])
                if group not in tags:   # 絵と付属は同じ名前で戻す。先に移した物で空き具合が変わる前に 1 度だけ決める
                    tags[group] = _free_tag(dst, box, m, record_dir)
                renamed[str(dst)] = str(_with_tag(dst, tags[group]))
                dst = Path(renamed[str(dst)])
            shutil.move(str(src), dst)
        for r in m.get("records", []):
            src, dst = box / r["stored"], record_dir(renamed.get(r["image"], r["image"]))
            if src.is_dir():
                if dst.exists():
                    shutil.rmtree(dst, ignore_errors=True)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), dst)
        lost = {f["from"] for f in missing}
        m["missing"] = [p for p in m["images"] if p in lost]
        rows = [it for it in m.get("library", []) if it.get("path") in lost]
        m["images"] = [renamed.get(p, p) for p in m["images"] if p not in lost]
        m["library"] = [it for it in m.get("library", []) if it.get("path") not in lost]
        for it in m["library"]:
            it["path"] = renamed.get(it.get("path", ""), it.get("path", ""))
        if m["missing"]:
            self._write_manifest(box, m["missing"], m["label"], [(None, None, f) for f in missing], rows)
        else:
            shutil.rmtree(box, ignore_errors=True)
        return m

    def purge(self, key: str | None = None):
        """本当に消す。key が無ければごみ箱を空にする"""
        if key is None:
            shutil.rmtree(self.root, ignore_errors=True)
        else:
            shutil.rmtree(self.root / key, ignore_errors=True)


def confirm(parent, title: str, text: str) -> bool:
    from PySide6.QtWidgets import QMessageBox
    return QMessageBox.question(parent, title, text) == QMessageBox.Yes


def open_dialog(w):
    """ごみ箱の画面。消した 1 回分ずつ並べ、選んで「戻す」か「本当に消す」。「空にする」は確かめてから消す"""
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QIcon, QPixmap
    from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem,
                                   QPushButton, QVBoxLayout)
    dlg = QDialog(w)
    dlg.setWindowTitle("ごみ箱")
    lay = QVBoxLayout(dlg)
    note = QLabel()
    note.setWordWrap(True)
    lay.addWidget(note)
    view = QListWidget()
    view.setViewMode(QListView.IconMode)
    view.setIconSize(QSize(88, 120))
    view.setGridSize(QSize(100, 150))
    view.setResizeMode(QListView.Adjust)
    view.setMovement(QListView.Static)
    view.setSelectionMode(QListWidget.ExtendedSelection)
    lay.addWidget(view, 1)

    def fill():
        view.clear()
        rows = w.trash.entries()
        note.setText("消した絵はここに残ります。選んで「戻す」で元の場所に戻します。" if rows else "ごみ箱は空です。")
        for m in rows:
            box = w.trash.root / m["key"]
            first = next((f for f in m["files"] if f["stored"].lower().endswith((".png", ".jpg", ".jpeg", ".webp"))), None)
            item = QListWidgetItem(m["when"][5:])
            if first:
                pm = QPixmap(str(box / first["stored"]))
                if not pm.isNull():
                    item.setIcon(QIcon(pm.scaled(176, 240, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
            item.setToolTip(f"{m['when']} に消した {Path(m['images'][0]).name if m['images'] else m['label']}"
                            + (f" ほか {len(m['images']) - 1} 枚" if len(m["images"]) > 1 else ""))
            item.setData(Qt.UserRole, m["key"])
            view.addItem(item)
        empty.setEnabled(bool(rows))

    def chosen():
        return [it.data(Qt.UserRole) for it in view.selectedItems()]

    def back():
        for key in chosen():
            w.restore_trash(key)
        fill()

    def really(keys):
        if not keys:
            return
        if confirm(dlg, "本当に消す", f"{len(keys)} 件を本当に消します。戻せません。"):
            for k in keys:
                w.trash.purge(k)
            fill()

    row = QHBoxLayout()
    restore = QPushButton("戻す")
    restore.setToolTip("選んだ絵を、消す前の場所と一覧に戻します")
    restore.clicked.connect(back)
    gone = QPushButton("本当に消す…")
    gone.setToolTip("選んだ絵をごみ箱からも消します（戻せません）")
    gone.clicked.connect(lambda: really(chosen()))
    empty = QPushButton("空にする…")
    empty.setToolTip("ごみ箱の絵を全部消します（戻せません）")
    empty.clicked.connect(lambda: really([m["key"] for m in w.trash.entries()]))
    for b in (restore, gone, empty):
        row.addWidget(b)
    row.addStretch()
    close = QDialogButtonBox(QDialogButtonBox.Close)
    close.rejected.connect(dlg.reject)
    row.addWidget(close)
    lay.addLayout(row)
    view.itemDoubleClicked.connect(lambda _it: back())

    def picked():
        # 選ぶ前は押しても何も起きなかったので、選ぶまで押せない形にする（理由はツールチップ）
        on = bool(view.selectedItems())
        restore.setEnabled(on)
        gone.setEnabled(on)
        restore.setToolTip("選んだ絵を、消す前の場所と一覧に戻します" if on else "戻す絵を一覧から選ぶと押せます")
        gone.setToolTip("選んだ絵をごみ箱からも消します（戻せません）" if on else "消す絵を一覧から選ぶと押せます")
    view.itemSelectionChanged.connect(picked)
    fill()
    picked()
    dlg.resize(560, 420)
    dlg.fill = fill   # 開いたまま別の所で消したときに並べ直す
    w._trash_dialog = dlg
    dlg.open()
    return dlg
