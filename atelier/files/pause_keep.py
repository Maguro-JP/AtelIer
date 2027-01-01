"""一時停止して、その時点の状態を残す。時間切れ・メモリ不足・見張りで処理を打ち切るとき、捨てずにここへ書き、
次は同じ所から続ける（進み具合の欄の「再開」、起動したときの「続きから」）。

前は打ち切ると、描いた途中の工程・一括生成の残り・取りかけの模型が全部消え、始めからやり直すしかなかった。
利用者が押す緊急停止はここを通さない（止めたい物を勝手に続けない）。

置き場は作業の自動保存（project.autosave_path）と同じフォルダーの paused/。アプリを閉じても残る。
1 件は <鍵>.json（画面に出す見出しと、再開に要る頼みの値）と <鍵>.pickle（途中の絵や工程の状態。無い件もある）。
pickle は自分で書いた物だけを読む（この置き場の外の物は読まない）。
"""
from __future__ import annotations

import hashlib
import json
import os
import pickle
import time
from pathlib import Path
from typing import Callable

ROOT: Path | None = None   # 試験が置き場を差し替える


class PhaseInstallFailed(RuntimeError):
    """A mandatory Pro stage never reached its drawing layer."""


class Paused(Exception):
    """一時停止した。key の件を読めば続きから始められる"""

    def __init__(self, msg: str, key: str | None = None):
        super().__init__(msg)
        self.key = key


def root() -> Path:
    if ROOT is not None:
        return ROOT
    # project.autosave_path() と同じ置き場（HOME/autosave）。描く処理から画面の部品（PySide6）を読まないよう、ここで組む
    from atelier.files.paths import HOME
    return HOME / "autosave" / "paused"


def key(*parts) -> str:
    return hashlib.sha1(json.dumps([str(p) for p in parts], ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def fresh_key(*parts) -> str:
    """新しく描き始める回の鍵。同じ頼み・種で一時停止した前の回の記録が残っていれば、番号を足した別の鍵にする。
    前は頼みの値だけの鍵をいつも使い、同じ頼みの新しい回が、前の回の途中を上書きし、描き終えると消した"""
    k, n = key(*parts), 1
    while any((root() / f"{k}{suf}").exists() for suf in (".json", ".pickle")):
        n += 1
        k = key(*parts, f"{n} 回目")
    return k


def is_pause(e: BaseException) -> bool:
    """止めて捨てる代わりに一時停止にする打ち切りか。メモリの見張り・メモリ不足・進みの止まり・取得の切れ。
    TimeoutError は、進みが止まってから測った見張り（progress_watch）と、届く物が途切れた取得だけが出す。
    描き進んでいる回を、全体の秒で一時停止にはしない"""
    if isinstance(e, Paused):
        return True
    if type(e).__name__ in ("Stopped",):
        return False   # 利用者の緊急停止はそのまま止める
    if type(e).__name__ in ("MemoryDanger", "Resumable", "FetchPaused") or isinstance(e, (MemoryError, TimeoutError)):
        return True
    try:
        from atelier.ai.engine import is_oom
        return is_oom(e)
    except Exception:   # noqa: BLE001
        return False


def save(k: str, kind: str, label: str, job: dict | None = None, state=None) -> Path:
    """1 件を書く。kind は phases・draw・batch・fetch。job は再開に要る頼みの値（JSON に書ける物）、state は途中の状態"""
    d = root()
    d.mkdir(parents=True, exist_ok=True)
    head = {"key": k, "kind": kind, "label": label, "job": job or {}, "has_state": state is not None,
            "at": time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() + 9 * 3600)) + "（日本時間）"}
    p = d / f"{k}.json"
    # 本文（pickle）と見出し（JSON）は組で読む。両方を別の名前に書き終えてから入れ替える。
    # 前は JSON だけを直に上書きし、書く途中で落ちると見出しが壊れて一覧（listing）から消え、残った本文を再開できなかった。
    # どちらかを書けなかったら何も入れ替えず、前に保存した組をそのまま残す（次の保存で新しい組に替わる）
    parts = []
    try:
        if state is not None:
            part = d / f"{k}.pickle.part"
            parts.append(part)
            part.write_bytes(pickle.dumps(state, protocol=pickle.HIGHEST_PROTOCOL))
        head_part = d / f"{k}.json.part"
        parts.append(head_part)
        head_part.write_text(json.dumps(head, ensure_ascii=False, indent=1), encoding="utf-8")
    except BaseException:
        for q in parts:
            q.unlink(missing_ok=True)
        raise
    if state is not None:
        (d / f"{k}.pickle.part").replace(d / f"{k}.pickle")
    head_part.replace(p)
    return p


def info(k: str) -> dict | None:
    try:
        got = json.loads((root() / f"{k}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(got, dict) and got.get("kind") == "phases" and isinstance(got.get("label"), str):
        # 前の版が残した件の見出しは、工程を前の名前で書いている。「続きから: …」に出すときは今の名前にする
        # （工程に分けて描く回の見出しだけ。ほかの件の見出しには利用者の頼みの言葉が入るので触らない）
        from atelier.ai.phases import read_old_label
        got["label"] = read_old_label(got["label"])
    return got


def state(k: str):
    """途中の状態。無い・読めない件は None（始めからやり直す）"""
    p = root() / f"{k}.pickle"
    try:
        # 読むのはこのアプリが自分のデータの置き場に書いたファイルだけ。中身はモデルの途中の状態（テンソル）で、JSON にできない
        return pickle.loads(p.read_bytes()) if p.exists() else None   # noqa: S301
    except Exception:   # noqa: BLE001  古い版の状態など。読めなければ始めから
        return None


def listing() -> list[dict]:
    """残っている件。新しい順"""
    d = root()
    if not d.exists():
        return []
    out = []
    def written(q) -> float:
        try:
            return q.stat().st_mtime
        except OSError:   # 並べている間に、再開や片付けで消えた件。下の info が読めずに飛ばす
            return 0.0
    for p in sorted(d.glob("*.json"), key=written, reverse=True):
        got = info(p.stem)
        if got:
            out.append(got)
    return out


def saved_at(k: str) -> int | None:
    """その件を最後に書いた時刻（ns）。再開した回が続きを残し直したかを見分ける。記録が無ければ None"""
    try:
        return (root() / f"{k}.json").stat().st_mtime_ns
    except OSError:
        return None


def put_last(k: str):
    """その件を残したまま、一覧（listing）の最後に回す。再開しても進めなかった件が先頭に居続けると、
    「再開」がいつも同じ件を指し、ほかの件に届かない。順は記録の時刻だけで決まるので、アプリを開き直しても変わらない"""
    others = [at for p in root().glob("*.json") if p.stem != k and (at := saved_at(p.stem)) is not None]
    if others and saved_at(k) is not None:
        at = min(others) - 10 ** 9
        os.utime(root() / f"{k}.json", ns=(at, at))


def set_seeds(k: str, seeds: list, label: str):
    """1 回で描く件（draw）の、まだ描いていない種と見出しだけを書き直す。元にする絵（pickle）はそのまま。
    書く途中で落ちても前の記録が残るように、別の名前に書いてから入れ替える（save と同じ）"""
    p = root() / f"{k}.json"
    head = json.loads(p.read_text(encoding="utf-8"))
    head["job"]["seeds"], head["label"] = list(seeds), label
    part = root() / f"{k}.json.part"
    part.write_text(json.dumps(head, ensure_ascii=False, indent=1), encoding="utf-8")
    part.replace(p)


def clear(k: str | None):
    if not k:
        return
    for suf in (".json", ".pickle", ".json.part", ".pickle.part"):
        (root() / f"{k}{suf}").unlink(missing_ok=True)


def wait_memory(need_gb: float, wait_s: float = 120.0, step_s: float = 5.0, free: Callable[[], float] | None = None,
                sleep: Callable[[float], None] = time.sleep, stopped: Callable[[], bool] = lambda: False) -> bool:
    """模型を降ろしたあと、空きが need_gb になるまで待つ。空けば True。
    wait_s は待つ全体の秒ではなく、空きが増えない（ほかの進みも無い）まま待つ秒。空きが前の一番多い所より
    増えた回と、回のほかの進み（progress_watch.beat）が届いた回は、そこから数え直す。
    前は空きが増え続けていても 120 秒で一時停止にしていた。増えなくなってから wait_s 待っても空かなければ False（呼び手が一時停止にする）"""
    from atelier.ai import progress_watch
    if free is None:
        def free():
            try:
                import psutil
                return psutil.virtual_memory().available / 1e9
            except Exception:   # noqa: BLE001  測れなければ待たない
                return float("inf")
    waited = [0.0]
    best = [free()]
    if best[0] >= need_gb:
        return True

    def grew():
        return round(best[0], 2)   # 0.01GB より細かい揺れは進みに数えない

    watch = progress_watch.StallClock(wait_s, grew, clock=lambda: waited[0])
    while True:
        if stopped() or watch.stalled():
            return False
        sleep(step_s)
        waited[0] += step_s
        now = free()
        if now >= need_gb:
            return True
        best[0] = max(best[0], now)
