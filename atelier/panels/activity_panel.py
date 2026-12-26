"""描いた絵の欄。上に AI の今の状態（工程・進み・かかった時間と残りの目安）、下に描いた絵の履歴（頼み・時刻・かかった時間・結果）を出す"""
from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QProgressBar, QSizePolicy, QTabWidget,
                               QToolButton, QVBoxLayout, QWidget)

# AI が 1 枚を描くまでの工程。状態の言葉の頭で、今どの工程かを決める
STAGES = (("確かめる", "AI が使えるか"), ("言葉", "頼みを描く言葉に直して"), ("読む", "絵の模型を読んで"),
          ("描く", "描いて"), ("置く", "キャンバスに置"))


STAGE_TITLE = {0: "確認中", 1: "言葉に変換中", 2: "模型を準備中", 3: "描画中", 4: "仕上げ中"}

# STAGES の見出しでは始まらないが、工程の前に長くかかる処理の知らせ（文の頭 → 工程の番号）。
# 結び付けないと、絵の模型を選ぶ間（言葉の模型の読み込みと答えを含む）も「確認中」のまま止まって見えた
MORE_HEADS = (("頼みに合う絵の模型を", 2), ("お気に入りの絵の模型を", 2), ("絵の模型: ", 2), ("おまかせで選べる絵の模型", 2))
# 待っている間の知らせ。見出しは「確認中」ではなく、待っている物を出す
WAIT_TITLE = (("前の処理の後片付けを待っています", "前の処理の終わりを待っています"),)


def fmt(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 60}分{sec % 60:02d}秒" if sec >= 60 else f"{sec}秒"


class _ShortName(QLabel):
    """1 行の名前。欄が狭ければ、描くときの幅に合わせて「…」で縮める。幅を固定すると欄がそれより狭くならず、横のボタンが外へ出る"""

    def __init__(self):
        super().__init__("")
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def show_name(self, name: str):
        self.setText(name)
        self.setToolTip(name)
        self.setMaximumWidth(min(460, self.fontMetrics().horizontalAdvance(name) + 6))   # 「再開」を名前のすぐ横に置く

    def minimumSizeHint(self):
        return QSize(40, super().minimumSizeHint().height())

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, self.fontMetrics().elidedText(self.text(), Qt.ElideRight, self.width()))


class ActivityPanel(QWidget):
    # 進みが変わったとき（文、割合）。割合は 0〜100、どこまで進んだか分からない間は -1、待ちに戻ったら -2
    changed = Signal(str, int)
    begun = Signal()   # 新しい 1 回分が始まった（ポップアップの「閉じた」を戻す）
    fitted = Signal(int)   # 進みの欄の中身の高さが変わった（窓の側で欄の高さを合わせる）
    behind_told = Signal(str)   # 裏の描き直しの今（1 秒ごと。窓が状態の帯に出す）

    def __init__(self):
        super().__init__()
        self.state = QLabel("待機中")
        self.state.setObjectName("stateTitle")
        self.detail = QLabel("頼みを書いて「AI で描く」を押してください")
        self.detail.setObjectName("stateDetail")
        self.detail.setWordWrap(True)
        self.detail.setVisible(True)   # 今している事を常に出す。隠すと、帯が止まって見えたときに何をしているか分からなかった
        self.steps = QHBoxLayout()
        self.steps.setSpacing(4)
        self.step_labels = []
        for short, head in STAGES:
            lb = QLabel("")
            lb.setFixedHeight(4)
            lb.setToolTip(short)
            lb.setAlignment(Qt.AlignCenter)
            lb.setObjectName("step")
            self.step_labels.append(lb)
            self.steps.addWidget(lb)
        # 担当編集者の工程と状態（atelier/ai/director.py の「担当編集者: 〜」の知らせ）。どの工程で何回目かを出す
        self.editor = QLabel("")
        self.editor.setObjectName("stateDetail")
        self.editor.setWordWrap(True)
        self.editor.setToolTip("担当編集者が進めている工程と、検品で見つけたこと")
        self.editor_log: list[str] = []
        self.phase, self.phase_last, self.words_log = None, None, []   # 工程に分けて描くときの今の工程と、模型に渡した言葉
        # Pro と Plus で描く回は、確かめ（検品）を裏で行い、詳細の行に出さない（atelier/ui/phase_display.py の quiet）。
        # 窓が描き始めに立て、begin が下ろす
        self.quiet = False
        self.behind, self.behind_at, self.behind_step = None, 0.0, None   # 裏の描き直しの文、今の段に入った時刻、前の段の長さ
        self.step_label = ""
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(10)
        self.time = QLabel("")
        self.time.setObjectName("stateDetail")
        # 固まっていないかが分かるように、最後に進んだ時刻を出す。裏の処理（保存・読み込み・言葉の模型）も同じ所に出す
        self.alive = QLabel("")
        self.alive.setObjectName("stateDetail")
        self.alive.setWordWrap(True)
        self.background: dict[int, str] = {}
        self.last_step: float | None = None
        self.stop_tool = QToolButton()   # 緊急停止（窓の側で動きを入れる）
        self.stop_tool.setObjectName("emergencyStop")
        self.stop_tool.setToolButtonStyle(Qt.ToolButtonTextOnly)
        # 一時停止した処理（atelier/files/pause_keep.py）を続きから始める。残っている件があるときだけ出す
        self.resume_tool = QToolButton()
        self.resume_tool.setObjectName("resumePaused")
        self.resume_tool.setText("▶ 再開")
        self.resume_tool.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.resume_tool.hide()
        self.resume_tool.clicked.connect(lambda _on=False: self._resume())
        self._on_resume = None
        # 止めた絵の名前と、2 件以上あるときに選ぶ一覧。左の自分の行に「再開」と並べる。前は「再開」の横の細い矢印
        # （幅 12 画素ほど）だけで、緊急停止のすぐ左・欄の × の真下にあり、押し間違えやすく、開くまで何を再開するか見えなかった
        self.resume_head = QLabel("止めた絵")
        self.resume_name = _ShortName()
        self.resume_pick = QComboBox()
        self.resume_pick.setObjectName("resumePick")
        self.resume_pick.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.resume_pick.setMinimumWidth(48)   # 欄が狭いときは一覧を縮め、「再開」と「緊急停止」を欄の外へ押し出さない
        self.resume_pick.setMaximumWidth(460)
        self.resume_pick.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.resume_pick.setFocusPolicy(Qt.StrongFocus)
        self.resume_pick.currentIndexChanged.connect(self._show_pick)
        self._choices = []
        self._first_label = ""
        self.picked_key = None   # 利用者が一覧で選んだ絵の記録の番号。名前と時刻は同じ絵が 2 つあり得るので、名前では覚えない
        for x in (self.resume_head, self.resume_name, self.resume_pick):
            x.hide()
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(84, 122))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setSpacing(2)
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # 進み（工程・帯・時間）は別の欄（progress_view）に出す。画面の真ん中の上に置けるように、履歴とは分ける
        self.progress_view = QWidget()
        top = QVBoxLayout(self.progress_view)
        top.setContentsMargins(10, 4, 10, 6)
        top.setSpacing(4)
        # 狭い窓（800 など）でも横に流す棒を出さないよう、状態と時間は折り返して縮められるようにする
        for lb in (self.state, self.time):
            lb.setWordWrap(True)
            lb.setMinimumWidth(40)
        head = QHBoxLayout()
        head.addWidget(self.state, 1)
        head.addWidget(self.stop_tool)
        # 動いていない間は隠す。上の帯にも緊急停止があり、待っている間は 2 つ並んで見えた（動いている間だけ進みの横に出す）
        self.stop_tool.hide()
        top.addLayout(head)
        paused = QHBoxLayout()
        paused.setSpacing(6)
        paused.addWidget(self.resume_head)
        paused.addWidget(self.resume_pick, 1)
        paused.addWidget(self.resume_name, 1)
        paused.addWidget(self.resume_tool)
        paused.addStretch(0)
        top.addLayout(paused)
        top.addLayout(self.steps)
        top.addWidget(self.bar)
        top.addWidget(self.time)   # 時間は帯の下に。見出しの横に置くと、狭い窓で状態の文が 1 字ずつ折れた
        top.addWidget(self.detail)
        top.addWidget(self.editor)
        top.addWidget(self.alive)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 8)
        lay.setSpacing(6)
        # 下はタブで切り替える。描いた絵と、キャンバスの操作の履歴（選ぶとそこまで戻る）
        self.ops = QListWidget()
        self.ops.setToolTip("選ぶと、その操作のあとまで戻ります")
        self.tabs = QTabWidget()
        self.tabs.addTab(self.list, "描いた絵")
        self.tabs.addTab(self.ops, "操作")
        # 右下に出て消えた通知（Window.notify）を見返す所。出さない設定の種類もここには残す
        self.notes = QListWidget()
        self.notes.setWordWrap(True)
        self.notes.setToolTip("出た通知を新しい順に並べます。消えた通知もここで見返せます")
        self.tabs.addTab(self.notes, "知らせ")
        lay.addWidget(self.tabs, 1)
        self.started: float | None = None
        self.step_started: float | None = None
        self.stage = -1
        self.text = ""
        self.mode = ""
        self.tick = QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self._show_time)
        # 工程の数が分かるまでの動き。Qt の「動く帯」（範囲 0〜0）はテーマの色を当てると止まって見えたので、自分で往復させる
        self.pulse = QTimer(self)
        self.pulse.setInterval(60)
        self.pulse.timeout.connect(self._pulse)
        self._pulse_at = 0
        self._mark(-1)
        self.progress_view.installEventFilter(self)
        self.resume_pick.installEventFilter(self)   # 上で車輪を回しただけで、選んだ絵が替わらないようにする
        self._fit()

    MARK = {"ok": "✓", "error": "✕", "warn": "!", "info": "・"}

    def note(self, text: str, kind: str = "info"):
        """通知を「知らせ」のタブの先頭に残す（古い物は 200 件で落とす）"""
        self.notes.insertItem(0, f"{time.strftime('%H:%M')} {self.MARK.get(kind, '・')} {text}")
        while self.notes.count() > 200:
            self.notes.takeItem(self.notes.count() - 1)

    def eventFilter(self, obj, e):
        if obj is self.resume_pick and e.type() == QEvent.Wheel:
            e.ignore()
            return True
        if obj is self.progress_view and e.type() == QEvent.Resize and e.size().width() != e.oldSize().width():
            self._fit()   # 幅が変わると折り返しの行数が変わるので、高さを合わせ直す
        return False

    def _fit(self):
        """進みの欄を中身に見合う高さにする。描いていない間は状態と 1 行の説明だけにして場所を取らない。
        前は空の帯や古い検品の文、空いた行が残り、描いていなくても欄が大きく、描いている間は文が切れた"""
        busy = self.started is not None
        for lb in self.step_labels:
            lb.setVisible(busy)
        self.bar.setVisible(busy)
        # 検品の文が今の説明と同じときは 2 行に重ねて出さない
        self.editor.setVisible(busy and bool(self.editor.text()) and self.editor.text() != self.detail.text())
        self.alive.setVisible(bool(self.alive.text()))
        self.time.setVisible(bool(self.time.text()))
        self.detail.setVisible(bool(self.detail.text()))
        lay = self.progress_view.layout()
        width = self.progress_view.width()
        self.resume_head.setVisible(bool(self._choices) and width >= 300)   # 狭い欄では見出しを外し、絵の名前と「再開」を残す
        lay.activate()
        h = lay.heightForWidth(width) if lay.hasHeightForWidth() and width > 50 else lay.sizeHint().height()
        h = max(h, lay.minimumSize().height())
        if self.progress_view.minimumHeight() != h or self.progress_view.maximumHeight() != h:
            self.progress_view.setFixedHeight(h)
            self.fitted.emit(h)

    def offer_resume(self, label: str | None, on_resume=None, choices=()):
        """一時停止した件を「再開」のボタンで出す。label が None なら隠す。説明はボタンの中に書かずツールチップに出す。
        choices（見出し、始め方、記録の番号の組）が 2 件以上あれば、左の一覧からどれを再開するかを選べる"""
        self._on_resume = on_resume
        self._first_label = label or ""
        self._choices = list(choices) if label else []
        many = len(self._choices) > 1
        self.resume_pick.blockSignals(True)
        self.resume_pick.clear()
        for name, _start, _key in self._choices:
            self.resume_pick.addItem(name)
            self.resume_pick.setItemData(self.resume_pick.count() - 1, name, Qt.ToolTipRole)
        # 出し直しても、利用者が選んだ絵のままにする。その絵が無くなっていれば先頭の絵にする
        self.resume_pick.setCurrentIndex(next((i for i, c in enumerate(self._choices) if c[2] == self.picked_key), 0) if many else -1)
        self.resume_pick.blockSignals(False)
        self.resume_pick.setVisible(many)
        self.resume_name.show_name(self._choices[0][0] if self._choices else "")
        self.resume_name.setVisible(bool(self._choices) and not many)
        self.resume_tool.setVisible(bool(label))
        self._tell_pick()
        self._fit()

    def _show_pick(self, at: int):
        """利用者が一覧で絵を選んだ。始めずに、どの絵が始まるかを覚えて見せる"""
        if 0 <= at < len(self._choices):
            self.picked_key = self._choices[at][2]
        self._tell_pick()

    def _tell_pick(self):
        """「再開」と一覧の説明に、押すと始まる絵の名前を全部出す（狭い欄では一覧の名前が途中で切れる）"""
        at = self.resume_pick.currentIndex()
        name = f"続きから: {self._choices[at][0]}" if 0 < at < len(self._choices) else self._first_label
        self.resume_tool.setToolTip(f"{name}\n押すと、保存した所から続きを始めます")
        self.resume_pick.setToolTip(f"{name}\n再開する絵を選びます。選んだだけでは始まりません")

    def _resume(self):
        """「再開」を押した。一覧で選んである絵を始める（選んでいなければ先頭の絵）"""
        at = self.resume_pick.currentIndex()
        fn = self._choices[at][1] if 0 < at < len(self._choices) else self._on_resume
        self.offer_resume(None)
        if fn is not None:
            fn()

    def _busy(self, on: bool):
        if on:
            self.bar.setRange(0, 100)
            self.pulse.start()
        else:
            self.pulse.stop()

    def _pulse(self):
        self._pulse_at = (self._pulse_at + 3) % 200
        self.bar.setValue(self._pulse_at if self._pulse_at <= 100 else 200 - self._pulse_at)

    def _mark(self, stage: int):
        self.stage = stage
        for i, lb in enumerate(self.step_labels):
            state = "done" if i < stage else "now" if i == stage else "todo"
            lb.setProperty("state", state)
            lb.style().unpolish(lb)
            lb.style().polish(lb)

    def set_sheet(self, i: int, n: int):
        """何枚目を描いているか（i/n）。進みのポップアップの見出しに出す"""
        self.sheet = (max(1, int(i)), max(1, int(n)))

    def eta(self) -> str:
        """残りの見込み。描画の工程の速さから出す。まだ測れないときは空"""
        if self.started is None or self.stage != 3 or getattr(self, "steps_done", 0) < 1 or not getattr(self, "step_started", None):
            return ""
        per = (time.time() - self.step_started) / self.steps_done
        i, n = getattr(self, "sheet", (1, 1))
        left = per * (self.steps_total - self.steps_done) + per * self.steps_total * (n - i)   # 残りの枚の分も足す
        return "残り約 " + fmt(left)

    BEHIND_FIRST = 300   # 裏の描き直しの 1 段目が済む前に「長く進んでいません」と出すまでの秒（1 段の長さがまだ分からない。私の推測）
    BEHIND_LATE = 3      # 前の段の長さの何倍を過ぎたら「長く進んでいません」と出すか（私の推測）

    def _tell_behind(self):
        """裏の描き直しの文に、今の段に入ってからの秒を添えて、欄と状態の帯に出す。1 段に 1 分以上掛かる模型では、段の数だけだと
        その間は何も変わらず、固まって見えた（B-563）"""
        if self.behind is None:
            return
        text = f"{self.behind}　今の段 {fmt(time.time() - self.behind_at)}"
        self.detail.setText(text)
        self._fit()
        self.behind_told.emit(text)

    def begin(self, text: str, mode: str):
        self.behind, self.behind_step = None, None
        self.stop_tool.show()
        self.sheet = (1, 1)
        self.phase, self.phase_last, self.words_log = None, None, []
        self.phase_pct, self.phase_total, self.phase_steps = None, None, None
        self.quiet, self.step_label = False, ""
        self.detail.setToolTip("")
        self.started = time.time()
        self.text, self.mode = text, mode
        self.state.setText("準備中")
        self.progress_view.setToolTip(f"{mode}\n{text}")
        self._busy(True)   # 工程の数が分かるまでは往復する帯にする
        self._mark(0)
        self.last_step = time.time()
        self.tick.start()
        self._show_time()
        self.editor_log = []
        self.editor.setText("")
        self.begun.emit()
        self._fit()
        self.changed.emit(f"{mode}: 準備中", -1)

    def status(self, msg: str, step: int | None = None, total: int | None = None):
        import re
        from atelier.ai.phases import BEHIND_NOTE, COMPLEMENT_NOTE, COUNT_NOTE, WORDS_NOTE
        from atelier.ui.phase_display import relabel
        shown = relabel(msg)
        if shown is None:   # 描かない工程（目的）は見せない。番号は描く工程だけで数える
            return
        msg = shown
        if msg.startswith((WORDS_NOTE, COMPLEMENT_NOTE)):
            # AI の補完の指示も、利用者の頼みの言葉とは別に詳細にだけ積む
            # 模型に渡す言葉は今の文を置き換えず、詳細のツールチップにだけ積む（会話にも出さない）
            self.words_log.append((f"工程 {self.phase[0]}/{self.phase[1]}「{self.phase[2]}」: " if self.phase else "") + msg)
            self.detail.setToolTip("\n".join(self.words_log[-12:]))
            return
        if msg.startswith(COUNT_NOTE):
            # 工程の数（今の工程 i、要る工程の数 N、累計 m）。見出しの 1 行だけを書き換え、文としては出さない。
            # 前は数が工程の知らせの文（「直し n 回、累計 m 工程」）や「要る工程 a→b」にも載り、詳細の文と見出しに同じ数が並んだ
            c = re.match(re.escape(COUNT_NOTE) + r"(\d+)/(\d+)、累計 (\d+)", msg)
            if c:
                self.phase_total = int(c.group(3))
                if self.phase:   # 直しで工程が足されたら N をすぐ増やす。飛ばされた工程で番号が N を超えたら i も直す
                    i, n = int(c.group(1)), int(c.group(2))
                    self.phase = (i, n, self.phase[2])
                    self._phase_line()
                    # 帯と外へ出す割合も今の i/N で出し直す。前は前の i/N の割合のままで、N が増えても帯が進んだ所に残った
                    seen = getattr(self, "phase_pct", None)
                    # 同じ工程の中なら、工程の中で進んだ分（描画の i/n）は保ったまま、新しい N で割り直す
                    frac = 0.0
                    if seen is not None and seen[0][0] == i:
                        frac = min(max(seen[1] * seen[0][1] / 100 - (i - 1), 0.0), 1.0)
                    pct = seen[1] if seen is not None and seen[0] == (i, n) else int(((i - 1) + frac) * 100 / max(n, 1))
                    self.phase_pct = ((i, n), pct)
                    self._busy(False)
                    self.bar.setRange(0, 100)
                    self.bar.setValue(min(pct, 99))
                    self.phase_last = (i, n)
                    self.changed.emit(f"{self.mode}: {self.state.text()}", min(pct, 99))
            return
        if self.behind is not None:
            self.detail.setText(self.behind)   # 添えた秒を外す（この知らせを隠す回は、前の文がそのまま残る）
        text = msg   # 詳細に出す文
        p = re.match(r"工程 (\d+)/(\d+)「([^」]+)」[:：]?\s*", msg)
        if p:   # 工程に分けて描く（atelier/ai/phases.py）。どの工程かを覚え、帯は全体の進みで出す
            self.phase = (int(p.group(1)), int(p.group(2)), p.group(3))
            # 番号と名前は見出しの 1 行に出すので、詳細には工程の中でしている事だけを出す（同じ番号を 2 か所に出さない）
            text = msg[p.end():] or self.detail.text()
        m = re.match(r"(\d+)/(\d+) 枚目", msg)
        if m:
            if (int(m.group(1)), int(m.group(2))) != getattr(self, "sheet", (1, 1)):
                # 次の 1 枚を始めた。前の枚の工程（最後の「仕上げ」と 99%）を出したままにすると、次の枚の準備の間も
                # 前の枚の最後の工程で止まって見えたので、工程の覚えを戻して頭から数え直す
                self.phase, self.phase_last, self.phase_pct, self.phase_total = None, None, None, None
                self.step_label = ""
                self._mark(0)
                self._busy(True)
            self.set_sheet(int(m.group(1)), int(m.group(2)))
        if self.quiet:
            # 確かめの文は出さず、直しが要ったときだけ短い 1 行にする。見出しの 1 行（工程 i/N 名前　累計 m 工程）は下で書き換える
            if p:
                self.step_label = p.group(3)
            from atelier.ui.phase_display import quiet
            shown_text = quiet(text, self.step_label, bool(p))
            text = self.detail.text() if shown_text is None else shown_text
        if msg.startswith("担当編集者:"):
            self.editor_log.append(msg)
            self.editor.setText(msg)
            self.editor.setToolTip("\n".join(self.editor_log[-12:]))
        heads = [(head, i) for i, (_short, head) in enumerate(STAGES)] + list(MORE_HEADS)
        for head, i in heads:
            if msg.startswith(head) and i != self.stage:
                self._mark(i)
                self.step_started = time.time()
                break
        waiting = next((title for head, title in WAIT_TITLE if msg.startswith(head)), None)
        pct = int(step * 100 / total) if step is not None and total else -1
        if self.phase:
            # 工程の中の描画の i/n を、全体（工程の数）の中の進みに直す。前は 1 工程目の i/n で帯が満ち、
            # 見出しも 1 枚の描き方の「工程 4/5 描画中」になって、1 工程で終わったように見えた
            i, n, name = self.phase
            frac = (step / total) if step is not None and total else 0.0
            pct = int(((i - 1) + min(frac, 1.0)) * 100 / n)
            if self.phase_last != (i, n) or step is not None:
                self._busy(False)
                self.bar.setRange(0, 100)
                self.bar.setValue(min(pct, 99))   # 最後の工程の描画が満ちても、終わるまでは満たさない
                self.phase_last = (i, n)
            if step is not None and total:
                self.steps_done, self.steps_total = step, total
            # 同じ工程の中では、外へ出す割合を戻さない。描画の i/n のあとに文だけの知らせが届くと、工程の頭の値へ戻り、
            # 進みのポップアップの帯と窓の題名が行ったり来たりして、戻った・止まったように見えた
            seen = getattr(self, "phase_pct", None)
            if seen is not None and seen[0] == (i, n):
                pct = max(pct, seen[1])
            self.phase_pct = ((i, n), pct)
            self.phase_steps = (step, total) if step is not None and total else None
            self._phase_line()
            pct = min(pct, 99)
        else:
            if step is not None and total:
                self._busy(False)
                self.bar.setRange(0, total)
                self.bar.setValue(step)
                self.steps_done, self.steps_total = step, total
            n = f"工程 {self.stage + 1}/{len(STAGES)}　" if 0 <= self.stage < len(STAGES) else ""
            self.state.setText(n + (waiting or STAGE_TITLE.get(self.stage, "準備中"))
                               + (f"  {step}/{total}" if step is not None and total else ""))
        self.last_step = time.time()
        if msg.startswith(BEHIND_NOTE):
            if step is not None and self.behind is not None:
                self.behind_step = time.time() - self.behind_at   # 1 段の長さ
            self.behind, self.behind_at = msg, time.time()
        elif not msg.startswith("描いています（"):   # 同じ段の知らせ（模型の i/n）が先に届く。裏の描き直しは続いている
            self.behind = None
        self.detail.setText(text)   # 今している事を文でも出す（帯だけでは止まって見える）
        self.changed.emit(f"{self.mode}: {self.state.text()}", pct)
        self.progress_view.setToolTip(f"{text}\n{self.mode}\n{self.text}")
        self._show_time()
        self._fit()

    def _phase_line(self):
        """進み具合の欄の見出しの 1 行「工程 i/N 名前　累計 m 工程」。工程の数は、ここ 1 か所にだけ出す"""
        if not self.phase:
            return
        i, n, name = self.phase
        run = getattr(self, "phase_total", None)
        steps = getattr(self, "phase_steps", None)
        self.state.setText(f"工程 {i}/{n} {name}" + (f"　累計 {run} 工程" if run is not None else "")
                           + (f"  {steps[0]}/{steps[1]}" if steps else ""))

    def _show_time(self):
        self._show_alive()
        self._tell_behind()
        if self.started is None:
            self.time.setText("")
            return
        took = time.time() - self.started
        line = "経過 " + fmt(took)
        if self.stage == 3 and getattr(self, "steps_done", 0) > 1 and self.step_started:
            per = (time.time() - self.step_started) / self.steps_done
            line += f"　残り約 {fmt(per * (self.steps_total - self.steps_done))}"
        else:
            line += "　残りの目安: 測っています"
        self.time.setText(line)

    def _late_after(self) -> float:
        """進みの知らせがこの秒より途切れたら「長く進んでいません」と出す。裏の描き直しは 1 段が 60 秒を超える機械があるので、段の長さに合わせる"""
        if self.behind is None:
            return 60
        return self.BEHIND_FIRST if self.behind_step is None else max(60, self.BEHIND_LATE * self.behind_step)

    def _show_alive(self):
        """最後に進んだ時刻と、裏の処理を出す。何も動いていなければ「待機中」"""
        parts = []
        if self.started is not None and self.last_step is not None:
            ago = time.time() - self.last_step
            parts.append(f"最後に進んだ時刻 {time.strftime('%H:%M:%S', time.localtime(self.last_step))}（{fmt(ago)}前）"
                         + ("　長く進んでいません。止めるときは「緊急停止」" if ago >= self._late_after() else ""))
        if self.background:
            names = list(dict.fromkeys(self.background.values()))
            parts.append("裏で動いています: " + "、".join(names))
        self.alive.setText("\n".join(parts))
        if self.started is None:
            self.state.setText("裏の処理中" if self.background else "待機中")
        if self.alive.isVisible() != bool(self.alive.text()):
            self._fit()

    def bg_begin(self, key: int, name: str):
        """裏の処理（取得・検品・保存・読み込み・言葉の模型）が始まった"""
        self.background[key] = name
        if not self.tick.isActive():
            self.tick.start()
        self._show_alive()

    def bg_end(self, key: int):
        self.background.pop(key, None)
        if self.started is None and not self.background:
            self.tick.stop()
        self._show_alive()

    def idle_check(self):
        self._show_alive()

    def add(self, path: str, prompt: str = "") -> QListWidgetItem:
        """できた 1 枚を履歴の先頭に足す（何枚もまとめて描くときは 1 枚ずつ）"""
        item = QListWidgetItem("")
        item.setSizeHint(QSize(92, 132))
        item.setIcon(QIcon(QPixmap(path).scaledToHeight(184, Qt.SmoothTransformation)))
        item.setData(Qt.UserRole, path)
        # 出すのは時刻と頼み（利用者の言葉）だけ。絵の模型に渡した英語の言葉は、書く欄にカーソルを合わせたときに出す
        item.setToolTip(f"{time.strftime('%H:%M')}　{self.text}" if self.text else time.strftime("%H:%M"))
        # 使った模型・種・大きさは、絵に埋めた記録から足す（後から同じ設定で描き直せるように）
        try:
            from atelier.ai.finishers import sidecar
            meta = dict(sidecar(path))
            if meta.get("model"):
                from atelier.models.catalog import image_model
                try:
                    meta["model"] = image_model(meta["model"]).name   # 型番ではなく、模型の管理に出る名前で見せる
                except Exception:
                    pass
            info = [f"{k}: {meta[key]}" for k, key in (("模型", "model"), ("種", "seed"), ("大きさ", "size"), ("作風", "style"))
                    if meta.get(key) not in (None, "")]
            if info:
                item.setToolTip(item.toolTip() + "\n" + "\n".join(info))
        except Exception:   # 記録が読めなくても履歴には出す
            pass
        self.list.insertItem(0, item)
        return item

    def end(self, result: str, path: str | None = None, record: bool = True):
        """1 回分を終える。record なら履歴の先頭に足す（できた絵を add で足したときは足さない）。状態を待ちに戻す"""
        self.stop_tool.hide()
        took = fmt(time.time() - self.started) if self.started else ""
        stamp = time.strftime("%H:%M")
        item = None
        if record:
            item = QListWidgetItem("" if path else result)
            item.setSizeHint(QSize(92, 132))
            if path:
                item.setIcon(QIcon(QPixmap(path).scaledToHeight(184, Qt.SmoothTransformation)))
                item.setData(Qt.UserRole, path)
            item.setToolTip(f"{stamp}　{result}" + (f"\n{self.text}" if self.text else ""))
            self.list.insertItem(0, item)
        self._busy(False)
        self.behind = None
        self.started = None
        self.last_step = None
        if not self.background:
            self.tick.stop()
        self.steps_done = 0
        self.phase, self.phase_last, self.phase_pct = None, None, None
        self.bar.setRange(0, 1)
        self.bar.setValue(1 if path else 0)
        self._mark(len(STAGES) if path or not record else -1)
        self.state.setText("裏の処理中" if self.background else "待機中")
        self._show_alive()
        self.progress_view.setToolTip(f"前の 1 枚: {result}（{took}）")
        self.time.setText("")
        self.detail.setText(f"前の 1 枚: {result}（{took}）")
        self.editor.setText("")   # 前の回の検品の文を待っている間に残さない
        self._fit()
        self.changed.emit(result, -2)
        return item


def show_ops(view: QListWidget, canvas):
    """操作の履歴を出す。先頭は「始め」、済んだ操作のあとに戻した操作を薄く並べ、今いる所を選んでおく"""
    view.blockSignals(True)
    view.clear()
    view.addItem("始め")
    for name in canvas.undo_names:
        view.addItem(name)
    for name in reversed(canvas.redo_names):
        it = QListWidgetItem(name)
        it.setForeground(Qt.gray)
        view.addItem(it)
    view.setCurrentRow(len(canvas.undo_names))
    view.blockSignals(False)
