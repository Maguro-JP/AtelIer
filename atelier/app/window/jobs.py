"""裏で回す処理（描く仕事、時間のかかる処理）と、止める旗の扱い"""
from __future__ import annotations

from PySide6.QtCore import QObject
from PySide6.QtCore import Qt
from PySide6.QtCore import Signal
from atelier.ai.engine import Studio
from atelier.paint.canvas import preload
import threading
import time
import weakref


class PhaseAsk(QObject):
    """Pro モードの工程の確かめ。描く糸から呼ばれ、画面の糸に窓を出させて、答えが来るまで描く糸を待たせる。
    待つ間も止めるボタンは効く（止める旗を 0.2 秒ごとに見る）"""
    ask = Signal(object)

    def __init__(self, window, job=None):
        super().__init__()
        self.window = window
        self.job_ref = weakref.ref(job) if job is not None else None
        studio = job.studio if job is not None else getattr(window, "job_studio", None) or window.studio
        self.painter = getattr(studio, "painter", None)
        self.ask.connect(self._show, Qt.QueuedConnection)

    def __call__(self, i, name, image, row):
        import threading
        box = {"event": threading.Event(), "answer": "go", "i": i, "name": name, "image": image, "row": row}
        self.ask.emit(box)
        while not box["event"].wait(0.2):
            if getattr(self.painter, "stop", False) is True:
                break
        return box["answer"]

    def _current_owner(self):
        if self.job_ref is None:
            return True
        job = self.job_ref()
        w = self.window
        return (job is not None and w.thread is not None and job is w._worker
                and job.phase_document_epoch == w.canvas.document_epoch)

    def _show(self, box):
        try:
            if not self._current_owner():
                return  # Keep the neutral answer, but always release the worker.
            answer = self.window.ask_phase(box["i"], box["name"], box["image"], box["row"])
            if self._current_owner():
                box["answer"] = answer
        finally:
            box["event"].set()


class DraftAck:
    """The workspace must install a mandatory layer, not just release the wait."""

    def __init__(self, mandatory=False):
        from threading import Event
        self.event = Event()
        self.mandatory = mandatory
        self.error = None
        self.stale = False

    def wait(self, timeout):
        return self.event.wait(timeout)

    def set(self):
        self.event.set()


class Job(QObject):
    """AI の 1 回分を裏で回す。描く（枚数分）か、直す（regions を渡したとき）"""
    status = Signal(str)
    preview = Signal(object)   # 描いている途中の絵（PIL）
    draft_ready = Signal(object, object, object)  # 仕事、工程の絵、描き終わりの合図
    base_thumb = Signal(object)   # 土台の絵（PIL）。見せる絵ではないので preview とは別の通り道で渡す（デバッグの重ね表示用）
    one = Signal(str, str)     # 1 枚できた（描く言葉、置き場）
    done = Signal()
    failed = Signal(str)

    def __init__(self, studio: Studio, text: str, seeds, base=None, strength: float = 0.6, size=None, style: str = "",
                 regions=None, reference=None, ref_scale: float = 0.6, meta: dict | None = None, check: bool = True,
                 resume: bool = False, phase_resume: str | None = None):
        super().__init__()
        self.phase_confirm = None
        self.phase_document_epoch = None
        self.seeds = [seeds] if isinstance(seeds, int) else list(seeds)
        self.studio, self.text, self.style = studio, text, style
        self.base, self.strength, self.size = base, strength, size
        self.regions, self.reference, self.ref_scale, self.meta = regions, reference, ref_scale, meta or {}
        self.check = check
        self.resume = resume   # 一時停止の続きから描く回か。新しい描画は、同じ頼み・種でも前の途中を引き継がない
        self.phase_resume = phase_resume   # Pro は選んだ途中保存の鍵で再開する
        self.resume_key = None   # 再開した一時停止の鍵。描き終えるまで記録を消さない（受け付けられずに落ちた回は残して、もう一度選べる）
        # 窓から再開した回か。記録は、描き終えたときでなく、窓が絵を受け取ったとき（received）に片付ける。
        # 描き終えた瞬間に消すと、画面に届く前に「止める」を押した回で、絵も記録も残らなかった（B-741）
        self.record_by_window = False
        self._record_lock = threading.RLock()   # 記録は裏の糸（一時停止）と画面の糸（受け取り）の両方が書く
        # 受け付けた時点の描き方。描いている間に画面で切り替えても、同じ依頼の残りの枚は同じ描き方で描く（次の依頼から効かせる）
        self.way = getattr(studio, "way", None)
        # 1 枚ごとの描き終わりの状態（検品を通ったか、工程、聞いて止まったか）。studio の記録は次の枚を描くと上書きされ、
        # 窓が前の枚の知らせを後から受け取ると、後の枚の状態で前の枚を分けていた。置き場ごとに控え、窓が受け取るときに取る
        self.completions: dict[str, dict] = {}
        self.tid = None   # 走っている裏の糸の番号。緊急停止がここへ Stopped を投げ込む
        self.held: list[str] = []   # 検品で保留になった枚の記録の鍵。窓が、終わったときに「再開」を出すかを決める
        self.checks = []   # 描いた 1 枚ごとの (検品を通ったか, 残った崩れ)。窓が描き終えたあとに読む
        self._last_preview = 0.0
        self._wait_for_drafts = False
        fresh_stop(studio, self)

    PREVIEW_GAP = 0.4   # 途中の絵を画面に渡す間（秒）

    def connect_preview(self, window):
        if self.phase_document_epoch is None:
            self.phase_document_epoch = getattr(getattr(window, "canvas", None), "document_epoch", None)
        self.preview.connect(window.show_preview)
        self.draft_ready.connect(window.show_draft_preview, Qt.QueuedConnection)
        self._wait_for_drafts = True

    def _preview(self, img):
        """途中の絵は工程ごとに届く。全部を画面の糸に積むと、速い模型では置く処理が溜まって画面とメモリを圧迫したので、間を空けて渡す"""
        from atelier.ai import progress_watch
        from atelier.ai.phases import BASE_TAG, PHASE_TAG
        from atelier.paint.pro_layers import COLOR_KINDS, LINE_KINDS
        progress_watch.beat()   # 途中の絵は進み（止まった見張りはここから数え直す）
        info = getattr(img, "info", {})
        tag = info.get(PHASE_TAG) or {}
        layer = tag.get("layer", tag.get("phase"))
        # Plus の色はレイヤーへ直描きしないが、最後の見せ方が終わる前に仕事を完了しない。
        plus_color = layer in COLOR_KINDS and bool(tag.get("plus_trace"))
        if self._wait_for_drafts and (plus_color or tag.get("draw_on_layer") or layer in LINE_KINDS):
            mandatory = bool(tag.get("draw_on_layer") and not tag.get("plus_trace")
                             and layer in ("線画", "清書") + COLOR_KINDS)
            drawn = DraftAck(mandatory=mandatory)
            self.draft_ready.emit(self, img, drawn)
            while not drawn.wait(0.1):
                self._stopped()
            self._stopped()
            if drawn.stale:
                from atelier.ai.engine import Stopped
                raise Stopped("描画先が変わりました")
            if drawn.error:
                from atelier.files.pause_keep import PhaseInstallFailed
                raise PhaseInstallFailed(drawn.error)
            if tag.get("plus_trace") and layer in LINE_KINDS + COLOR_KINDS:
                from atelier.ai.plus_pipeline import PlusReplayIncomplete
                receipt = getattr(drawn, "plus_receipt", {})
                if not receipt.get("accepted"):
                    raise PlusReplayIncomplete(layer, receipt.get("reason") or "筆の完了を確認できません",
                                               receipt.get("partial"))
            return
        if PHASE_TAG in info or BASE_TAG in info:
            # 工程の絵は間引かない（間引くと描けた工程が窓に出なかった）。土台の絵も 1 枚だけなのでそのまま渡す
            self.preview.emit(img)
            return
        now = time.monotonic()
        if now - self._last_preview < self.PREVIEW_GAP:
            return
        self._last_preview = now
        self.preview.emit(img)

    _preview.apart = True   # 工程の流れは、絵を渡したら筆を待たずに次の計算へ進み、検品の前に wait_only の印で描き終わりを待つ

    def _base(self, img):
        """土台の絵の渡し口。1 回の描画で 1 枚だけ届く。preview（見せる絵）には混ぜない"""
        self.base_thumb.emit(img)

    def _say(self, msg: str):
        """工程の知らせ。止める旗が立っていれば、ここで止める（旗を見ない工程の区切りでも止まる）"""
        from atelier.app import debug_log as debuglog
        from atelier.ai import progress_watch
        from atelier.ai.engine import check_stop
        check_stop()
        progress_watch.beat()   # 工程・歩の知らせは進み
        debuglog.log("工程", msg)
        self.status.emit(msg)

    def run(self):
        guarded(self, self._run)

    def _run(self):
        self.studio.proposal = bool(self.meta.get("proposal"))   # 案を並べる回は、案を描くだけにして速く出す
        try:
            if isinstance(self.studio, Studio):
                with self.studio.phase_confirmation_for_job(self.phase_confirm):
                    self._run_job()
            else:
                self._run_job()
        finally:
            self.studio.proposal = False

    def _run_job(self):
        try:
            if self.regions is not None:
                # 種が 2 つ以上なら、同じ所を種ごとに直して案として返す（窓の側で並べて選ぶ）
                for i, seed in enumerate(self.seeds, 1):
                    if len(self.seeds) > 1:
                        self.status.emit(f"{i}/{len(self.seeds)} 枚目を直します")
                    prompts, path = self.studio.fix(self.base, self.regions, seed, on_status=self._say,
                                                    style=self.style, strength=self.strength, reference=self.reference,
                                                    ref_scale=self.ref_scale, check=self.check,
                                                    **({"source": self.meta["source"]} if self.meta.get("source") else {}))
                    self._stopped()
                    preload(path)
                    self.one.emit(" / ".join(prompts), str(path))
            else:
                self._draw_all()
            if not self.record_by_window:
                self._drop_resumed()
            self.done.emit()
        except Exception as e:  # 描けなかった理由を、次に何をすればよいか分かる日本語で会話に出す
            from atelier.app import debug_log as debuglog
            from atelier.files import pause_keep as pausekeep
            if pausekeep.is_pause(e) and self.regions is None:
                with self._record_lock:
                    self.paused = self._keep_paused(e)
                self.failed.emit(PAUSED_HEAD + str(e).splitlines()[0])
                return
            self.trace = debuglog.exception("描く・直す", e)
            from atelier.ai.engine import explain
            self.failed.emit(explain(e))   # 何が起きたかを 1 行で返す（「描けませんでした」の決まり文句は付けない）

    def _keep_paused(self, e) -> str:
        """メモリ・時間の打ち切りを、止めて捨てずに一時停止として残す。工程に分けて描いた回は phases.py が途中の工程まで残している。
        1 回で描く回は、まだ描いていない種と頼みを残し、「再開」でその種から描く。返すのは pausekeep の鍵"""
        from atelier.files import pause_keep as pausekeep
        k = getattr(e, "key", None) or getattr(e.__cause__, "key", None)
        # 止まった枚の位置から先だけを残す。描けた枚数から数えると、先に描けずに飛ばした枚があるとき、保存済みの枚まで再開の範囲に入った（#524）
        left = self.seeds[getattr(self, "at", getattr(self, "drawn", 0)):] or self.seeds
        job, given = self._pause_job(left)
        failed = list(getattr(self, "failed_seeds", None) or [])
        if failed:
            job["failed"] = failed   # 先に描けなかった枚は、再開の範囲（seeds）とも保存済みの枚とも分けて残す
        if k and pausekeep.info(k):
            self._keep_rest(k, failed)
            return k
        k = pausekeep.key("draw", self.text, left[0], self.style)
        if k != self.resume_key:   # 自分が再開した記録でなければ、同じ頼みの別の回の記録を上書きしない
            k = pausekeep.fresh_key("draw", self.text, left[0], self.style)
        lost = f"。描けなかった種 {'、'.join(map(str, failed))}" if failed else ""
        pausekeep.save(k, "draw", f"「{self.text[:30]}」を描く途中で一時停止（種 {left[0]} から{lost}）", job, given)
        if self.resume_key != k:
            self._drop_resumed()   # 再開した前の記録は、新しく残した記録に置き換える（同じ件を 2 つ並べない）
        return k

    def _pause_job(self, seeds: list) -> tuple[dict, dict | None]:
        """seeds を描く続きの記録に要る値と、元にするラフ・参考画像。元の絵を残さないと、再開した枚がラフを無視した別の絵になった"""
        job = {"text": self.text, "seeds": seeds, "style": self.style, "size": list(self.size) if self.size else None,
               "meta": self.meta, "model": getattr(self.studio.painter, "model", "")}
        given = {name: x.copy() for name, x in (("base", self.base), ("reference", self.reference)) if x is not None}
        if given:
            job.update(given=list(given), strength=self.strength, ref_scale=self.ref_scale)
        return job, given or None

    def _keep_rest(self, k: str, failed: list):
        """止まった枚は工程の記録 k が持つ。まだ描いていない枚を別の記録に残す（前は k だけを残し、残りの枚が消えた）"""
        import os
        from atelier.files import pause_keep as pausekeep
        rest = self.seeds[getattr(self, "at", 0) + 1:]
        if not rest:
            self._drop_resumed()   # 再開した記録の枚は、全部描いたか k に移った
            return
        job, given = self._pause_job(rest)
        if failed:
            job["failed"] = failed
        own = self.resume_key or pausekeep.fresh_key("draw", self.text, rest[0], self.style)
        try:
            path = pausekeep.save(own, "draw", self._rest_label(rest), job, given)
            at = (pausekeep.root() / f"{k}.json").stat().st_mtime - 1
            os.utime(path, (at, at))   # 一覧は新しい順。止まった枚の続きを先に出す
        except OSError as e:   # 残りを書けなくても、止まった枚の一時停止は窓へ知らせる
            self.status.emit(f"まだ描いていない {len(rest)} 枚の続きを残せませんでした（{e}）")

    def _drop_resumed(self):
        """再開した一時停止の記録を消す。描き終えたか、新しい記録に置き換えたときだけ呼ぶ"""
        k, self.resume_key = self.resume_key, None
        if k:
            from atelier.files import pause_keep as pausekeep
            pausekeep.clear(k)

    def received(self, seed, asked: bool = False):
        """種 seed の絵を窓が受け取った。再開した記録から、その枚を外す。全部外れたら記録を消す。
        保留（asked）の枚は自分の工程の記録を持つので、工程の記録から再開した回では消さない"""
        if not self.record_by_window:
            return
        from atelier.files import pause_keep as pausekeep
        with self._record_lock:
            if self.phase_resume is not None:
                if not asked:
                    pausekeep.clear(self.phase_resume)
                return
            rec = pausekeep.info(self.resume_key) if self.resume_key else None
            seeds = list(((rec or {}).get("job") or {}).get("seeds") or [])
            if seed not in seeds:
                return   # 一時停止が先に残りだけへ書き直した
            seeds.remove(seed)
            if not seeds:
                self._drop_resumed()
                return
            try:
                pausekeep.set_seeds(self.resume_key, seeds, self._rest_label(seeds))
            except OSError as e:   # 書けなければ前の記録のまま。続きでもう一度描くだけで、失う物は無い
                from atelier.app import debug_log as debuglog
                debuglog.exception("続きの記録の書き直し", e)

    def _rest_label(self, seeds: list) -> str:
        return f"「{self.text[:30]}」のまだ描いていない {len(seeds)} 枚（種 {seeds[0]} から）"

    def _draw_one(self, seed):
        self._stopped()
        if self.way is not None and getattr(self.studio, "way", None) != self.way:
            self.studio.way = self.way   # 受け付けた時点の描き方で描く（窓は描いている間、描き方を変えない。_apply_way）
        if self.phase_resume is not None:
            prompt, path = self.studio.resume_phases(self.phase_resume, on_status=self._say, on_preview=self._preview, on_base=self._base,
                                                       **({"keep_record": True} if self.record_by_window else {}))
        else:
            extra = dict(reference=self.reference, ref_scale=self.ref_scale) if self.reference is not None else {}
            # 落ちても止めず、軽い設定・小さい大きさ・別の模型・別の種と段を下げて描く（engine.Studio.draw_anyway）
            draw = getattr(self.studio, "draw_anyway", None) or self.studio.draw   # 段を下げる形を持たない描き手（試験の偽物など）はそのまま描く
            prompt, path = draw(self.text, seed, on_status=self._say, base=self.base, strength=self.strength, size=self.size,
                                on_preview=self._preview, on_base=self._base, style=self.style, meta=self.meta,
                                # 工程の記録の無い枚は、Pro では工程の始めから描く。続きからと頼むと「工程が読めない」と断られ、いつまでも描けなかった
                                resume=self.resume and self.way != "phases", **extra)
        self._stopped()
        # 検品を通ったかを 1 枚ごとに覚える。studio の記録は次の枚を描くと上書きされるので、描いた直後にこの糸で写す。
        # 窓はこれを見て、通らなかった絵が 1 枚でもあれば「描けました」と出さない
        self.checks.append((getattr(self.studio, "last_passed", None), list(getattr(self.studio, "last_left", None) or [])))
        preload(path)   # 置くときに画面の糸で絵を読まないよう、ここ（裏の糸）で先に読む
        # 工程に分けて描いた絵か（Pro モード）を、絵を渡す前にここへ控える。窓は置くときにこれも見る（_pro_drawing）。
        # 描き手の工程の記録は次の枚を描き始めると戻るので、枚数が 2 枚以上の回では、窓が前の枚を置く前に消えていることがある
        self.phased = bool(getattr(self.studio, "last_phases", None))
        done = {**self._completion(), "seed": seed}
        self.completions[str(path)] = done
        if (done["asked"] or {}).get("key"):
            self.held.append(done["asked"]["key"])
            self.received(seed, asked=True)   # 保留の絵と工程は自分の記録にある。残りの記録に置いたままだと、続きでもう一度描いて保留が増える
        self.one.emit(prompt, str(path))

    def _completion(self) -> dict:
        """描いた直後の 1 枚の状態の写し。窓は前の枚の知らせを、次の枚を描き始めたあとに受け取ることがある"""
        import copy
        st = self.studio
        rows = getattr(st, "last_phases", None)
        check = getattr(st, "last_check", None)
        try:
            check = copy.deepcopy(check)
        except Exception:   # noqa: BLE001  写せない物は、そのまま渡す（知らせを出すのに使うだけ）
            pass
        return {"way": getattr(st, "way", None),
                "phases": [dict(r) if isinstance(r, dict) else r for r in rows] if rows else rows,
                "passed": getattr(st, "last_passed", None),
                "asked": copy.copy(getattr(st, "last_asked", None)),
                "lost": list(getattr(st, "last_lost", None) or []),
                "check": check}

    def _draw_all(self):
        """枚数分を描く。1 枚が描けなくても残りを描き続け、描けなかった枚と理由を覚えて最後に知らせる。
        前は 1 枚の例外が外へ抜けて、まだ描いていない枚まで全部取り消された"""
        from atelier.app import debug_log as debuglog
        from atelier.ai.engine import Stopped, explain
        from atelier.ai.plus_pipeline import PlusReplayIncomplete
        self.drawn, self.reasons, self.failed_seeds = 0, [], []
        many = len(self.seeds) > 1
        for i, seed in enumerate(self.seeds, 1):
            self.at = i - 1   # 今描いている枚の位置。一時停止の再開はここから（_keep_paused）
            debuglog.log("工程", f"{i}/{len(self.seeds)} 枚目を描きます（種 {seed}）", mem=True)
            self.status.emit(f"{i}/{len(self.seeds)} 枚目を描きます")   # 進みの見出しに何枚目かを出す
            try:
                self._draw_one(seed)
                self.drawn += 1
            except Stopped:
                raise
            except Exception as e:   # noqa: BLE001  1 枚だけの失敗で、ほかの枚を取り消さない
                from atelier.files import pause_keep as pausekeep
                if isinstance(e, PlusReplayIncomplete):
                    # 筆の見せ方が最後まで届かなかったのは、その 1 枚の失敗。利用者が止めたときだけ止め、残りの枚は描く
                    # （前は止めたのと同じ扱いにして、残りの枚まで描かずに終えていた）
                    self._stopped()
                if not many or "描きません" in str(e) or pausekeep.is_pause(e):   # メモリ・時間の打ち切りは一時停止にして残りを残す
                    raise   # 1 枚だけの頼みと、描かない頼み（childsafe）は、今までどおり理由を返して終える
                self.trace = debuglog.exception(f"{i} 枚目", e)
                self.failed_seeds.append(seed)
                self.reasons.append(f"{i} 枚目: {explain(e)}")
                self.status.emit(f"{i} 枚目は描けませんでした（{explain(e)}）。残りを描きます")
        if many and not self.drawn:
            raise RuntimeError("、".join(self.reasons[:3]))

    def _stopped(self):
        """止められたあとに返ってきた絵（直しの途中で抜けた物など）は置かずに捨てる。キャンバスは元のまま"""
        from atelier.ai.engine import STOP, Stopped
        if STOP.is_set() or getattr(self.studio.painter, "stop", False) is True:
            raise Stopped("止めました")


PAUSED_HEAD = "一時停止しました: "   # fail がこの頭を見て「再開」のボタンを出す


def fresh_stop(studio=None, obj=None):
    """裏の 1 回分を始める前に、止める旗を戻す（戻すのはここと guarded だけ）。
    前の回が止めたあとの後片付け中（WORK を持っている）なら、ここでは戻さない。戻すと後片付け中の前の回の旗まで消え、
    前の回が最後まで描き続けて、新しい回はその間ずっと待たされた。そのときは guarded が WORK を取ってから戻す"""
    from atelier.ai.engine import STOP, WORK
    if obj is not None:
        obj._stop_seen = getattr(STOP, "count", 0)   # 作った時点までに押された「止める」の数。これより後の「止める」はこの回に効かせる
    if WORK.locked():
        if obj is not None:
            obj._clear_later = True
        return
    _clear_stop(studio)


def _clear_stop(studio=None):
    from atelier.ai.engine import STOP
    STOP.clear()
    painter = getattr(studio, "painter", None)
    if painter is not None and "stop" in vars(painter):
        painter.stop = False   # 試験の偽の模型など、自分の旗を持つ物


def guarded(obj, body):
    """裏の 1 回分を、1 つずつ・止められる形で走らせる。前の回が止めたあとの後片付け中なら終わるのを待つ。
    緊急停止が投げ込む Stopped は、どこで届いても failed で返す"""
    import threading
    from atelier.ai.engine import STOP, WORK, Stopped
    try:
        if not WORK.acquire(blocking=False):
            obj.status.emit("前の処理の後片付けを待っています")
            # 待つ間も止める旗を見る。前は旗を見ずに待ち続け、前の回が終わらないと「止める」も効かずに止まって見えた
            from atelier.ai.engine import STOP
            painter = getattr(getattr(obj, "studio", None), "painter", None)
            while not WORK.acquire(timeout=0.2):
                # この回が作られたあとに押された「止める」だけを、この回への物とする。作られる前に押された分は
                # 前の回への物で、旗が残っていてもこの回を止めない（_stop_seen と count の照合。_clear_later と同じ物差し。
                # 前は旗が立っているだけで止めていたので、前の回を止めた押下が残っていると、新しい回が待った瞬間に
                # 「止めました」になって本体が走らなかった。バグ捜し 2026-12-03 の項目7）
                pressed = getattr(STOP, "count", 0) != getattr(obj, "_stop_seen", 0)
                own = painter is not None and "stop" in vars(painter) and getattr(painter, "stop", False) is True
                if pressed or own:
                    raise Stopped("止めました")
        try:
            if getattr(obj, "_clear_later", False):
                # 前の回の後片付けを待っていた。待つ間に押された「止める」はこの回へのものなので、そのときは始めずに止める。
                # 押されていなければ、前の回のために立てた旗をここで戻す
                obj._clear_later = False
                if getattr(STOP, "count", 0) != getattr(obj, "_stop_seen", 0):
                    raise Stopped("止めました")
                _clear_stop(getattr(obj, "studio", None))
            obj.tid = threading.get_ident()
            body()
        finally:
            # 緊急停止が tid を読んだ直後に描き終えると、投げ込んだ Stopped がこの後片付けの中で届くことがある。
            # 鍵を返す前に届くと鍵が返らず、次からの頼みが全部「後片付けを待っています」のまま進まなかったので、
            # 鍵を返すのは内側の finally に置き、どこで届いても必ず返す
            try:
                obj.tid = None
            finally:
                WORK.release()
    except Stopped:
        obj.failed.emit("止めました")
    except BaseException as e:   # noqa: BLE001  落ちても画面に必ず返す
        from atelier.app import debug_log as debuglog
        obj.trace = debuglog.exception("裏の処理", e)
        obj.failed.emit(f"できませんでした: {e}")


class Task(QObject):
    """時間のかかる処理（拡大など）を裏で回す。fn(on_step) の返りを done で返す"""
    status = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.tid = None
        fresh_stop(None, self)

    def _step(self, i, n):
        from atelier.ai import progress_watch
        from atelier.ai.engine import check_stop
        check_stop()
        progress_watch.beat()
        self.status.emit(f"描いています（{i}/{n}）")

    def run(self):
        guarded(self, self._run)

    def _run(self):
        try:
            self.done.emit(self.fn(self._step))
        except Exception as e:
            from atelier.ai.engine import explain
            self.failed.emit(f"できませんでした: {explain(e)}")


class Bridge(QObject):
    """裏の糸（threading）から画面へ結果を渡す"""
    got = Signal(object)
