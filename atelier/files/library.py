"""ライブラリー（作った絵）と資料（ドキュメント）を貯め、そこから利用者の好みを読み取る。

決まった物しか作れない道具にしないため、描く言葉の足し方は利用者の手元で育てる。
- 作品: 描いた絵は自動で入る（崩れの残った絵は未完成の印を付けて同じ一覧に入る）。
  好みの評価（好き・いまいち・嫌い・不快）を 1 つ付けられ、それとは別の軸の印（壊れてる）を一緒に付けられる
- 資料: 利用者が置いた参考の絵やメモ。言葉（タグ）を付けられる
- 好み: 「好き」の作品と資料に多く出る言葉・作風・模型を数え、「いまいち」「嫌い」「不快」に多く出る言葉を避ける。
  嫌いと不快はいまいちより重く数える。印（壊れてる）は好みに数えない（好きだけど壊れている絵の、好きの言葉は数える）
索引（index.json）は利用者ごとのデータの置き場（paths.HOME / library）に置き、作品の絵は保存先に置く。
作品の一覧は保存先のファイルを正とし、索引は評価・言葉などの記録だけを持つ（scan と apply。atelier/files/storage.py）。
未完成の絵も同じ索引・同じ一覧に、未完成の印（unfinished）を付けて入れる。
完成か未完成かは利用者が手で付け替えられる（verdict）。利用者の判定は AI の検品の判定より優先し、
AI の元の判定は別の欄（ai_unfinished）に残す。AI の判定は崩れを見逃しも見誤りもするので、決めるのは利用者にする。
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
import time
import uuid
from collections import Counter
from pathlib import Path

LIKE, NONE, DISLIKE = 1, 0, -1
# いまいちより強い評価。前の版の値（1・0・-1）はそのまま読めるよう、新しい段階は下に足す（変換はしない）
HATE, UNPLEASANT = -2, -3
RATINGS = (LIKE, NONE, DISLIKE, HATE, UNPLEASANT)
# 避ける重さ。嫌い・不快は 1 枚でいまいち 2 枚・3 枚と同じだけ避ける
AVOID_WEIGHT = {DISLIKE: 1, HATE: 2, UNPLEASANT: 3}
# 好みとは別の軸の印。好みと一緒に付けられる。足すときはここに行を足す
BROKEN = "broken"
FLAGS = {BROKEN: "壊れてる"}
MOVES_END = "end"          # 引っ越しの控えの、書き手が終わった印
MOVES_KEEP = 7 * 86400     # 印の無い控え（途中で落ちた回の物）を残しておく秒数
MIN_SEEN = 2   # 好みにするには、少なくとも 2 回出た言葉だけを使う（1 回だけの偶然に振り回されない）
# 利用者が手で付ける完成・未完成の判定。AI の判定（ai_unfinished）とは別の欄に持ち、こちらを優先する
FINISHED, UNFINISHED = "finished", "unfinished"
VERDICT_WORD = {FINISHED: "完成", UNFINISHED: "未完成"}
# 好みに数えない言葉（どの絵にも付く決まり文句）
COMMON = {"masterpiece", "best quality", "1girl", "1boy", "solo", "simple background", "white background", ""}


def _tags(text: str) -> list[str]:
    return [t.strip().lower() for t in (text or "").replace("\n", ",").split(",") if t.strip()]


def _normalize(rows) -> list[dict]:
    """読んだ一覧の行を、欄のそろった形にする。CharacterDesigner から引き継いだ index.json や前の版の行には
    id・kind・rating の無い行、道が None の行、辞書でない行があり、読んだだけで起動が落ちた。
    道の無い行は絵を指していないので外し、ほかの欠けた欄は既定の値で埋める"""
    if not isinstance(rows, list):
        return []
    out, ids = [], set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str) or not row["path"].strip():
            continue
        row = dict(row)
        if not isinstance(row.get("id"), str) or row["id"] in ids:
            row["id"] = uuid.uuid4().hex[:12]
        ids.add(row["id"])
        if row.get("kind") not in ("work", "doc"):
            row["kind"] = "work"
        if row.get("rating") not in RATINGS or isinstance(row.get("rating"), bool):
            row["rating"] = NONE
        # 知らない印も消さずに持つ（後の版で足した印を前の版で開いても失わない）
        flags = row.get("flags") if isinstance(row.get("flags"), list) else []
        row["flags"] = list(dict.fromkeys(f for f in flags if isinstance(f, str) and f))
        if not isinstance(row.get("tags"), list):
            row["tags"] = []
        row["tags"] = [str(t) for t in row["tags"] if t]
        row["unfinished"] = row.get("unfinished") is True
        # 利用者の判定の無い前の版の行は、今の印を AI の判定として残す
        verdict = row.get("verdict") if row.get("verdict") in VERDICT_WORD else None
        if not isinstance(row.get("ai_unfinished"), bool):
            row["ai_unfinished"] = row["unfinished"] if verdict is None else False
        row["verdict"] = verdict
        row["unfinished"] = (verdict == UNFINISHED) if verdict else row["ai_unfinished"]
        if not isinstance(row.get("verdict_reason"), str):
            row["verdict_reason"] = ""
        # 道が決まったときの番号（引っ越しの控えの、どこまでに付いて行ったか）。-1 は、番号を知らない前の版の行
        if type(row.get("placed")) is not int:
            row["placed"] = -1
        for key in ("added", "text", "prompt", "style", "model", "note"):
            if not isinstance(row.get(key), str):
                row[key] = ""
        out.append(row)
    return out


def plus_defects(meta) -> list[str]:
    review = meta.get("plus_review")
    notes = review.get("defects") if isinstance(review, dict) else None
    if (meta.get("drawing_route") == "plus" and meta.get("passed") is False
            and isinstance(notes, list)):
        return [note.strip() for note in notes if isinstance(note, str) and note.strip()]
    return []


def _under(path: str, root: Path) -> bool:
    """path が root の下か。Windows の道を Linux の試験でも分けられるよう、区切りと大文字小文字をそろえて比べる"""
    p = str(path).replace("\\", "/").rstrip("/")
    r = str(root).replace("\\", "/").rstrip("/")
    return p.lower() == r.lower() or p.lower().startswith(r.lower() + "/")


def _check_group(path: str, places, home: Path) -> str:
    """確かめで、無い物の道がどこを指しているかの組。CharacterDesigner の置き場は migrate と同じ見分け方"""
    from atelier.app import migrate
    if migrate.rebase(path, places, home) is not None:
        return "CharacterDesigner の置き場"
    parts = [x for x in str(path).replace("\\", "/").split("/") if x]
    if any(x.lower() == "characterdesigner" for x in parts):
        return "CharacterDesigner の保存先など"
    if _under(path, home):
        return "AtelIer の置き場"
    return "その他"


def format_check(rep: dict) -> str:
    """確かめの結果を、人が読む報告の文にする"""
    lines = [f"一覧: {rep['index']}"]
    if rep["shape_error"]:
        lines.append(rep["shape_error"])
    lines.append(f"行の数: {rep['rows']}（道の無い行 {rep['dropped']} 件は読めないので外しました）")
    lines.append(f"作品: {rep['works']} 件、資料: {rep['docs']} 件")
    lines.append(f"絵のファイルがある: {rep['exist']} 件")
    lines.append(f"絵のファイルが無い: {rep['missing']} 件")
    if rep["missing"]:
        lines.append("")
        lines.append("―― ファイルが無い物の、道の指す先 ――")
        for group, n in sorted(rep["groups"].items(), key=lambda kv: -kv[1]):
            lines.append(f"  {group}: {n} 件")
        if rep["fixable"]:
            lines.append(f"  うち、AtelIer の置き場に絵がある（道が古いだけ）: {rep['fixable']} 件")
        lines.append("")
        lines.append("―― ファイルが無い物の一覧 ――")
        for item in rep["missing_items"]:
            note = "（AtelIer の置き場に絵あり）" if item["fixable"] else ""
            lines.append(f"  [{item['kind']}] {item['path']}{note}")
    return "\n".join(lines)


def exists(item: dict) -> bool:
    """項目の絵のファイルがあるか。消された・動かされた・別の機械の道（C:\\ など）を指す項目は False"""
    try:
        return Path(item.get("path") or "").is_file()
    except (OSError, ValueError):
        return False


def _same_file(a, b) -> bool:
    """2 つのファイルの中身が同じか。どちらかを読めなければ False"""
    import filecmp
    try:
        return filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


def _folder_reachable(item: dict) -> bool:
    """項目の絵の入っていたフォルダーが今見えるか。見えないのは、前の保存先の外付けを外している・ネットワークの
    置き場が切れている間で、絵が消えたとは限らない。そのときに索引から外すと、評価・タグ・メモ・作品 ID が消え、
    つなぎ直しても別の行として足し直された（#573）。フォルダーが見えてファイルだけが無いときだけ消えたとみる"""
    try:
        return Path(item.get("path") or "").parent.is_dir()
    except (OSError, ValueError):
        return False


class Library:
    def __init__(self, root: Path | None = None):
        from atelier.files.paths import HOME
        self.root = Path(root) if root else HOME / "library"
        self.index = self.root / "index.json"
        self.unfinished_index = self.root / "plus-unfinished.sqlite3"
        self.moves_log = self._new_moves_log()   # 引っ越しの間だけある、移し終えた絵の元 → 先の控え（この Library だけが書く）
        self._moves: list[tuple[int, str, str]] = []   # この処理が書いた控え（ファイルに書けなくても、開いている間は付いて行けるように）
        self.moves_unsaved = ""   # 控えを行に映したが、索引に書けていない訳（書けたら空）
        self._clock = 0                      # 最後に付けた・見た番号
        self._clock_lock = threading.Lock()
        self.last_good = self.root / "index.last-good.json"   # 最後に正しく開けたときの索引の写し
        self.unsaved = self.root / "index.unsaved.json"       # 索引を読めない間の行。合わせたら消す
        self.unread = False           # 索引があるのに、今は読めない。この間は索引に書かない
        self.trouble = ""             # 索引を読めなかった・壊れていた訳。窓が 1 回だけ知らせて空にする
        self._unsaved_here = False    # self.unsaved の中身が、今の一覧に入っている
        self._alias: dict[str, str] = {}   # 読めない間に付けた作品 ID → 前の一覧の作品 ID（画面が覚えている分を通す）
        self.items: list[dict] = []
        self.verdict_undo: list[tuple[str, dict]] = []   # 判定の付け替えを戻すための前の値（新しい物が後ろ）
        self.load()

    def load(self):
        waiting = self._read_unsaved()
        disk = self._read_index()
        self.unread = disk is None
        if waiting and self._already_joined(waiting, self._read_last_good() if disk is None else disk):
            waiting = []   # 合わせ終えたのに消せずに残った物。もう一度使うと、そのあとに付けた評価を古い評価で上書きした
            self._drop_unsaved()
        self.moves_unsaved = ""
        self._alias.clear()
        if disk is not None and waiting:
            self._join(disk, waiting)   # 前に読めないまま閉じた回の変更
        else:
            self.items = waiting if disk is None else disk
            self._place_old_rows(self.items, self._read_moves()[0])
        self._see_clock()
        self.follow_moves()   # 引っ越しの途中で閉じた・落ちたときの続き
        self._drop_redpen_results()

    # ---- 索引を読めないとき ----
    # 読めないまま空の一覧で始めて保存すると、前の評価・タグ・メモが全部消えた。読めない間は索引に書かず、その回の行を
    # 別のファイル（index.unsaved.json）に置き、読めるようになったら前の一覧に合わせる。
    # 壊れていれば、壊れた中身を別の名前で残し、最後に正しく開けたときの写し（index.last-good.json）から戻す
    def _read_index(self) -> list[dict] | None:
        """索引の行。今は読めないだけなら None。壊れていれば中身を残し、最後に正しく開けたときの行を返す"""
        try:
            text = self.index.read_text(encoding="utf-8")
            raw = json.loads(text)
            if not isinstance(raw, list):
                raise ValueError("行の並びではありません")
        except FileNotFoundError:
            return []
        except OSError as e:
            self.trouble = f"{e}"
            return None
        except ValueError:
            return self._set_aside()
        rows = _normalize(raw)
        if rows:
            try:
                if not self.last_good.exists() or self.last_good.read_text(encoding="utf-8", errors="replace") != text:
                    self._write(self.last_good, text)
            except OSError:
                pass   # 写しは守りの 2 枚目なので、書けなくても開く
        return rows

    def _set_aside(self) -> list[dict] | None:
        """壊れた索引の中身を別の名前で残し、最後に正しく開けたときの写しに替える。残せなければ、上書きしないよう None"""
        from atelier.files.storage import _free
        try:
            # 索引を置き換えられない間は、読み直すたびにここへ来る。同じ中身を何個も残さない
            keep = next((p for p in self.root.glob("index.broken-*.json") if _same_file(p, self.index)), None)
            if keep is None:
                keep = _free(self.index.with_name(f"index.broken-{time.strftime('%Y%m%d-%H%M%S')}.json"))
                shutil.copy2(self.index, keep)
            try:
                text = self.last_good.read_text(encoding="utf-8")
                rows = _normalize(json.loads(text))
            except FileNotFoundError:
                text, rows = "[]", []
            except ValueError:
                text, rows = "[]", []   # 写しも壊れている
            self._write(self.index, text)
        except OSError as e:
            self.trouble = f"一覧が壊れていて、中身を別の名前で残せませんでした（{e}）"
            return None
        self.trouble = ("一覧のファイルが壊れていました。" + (f"最後に正しく開けたときの一覧（{len(rows)} 件）に戻しました。そのあとに付けた評価と言葉は戻っていません"
                                                if rows else "戻せる写しが無いので、保存先の絵から作り直します")
                        + f"\n壊れたファイルは残してあります: {keep}")
        return rows

    def _read_unsaved(self) -> list[dict]:
        """前に索引を読めないまま閉じた回の行（無ければ空）"""
        try:
            raw = json.loads(self.unsaved.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        self._unsaved_here = True
        return _normalize(raw) if isinstance(raw, list) else []

    def _write_unsaved(self):
        """索引を読めない間の行を置く。合わせたかどうかを後で見分けられるよう、行に書くたびに変わる名前を付ける。
        同じ名前を使い続けると、別の窓が合わせたあとの変更まで、合わせ済みとみなして捨てた"""
        name = uuid.uuid4().hex[:12]
        for i in self.items:
            i["session"] = name
        self._write_rows(self.unsaved)
        self._unsaved_here = True

    @staticmethod
    def _already_joined(waiting: list[dict], rows: list[dict]) -> bool:
        return bool({i.get("session") for i in waiting} & {i["session"] for i in rows if i.get("session")})

    def _read_last_good(self) -> list[dict]:
        try:
            raw = json.loads(self.last_good.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return _normalize(raw) if isinstance(raw, list) else []

    def reread(self) -> bool:
        """読めなかった索引をもう一度読み、今の回の変更と合わせる。読めていれば True"""
        if self.unread:
            self.trouble = ""   # 前に読めなかった訳を、読めたあとまで残さない
            disk = self._read_index()
            if disk is None:
                return False
            self._join(disk, self.items)
        return True

    def _join(self, disk: list[dict], session: list[dict]):
        """前の一覧の行（disk）に、それを読めない間の行（session）の変更を足して、今の一覧にする"""
        moves, over = self._read_moves()
        for rows in (disk, session):
            self._place_old_rows(rows, moves)
            self._walk_moves(rows, moves)
        self.items = self._merged(disk, session)
        self._see_clock(moves)
        self.unread = False
        self.verdict_undo.clear()   # 前の値を知らずに積んだ物で戻すと、前の一覧の判定を消す
        self.moves_unsaved = "まだ保存していません"
        self._settle_moves(moves, over)

    def _merged(self, disk: list[dict], session: list[dict]) -> list[dict]:
        """同じ絵の行を 1 つにする。作品 ID は前の一覧の物にし、読めない間に付けた物だけを上に重ねる"""
        from atelier.files import storage
        rows = list(disk)
        at = {storage._key(i["path"]): i for i in disk}
        for new in session:
            old = at.get(storage._key(new["path"]))
            if old is None:
                rows.append(new)
                continue
            self._alias[new["id"]] = old["id"]
            old["placed"] = max(old["placed"], new["placed"])
            if new.get("session"):
                old["session"] = new["session"]
            if new["rating"] != NONE:
                old["rating"] = new["rating"]
            for key in ("flags", "tags"):
                old[key] = list(dict.fromkeys(old[key] + new[key]))
            if new["note"] and not new["note"].startswith("残った崩れ: ") and new["note"] not in old["note"]:
                old["note"] = "\n".join(x for x in (old["note"], new["note"]) if x)
            if new["verdict"]:
                old.update({k: new.get(k) for k in self._VERDICT_KEYS})
        rows.sort(key=lambda i: i.get("added", ""), reverse=True)
        return rows

    def _drop_redpen_results(self):
        """前の版が作品として足した、赤ペンの直しだけの絵（直した所のほかは透明）を外す。直しはレイヤーにだけ置く物で、
        作品ではない。絵のファイルには触らない。1 度見た項目には印を付け、次に開くときは読み直さない"""
        from atelier.files.redpen_clean import is_redpen_result
        keep, changed = [], False
        self.dropped_redpen = []   # 外した絵の置き場。アプリがごみ箱へ移す（ファイルは消さない）
        for item in self.items:
            if item.get("kind") == "work" and not item.get("seen"):
                changed = True
                if Path(item.get("path", "")).is_file() and is_redpen_result(item["path"]):
                    self.dropped_redpen.append(item["path"])
                    continue
                item["seen"] = True
            keep.append(item)
        self.items = keep
        if changed:
            try:
                self.save()
            except OSError:
                pass

    def phase_interim(self) -> list[str]:
        """前の版が作品として足した、Pro モードの途中の絵の置き場。見分けられる物だけを返す（裏の糸で呼ぶ。PNG を読む）。
        見分け方は 3 つで、どれも描いた版が書いた印を読む。印の無い絵（見分けられない物）は返さない。
        1. 置き場が工程の作業の置き場（.stages の下）にある
        2. PNG に埋めた頼みに interim（聞いて止まった回の絵）の印がある
        3. Pro モード（way=phases）の絵で、その回の作業の置き場の phases.json に、聞いて止まった（asked）記録がある"""
        found = []
        for item in list(self.items):   # 画面の糸が足し引きしても回せるよう写しを回す
            if item.get("kind") != "work":
                continue
            p = Path(item.get("path", ""))
            if ".stages" in p.parts:
                found.append(str(p))
                continue
            if not p.is_file():
                continue
            from atelier.ai.finishers import sidecar
            meta = sidecar(p)
            if meta.get("way") != "phases":
                continue
            if meta.get("interim"):
                found.append(str(p))
                continue
            try:
                rec = json.loads((Path(str(meta.get("stages") or "")) / "phases.json").read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError):
                continue
            if isinstance(rec, dict) and rec.get("asked"):
                found.append(str(p))
        return found

    def _write(self, path: Path, text: str):
        self.root.mkdir(parents=True, exist_ok=True)
        # 書きかけの名前は処理と糸ごとに分ける。同じ名前だと、2 つの処理が同時に保存したとき、先に置き換えた側が
        # 書きかけを持っていき、後の側の置き換えが FileNotFoundError で落ちた（名前は .part で終わり、残っても掃除の対象）
        part = path.with_name(f"{path.stem}.{os.getpid()}-{threading.get_ident()}.part")
        part.write_text(text, encoding="utf-8")
        part.replace(path)

    def _write_rows(self, path: Path):
        # 字下げを付けると json は C の速い書き方を使えず、評価を 1 つ付けるたびに画面の糸で数百 ms かかった。1 行で書く
        self._write(path, json.dumps(self.items, ensure_ascii=False, separators=(",", ":")))

    def save(self):
        if self.unread:
            if not self.reread():
                self._write_unsaved()
            elif self.moves_unsaved:
                raise OSError(self.moves_unsaved)   # 合わせたが、索引に書けなかった
            return
        self._write_rows(self.index)
        self.moves_unsaved = ""
        if self._unsaved_here:   # 合わせ終えた
            self._drop_unsaved()

    def _drop_unsaved(self):
        try:
            self.unsaved.unlink(missing_ok=True)
            self._unsaved_here = False
        except OSError:
            pass   # 残っても、行に付けた名前で合わせ済みと分かる

    # ---- 足す・付ける・消す ----
    def add_work(self, path: str, meta: dict | None = None) -> dict:
        """描いた絵を作品として足す（絵はその場に置いたまま、場所だけ覚える）"""
        meta = meta or {}
        if not meta:
            from atelier.ai.finishers import sidecar
            meta = sidecar(path)   # PNG に埋めた頼み。前の版の絵は隣の .json
        from atelier.files.redpen_clean import is_redpen_result
        if meta.get("mode") == "直す" or (meta.get("drawing_route") == "plus" and meta.get("interim") is True):
            return {}
        if is_redpen_result(path):
            return {}   # 赤ペンの直しはレイヤーにだけ置く
        from atelier.files import storage
        self.follow_moves()   # 移し終えた絵の行が前の道に残っていると、同じ道に入った別の絵をその行と取り違える
        have = next((i for i in self.items if storage.same(i["path"], path)), None)
        if have is not None:   # 同じ絵を 2 度足さない（足し直しても同じ行を返す）
            return have
        defects = plus_defects(meta)
        unfinished = bool(defects) or storage.is_unfinished(path, meta)
        item = {"id": uuid.uuid4().hex[:12], "kind": "work", "path": str(path), "added": time.strftime("%Y-%m-%d %H:%M"),
                "text": meta.get("text", ""), "prompt": meta.get("prompt", ""), "style": meta.get("style_name", ""),
                "model": meta.get("model", ""), "seed": meta.get("seed"), "rating": NONE, "flags": [], "tags": [],
                "note": ("残った崩れ: " + "、".join(defects[:5])) if defects else "", "seen": True, "unfinished": unfinished,
                "ai_unfinished": unfinished, "verdict": None, "verdict_reason": "", "placed": self._tick()}
        self.items.insert(0, item)
        try:
            self.save()
        except BaseException:
            # 索引に書けなかった行は覚えに残さない。残すと、同じ絵を足し直しても既にある行を返すだけで索引を書き直さず、
            # 登録できたように見えたまま、開き直すと消えていた。絵のファイルには触らない
            self.items[:] = [row for row in self.items if row is not item]
            raise
        return item

    @staticmethod
    def _unfinished_row(row):
        row_id, path, added, note = row
        return {"id": row_id, "kind": "work", "path": path, "added": added, "note": note, "text": "", "prompt": "",
                "style": "", "model": "", "tags": [], "rating": NONE, "flags": [], "seen": True, "unfinished": True}

    def _legacy_unfinished(self, strict=False) -> list[dict]:
        """前の版が別の索引（plus-unfinished.sqlite3）に分けて持った未完成の行。読むだけで、書かない"""
        from contextlib import closing
        try:
            if self.unfinished_index.is_symlink() or not self.unfinished_index.exists():
                return []
            uri = self.unfinished_index.absolute().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=.4)) as db:
                rows = db.execute("SELECT id, path, added, note FROM pending ORDER BY seq DESC").fetchall()
            return [self._unfinished_row(row) for row in rows]
        except (OSError, ValueError, sqlite3.Error) as exc:
            if strict:
                raise OSError("前の版の未完成の一覧を読み込めません") from exc
            return []

    def unfinished(self, *, strict=False):
        """未完成の印の付いた作品。完成の作品と同じ索引・同じ一覧に入っている"""
        return [i for i in self.items if i["kind"] == "work" and i.get("unfinished")]

    # ---- 保存先と合わせる（ファイルの側を正とする） ----
    def scan(self, root) -> dict:
        """保存先のファイルと索引を比べる（裏の糸で呼ぶ。索引は読むだけで変えない）。
        返すのは、索引に無いファイルの新しい行（new）と、ファイルの無い作品の行（gone。id と、そのとき見た道）"""
        from atelier.files import storage
        from atelier.ai.finishers import embedded
        placed = self._tick()   # ファイルを見る前の番号。見たあとに移った絵には、次に映すときに付いて行く
        rows = list(self.items)
        known = {storage._key(i["path"]) for i in rows}
        new = []
        for row in self._legacy_unfinished():   # 前の版の別の索引の未完成も、同じ一覧へ入れる
            if storage._key(row["path"]) not in known and Path(row["path"]).is_file():
                known.add(storage._key(row["path"]))
                new.append(row)
        from atelier.files.project_file import SUFFIX
        for f in storage.walk(root, storage.IMAGES + (SUFFIX,)):
            k = storage._key(f)
            if k in known:
                continue
            if f.suffix.lower() == SUFFIX:
                # 絵と組の作業ファイル（a.png と a.atelier）は、絵の行 1 つにまとめる（レイヤーは開くときに読む）。
                # 絵が無い作業ファイルだけを 1 つの作品として並べる
                if any(f.with_suffix(x).is_file() for x in storage.IMAGES):
                    continue
                known.add(k)
                try:
                    added = time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime))
                except OSError:
                    continue
                new.append({"id": uuid.uuid4().hex[:12], "kind": "work", "path": str(f), "added": added, "text": "",
                            "prompt": "", "style": "", "model": "", "seed": None, "rating": NONE, "flags": [], "tags": [],
                            "note": "", "seen": True, "unfinished": False})
                continue
            known.add(k)
            meta = embedded(f) if f.suffix.lower() == ".png" else {}
            if meta.get("mode") == "直す":
                continue   # 赤ペンの直しだけの絵はレイヤーにだけ置く物で、作品にしない
            try:
                added = time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime))
            except OSError:
                continue
            defects = plus_defects(meta)
            new.append({"id": uuid.uuid4().hex[:12], "kind": "work", "path": str(f), "added": added,
                        "text": str(meta.get("text") or ""), "prompt": str(meta.get("prompt") or ""),
                        "style": str(meta.get("style_name") or ""), "model": str(meta.get("model") or ""),
                        "seed": meta.get("seed"), "rating": NONE, "flags": [], "tags": [],
                        "note": ("残った崩れ: " + "、".join(defects[:5])) if defects else "",
                        "seen": True, "unfinished": storage.is_unfinished(f, meta)})
        gone = {i["id"]: i["path"] for i in rows if i["kind"] == "work" and not exists(i) and _folder_reachable(i)}
        for row in new:
            row["placed"] = placed
        return {"new": new, "gone": gone}

    def apply(self, found: dict) -> bool:
        """scan の結果を索引に映す（画面の糸で呼ぶ）。変わったら True。
        裏の走査から映すまでの間に、絵が元の場所に戻る・行が別の場所に付け替わることがある。id だけで外すと、
        絵があるのに評価・タグ・メモ・作品 ID が消えた（#637）。外す行は、同じ道のまま今も無いかをもう一度見る。
        フォルダーごと見えない行（外付けを外している間など）は、どこから呼ばれても外さない（#573）。
        引っ越しで移し終えた絵の行は、消えたのではないので、先に道を移した先へ直す"""
        followed = self.follow_moves() > 0 or self._follow_renamed(found)
        seen = found.get("gone") or {}
        gone = {i["id"] for i in self.items if i["id"] in seen and i["path"] == seen[i["id"]]
                and not exists(i) and _folder_reachable(i)}
        from atelier.files import storage
        new = list(found.get("new") or [])
        if not gone and not new:
            return followed
        before = self.items
        self.items = [i for i in self.items if i["id"] not in gone]
        known = {storage._key(i["path"]) for i in self.items}
        self.items.extend(r for r in _normalize(new) if storage._key(r["path"]) not in known)
        self.items.sort(key=lambda i: i.get("added", ""), reverse=True)
        try:
            self.save()
        except BaseException:
            # 索引に書けなかった変更は覚えに残さない。残すと、次の走査が既にある行と見て差分なしで終わり、
            # 書けるようになっても索引に入らなかった（#489）。絵のファイルには触らない
            self.items = before
            raise
        return True

    def _follow_renamed(self, found: dict) -> bool:
        """見えなくなった作品と同じ絵が、保存先の別の場所に新しく見つかっていれば、その行の道を付け替える。
        フォルダーの名前を変えたり、エクスプローラーで移したりした絵が、評価・タグ・メモの無い別の作品になっていた。
        同じ絵とみなすのは、ファイル名が同じ物がどちらにも 1 つだけあり、絵に埋めた頼みと種も同じときだけ"""
        def mark(row):
            return (Path(row["path"]).name.lower(), str(row.get("text") or ""), str(row.get("seed")))
        fresh, lost = {}, {}
        for row in found.get("new") or []:
            if row.get("text") or row.get("seed") is not None:   # 頼みも種も無い絵は、名前だけでは同じ絵と言えない
                fresh.setdefault(mark(row), []).append(row)
        if not fresh:
            return False
        for row in self.items:
            if row.get("kind") == "work" and mark(row) in fresh and not exists(row):
                lost.setdefault(mark(row), []).append(row)
        pairs = [(rows[0], fresh[k][0]) for k, rows in lost.items() if len(rows) == 1 and len(fresh[k]) == 1
                 and Path(fresh[k][0]["path"]).is_file()]
        if not pairs:
            return False
        before = [(old, old["path"]) for old, _new in pairs]
        for old, new in pairs:
            old["path"] = new["path"]
        try:
            self.save()
        except BaseException:
            for old, path in before:
                old["path"] = path
            raise
        return True

    def sync(self, root) -> dict:
        """保存先と索引を合わせる（scan と apply を続けて行う）。数を返す"""
        found = self.scan(root)
        self.apply(found)
        return {"added": len(found["new"]), "dropped": len(found["gone"])}

    def repath(self, moved: dict) -> int:
        """移した絵の行の道を、移した先に直す。直した数を返す"""
        from atelier.files import storage
        to = {storage._key(k): v for k, v in (moved or {}).items()}
        n = 0
        for i in self.items:
            new = to.get(storage._key(i["path"]))
            if new:
                i["path"] = new
                n += 1
        if n:
            self.save()
        return n

    # ---- 引っ越しの控え ----
    # 全部移し終えてから行の道を直すと、その前に並べ直した・止まった・閉じたときに、移し終えた絵が「消えた絵」とみなされ、
    # 評価・タグ・メモが消えた。1 枚ごとに、元を消す前に控えを書き、行はそれを見て移した先へ付いて行く。
    # 控えは時の順に並ぶ番号の付いた「元 → 先」で、元を消せなかった絵には「先 → 元」を続けて書く。
    # 行は、道が決まったときの番号（placed）を持ち、それより後の控えにだけ付いて行く。同じ控えを 2 度映さないので、控えが消せずに
    # 残っても、あとで同じ道に入った別の絵の評価は、前に移した絵へ付かない。
    # 控えのファイルは書き手ごとに分ける。1 つを分け合うと、片付ける側が書いている途中の分を消し、防ぐ鍵を待つ間は画面も止まった
    def _tick(self) -> int:
        """必ず増える番号。時計の刻みが粗い・戻ったときも、前に見た番号より大きくする"""
        with self._clock_lock:   # 数えるだけの間で、ファイルは待たない
            self._clock = max(self._clock + 1, time.time_ns())
            return self._clock

    def note_move(self, src, dst):
        """src を dst へ写し終え、これから元を消すこと（元を消せなかったときは、その逆）を控える（引っ越しの裏の糸で呼ぶ）"""
        move = (self._tick(), str(src), str(dst))
        self._moves.append(move)
        self._append_log(move)

    def end_moves(self):
        """引っ越しが 1 回終わった（失敗でも）。このファイルにはもう書かないので、行に映した後に片付けてよい"""
        if self.moves_log.exists():
            self._append_log(MOVES_END)
        self.moves_log = self._new_moves_log()

    def _new_moves_log(self) -> Path:
        return self.root / f"moves-{os.getpid()}-{uuid.uuid4().hex[:8]}.jsonl"

    def _append_log(self, row):
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            with self.moves_log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
        except OSError:
            pass   # 空きを作るための引っ越しもあるので、控えを書けなくても止めない。開いている間は覚えで付いて行く

    def _read_moves(self) -> tuple[list[tuple[int, str, str]], list[Path]]:
        """今ある控えを番号の順に並べた物と、書き手が終わっていて片付けてよいファイル"""
        moves, over = set(self._moves), []
        for path in self.root.glob("moves-*.jsonl"):
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                old = time.time() - path.stat().st_mtime > MOVES_KEEP
            except OSError:
                continue   # 今は読めない。次に読む
            for line in lines:
                try:
                    at, src, dst = json.loads(line)
                    moves.add((int(at), str(src), str(dst)))
                except (ValueError, TypeError):
                    continue   # 終わりの印か、書いている途中で落ちた行
            if old or lines and lines[-1] == json.dumps(MOVES_END):
                over.append(path)
        return sorted(moves), over

    def follow_moves(self) -> int:
        """控えのとおりに、移した絵の行の道を直し、済んだ控えを片付ける。直した数を返す。
        索引に書けないときは落とさず、行だけを直して控えを残す（moves_unsaved に訳が入る）"""
        moves, over = self._read_moves()
        if not moves and not over:
            return 0
        went = self._walk_moves(self.items, moves)
        n = len(went)
        if went:
            # 控えが書かれる前に、写しを新しい絵として並べていたら、その行を捨てる。何か付いている行は、消した別の絵の
            # 記録のこともあるので、移した絵に混ぜずに 2 行のまま残す
            from atelier.files import storage
            places = {storage._key(i["path"]): i for i in went}
            for i in list(self.items):
                kept = places.get(storage._key(i["path"]), i)
                if kept is not i and i["rating"] == NONE and not (i["tags"] or i["flags"] or i["note"] or i["verdict"]):
                    self.items.remove(i)
                    self._alias[i["id"]] = kept["id"]   # 画面が捨てた行を覚えている間に付けた評価も届かせる
        self._see_clock(moves)
        if self.unread:   # 前の一覧の行はまだ映していないので、控えは片付けない
            if n:
                try:
                    self._write_unsaved()
                except OSError:
                    pass
            return n
        if n and not self.moves_unsaved:
            self.moves_unsaved = "まだ保存していません"
        self._settle_moves(moves, over)
        return n

    def _settle_moves(self, moves, over: list[Path]):
        """行に映した控えを、索引に書けたら片付ける。書けなければ訳を moves_unsaved に置いて残す"""
        if self.moves_unsaved:
            try:
                self.save()
            except OSError as e:
                self.moves_unsaved = str(e) or type(e).__name__
                return
            try:   # 控えはこのあと片付けるので、写しの道も移した先にそろえる。前の道のままだと、戻したときに評価が絵に付かない
                self._write_rows(self.last_good)
            except OSError:
                pass
        done = set(moves)
        self._moves[:] = [m for m in self._moves if m not in done]   # 映している間に裏の糸が足した分は残す
        for path in over:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass   # 残っても、行の番号より前の控えなので 2 度は映らない

    def _see_clock(self, moves=()):
        """今ある行と控えの番号より後の番号を付けるようにする"""
        seen = max([i["placed"] for i in self.items] + [m[0] for m in moves], default=0)
        with self._clock_lock:
            self._clock = max(self._clock, seen)

    @staticmethod
    def _place_old_rows(items: list[dict], moves):
        """番号の無い行（前の版が書いた一覧）に番号を付ける。残っていた控えの元の道に、写した物とは別の絵が今あれば、
        その行は控えの後に前の版で足した絵なので、付いて行かせない"""
        from atelier.files import storage
        left: dict[str, list[tuple[int, str]]] = {}
        for at, src, dst in moves:
            left.setdefault(storage._key(src), []).append((at, dst))
        for i in items:
            if i["placed"] >= 0:
                continue
            i["placed"] = 0
            gone = left.get(storage._key(i["path"])) if left else None
            if gone and exists(i) and not any(_same_file(i["path"], dst) for _at, dst in gone):
                i["placed"] = gone[-1][0]

    @staticmethod
    def _walk_moves(items: list[dict], moves) -> list[dict]:
        """番号の順に並べた控えを、行ごとに最後までたどって道を直す（続けて移すと何段にもなる）。変えた行を返す"""
        from atelier.files import storage
        if not moves:
            return []
        at_place: dict[str, list[dict]] = {}
        for i in items:
            at_place.setdefault(storage._key(i["path"]), []).append(i)
        trail: dict[int, tuple[dict, list[str]]] = {}   # 動いた行と、たどった道
        for at, src, dst in moves:
            here = storage._key(src)
            going = [i for i in at_place.get(here, ()) if i["placed"] < at]
            if not going:
                continue
            at_place[here] = [i for i in at_place[here] if i["placed"] >= at]
            for i in going:
                trail.setdefault(id(i), (i, [i["path"]]))[1].append(dst)
                i["placed"] = at
            at_place.setdefault(storage._key(dst), []).extend(going)
        for i, places in trail.values():
            back = places[::-1]
            # 絵のある一番後の道。どこにも無ければ、フォルダーごと見えない（外付けを外した）一番後の道。それも無ければ元のまま
            i["path"] = (next((p for p in back if exists({"path": p})), None)
                         or next((p for p in back if not _folder_reachable({"path": p})), i["path"]))
        return [i for i, _places in trail.values()]

    def add_doc(self, src: str, note: str = "", tags: list[str] | None = None) -> dict:
        """資料を足す。元のファイルが消えても困らないよう、ライブラリーの置き場に写しを取る"""
        docs = self.root / "docs"
        docs.mkdir(parents=True, exist_ok=True)
        dst = docs / f"{uuid.uuid4().hex[:8]}-{Path(src).name}"
        shutil.copy2(src, dst)
        item = {"id": uuid.uuid4().hex[:12], "kind": "doc", "path": str(dst), "added": time.strftime("%Y-%m-%d %H:%M"),
                "text": "", "prompt": "", "style": "", "model": "", "seed": None, "rating": LIKE, "flags": [],
                "tags": [t.strip().lower() for t in (tags or []) if t.strip()], "note": note}
        self.items.insert(0, item)
        self.save()
        return item

    def has_work(self, path) -> bool:
        """path の絵がライブラリーの作品か"""
        from atelier.files import storage
        return any(i["kind"] == "work" and storage.same(i["path"], path) for i in self.items)

    def get(self, item_id: str) -> dict | None:
        item_id = self._alias.get(item_id, item_id)
        return next((i for i in self.items if i["id"] == item_id), None)

    def rate(self, item_id: str, rating: int):
        item = self.get(item_id)
        if item:
            item["rating"] = rating
            self.save()

    def set_flag(self, item_id: str, flag: str, on: bool):
        """好みとは別の軸の印（壊れてる など）を付ける・外す。評価には触らない"""
        item = self.get(item_id)
        if not item:
            return
        flags = [f for f in item.get("flags", []) if f != flag]
        if on:
            flags.append(flag)
        item["flags"] = flags
        self.save()

    # ---- 完成・未完成の判定（利用者が手で付ける） ----
    _VERDICT_KEYS = ("verdict", "verdict_at", "verdict_reason", "unfinished")

    def set_verdict(self, item_id: str, verdict: str | None, reason: str = "") -> dict | None:
        """利用者の判定を付ける。verdict は FINISHED・UNFINISHED、None は外して AI の判定に戻す。
        前の値を戻せるよう積み、判定の記録（verdicts.jsonl）に 1 行足す。付けた行を返す"""
        item = self.get(item_id)
        if not item or item.get("kind") != "work" or (verdict is not None and verdict not in VERDICT_WORD):
            return None
        self.verdict_undo.append((item_id, {k: item.get(k) for k in self._VERDICT_KEYS}))
        if verdict is None:
            item.update(verdict=None, verdict_at="", verdict_reason="", unfinished=bool(item.get("ai_unfinished")))
        else:
            item.update(verdict=verdict, verdict_at=time.strftime("%Y-%m-%d %H:%M"), verdict_reason=(reason or "").strip(),
                        unfinished=verdict == UNFINISHED)
        self.save()
        self._log_verdict(item, verdict)
        return item

    def can_undo_verdict(self, item_id: str | None = None) -> bool:
        return bool(self.verdict_undo) and (item_id is None or self.verdict_undo[-1][0] == item_id)

    def undo_verdict(self) -> dict | None:
        """直前の判定の付け替えを戻す。戻した行を返す（行が消えていれば None）"""
        while self.verdict_undo:
            item_id, before = self.verdict_undo.pop()
            item = self.get(item_id)
            if item is None:
                continue
            item.update(before)
            self.save()
            self._log_verdict(item, item.get("verdict"), undo=True)
            return item
        return None

    def _log_verdict(self, item: dict, verdict, undo: bool = False):
        """利用者の判定を、検品の学びの材料として 1 行ずつ残す（索引を作り直しても消えないよう別のファイルにする）"""
        row = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "path": item["path"],
               "ai": VERDICT_WORD[UNFINISHED if item.get("ai_unfinished") else FINISHED],
               "user": VERDICT_WORD.get(verdict, ""), "reason": item.get("verdict_reason", ""), "undo": undo}
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            with (self.root / "verdicts.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            pass   # 記録を書けなくても、判定そのものは索引に残っている

    def flagged(self, flag: str = BROKEN) -> list[dict]:
        """印の付いた作品。壊れてるの印の付いた絵は、検品の崩れの手本として残す"""
        return [i for i in self.items if i["kind"] == "work" and flag in i.get("flags", [])]

    def set_tags(self, item_id: str, tags: list[str], note: str | None = None):
        item = self.get(item_id)
        if item:
            item["tags"] = [t.strip().lower() for t in tags if t.strip()]
            if note is not None:
                item["note"] = note
            self.save()

    def remove(self, item_id: str):
        """一覧から外す。作品の絵は消さない（描いた絵の置き場に残る）。資料はライブラリーが取った写しだけを消す"""
        item = self.get(item_id)
        if not item:
            return
        self.items.remove(item)
        if item["kind"] == "doc":
            try:
                Path(item["path"]).unlink(missing_ok=True)
            except OSError:
                pass   # 別の機械の道や読めない場所。一覧から外すだけにする
        self.save()

    def take(self, paths: list[str]) -> list[dict]:
        """その絵の記録を一覧から外して返す（ごみ箱へ移すとき。戻すときに put_back で戻せるように記録ごと返す）"""
        want = {str(p) for p in paths}
        gone = [i for i in self.items if i["path"] in want]
        if gone:
            self.items = [i for i in self.items if i["path"] not in want]
            self.save()
        return gone

    def put_back(self, items: list[dict]):
        """ごみ箱から戻した記録を一覧に戻す。新しい順の並びを保つため、足した時刻で並べ直す"""
        have = {i["id"] for i in self.items}
        for i in items:
            i["placed"] = self._tick()   # 今その道に戻した。ごみ箱にある間の控えには付いて行かない
        self.items.extend(i for i in items if i["id"] not in have)
        self.items.sort(key=lambda i: i.get("added", ""), reverse=True)
        self.save()

    def relocate(self, item_id: str, path: str) -> bool:
        """ファイルが無い項目の道を、利用者が探した場所に付け替える"""
        item = self.get(item_id)
        if not item or not Path(path).is_file():
            return False
        before = item["path"]
        item["path"] = str(path)
        item["placed"] = self._tick()
        self.save()
        if item.get("verdict") == UNFINISHED:
            # 続きから描く一覧は道で引くので、旧い道の項目を外して新しい道で置き直す（旧い道の別の絵を開かないように）
            from atelier.files import pause_keep
            pause_keep.clear(pause_keep.key("image", str(before)))
            pause_keep.save(pause_keep.key("image", str(path)), "image", f"未完成にした絵「{Path(path).name}」",
                            {"path": str(path), "text": item.get("text", ""), "item": item["id"]})
        return True

    def missing(self) -> list[dict]:
        return [i for i in self.items if not exists(i)]

    def check(self) -> dict:
        """ライブラリーの中身を確かめる。何百件でも一気に見る（絵は読まず、あるかないかだけ見る）。
        CharacterDesigner の置き場を指す道で、AtelIer の置き場に絵がある物は「直せる物」として数える。
        絵のファイルには触らない。一覧のファイルそのものを読み直すので、開いてから外で変わっても今の姿を見る。
        返すのは、一覧の有無と形・行の数・作品と資料の数・ある物と無い物の数・
        無い物の道の指す先の組・無い物の一覧。文にするには format_check を使う"""
        from atelier.app import migrate
        home = self.root.parent
        places = migrate.source_places()
        index_exists = self.index.is_file()
        shape_error = "" if self.unread else self.trouble   # 開いたときに壊れていて、もう戻した物も伝える
        raw: list = []
        if index_exists:
            try:
                raw = json.loads(self.index.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                shape_error = f"一覧が読めません（{e}）"
                raw = []
        else:
            shape_error = "一覧がありません（ライブラリーは空です）"
        if not isinstance(raw, list):
            if not shape_error:
                shape_error = "一覧の形が違います（行の集まりではありません）"
            raw = []
        rows = _normalize(raw)
        dropped = len(raw) - len(rows)
        works = [r for r in rows if r["kind"] == "work"]
        docs = [r for r in rows if r["kind"] == "doc"]
        exist = [r for r in rows if exists(r)]
        missing = [r for r in rows if not exists(r)]
        groups: dict[str, int] = {}
        missing_items = []
        fixable = 0
        for row in missing:
            group = _check_group(row["path"], places, home)
            groups[group] = groups.get(group, 0) + 1
            target = migrate.rebase(row["path"], places, home)
            is_fixable = target is not None and target.is_file()
            if is_fixable:
                fixable += 1
            missing_items.append({"kind": row["kind"], "path": row["path"],
                                  "added": row.get("added", ""), "fixable": is_fixable})
        return {"index": str(self.index), "index_exists": index_exists, "shape_error": shape_error,
                "rows": len(raw), "dropped": dropped, "works": len(works), "docs": len(docs),
                "exist": len(exist), "missing": len(missing), "groups": groups,
                "fixable": fixable, "missing_items": missing_items}

    def works(self) -> list[dict]:
        """完成の作品（好み・学習・描き直しの候補に使う）。未完成の印の付いた絵は入れない"""
        return [i for i in self.items if i["kind"] == "work" and not i.get("unfinished")]

    def listing(self) -> list[dict]:
        """ライブラリーの作品の一覧に並べる物。完成も未完成も同じ一覧に入れる（未完成は印で見分ける）"""
        return [i for i in self.items if i["kind"] == "work"]

    @staticmethod
    def present(rows):
        """rows のうち、絵のファイルが今ある行を順に返す。フォルダーごと見えない作品（外付けを外している・フォルダーを
        消した）の行は索引に残るので、works や listing の絵を見せる・渡す・評価する側はここを通す。通さないと、
        無い絵がスマホの一覧の枠を占め、「この絵が好き」が無い絵に付いた。
        要る分だけ取り出せるよう 1 行ずつ返し、見えないフォルダーは 1 回だけ確かめる（切れた置き場は 1 回が遅い）"""
        away = set()
        for item in rows:
            folder = os.path.dirname(str(item.get("path") or ""))
            if folder in away:
                continue
            if exists(item):
                yield item
            elif not _folder_reachable(item):
                away.add(folder)

    def docs(self) -> list[dict]:
        return [i for i in self.items if i["kind"] == "doc"]

    # ---- 好み ----
    def profile(self, top: int = 8) -> dict:
        """好みの言葉・避ける言葉・よく選ぶ作風と模型。評価が少ないうちは空のまま（勝手に寄せない）"""
        like, dislike, strong = Counter(), Counter(), Counter()
        styles, models = Counter(), Counter()
        rated = 0
        for i in self.items:
            if i.get("unfinished"):
                continue   # 未完成の絵は好みに数えない
            words = set(_tags(i.get("prompt", ""))) | set(i.get("tags", []))
            words -= COMMON
            if i["rating"] == LIKE:
                rated += 1
                like.update(words)
                if i.get("style") and i["style"] != "おまかせ":
                    styles[i["style"]] += 1
                if i.get("model"):
                    models[i["model"]] += 1
            elif i["rating"] in AVOID_WEIGHT:
                rated += 1
                weight = AVOID_WEIGHT[i["rating"]]
                for word in words:
                    dislike[word] += weight
                    if i["rating"] != DISLIKE:
                        strong[word] += weight
            # 印（壊れてる）は好みに数えない。好きだけど壊れている絵も、上の評価のとおりに数える
        tags = [t for t, n in like.most_common() if n >= MIN_SEEN and n > dislike[t]][:top]
        # いまいちだけの言葉は、好きに 1 度も出ないときだけ避ける（前の版と同じ）。
        # 嫌い・不快の言葉は、好きに出た回数より重ければ避ける
        avoid = [t for t, n in dislike.most_common() if n >= MIN_SEEN and (like[t] == 0 or strong[t] > like[t])][:top]
        return {"tags": tags, "avoid": avoid, "style": styles.most_common(1)[0][0] if styles else "",
                "model": models.most_common(1)[0][0] if models else "", "rated": rated,
                "liked": sum(1 for i in self.items if i["rating"] == LIKE),
                "broken": len(self.flagged(BROKEN))}
