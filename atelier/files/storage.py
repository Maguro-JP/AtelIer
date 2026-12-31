"""描いた絵の保存先を 1 か所で持ち、保存・一覧・引っ越しをここに通す。

- 既定の保存先は OS の既定のピクチャ（Qt の PicturesLocation。Windows では既知のフォルダーの「ピクチャ」で、
  OneDrive や利用者が場所を移した物もそのまま返る）の下の AtelIer。ドライブや道を決め打ちしない
- 完成の絵も未完成の絵も同じ保存先に 1 枚 1 ファイルで置く。未完成は PNG に埋めた頼みの欄に印（unfinished）を付ける。
  前は未完成を別の置き場（未完成のフォルダーや別の索引）に分けたため、一覧が 2 つに割れ、置き場が散らばった
- ライブラリーの一覧は保存先のファイルを正とする。索引に無いファイルも拾い、ファイルの無い行は索引から外す
- 保存先を移すときは、写す → 中身を比べる → 元を消す、の順にする。途中で失敗しても元の絵は残る。
  写しかけのファイル（.atelier-part）は失敗したらその場で消し、次の引っ越しの前にも掃除する
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import uuid
from io import BytesIO
from pathlib import Path

FOLDER = "AtelIer"
IMAGES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
MEDIA = IMAGES + (".mp4", ".webm")   # 引っ越しで運ぶ物（タイムラプスの動画も保存先に書く）
PART = ".atelier-part"               # 写しかけの印。残っていたら掃除する
LEFTOVER = (PART, ".part")           # 前の版の埋め直し（finishers.embed）が残しうる書きかけも掃除の対象にする
UNFINISHED = "unfinished"            # PNG に埋めた頼みの欄の、未完成の印
PREVIOUS = "storage/previous_dirs"   # 移さなかった前の保存先（QSettings のキー）
LEGACY_UNFINISHED = "未完成"         # 前の版が未完成の絵だけを分けて置いたフォルダー


# ---- 場所 ----
def pictures_dir() -> Path:
    """OS の既定のピクチャ。取れないときはホーム（どちらも OS が返す場所で、道は決め打ちしない）"""
    from PySide6.QtCore import QStandardPaths
    loc = QStandardPaths.writableLocation(QStandardPaths.PicturesLocation)
    if loc:
        return Path(loc)
    home = QStandardPaths.writableLocation(QStandardPaths.HomeLocation)
    return Path(home) if home else Path.home()


def default_dir() -> Path:
    """描いた絵の保存先の既定"""
    return pictures_dir() / FOLDER


def _key(path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def same(a, b) -> bool:
    return _key(a) == _key(b)


def under(path, root) -> bool:
    p, r = _key(path), _key(root).rstrip(os.sep)
    return p == r or p.startswith(r + os.sep)


def _hidden(rel: Path) -> bool:
    """アプリの置き場（.stages、.trash など . で始まる物）か"""
    return any(part.startswith(".") for part in rel.parts)


def walk(root, exts=IMAGES):
    """保存先の絵を順に返す。. で始まるディレクトリ（工程の作業・ごみ箱）と写しかけは見ない"""
    root = Path(root)
    if not root.is_dir():
        return
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            if name.startswith(".") or name.endswith(LEFTOVER):
                continue
            if Path(name).suffix.lower() in exts:
                yield Path(dirpath) / name


def sweep(root) -> int:
    """保存先に残った写しかけ・書きかけを消す。消した数を返す"""
    root = Path(root)
    n = 0
    if not root.is_dir():
        return 0
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            if name.endswith(LEFTOVER):
                try:
                    (Path(dirpath) / name).unlink()
                    n += 1
                except OSError:
                    pass
    return n


# ---- 保存 ----
def plus_defects(meta) -> list[str]:
    from atelier.files.library import plus_defects as defects
    return defects(meta)


def save_png(image, folder, stem: str, meta: dict | None = None, *, unfinished: bool = False) -> Path:
    """絵を 1 枚の PNG として保存先に書く。頼み・設定は PNG の文字の欄に埋め、隣にほかのファイルを作らない。
    同じ名前があれば -2、-3 と番号を足し、前の絵は開きも書き換えもしない。未完成は欄に印を付ける"""
    from PIL import PngImagePlugin
    from atelier.ai.finishers import KEY
    meta = dict(meta or {})
    if unfinished or plus_defects(meta):
        meta[UNFINISHED] = True
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    info = PngImagePlugin.PngInfo()
    info.add_itxt(KEY, json.dumps(meta, ensure_ascii=False, default=str))
    encoded = BytesIO()   # 先に絵を作り、名前を取ってから一度に書く（書けなければ取った名前を消す）
    image.save(encoded, format="PNG", pnginfo=info)
    with encoded.getbuffer() as png:
        for n in range(1, 10001):
            target = folder / (f"{stem}.png" if n == 1 else f"{stem}-{n}.png")
            if os.path.lexists(target):
                continue
            # 別の名前に書き終えてから、絵の名前にする。直接書くと、書いている間に落ちたとき、壊れた PNG が作品として残った
            part = target.with_name(f"{target.name}.{uuid.uuid4().hex[:8]}{PART}")
            try:
                with part.open("xb") as out:
                    out.write(png)
                _name_new(part, target)
            except FileExistsError:
                continue   # 書いている間に、同じ名前の絵が出来た
            finally:
                part.unlink(missing_ok=True)
            return target
    raise FileExistsError(f"絵を保存する新しい名前が見つかりません: {folder / stem}")


def _name_new(part: Path, target: Path) -> None:
    """書き終えた part に target の名前を付ける。target が既にあれば FileExistsError（前の絵は上書きしない）"""
    if os.name == "nt":
        os.rename(part, target)   # Windows の rename は、先に同じ名前があると失敗する
        return
    try:
        os.link(part, target)     # ほかの OS の rename は黙って上書きするので、名前を足す形で付ける
    except FileExistsError:
        raise
    except OSError:               # 名前を足せない置き場（FAT など）は、空の名前を取ってから置き換える
        target.open("xb").close()
        try:
            os.replace(part, target)
        except BaseException:
            target.unlink(missing_ok=True)
            raise


def day_folder(root) -> Path:
    return Path(root) / time.strftime("%Y-%m-%d")


def is_unfinished(path, meta: dict | None = None) -> bool:
    """未完成の絵か。新しい絵は欄の印で、前の版の絵は置き場と名前で見分ける"""
    p = Path(path)
    if meta is None:
        from atelier.ai.finishers import embedded
        meta = embedded(p) if p.suffix.lower() == ".png" else {}
    if meta.get(UNFINISHED) is True or plus_defects(meta):
        return True
    return p.parent.name == LEGACY_UNFINISHED or "-未完成-" in p.name or p.name.startswith("memory-stop-partial")


# ---- 引っ越し ----
def _sidecars(path: Path) -> list[Path]:
    """前の版が絵の隣に書いた頼みの .json と部位分けの .parts.png。絵と一緒に運ぶ"""
    out = []
    # レイヤーの作業ファイル（a.atelier。atelier/files/project_file.py の beside）も運ぶ。運ばないと移した先で合成の絵だけになる
    for extra in (path.with_suffix(".json"), path.with_name(path.stem + ".parts.png"), path.with_suffix(".atelier")):
        if extra.is_file() and extra != path:
            out.append(extra)
    return out


def _plan_groups(sources, loose, dst) -> list[tuple[Path, Path, list[tuple[Path, Path]]]]:
    """移す組を、絵と付属ファイル（_sidecars）の 1 組ずつで並べる。付属ファイルは絵の名前に付いて行く"""
    dst = Path(dst)
    groups: list[tuple[Path, Path, list[tuple[Path, Path]]]] = []
    seen: set[str] = set()

    def owned(src: Path) -> bool:
        # a.parts.png は絵の a.png の付属。並びで先に来ても、ひとりの絵として運ばない（名前が絵から離れる）
        return src.name.endswith(".parts.png") and src.with_name(src.name[:-len(".parts.png")] + ".png").is_file()

    def add(src: Path, target: Path, inside: bool = False):
        k = _key(src)
        if k in seen or (under(src, dst) and not inside) or not src.is_file() or owned(src):
            return
        seen.add(k)
        extras = []
        for extra in _sidecars(src):
            ek = _key(extra)
            if ek in seen or (under(extra, dst) and not inside):
                continue
            seen.add(ek)
            extras.append((extra, target.parent / extra.name))
        groups.append((src, target, extras))

    for root in sources:
        root = Path(root)
        if not root.is_dir() or same(root, dst):
            continue
        inside = under(root, dst)
        for f in walk(root, MEDIA):
            rel = f.relative_to(root)
            if root.name == LEGACY_UNFINISHED:
                rel = Path(rel.name)   # 前の版の未完成のフォルダーの絵は、保存先の直下へ出す（別の置き場を作り直さない）
            elif rel.parts[0] == LEGACY_UNFINISHED and len(rel.parts) > 1:
                rel = Path(*rel.parts[1:])
            add(f, dst / rel, inside)
    for f in loose:
        f = Path(f)
        add(f, dst / f.name)
    return groups


def plan(sources, loose, dst) -> list[tuple[Path, Path]]:
    """移す組（元、先）を並べる。sources はディレクトリごと（中の並びを保って移す）、loose は 1 枚ずつ（先の直下へ）。
    先の中にある物と、. で始まるアプリの置き場は運ばない"""
    pairs: list[tuple[Path, Path]] = []
    for src, target, extras in _plan_groups(sources, loose, dst):
        pairs.append((src, target))
        pairs.extend(extras)
    return pairs


def _renamed(extra: Path, old_stem: str, new_stem: str) -> Path:
    """付属ファイルの名前を、絵の新しい名前に合わせる（a.atelier → a-2.atelier）"""
    return extra.with_name(new_stem + extra.name[len(old_stem):])


def _free_group(target: Path, extras: list[Path]) -> Path:
    """絵と付属ファイルのどれもふさがっていない名前を、組で選ぶ。
    絵だけを a-2.png にすると、作業の a.atelier が先にいた別の a.png に紐付く"""
    stem = target.stem
    for n in range(1, 10001):
        new_stem = stem if n == 1 else f"{stem}-{n}"
        cand = target.with_name(new_stem + target.suffix)
        if not cand.exists() and not any(_renamed(e, stem, new_stem).exists() for e in extras):
            return cand
    raise FileExistsError(f"移す先の名前が見つかりません: {target}")


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _free(target: Path) -> Path:
    if not target.exists():
        return target
    for n in range(2, 10001):
        cand = target.with_name(f"{target.stem}-{n}{target.suffix}")
        if not cand.exists():
            return cand
    raise FileExistsError(f"移す先の名前が見つかりません: {target}")


def move_one(src: Path, target: Path, on_copied=None) -> Path:
    """1 つを移す。写す → 比べる → 元を消す。写しが元と違えば写しを消して元を残す（絵は失わない）。
    on_copied(元, 先) は、元を消す直前に呼ぶ。元を消せなければ、絵は元の場所のままなので (先, 元) でもう一度呼ぶ"""
    target.parent.mkdir(parents=True, exist_ok=True)
    target = _free(target)
    part = target.with_name(target.name + PART)
    want = _digest(src)
    try:
        shutil.copy2(src, part)
        if _digest(part) != want:
            raise OSError(f"写した中身が元と違います: {src}")
        if target.exists():   # 写している間に同じ名前ができた
            target = _free(target)
        os.replace(part, target)
        if _digest(target) != want:
            target.unlink(missing_ok=True)
            raise OSError(f"写した中身が元と違います: {src}")
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    if on_copied:
        on_copied(src, target)
    try:
        src.unlink()
    except OSError:
        if on_copied:
            on_copied(target, src)
        raise
    return target


def _prune(root: Path):
    """移して空になったディレクトリを片付ける（根と . で始まる物は残す）"""
    if not root.is_dir():
        return
    for dirpath, dirs, _files in os.walk(root, topdown=False):
        d = Path(dirpath)
        if d == root or _hidden(d.relative_to(root)):
            continue
        try:
            d.rmdir()   # 空でなければ失敗するだけ
        except OSError:
            pass


def move(sources, loose, dst, on_step=None, on_copied=None) -> dict:
    """前の保存先の絵を新しい保存先へ全部移す。返すのは moved（元 → 先の対応）と failed（元、理由）。
    失敗した物は元の場所に残る。on_copied は move_one に渡す（途中で止まっても、移し終えた分が分かるように控える口）"""
    dst = Path(dst)
    dst.mkdir(parents=True, exist_ok=True)
    sweep(dst)
    groups = _plan_groups(sources, loose, dst)
    total = sum(1 + len(extras) for _src, _target, extras in groups)
    moved: dict[str, str] = {}
    failed: list[tuple[str, str]] = []
    done = 0

    def one(src: Path, target: Path) -> Path | None:
        nonlocal done
        out = None
        try:
            out = move_one(src, target, on_copied)
            moved[str(src)] = str(out)
        except OSError as e:
            failed.append((str(src), str(e)))
        done += 1
        if on_step:
            on_step(done, total)
        return out

    for src, target, extras in groups:
        stem = target.stem
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target = _free_group(target, [t for _e, t in extras])
        except OSError:
            pass   # 名前を選べなければ move_one が理由を返す
        out = one(src, target)
        new_stem = (out or target).stem   # 写している間に名前が変わっても、付属ファイルは絵の名前に合わせる
        for extra, extra_target in extras:
            one(extra, _renamed(extra_target, stem, new_stem))
    for root in sources:
        root = Path(root)
        if root.is_dir() and not same(root, dst):
            sweep(root)
            _prune(root)
            if root.name == LEGACY_UNFINISHED:
                try:
                    root.rmdir()
                except OSError:
                    pass
    return {"moved": moved, "failed": failed, "total": total}


# ---- 前の保存先の記録 ----
def previous_dirs(store) -> list[Path]:
    raw = store.value(PREVIOUS, []) or []
    if isinstance(raw, str):
        raw = [raw]
    return [Path(p) for p in dict.fromkeys(str(p) for p in raw if p)]


def remember(store, old) -> None:
    """移さなかった前の保存先を覚える（あとでメニューの「前の保存先の絵を移す」で拾う）"""
    have = [str(p) for p in previous_dirs(store)]
    if str(old) and not any(same(old, p) for p in have):
        have.append(str(old))
    store.setValue(PREVIOUS, have)


def forget(store, dirs) -> None:
    keep = [str(p) for p in previous_dirs(store) if not any(same(p, d) for d in dirs)]
    store.setValue(PREVIOUS, keep)


def has_media(root) -> bool:
    return next(iter(walk(root, MEDIA)), None) is not None


def legacy_dirs() -> list[Path]:
    """前の版の既定の保存先。今の既定（ピクチャの下）と、ピクチャの場所を OS に聞かなかった版の既定"""
    return [default_dir(), Path.home() / "Pictures" / FOLDER]


def scattered(store, current, library=None, legacy=None) -> tuple[list[Path], list[Path]]:
    """今の保存先の外に散らばった絵を拾う。（ディレクトリの並び、1 枚ずつの並び）を返す。
    ディレクトリは、移さなかった前の保存先・既定の保存先・前の版の未完成のフォルダー。
    1 枚ずつは、ライブラリーの索引の作品の行で、今の保存先の外にあるファイル（資料の写しとアプリの置き場は除く）"""
    current = Path(current)
    if legacy is None:
        legacy = legacy_dirs()
    dirs: list[Path] = []
    for d in [*previous_dirs(store), *legacy, current / LEGACY_UNFINISHED]:
        d = Path(d)
        if same(d, current) or any(same(d, x) for x in dirs) or under(current, d):
            continue   # 今の保存先そのものと、今の保存先を中に含む所（ピクチャ全体など）は丸ごと運ばない
        if d.is_dir() and has_media(d):
            dirs.append(d)
    loose: list[Path] = []
    if library is not None:
        docs = Path(library.root) / "docs"
        for row in library.items:
            if row.get("kind") not in ("work", "unfinished"):
                continue
            p = Path(row.get("path") or "")
            if not p.is_file() or under(p, current) or under(p, docs) or any(under(p, d) for d in dirs):
                continue
            if any(part.startswith(".") for part in p.parts[1:]):
                continue
            loose.append(p)
    return dirs, loose
