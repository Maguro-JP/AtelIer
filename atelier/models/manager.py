"""模型の管理。目録の絵の模型を全部並べ、絞り込みと並べ替え、取得・使う・削除・更新と、Hugging Face の名前で足す入口を持つ。

行に出すのは、名前・点（1 つの数）・大きさ・取得済みか・得意なこと（1 行）だけにする。詳しいこと（商用の可否など）はカーソルを
合わせたときのツールチップにまとめる（tip / words_tip）。道・型番・Hugging Face の名前・世代の名前は利用者に要らないので出さない。
模型を選ぶ入口はこの画面の 1 か所だけ（設定の窓には出さない）。言葉の模型の「使う」「使わない」もここで選び、選んだ物は覚えて
起動のたびに聞かない（words_chosen）。
点は利用者が付けた点があればそれ、無ければ目録の点（ratings）。既定の並びは点の高い順。
絞り込みに合う物だけを出し、その中で手元にある模型と ★（お気に入り）を先にする。非表示にした物は「非表示にした模型」にだけ出す。
ボタンが増えて並びが混まないように、まれにしか使わない操作（点・タグ・削除、ディレクトリ）はドロップダウンにまとめる。
まだ確かめていない模型も取って使えるが、「未確認」と書いて分ける。
消すのは、利用者がこの画面で選んで確かめたときだけ。使っている模型は消せない。
"""
from __future__ import annotations

import json
import re
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox,
                               QProgressBar, QPushButton, QToolButton, QVBoxLayout, QWidget)

from atelier.models.catalog import FILTERS, HIDDEN, SORTS, WORDS, ImageModel, catalog_images, family, fits, listed, machine, pick, verified_words
from atelier.files.paths import GGUF, HUB, OWN_LLM
from atelier.models.first_setup import AUTO, Fetcher, folder_gb


@dataclass
class Item:
    kind: str        # "image"（取得済みの絵の模型）、"partial"（途中まで取った絵の模型）、"manual"、"words"
    name: str
    path: Path
    gb: float
    key: str         # 設定に書く値（絵は repo、言葉は道）


_WEIGHT_SUFFIXES = (".safetensors", ".bin", ".gguf", ".pt")
_SHARD_INDEX = re.compile(r"\.index(\.[^.]+)?\.json$")   # model.safetensors.index.json、…index.fp16.json、pytorch_model.bin.index.json


def _model_index(snap: Path) -> dict | None:
    try:
        index = json.loads((snap / "model_index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return index if isinstance(index, dict) else None


def _part_ready(d: Path) -> bool:
    """部品のフォルダーに、読める重みがそろっているか。
    分けて配られた重み（model-00001-of-00003.safetensors など）は、目録（*.index.json の weight_map）に挙がったファイルが
    全部あって初めてそろう。重みのファイルが 1 つでもあればそろったと見ると、1 つ目の分けた重みだけが来た途中の取得に「使う」が出た。
    fp16 と fp32 の両方の目録が置かれることがあるので、どれか 1 つの目録がそろうか、目録に無い 1 つの重みがあればそろったと見る"""
    if not d.is_dir():
        return False
    names = {f.name for f in d.iterdir()}
    shards: set[str] = set()
    for name in names:
        if not _SHARD_INDEX.search(name):
            continue
        try:
            want = set((json.loads((d / name).read_text(encoding="utf-8")).get("weight_map") or {}).values())
        except (OSError, ValueError, AttributeError):
            continue
        if want and want <= names:
            return True
        shards |= want
    return any(Path(n).suffix in _WEIGHT_SUFFIXES and n not in shards for n in names)


def _weights_ready(snap: Path) -> bool:
    """snapshot の diffusers の模型が、model_index.json の重みの要る部品の全部に重みを持つか。
    取得は小さい設定（model_index.json、部品の config.json、tokenizer、分けた重みの目録）が先にそろい、重みは後から来る。
    model_index.json があるだけで手元にあると数えると、途中で切れた取得に「使う」が出て描けず、続きから取る「取る」も消えた"""
    from atelier.models.first_setup import parts
    index = _model_index(snap)
    return index is not None and bool(parts(index)) and all(_part_ready(snap / k) for k in parts(index))


def _borrowed_ready(snap: Path, family_name: str) -> bool:
    """1 つのファイルの模型を読むのに元の模型から借りる物（single_base_files）が、snapshot にそろっているか。
    部品ごとの設定は全部の部品に要り、重みは借りる型に部品のフォルダーが入っている物（新しい世代の言葉の部品・VAE）だけに要る。
    借りる物の取得が切れても 1 つのファイルがあるだけで取得済みに並べると、「使う」を押しても読めなかった"""
    from atelier.models.catalog import single_base_files
    from atelier.models.first_setup import parts
    index = _model_index(snap)
    if index is None:
        return False
    for k, v in index.items():
        if k.startswith("_") or not isinstance(v, (list, tuple)) or len(v) < 2 or v[1] is None:
            continue
        d = snap / k
        if not d.is_dir() or not any(f.suffix == ".json" for f in d.iterdir()):
            return False
    patterns = single_base_files(family_name).get("allow_patterns", [])
    return all(_part_ready(snap / k) for k in parts(index) if f"{k}/*" in patterns)


def _hub_dir(repo: str) -> Path:
    return HUB / ("models--" + repo.replace("/", "--"))


def installed() -> list[Item]:
    """手元にある模型。絵を描く模型（部品の重みと、1 つのファイルの模型なら借りる物までそろった物）と .gguf。部品（ラフ用など）は出さない。
    取得が途中で切れた物は "partial" として返す。取得済みには数えないが、続きから取る・取った分を消すために一覧には出す"""
    from atelier.models.catalog import SINGLE_BASE
    items: list[Item] = []
    catalog = catalog_images()
    names = {m.repo: m.name for m in catalog}
    singles = [m for m in catalog if m.file]
    # 手元の 1 つのファイルの模型が設定を借りている元の模型。借りた設定は重みが無くてもその模型の一部なので、別の途中の模型として並べない
    # （並べると消せてしまい、消すと借りていた模型が読めなくなる）
    borrowed = {SINGLE_BASE[m.family] for m in singles if m.family in SINGLE_BASE
                and any(s.joinpath(m.file).exists() for s in _hub_dir(m.hub).glob("snapshots/*"))}
    if HUB.is_dir():
        for d in sorted(HUB.glob("models--*")):
            repo = d.name[len("models--"):].replace("--", "/")
            snaps = list(d.glob("snapshots/*"))
            if any(_weights_ready(s) for s in snaps):
                items.append(Item("image", names.get(repo, repo.split("/")[-1]), d, folder_gb(d), repo))
            elif repo not in borrowed and any(s.joinpath("model_index.json").exists() for s in snaps):
                items.append(Item("partial", names.get(repo, repo.split("/")[-1]), d, folder_gb(d), repo))
            for m in (m for m in singles if m.hub == repo):   # 1 つのファイルで置かれた模型
                if any(s.joinpath(m.file).exists() for s in snaps):
                    base = SINGLE_BASE.get(m.family)
                    ready = not base or any(_borrowed_ready(s, m.family) for s in _hub_dir(base).glob("snapshots/*"))
                    items.append(Item("image" if ready else "partial", m.name, d, folder_gb(d), m.repo))
    from atelier.models.catalog import manual_images
    for m in manual_images():
        items.append(Item("manual", m.name, Path(m.repo), m.gb, m.repo))   # 手で置いた物は、置いた人が消す（ここでは消さない）
    files = {m.file: m.name for m in WORDS}
    seen = set()
    from atelier.files.paths import llm_dirs
    for d in [GGUF, OWN_LLM, *(x for x in llm_dirs() if x not in (GGUF, OWN_LLM))]:   # ほかのアプリの置き場の物も一覧に出す（使い回せるように）
        for f in sorted(d.glob("*.gguf")) if d.is_dir() else []:
            if f.is_symlink() or f.name in seen:
                continue
            seen.add(f.name)
            items.append(Item("words", files.get(f.name, f.stem), f, f.stat().st_size / 1e9, str(f)))
    return items


def _resume_model(it: Item) -> ImageModel:
    """目録に無い Hugging Face の置き場の途中の模型を、続きから取るための形。世代は置き場の model_index.json の部品の名前で見分け、
    新しい世代（DiT）は DiT の取り方にする（SD の取り方では transformer の重みと tokenizer の .model が取れない）"""
    from dataclasses import replace
    from atelier.models.catalog import DIT, NEW, family_from_class, image_model
    m = image_model(it.key)
    for snap in it.path.glob("snapshots/*"):
        index = _model_index(snap)
        fam = family_from_class(str(index.get("_class_name", ""))) if index is not None else "unknown"
        if fam != "unknown":
            return replace(m, family=fam, files=DIT if fam in NEW else m.files)
    return m


NO_WORDS_TIP = "言葉の模型を使いません。日本語の頼みは語の表で英語に直し、チャットは操作だけに答えます"


def license_gist(m) -> str:
    """ライセンスの要点（「商用可」「商用不可」など、括弧の前だけ）"""
    return (getattr(m, "commercial", "") or "札を確かめる").split("（")[0]


def tip(m: ImageModel, have: bool, pc: tuple[float, float] | None = None) -> str:
    """絵の模型のツールチップ。名前・評価の数 1 つ・得意な物・大きさ・取得済みか・ライセンスの要点。動かない PC のときだけそれも書く"""
    from atelier.models.ratings import rating_text
    lines = [m.name, f"評価: {rating_text(m)}",
             f"得意: {m.good}" if m.good else "", f"大きさ: {m.gb:.1f}GB", "取得済み" if have else "まだ取っていません",
             f"商用: {license_gist(m)}"]
    if pc is not None and fits(m, *pc) == "no":
        lines.append("この PC ではメモリが足りないので、退避して動かします（とても遅い）")
    return "\n".join(x for x in lines if x)


def words_tip(m, have: bool) -> str:
    """言葉の模型のツールチップ（m は WordsModel。目録に無い .gguf は名前と大きさだけ）"""
    lines = [m.name, f"評価: {m.score} 点" if getattr(m, "score", 0) else "", f"得意: {m.good}" if getattr(m, "good", "") else "",
             f"大きさ: {m.gb:.1f}GB", "取得済み" if have else "まだ取っていません"]
    return "\n".join(x for x in lines if x)


def words_chosen(settings) -> bool:
    """言葉の模型を利用者が選んだ（「使わない」を含む）か。選んだら起動のたびには聞かない"""
    store = getattr(settings, "store", None)
    value = store.value("words_chosen", 0) if store is not None else settings.get("words_chosen")
    return bool(int(value or 0))


def choose_words(settings, path: str):
    """言葉の模型を選んで覚える。空なら「使わない」"""
    settings.set("words_model", path)
    settings.set("words_chosen", 1)


def _remove_from_hub(d: Path, keep) -> None:
    """Hugging Face の置き場 d の snapshots から、keep（snapshot の中の相対の道）が偽の物だけを消す。
    中身は blobs にあり snapshots は別名で指すので、残す物が指していない blob も消す（消した模型の中身を残さない）"""
    blobs = (d / "blobs").resolve()
    kept, dropped = set(), set()
    for snap in d.glob("snapshots/*"):
        for p in sorted(snap.rglob("*"), reverse=True):   # 深い物から見て、空になったフォルダーも片付ける
            if p.is_dir() and not p.is_symlink():
                if not any(p.iterdir()):
                    p.rmdir()
                continue
            target = p.resolve() if p.is_symlink() else None
            if keep(p.relative_to(snap).as_posix()):
                kept.add(target)
            else:
                dropped.add(target)
                p.unlink()
        if not any(snap.iterdir()):
            snap.rmdir()
    for b in dropped - kept:
        if b is not None and b.parent == blobs and b.exists():
            b.unlink()


def delete(item: Item):
    """模型を消す。共有の置き場（と前の版の置き場）の中の物だけを消す"""
    hub_item = item.kind in ("image", "partial")   # 途中まで取った物も同じ置き場の物（同じ置き場の取得済みの模型を巻き込まない）
    root = HUB if hub_item else item.path.parent
    if root not in (HUB, GGUF, OWN_LLM) or not item.path.resolve().is_relative_to(root.resolve()):
        raise ValueError("置き場の外の物は消しません")
    if hub_item and item.path.is_dir():
        # 同じ Hugging Face の置き場に、diffusers の形の模型と 1 つのファイルの模型が並ぶことがある（目録の Animagine XL 4.0 と Opt）。
        # 置き場ごと消すと、選んでいない模型まで消えた。ほかの模型が置き場にあるときは、選んだ模型のファイルだけを消す
        repo = item.path.name[len("models--"):].replace("--", "/")
        snaps = list(item.path.glob("snapshots/*"))
        singles = {m.file for m in catalog_images() if m.file and m.hub == repo}
        present = {f for f in singles if any(s.joinpath(f).exists() for s in snaps)}
        has_full = any(s.joinpath("model_index.json").exists() for s in snaps)
        mine = item.key[len(repo) + 1:] if item.key.startswith(repo + "/") else ""   # 1 つのファイルの模型なら、そのファイル名
        if mine:
            if has_full or present - {mine}:
                _remove_from_hub(item.path, lambda rel: rel != mine)
                return
        elif present:
            _remove_from_hub(item.path, lambda rel: rel in present)
            return
    if item.path.is_dir():
        shutil.rmtree(item.path)
    else:
        item.path.unlink()


class ModelManager(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("模型の管理")
        self.setMinimumWidth(520)
        self.body = QVBoxLayout(self)
        tools = QHBoxLayout()
        self.filter = QComboBox()
        self.filter.addItems(list(FILTERS))
        self.filter.setToolTip("出す模型を絞ります。未確認の模型も取って使えます")
        self.sort = QComboBox()
        self.sort.addItems(list(SORTS))
        self.sort.setToolTip("並べ方")
        self.filter.currentTextChanged.connect(self.refresh)
        self.sort.currentTextChanged.connect(self.refresh)
        # タグはいくつでも選べるドロップダウン。選んだタグを全部持つ模型だけを出す
        self.tag_button = QToolButton()
        self.tag_button.setText("タグ")
        self.tag_button.setPopupMode(QToolButton.InstantPopup)
        self.tag_button.setToolTip("好みのタグで絞ります（いくつでも選べます）。自分のタグは各模型の「…」から足せます")
        self.tag_menu = QMenu(self.tag_button)
        self.tag_menu.aboutToShow.connect(self._fill_tags)
        self.tag_button.setMenu(self.tag_menu)
        self.chosen_tags: list[str] = []
        tools.addWidget(self.filter)
        tools.addWidget(self.sort)
        tools.addWidget(self.tag_button)
        tools.addStretch()
        self.body.addLayout(tools)
        # 模型が多いので、並びだけを窓の中で流す（窓が画面より縦に長くならないように）
        from PySide6.QtWidgets import QScrollArea, QWidget as _W
        holder = _W()
        self.list = QVBoxLayout(holder)
        self.list.setContentsMargins(0, 0, 0, 0)
        box = QScrollArea()
        box.setWidget(holder)
        box.setWidgetResizable(True)
        box.setFrameShape(QScrollArea.NoFrame)
        self.body.addWidget(box, 1)
        self.resize(560, 600)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setVisible(False)
        self.status = QLabel("")
        self.status.setObjectName("cardMeta")
        self.body.addWidget(self.bar)
        self.body.addWidget(self.status)
        add = QHBoxLayout()
        self.hf_name = QLineEdit()
        self.hf_name.setPlaceholderText("持ち主/名前")
        self.hf_name.setToolTip("Hugging Face の模型の名前（例: cagliostrolab/animagine-xl-4.0）。取れるか、読める形かを確かめてから一覧に足します")
        self.hf_name.returnPressed.connect(self.add_by_name)
        self.add_button = QPushButton("Hugging Face の名前で足す")
        self.add_button.setToolTip("diffusers の形か、.safetensors が 1 つの模型を足せます。足した物は「未確認」として一覧に出ます")
        self.add_button.clicked.connect(self.add_by_name)
        add.addWidget(self.hf_name, 1)
        add.addWidget(self.add_button)
        self.body.addLayout(add)
        row = QHBoxLayout()
        # ディレクトリは 1 つのドロップダウンにまとめる（模型の置き場と、手で置く模型の置き場）
        self.folder_button = QToolButton()
        self.folder_button.setText("ディレクトリを開く")
        self.folder_button.setPopupMode(QToolButton.InstantPopup)
        self.folder_button.setToolTip("模型の置き場をエクスプローラーで開きます。無ければ作ってから開きます")
        folder_menu = QMenu(self.folder_button)
        folder_menu.setToolTipsVisible(True)
        from atelier.files.paths import LLM_HOME
        a = folder_menu.addAction("模型の置き場", lambda: self.open_dir(LLM_HOME))
        a.setToolTip("絵と言葉の模型を置く所。ほかの自作アプリと共有します")
        a = folder_menu.addAction("手で置く模型", self.open_manual_dir)
        a.setToolTip("ここに .safetensors か、model_index.json のあるディレクトリを置くと、一覧に出ます")
        a = folder_menu.addAction("模型の置き場を変える…", self.change_model_dir)
        a.setToolTip("絵と言葉の模型を置く所を変えます。次の起動から効きます。前の置き場の模型は動かしません")
        self.folder_button.setMenu(folder_menu)
        pick = QPushButton("ファイルを選んで使う…")
        pick.setToolTip("手元の絵の模型（.safetensors）を選んで、そのまま使います。ファイルは動かしません")
        pick.clicked.connect(self.pick_file)
        lora_button = QPushButton("LoRA…")
        lora_button.setToolTip("LoRA を手元のファイルか、Civitai・Hugging Face の URL から足します。描くときは AI の欄の「模型」で選びます")
        lora_button.clicked.connect(self.open_loras)
        self.lora_button = lora_button
        self.update_button = QPushButton("更新を確かめる")
        self.update_button.setToolTip("手元にある確かめ済みの模型に新しい版があれば取ります")
        self.update_button.clicked.connect(self.update_all)
        close = QPushButton("閉じる")
        close.clicked.connect(self.accept)
        row.addWidget(self.folder_button)
        row.addWidget(pick)
        row.addWidget(lora_button)
        row.addWidget(self.update_button)
        row.addStretch()
        row.addWidget(close)
        self.body.addLayout(row)
        self.fetcher = Fetcher()
        self.fetcher.progress.connect(lambda msg, pct: (self.status.setText(msg), self.bar.setValue(pct)), Qt.QueuedConnection)
        self.fetcher.finished.connect(self._fetched, Qt.QueuedConnection)
        if hasattr(parent, "watch_fetch"):   # 窓の右下の進みにも出す（この窓を閉じても進みが見える）
            parent.watch_fetch(self.fetcher)
        self.prober = Prober()
        self.prober.done.connect(self._probed, Qt.QueuedConnection)
        self.refresh()

    def open_loras(self):
        from atelier.panels.lora_dialog import LoraDialog
        from atelier.models.catalog import image_model
        try:
            fam = image_model(self.settings.get("image_model") or "").family
        except Exception:
            fam = ""
        self.lora_dialog = LoraDialog(self, fam)
        self.lora_dialog.exec()

    def in_use(self, item: Item) -> bool:
        key = self.settings.get("image_model" if item.kind == "image" else "words_model")
        if key in (AUTO, ""):
            return False
        return key == item.key if item.kind == "image" else Path(key).name == item.path.name

    def refresh(self):
        """絵の模型は目録の全部を絞り込みと並べ替えで出す。言葉の模型は手元の物と確かめ済みの物を出す"""
        while self.list.count():
            it = self.list.takeAt(0)
            if it.widget():
                it.widget().hide()   # 消えるまでの間、作り直した並びの上に前の部品が重なって見えないように
                it.widget().deleteLater()
        have = installed()
        mine = {it.key: it for it in have if it.kind == "image"}
        part = {it.key: it for it in have if it.kind == "partial"}   # 途中まで取った物。取得済みではないが、続きから取る・消す行を出す
        head = QLabel("絵の模型")
        head.setObjectName("dialogTitle")
        self.list.addWidget(head)
        hiding = self.filter.currentText() == HIDDEN
        if not hiding:   # おまかせも 1 つの選び方として出す（描くたびに手元の模型から頼みに合う物を選ぶ）
            auto = self.settings.get("image_model") == AUTO
            self.list.addWidget(self._row("おまかせ", "手元の模型から、頼みに合い点の高い物を描くたびに選びます",
                                          "使用中" if auto else "使う", None if auto else self.use_auto))
            self.list.addWidget(self._sets_row())
        catalog = catalog_images()
        # 一覧に出すのは、推奨に届いた物と手元の物と自分で足した物だけ（models.shown）。点の届かない物は見せない
        offer = catalog if hiding else listed(catalog, {*mine, *part})
        shown = pick(offer, self.filter.currentText(), self.sort.currentText(), self.chosen_tags, have=mine)
        known = {m.repo for m in catalog}
        # 目録に無い手元の物（前に取った物、手で置いた物）は、点やタグを持たないので「すべて」と「取得済み」でだけ出す。
        # 前はどの絞り込みでも出し、絞り込めたかが分からなかった
        if self.filter.currentText() in ("すべて", "取得済み") and not self.chosen_tags:
            for it in (it for it in mine.values() if it.key not in known):
                self.list.addWidget(self._row(it.name, f"{it.gb:.1f}GB・取得済み", *self._image_actions(it.key, it)))
            for it in (it for it in part.values() if it.key not in known and self.filter.currentText() == "すべて"):
                # 目録に無い途中の物（ほかのアプリが共有の置き場に取りかけた物など）。取得済みではないので「すべて」にだけ出す
                self.list.addWidget(self._row(it.name, f"{it.gb:.1f}GB・途中まで", "取る", lambda _=False, it=it: self.fetch(_resume_model(it)),
                                              "削除", lambda _=False, it=it: self.ask_delete(it)))
            for it in [x for x in have if x.kind == "manual"]:
                use = (lambda _=False, it=it: self.pick_file(it.key))
                self.list.addWidget(self._row(it.name, f"{it.gb:.1f}GB・手で置いた模型", "使用中" if self.settings.get("image_model") == it.key
                                              else "使う", None if self.settings.get("image_model") == it.key else use))
        for m in shown:
            self.list.addWidget(self._image_row(m, mine.get(m.repo), part.get(m.repo)))
        if not shown:
            self.list.addWidget(QLabel("ありません"))
        head = QLabel("言葉の模型")
        head.setObjectName("dialogTitle")
        self.list.addWidget(head)
        words = [it for it in have if it.kind == "words"]
        none = words_chosen(self.settings) and not self.settings.get("words_model")
        box = self._row("使わない", "", "使用中" if none else "使う", None if none else self.use_no_words)
        box.setToolTip(NO_WORDS_TIP)
        self.list.addWidget(box)
        known = {m.file: m for m in WORDS}
        for it in words:
            used = self.in_use(it)
            box = self._row(it.name, f"{it.gb:.1f}GB・取得済み", "使用中" if used else "使う",
                            None if used else (lambda _=False, it=it: self.use_words(it.key)),
                            "" if used else "削除", None if used else (lambda _=False, it=it: self.ask_delete(it)))
            m = known.get(it.path.name)
            box.setToolTip(words_tip(m, True) if m else words_tip(it, True))
            self.list.addWidget(box)
        names = {it.name for it in words}
        for m in verified_words():
            if m.name not in names:
                box = self._row(m.name, f"{m.gb:.1f}GB", "取る", lambda _=False, m=m: self.fetch(m))
                box.setToolTip(words_tip(m, False))
                self.list.addWidget(box)

    def use_words(self, path: str):
        choose_words(self.settings, path)
        self.status.setText(f"言葉の模型に {Path(path).stem} を使います。次からは聞きません")
        self._changed()

    def use_no_words(self):
        choose_words(self.settings, "")
        self.status.setText("言葉の模型を使いません。使うときはここで選びます")
        self._changed()

    def _image_actions(self, key: str, it: "Item | None", m: ImageModel | None = None, partial: "Item | None" = None):
        """ボタン（名前と働き）。取っていなければ「取る」、取ってあれば「使う」、使っている物は「使用中」。削除は「…」の中。
        途中まで取った物（partial）は、続きから取る「取る」と、取った分を消す「削除」の両方を出す"""
        if it is None:
            if partial is not None:
                return "取る", (lambda _=False, m=m: self.fetch(m)), "削除", (lambda _=False, it=partial: self.ask_delete(it))
            return "取る", (lambda _=False, m=m: self.fetch(m))
        if self.settings.get("image_model") == key:   # 使用中でも消せる（消す前にメモリから降ろす）
            return "使用中", None, "削除", (lambda _=False, it=it: self.ask_delete(it))
        return "使う", (lambda _=False, key=key, m=m: self.use(key, m)), "削除", (lambda _=False, it=it: self.ask_delete(it))

    def _more(self, m: ImageModel, actions: tuple) -> QMenu:
        """「…」のドロップダウン（行の右クリックでも同じ物）。自分の点、自分のタグ、非表示・ブロック（解除）、停止、削除"""
        from atelier.models.ratings import is_blocked, is_hidden
        menu = QMenu(self)
        menu.setToolTipsVisible(True)

        def add(label, fn, tip, enabled=True):
            a = menu.addAction(label, fn)
            a.setToolTip(tip)
            a.setEnabled(enabled)
            return a
        add("自分の点を付ける…", lambda m=m: self.ask_rating(m), "0〜100 の自分の点。目録の点より先に使います")
        add("自分のタグ…", lambda m=m: self.ask_tags(m), "好みで探すためのタグを足します")
        menu.addSeparator()
        blocked = is_blocked(m.repo)
        if blocked:
            add("ブロックを解除", lambda m=m: self.set_blocked(m, False), "おまかせ・推奨・AI のメニューに戻し、取れるようにします")
        else:
            if is_hidden(m.repo):
                add("表示に戻す", lambda m=m: self.set_hidden(m, False), "一覧と推奨に戻します")
            else:
                add("非表示にする", lambda m=m: self.set_hidden(m, True),
                    "一覧と推奨に出しません。取ってある物は「非表示にした模型」の絞り込みで出せます")
            add("ブロックする", lambda m=m: self.set_blocked(m, True),
                "非表示に加えて、おまかせ・推奨・AI のメニューのどこからも選ばず、取りにも行きません")
        menu.addSeparator()
        w = self.parent()
        mine = getattr(getattr(getattr(w, "studio", None), "painter", None), "model", None) == m.repo
        add("描いている処理を止める", self.stop_drawing, "いま描いている処理を止めます。途中の絵は捨て、キャンバスは元のままです",
            bool(mine and getattr(w, "drawing", lambda: False)()))
        add("メモリから降ろす", lambda m=m: self.unload(m), "読み込んだこの模型をメモリから降ろします。次に描くときに読み直します",
            bool(mine and w.studio.painter.loaded()))
        if len(actions) > 2 and actions[3] is not None:   # 非表示・ブロックした模型も、表示に戻さずにそのまま消せる
            menu.addSeparator()
            menu.addAction(actions[2], actions[3])
        return menu

    def set_hidden(self, m: ImageModel, on: bool):
        from atelier.models.ratings import set_hidden
        set_hidden(m.repo, on)
        self.status.setText(f"{m.name} を" + ("非表示にしました。「非表示にした模型」の絞り込みから戻せます" if on else "表示に戻しました"))
        self.refresh()

    def set_blocked(self, m: ImageModel, on: bool):
        from atelier.models.ratings import set_blocked
        from atelier.models.first_setup import AUTO
        if on and self.settings.get("image_model") == m.repo:   # 使っている模型をブロックしたら、おまかせに戻す
            self.settings.set("image_model", AUTO)
        set_blocked(m.repo, on)
        self.status.setText(f"{m.name} を" + ("ブロックしました。「非表示にした模型」の絞り込みから解除できます" if on else "ブロックを解除しました"))
        self.refresh()

    def stop_drawing(self):
        w = self.parent()
        if hasattr(w, "stop"):
            w.stop()
            self.status.setText("止めています。途中の絵は捨て、キャンバスは元のままです")

    def unload(self, m: ImageModel):
        w = self.parent()
        if hasattr(w, "unload_model"):
            self.status.setText(w.unload_model(m.repo))
        self.refresh()

    def toggle_favorite(self, m: ImageModel):
        from atelier.models.ratings import is_favorite, set_favorite
        set_favorite(m.repo, not is_favorite(m.repo))
        self.refresh()

    # ---- 役目ごとの編成（atelier/models/favorites.py）。構図・顔・背景などに使う模型の組を作る・名前を付ける・直す・消す・切り替える ----
    def _sets_row(self):
        from PySide6.QtWidgets import QPushButton
        from atelier.models import favorites as favmodels
        box = QFrame()
        box.setObjectName("card")
        lay = QVBoxLayout(box)
        top = QHBoxLayout()
        title = QLabel("役目ごとの編成")
        title.setToolTip("構図・仕上げ・顔・手・背景・直しに使う模型の組。切り替えて描けます")
        self.set_pick = QComboBox()
        self.set_pick.addItems(favmodels.sets())
        self.set_pick.setCurrentText(favmodels.active())
        self.set_pick.setToolTip("使う編成を切り替えます")
        self.set_pick.currentTextChanged.connect(self.switch_set)
        using = self.settings.get("image_model") == favmodels.FAV
        self.set_use = QPushButton("使用中" if using else "使う")
        self.set_use.setEnabled(not using)
        self.set_use.setToolTip("この編成で描きます（模型の選択にこの編成を選びます）")
        self.set_use.clicked.connect(self.use_sets)
        top.addWidget(title)
        top.addWidget(self.set_pick, 1)
        top.addWidget(self.set_use)
        lay.addLayout(top)
        data = favmodels.get_set(favmodels.active())
        from atelier.models.catalog import image_model
        self.set_summary = QLabel("、".join(f"{label}: {image_model(data[r]).name}" for r, (label, _t) in favmodels.ROLES.items()
                                           if r in data) or "まだ模型を選んでいません（「直す」で選びます）")
        self.set_summary.setObjectName("cardMeta")
        self.set_summary.setWordWrap(True)
        lay.addWidget(self.set_summary)
        btns = QHBoxLayout()
        for text, tip, fn in (("作る", "新しい編成を作ります", self.new_set), ("名前", "編成の名前を変えます", self.rename_set),
                              ("直す", "役目ごとの模型を選び直します", self.edit_set), ("消す", "この編成を消します", self.delete_set)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, f=fn: f())
            btns.addWidget(b)
        btns.addStretch()
        lay.addLayout(btns)
        return box

    def _have_models(self):
        from atelier.models.catalog import all_images
        mine = {it.key for it in installed() if it.kind in ("image", "manual")}
        return [m for m in all_images() if m.repo in mine]

    def _edit(self, data, title):
        from atelier.panels.favorite_models_panel import RoleModelsDialog
        dlg = RoleModelsDialog(self._have_models(), self, data=data, title=title)
        return dlg.values() if dlg.exec() else None

    def new_set(self, name: str | None = None):
        from atelier.models import favorites as favmodels
        if name is None:
            name, ok = QInputDialog.getText(self, "編成を作る", "編成の名前（例: アニメの立ち絵、背景つき）")
            if not ok:
                return
        if not name.strip() or name.strip() in favmodels.sets():
            self.status.setText("その名前は使えません（空か、ほかの編成と同じ）")
            return
        values = self._edit({}, f"編成「{name.strip()}」")
        if values is None:
            return
        favmodels.save_set(name, values)
        self.status.setText(f"編成「{name.strip()}」を作りました")
        self._changed()

    def rename_set(self, new: str | None = None):
        from atelier.models import favorites as favmodels
        old = favmodels.active()
        if new is None:
            new, ok = QInputDialog.getText(self, "編成の名前", "新しい名前", text=old)
            if not ok:
                return
        try:
            favmodels.rename_set(old, new)
        except (KeyError, ValueError) as e:
            self.status.setText(str(e).strip("'"))
            return
        self.status.setText(f"編成の名前を「{new.strip()}」にしました")
        self._changed()

    def edit_set(self):
        from atelier.models import favorites as favmodels
        name = favmodels.active()
        values = self._edit(favmodels.get_set(name), f"編成「{name}」")
        if values is None:
            return
        favmodels.save_set(name, values)
        self.status.setText(f"編成「{name}」を直しました")
        self._changed()

    def delete_set(self, confirm: bool = True):
        from atelier.models import favorites as favmodels
        name = favmodels.active()
        if confirm and QMessageBox.question(self, "編成を消す", f"編成「{name}」を消しますか？（模型そのものは消しません）") != QMessageBox.Yes:
            return
        favmodels.delete_set(name)
        self.status.setText(f"編成「{name}」を消しました")
        self._changed()

    def switch_set(self, name: str):
        from atelier.models import favorites as favmodels
        if not name or name == favmodels.active():
            return
        favmodels.use_set(name)
        self.status.setText(f"編成を「{name}」に切り替えました")
        self._changed()

    def use_sets(self):
        from atelier.models import favorites as favmodels
        self.settings.set("image_model", favmodels.FAV)
        self.status.setText(f"編成「{favmodels.active()}」で描きます")
        self._changed()

    def use_auto(self):
        self.settings.set("image_model", AUTO)
        self.status.setText("おまかせにしました。描くたびに、手元の模型から頼みに合う物を選びます")
        self._changed()

    def _changed(self):
        """一覧を作り直し、AI のメニューにも知らせる"""
        from atelier.models.ratings import changed
        self.refresh()
        changed()

    def ask_rating(self, m: ImageModel):
        from atelier.models.ratings import set_user_rating, user_rating
        value, ok = QInputDialog.getInt(self, "自分の点", f"{m.name} の点（0〜100。0 にすると確かめた点に戻ります）",
                                        user_rating(m.repo), 0, 100)
        if ok:
            set_user_rating(m.repo, value)
            self.refresh()

    def ask_tags(self, m: ImageModel):
        from atelier.models.ratings import set_user_tags, user_tags
        text, ok = QInputDialog.getText(self, "自分のタグ", f"{m.name} に付けるタグ（、で区切る）", text="、".join(user_tags(m.repo)))
        if ok:
            set_user_tags(m.repo, [t for t in text.replace(",", "、").split("、")])
            self.refresh()

    def _fill_tags(self):
        from atelier.models.ratings import all_tags
        self.tag_menu.clear()
        clear = self.tag_menu.addAction("絞らない", lambda: self.set_tags([]))
        clear.setEnabled(bool(self.chosen_tags))
        self.tag_menu.addSeparator()
        for t in all_tags(listed(catalog_images(), {it.key for it in installed() if it.kind in ("image", "partial")})):
            a = self.tag_menu.addAction(t)
            a.setCheckable(True)
            a.setChecked(t in self.chosen_tags)
            a.toggled.connect(lambda on, t=t: self.set_tags([x for x in self.chosen_tags if x != t] + ([t] if on else [])))

    def set_tags(self, tags: list[str]):
        self.chosen_tags = list(tags)
        self.tag_button.setText("タグ" + (f"（{len(tags)}）" if tags else ""))
        self.tag_button.setToolTip("選んでいるタグ: " + "、".join(tags) if tags else "好みのタグで絞ります（いくつでも選べます）")
        self.refresh()

    def _image_row(self, m: ImageModel, it: "Item | None", partial: "Item | None" = None) -> QWidget:
        from atelier.models.ratings import rating_text, user_rating
        if not hasattr(self, "_pc"):
            self._pc = machine()   # この PC の VRAM とメモリ（1 回だけ測る）
        sure = rating_text(m) + ("（自分の点）" if user_rating(m.repo) else "")
        state = "取得済み" if it is not None else "途中まで" if partial is not None else ""
        meta = "・".join(x for x in (state, sure, f"{m.gb:.1f}GB") if x)
        actions = self._image_actions(m.repo, it, m, partial)
        box = self._row(m.name, meta, *actions[:2], sub=m.good, more=self._more(m, actions), star=m)
        box.model = m   # 試験と右クリックで、どの模型の行かを引く
        box.setToolTip(tip(m, it is not None, self._pc))
        return box

    def use(self, key: str, m: ImageModel | None):
        self.settings.set("image_model", key)
        if m is not None:
            self.settings.set("steps", m.steps)
            self.settings.set("guidance", m.guidance)
        self.status.setText(f"{m.name if m else key} を使います" + ("（未確認の模型です）" if m is not None and m.score <= 0 else ""))
        self._changed()

    def add_by_name(self):
        name = self.hf_name.text().strip()
        if not name:
            self.status.setText("Hugging Face の模型の名前を「持ち主/名前」の形で書いてください")
            return
        self.add_button.setEnabled(False)
        self.status.setText(f"{name} を確かめています")
        threading.Thread(target=self.prober.run, args=(name,), daemon=True).start()

    def _probed(self, entry, err: str):
        self.add_button.setEnabled(True)
        if err:
            self.status.setText(err)
            return
        from atelier.models.catalog import add_user_entry
        m = add_user_entry(entry)
        self.hf_name.clear()
        self.status.setText(f"{m.name} を一覧に足しました（{family(m.family).name}、約 {m.gb:.1f}GB、未確認）。「取る」で取れます")
        self._changed()

    def change_model_dir(self, path: str | None = None):
        """模型の置き場を変える（設定の窓から移した）。起動の最初に読むので、QSettings ではなくファイルに書く"""
        from atelier.files.paths import chosen_model_dir, set_model_dir
        if path is None:
            from PySide6.QtWidgets import QFileDialog
            path = QFileDialog.getExistingDirectory(self, "模型の置き場", chosen_model_dir())
            if not path:
                return
        if path == chosen_model_dir():
            return
        try:
            set_model_dir(path)
        except OSError as e:
            self.status.setText(f"模型の置き場を変えられませんでした: {e}")
            return
        self.status.setText("模型の置き場を変えました。次の起動から使います。前の置き場の模型は動かしていません")

    def open_manual_dir(self):
        """手で置く模型の置き場を作って開く（エクスプローラー）"""
        from atelier.models.catalog import manual_dir
        d = self.open_dir(manual_dir())
        self.status.setText(f"{d} に置いたら、この窓を開き直すと一覧に出ます")

    def open_dir(self, path) -> Path:
        from atelier.files.folders import open_folder
        return open_folder(path)

    def pick_file(self, path: str | None = None):
        from PySide6.QtWidgets import QFileDialog
        from atelier.models.catalog import is_local, local_model
        if not isinstance(path, (str, Path)):   # ボタンからは clicked の真偽（False）が来る。前はそれを道として読み、毎回落ちた
            path, _ = QFileDialog.getOpenFileName(self, "絵の模型を選ぶ", "", "絵の模型 (*.safetensors)")
            if not path:
                return
        path = str(Path(path).resolve())
        if not is_local(path):
            self.status.setText("使えない形です。.safetensors のファイルか、model_index.json のあるディレクトリを選んでください")
            return
        m = local_model(path)
        from atelier.models.catalog import family as fam
        if m.family == "unknown":
            self.status.setText("形を見分けられませんでした。SDXL・SD1.5・FLUX.1 の .safetensors か、diffusers のディレクトリを選んでください")
            return
        self.settings.set("image_model", m.repo)
        self.settings.set("steps", m.steps)
        self.settings.set("guidance", m.guidance)
        self.status.setText(f"{m.name} を使います（{fam(m.family).name} として読みます）")
        self.refresh()

    def _row(self, name: str, size: str, action: str, fn, action2: str = "", fn2=None, sub: str = "", more: QMenu | None = None,
             star: ImageModel | None = None) -> QWidget:
        box = QFrame()
        box.setObjectName("card")
        row = QHBoxLayout(box)
        row.setContentsMargins(12, 6, 8, 6)
        if star is not None:   # ★ を押すと、お気に入りを付ける・外す
            from atelier.models.ratings import is_favorite
            fav = is_favorite(star.repo)
            b = QToolButton()
            b.setText("★" if fav else "☆")
            b.setCheckable(True)
            b.setChecked(fav)
            b.setAutoRaise(True)
            b.setToolTip("お気に入りを外します" if fav else "お気に入りにします。★ の模型は手元の模型の中で先頭に出ます")
            b.clicked.connect(lambda _=False, m=star: self.toggle_favorite(m))
            box.star = b
            row.addWidget(b)
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addWidget(QLabel(name))
        meta = QLabel(size + (f"\n{sub}" if sub else ""))
        meta.setObjectName("cardMeta")
        meta.setWordWrap(True)   # 長い説明で横に流れて「…」が窓の外に出ないように
        text.addWidget(meta)
        row.addLayout(text, 1)
        for label, f in ((action, fn), (action2, fn2)):
            if not label:
                continue
            b = QPushButton(label)
            b.setEnabled(f is not None)
            if f is not None:
                b.clicked.connect(f)
            row.addWidget(b)
        if more is not None:
            b = QToolButton()
            b.setText("…")
            b.setPopupMode(QToolButton.InstantPopup)
            b.setToolTip("自分の点・自分のタグ・非表示・ブロック・停止・削除。行の右クリックでも出ます")
            b.setMenu(more)
            box.more = more
            box.setContextMenuPolicy(Qt.CustomContextMenu)
            box.customContextMenuRequested.connect(lambda pos, box=box: box.more.popup(box.mapToGlobal(pos)))
            row.addWidget(b)
        return box

    def ask_delete(self, it: Item):
        ok = QMessageBox.question(self, "模型を消す",
                                  f"{it.name} を消しますか？\nほかの自作アプリも使っていることがあります。要るときは、もう一度取れます。",
                                  QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ok != QMessageBox.Yes:
            return
        try:
            w = self.parent()
            painter = getattr(getattr(w, "studio", None), "painter", None)
            if painter is not None and getattr(painter, "model", None) == getattr(it, "key", None) and hasattr(painter, "unload"):
                painter.unload()   # 使用中の模型は、降ろしてから消す（読み込んだまま消すと、次に描くときに落ちる）
            delete(it)
            self.status.setText(f"{it.name} を消しました")
        except Exception as e:
            self.status.setText(f"消せませんでした: {e}")
        self._changed()

    def fetch(self, m):
        from atelier.models.ratings import is_blocked
        if isinstance(m, ImageModel) and is_blocked(m.repo):
            self.status.setText(f"{m.name} はブロックしています。「…」から解除すると取れます")
            return
        self.bar.setVisible(True)
        image = m if isinstance(m, ImageModel) else None
        words = m if m in WORDS else None
        threading.Thread(target=self.fetcher.run, args=(image, words), daemon=True).start()

    def update_all(self):
        """手元にある確かめ済みの模型に新しい版があれば取る"""
        from atelier.models.first_setup import has_image, has_words
        self.bar.setVisible(True)
        from atelier.models.ratings import is_blocked
        images = [m for m in catalog_images() if has_image(m) and not is_blocked(m.repo)]
        words = [m for m in WORDS if has_words(m)]

        def run():
            for m in images:
                self.fetcher.run(m, None, True)
            for m in words:
                self.fetcher.run(None, m, True)
        threading.Thread(target=run, daemon=True).start()

    def _fetched(self, err: str):
        self.bar.setVisible(False)
        self.status.setText(err or "終わりました")
        self._changed()


class Prober(QObject):
    """Hugging Face の名前を、窓を止めずに確かめる（ネットワークを待つため）"""
    done = Signal(object, str)

    def run(self, name: str):
        from atelier.models.hugging_face_add import AddError, probe
        try:
            self.done.emit(probe(name), "")
        except AddError as e:
            self.done.emit(None, str(e))
        except Exception as e:  # 思わぬ返事も、理由を見せて止める
            self.done.emit(None, f"確かめられませんでした: {e}")
