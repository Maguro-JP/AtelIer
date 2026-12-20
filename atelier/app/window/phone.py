"""スマホから頼む: 同じ Wi-Fi のスマホのブラウザから頼みを送り、PC の AtelIer がいつもと同じ経路で描く"""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject
from PySide6.QtCore import QTimer
from PySide6.QtCore import Qt
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog

from atelier.app import phone_link
from atelier.app.phone_server import PhoneServer
from atelier.app.phone_server import lan_address

TOKEN_KEY = "phone/token"   # 前の版が合言葉を置いていた QSettings の鍵。今は phone.json に移し、読むのは引き継ぎのときだけ
RECENT_IMAGES = 30   # スマホに出す出来た絵の数（新しい順）。多いとスマホの通信が重くなる
QR_SIZE = 320   # QR を出す大きさ（画素）。スマホのカメラで 30〜50 cm 離れても読める大きさ（私の推測）
# スマホに渡す写しを作り直す間隔（ミリ秒）。描いている間は詰め、描いていない間は前の 1 秒に戻す。
# 写しは筆が進んだとき（レイヤーの絵が替わったとき）だけ作り、PNG に書くのは裏の糸（NowWriter）。測った数字は
# docs/knowledge/remote-refresh.md
STATUS_BUSY_MS = 250
STATUS_IDLE_MS = 1000
NOW_SIDE = 640   # スマホに渡す今の絵の長い辺の上限（画素）。前の写し（タイムラプスの記録 MAX_SIDE）と同じ大きさにし、取り直しを詰めても 1 回に送る量を増やさない


class PhoneAsks(QObject):
    """サーバーの糸から届いた頼みを、画面の糸へ渡す橋。窓と同じだけ生きる"""
    asked = Signal(str)
    stopped = Signal()   # スマホの「止める」。止める処理そのものは窓の stop（緊急停止）と同じ物を使う
    pair = Signal(str, str)   # 合言葉を知らないスマホアプリの「つなぐ」（頼みの印, スマホの名前）。PC で認めたときだけ合言葉を渡す


class NowWriter:
    """描いている最中の絵の写しを、裏の糸で 1 つのファイルに書く。書いている間に届いたコマは最新の 1 つだけを残す
    （古いコマを順に書くと、スマホに出る絵が遅れ続ける）。書きかけのファイルをスマホへ渡さないよう、
    隣のファイルに書いてから置き換える"""

    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self._pending = None
        self._last = None   # 最後に受け取ったコマ（同じコマを 2 度書かない）
        self._running = False
        self._done = threading.Event()
        self._done.set()
        self._ok = False
        self._rev = 0   # 書き終えた回数。スマホは、この印が替わったときだけ絵を読み直す

    def offer(self, frame):
        with self._lock:
            if frame is self._last:
                return
            self._last = frame
            self._pending = frame
            if self._running:
                return
            self._running = True
            self._done.clear()
        threading.Thread(target=self._run, name="remote-now-writer", daemon=True).start()

    def _run(self):
        import os
        while True:
            with self._lock:
                frame, self._pending = self._pending, None
                if frame is None:
                    self._running = False
                    self._done.set()
                    return
            tmp = self.path.with_name(self.path.name + ".part")
            try:
                if hasattr(frame, "save") and hasattr(frame, "scaled"):   # キャンバスの見え方（QImage）。縮めるのもこの糸で行う
                    from PySide6.QtCore import Qt
                    if max(frame.width(), frame.height()) > NOW_SIDE:
                        frame = frame.scaled(NOW_SIDE, NOW_SIDE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    if not frame.save(str(tmp), "PNG"):
                        raise OSError("PNG に書けませんでした")
                else:
                    frame.save(tmp, format="PNG")
                os.replace(tmp, self.path)
                ok = True
            except (OSError, ValueError):
                ok = False   # 書けなければ前の写しのまま（次のコマでまた書く）
            with self._lock:
                self._ok = self._ok or ok
                self._rev += ok

    def written(self) -> str | None:
        """書き終えた写しの置き場所。まだ 1 枚も書けていなければ None"""
        with self._lock:
            return str(self.path) if self._ok else None

    def revision(self) -> int:
        with self._lock:
            return self._rev

    def wait(self, timeout: float | None = None) -> bool:
        """裏の糸が書き終えるまで待つ（試験と、閉じるときだけ。画面の糸の普段の流れでは呼ばない）"""
        return self._done.wait(timeout)


def qr_pixmap(url: str, size: int = QR_SIZE):
    """URL の QR を、白地に黒の角の立った画像にする。QR を作る部品が無ければ None"""
    from PySide6.QtGui import QColor, QImage, QPixmap
    rows = phone_link.qr_rows(url)
    if rows is None:
        return None
    n = len(rows)
    img = QImage(n, n, QImage.Format_RGB32)
    black, white = QColor(0, 0, 0).rgb(), QColor(255, 255, 255).rgb()
    for y, row in enumerate(rows):
        for x, v in enumerate(row):
            img.setPixel(x, y, black if v else white)
    scale = max(1, size // n)
    return QPixmap.fromImage(img.scaled(n * scale, n * scale, Qt.IgnoreAspectRatio, Qt.FastTransformation))


class PhoneMixin:
    """「ファイル」→「スマホから頼む」。入れると受け口を立て、QR を大きく出す（Window が継承する）"""

    # ---- 控え（合言葉・番号・つないだスマホ）。利用者のデータの置き場の phone.json に置き、入れ直しても残す ----
    def phone_info(self) -> dict:
        info = getattr(self, "_phone_info", None)
        if info is None:
            store = self.settings.store
            old = str(store.value(TOKEN_KEY, "") or "")
            info = self._phone_info = phone_link.load(old_token=old)
        return info

    def phone_save(self):
        phone_link.save(self.phone_info())

    def phone_token(self) -> str:
        """合言葉は控えに残し、スマホのホーム画面のアイコンが次の起動でも入れ直しのあとでも使えるようにする"""
        return self.phone_info()["token"]

    def phone_on(self) -> bool:
        server = getattr(self, "_phone", None)
        return server is not None and server.running()

    def start_phone(self) -> str:
        """サーバーを立て、スマホで開く URL を返す。もう立っていれば同じ URL を返す"""
        if self.phone_on():
            return self._phone.url()
        if getattr(self, "_phone_bridge", None) is None:
            self._phone_bridge = PhoneAsks(self)
            self._phone_bridge.asked.connect(self._phone_asked, Qt.QueuedConnection)
            self._phone_bridge.stopped.connect(self._phone_stopped, Qt.QueuedConnection)
            self._phone_bridge.pair.connect(self._phone_pair, Qt.QueuedConnection)
            self._phone_timer = QTimer(self)
            self._phone_timer.setInterval(STATUS_IDLE_MS)
            self._phone_timer.timeout.connect(self._phone_status)
        info = self.phone_info()
        self._phone = PhoneServer(self._phone_bridge.asked.emit, info["token"], port=int(info.get("port") or 0) or 8771,
                                  on_stop=self._phone_bridge.stopped.emit, on_pair=self._phone_bridge.pair.emit)
        url = self._phone.start()
        if info.get("port") != self._phone.port:
            info["port"] = self._phone.port
            self.phone_save()
        # 名前（<name>.local）で見つける口。開けなければ名前を空にし、スマホは IP で開く
        # 同じ口で「AtelIer-Remote の受け口」（DNS-SD の _atelier-remote._tcp）も知らせ、入れ直して URL を忘れたスマホアプリが
        # 名前を知らなくても探して見つけられるようにする（Android の NsdManager が読む形）
        self._phone_mdns = phone_link.MdnsResponder(info["name"], lan_address,
                                                    service_port=lambda: self._phone.port if self._phone else 0)
        self._phone.name = info["name"] if self._phone_mdns.start() else ""
        self._phone_status()
        self._phone_timer.start()
        self._phone_button_update()
        return url

    def stop_phone(self):
        server = getattr(self, "_phone", None)
        if server is not None:
            self._phone_timer.stop()
            server.stop()
        mdns = getattr(self, "_phone_mdns", None)
        if mdns is not None:
            mdns.stop()
        self._phone = self._phone_mdns = None
        self._phone_button_update()

    def phone_autostart(self):
        """起動したときに、設定どおりに受け口を立てる（既定は、前につないだことがあるときだけ）。黙って立て、窓は出さない"""
        if not phone_link.should_autostart(self.phone_info()) or self.phone_on():
            return
        try:
            self.start_phone()
        except OSError:
            return
        action = getattr(self, "phone_action", None)
        if action is not None:
            action.blockSignals(True)
            action.setChecked(True)
            action.blockSignals(False)

    def toggle_phone(self, on: bool):
        """メニューの入り切り。入れたら QR を大きく出す"""
        if not on:
            self.stop_phone()
            self.statusBar().showMessage("スマホから頼むのを止めました", 4000)
            return
        try:
            url = self.start_phone()
        except OSError as e:
            self.phone_action.setChecked(False)
            self.notify("スマホから頼めません", "error", f"受け口を開けませんでした: {e}")
            return
        self.show_phone_url(url)

    def _phone_button_update(self):
        """帯の「スマホ」ボタン。立っている間だけ出し、押すと QR をもう一度出す"""
        from PySide6.QtWidgets import QToolButton
        btn = getattr(self, "_phone_button", None)
        if btn is None:
            btn = self._phone_button = QToolButton(self)
            btn.setText("スマホ")
            btn.setAutoRaise(True)
            btn.clicked.connect(lambda: self.show_phone_url(self.start_phone()))
            self.statusBar().addPermanentWidget(btn)
        on = self.phone_on()
        btn.setVisible(on)
        phones = self.phone_info().get("phones", [])
        btn.setToolTip("スマホから頼む受け口が開いています。押すと、つなぐための QR を出します"
                       + (f"（つないだスマホ: {len(phones)} 台）" if phones else ""))

    def show_phone_url(self, url: str):
        dlg = PhoneDialog(self, url)
        self._phone_dialog = dlg
        dlg.exec()

    def phone_revoke(self) -> str:
        """合言葉を取り消して新しくする。前の合言葉で開いていたスマホは、もうつながらない"""
        info = phone_link.revoke(self.phone_info())
        self.phone_save()
        self.settings.store.remove(TOKEN_KEY)   # 前の版の控えから、古い合言葉が戻ってこないようにする
        if self._phone is not None:
            self._phone.token = info["token"]
            return self._phone.url()
        return ""

    def _phone_asked(self, text: str):
        """スマホの頼みを、チャットに書いた頼みと同じ入口で描く。言葉は足さず・変えずに渡す"""
        self.say(text, "あなた（スマホ）")
        self.send(once=text)
        self._phone_status()

    def _phone_pair(self, pid: str, label: str):
        """スマホアプリの「つなぐ」を PC の利用者に見せる。認めたときだけ合言葉をスマホへ渡す（同じ Wi-Fi のだれでも頼めるので、
        黙って渡さない）。窓は止めずに出し（open）、描いている最中でも画面を塞がない"""
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(self)
        box.setWindowTitle("スマホをつなぐ")
        box.setIcon(QMessageBox.Question)
        box.setText(f"スマホ（{label}）の AtelIer-Remote が、この PC につなぎたいと言っています。")
        box.setInformativeText("自分のスマホなら「つなぐ」を押してください。心当たりが無ければ「断る」を押します。")
        ok = box.addButton("つなぐ", QMessageBox.AcceptRole)
        box.addButton("断る", QMessageBox.RejectRole)

        def done(_r=0):
            server = getattr(self, "_phone", None)
            if server is not None:
                server.approve_pair(pid, box.clickedButton() is ok)
            box.deleteLater()
        box.finished.connect(done)
        self._phone_pair_box = box
        box.open()

    def _phone_stopped(self):
        """スマホの「止める」を、窓の緊急停止（stop）で受ける。止める仕組みは PC 側のボタんと同じ物"""
        self.stop()
        self._phone_status()

    def _phone_now_writer_get(self) -> NowWriter:
        writer = getattr(self, "_phone_now_writer", None)
        if writer is None:
            import tempfile
            from pathlib import Path
            writer = self._phone_now_writer = NowWriter(Path(tempfile.gettempdir()) / "atelier-remote-now.png")
        return writer

    def _phone_now_path(self) -> str | None:
        """描いている最中の絵の写しを、スマホに出すためのファイルに置く。
        写すのは PC のキャンバスに今見えている絵（筆の途中も含む）。前はタイムラプスの記録の最新のコマを写していたが、
        Pro・Plus の記録は工程を描き終えたときだけ足すので、筆が動いている間（1 工程で数十秒〜数分）スマホの絵が
        前の工程のまま止まった（B-395）。キャンバスの無い窓（試験の代わりの窓）は前のとおり記録の最新のコマを写す。
        写しを作るのは、レイヤーの絵・見え方が替わったときだけ（同じ絵を何度も重ね直さない）。
        PNG に書くのは裏の糸（NowWriter）。画面の糸で書くと、コマが替わるたびに画面と筆が止まった（#424）"""
        canvas = getattr(self, "canvas", None)
        if canvas is not None and getattr(canvas, "layers", None):
            stamp = self._phone_view_stamp(canvas)
            writer = self._phone_now_writer_get()
            if stamp != getattr(self, "_phone_view_last", None):
                self._phone_view_last = stamp
                writer.offer(self._phone_view(canvas))
            return writer.written()
        frames = getattr(getattr(self, "recorder", None), "frames", None)
        if not frames:
            return None
        writer = self._phone_now_writer_get()
        writer.offer(frames[-1])   # 記録は同じ写しを足さず、足したコマを書き換えないので、同じ物かは id で分かる
        return writer.written()

    @staticmethod
    def _phone_overlay(canvas):
        overlay = getattr(canvas, "overlay", None)
        return overlay.pixmap() if overlay is not None and overlay.isVisible() else None

    def _phone_view_stamp(self, canvas) -> tuple:
        """キャンバスの見え方が替わったかの印。筆はレイヤーの絵に描き込むので、絵の cacheKey が替わる"""
        overlay = self._phone_overlay(canvas)
        return (tuple((id(item), item.image.cacheKey(), item.visible, item.opacity) for item in canvas.layers),
                overlay.cacheKey() if overlay is not None else None)

    def _phone_view(self, canvas):
        """キャンバスに今見えている絵（QImage）。重ね絵を見せている間は、その絵（ナビゲーターと同じ見方）"""
        overlay = self._phone_overlay(canvas)
        return overlay.toImage() if overlay is not None else canvas.flatten()

    def remote_snapshot(self) -> tuple[str, str, bool, list[str]]:
        """画面の糸で今の進み具合と出来た絵を読む。スマホと Company の口に同じ写しを置く（口の糸は Qt に触らない）"""
        popup = getattr(self, "progress_popup", None)
        title = popup.title.text() if popup is not None else ""
        text = popup.text.text() if popup is not None else ""
        busy = bool(self.drawing() or getattr(self, "asking", False))
        works = self.library.works() if hasattr(self, "library") else []
        paths = [w["path"] for w in works if w.get("path")][:RECENT_IMAGES][::-1]   # ライブラリーは新しい順。受け手には古い順で渡す
        return title, text, busy, paths

    def _phone_status(self):
        server = getattr(self, "_phone", None)
        if server is None:
            return
        seen = server.take_seen()
        if seen:
            info = self.phone_info()
            for ua in seen:
                phone_link.note_phone(info, phone_link.phone_label(ua))
            self.phone_save()
            self._phone_button_update()
        title, text, busy, paths = self.remote_snapshot()
        # 今の頼みは、PC から入れた物でもスマホで追えるように写しへ足す（頼みの言葉は last_text が持っている）
        current = str(getattr(self, "last_text", "") or "") if busy else ""
        now = self._phone_now_path() if busy else None
        writer = getattr(self, "_phone_now_writer", None)
        server.put_status(title, text, busy, paths, now=now, current=current,
                          now_rev=writer.revision() if now and writer is not None else 0)
        timer = getattr(self, "_phone_timer", None)
        want = STATUS_BUSY_MS if busy else STATUS_IDLE_MS
        if timer is not None and timer.interval() != want:
            timer.setInterval(want)   # 描いている間だけ詰める（描いていない間は前の間隔で、PC の負荷を増やさない）
        if not busy and not getattr(self, "asking", False):
            # 描いていないときに並んだ頼みがあれば、先頭の 1 件を描き始める（このタイマーが既存の回転の仕組み）
            nxt = server.pop_queued()
            if nxt is not None:
                self._phone_asked(nxt)


class PhoneDialog(QDialog):
    """つなぐための窓。QR を大きく出し、スマホのカメラで読めばそのまま開く。
    URL のコピー、起動したときの立て方、合言葉の取り消し、受け口を止める、をここに集める"""

    def __init__(self, win, url: str):
        super().__init__(win)
        from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
        self.win = win
        self.setWindowTitle("スマホとつなぐ")
        lay = QVBoxLayout(self)
        lead = QLabel("スマホのカメラで QR コードを読むと、AtelIer-Remote が開きます。\n"
                      "スマホと PC は同じ Wi-Fi につないでください。一度つないだスマホは、次から開くだけでつながります。")
        lead.setWordWrap(True)
        lay.addWidget(lead)
        self.qr = QLabel(alignment=Qt.AlignCenter)
        lay.addWidget(self.qr, 0, Qt.AlignCenter)
        self.url = QLabel(alignment=Qt.AlignCenter)
        self.url.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.url.setWordWrap(True)
        lay.addWidget(self.url)
        self.phones = QLabel()
        self.phones.setWordWrap(True)
        lay.addWidget(self.phones)
        auto_row = QHBoxLayout()
        auto_row.addWidget(QLabel("アプリを起動したとき"))
        self.auto = QComboBox()
        for mode in phone_link.AUTO_MODES:
            self.auto.addItem(phone_link.AUTO_LABELS[mode], mode)
        self.auto.setCurrentIndex(phone_link.AUTO_MODES.index(win.phone_info().get("auto", "used")))
        self.auto.setToolTip("次にアプリを起動したとき、スマホの受け口を自動で開くかを選びます")
        self.auto.currentIndexChanged.connect(self._auto_changed)
        auto_row.addWidget(self.auto, 1)
        lay.addLayout(auto_row)
        row = QHBoxLayout()
        self.copy = QPushButton("URL をコピー")
        self.copy.setToolTip("QR が読めないときは、この URL をスマホへ送って開きます")
        self.copy.clicked.connect(self._copy)
        self.revoke = QPushButton("合言葉を取り消す")
        self.revoke.setToolTip("今までにつないだスマホを、つながらないようにします。新しい QR を読んだスマホだけがつながります")
        self.revoke.clicked.connect(self._revoke)
        self.stop = QPushButton("受け口を止める")
        self.stop.setToolTip("スマホからの頼みを受けるのを止めます。メニューの「スマホから頼む」でまた開けます")
        self.stop.clicked.connect(self._stop)
        close = QPushButton("閉じる")
        close.setDefault(True)
        close.clicked.connect(self.accept)
        for b in (self.copy, self.revoke, self.stop):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        self.set_url(url)

    def set_url(self, url: str):
        self.current = url
        pix = qr_pixmap(url)
        if pix is None:
            self.qr.setText("QR コードを作る部品（segno）が入っていません。下の URL をスマホのブラウザで開いてください")
        else:
            self.qr.setPixmap(pix)
        self.url.setText(f"<span style='font-size:13px'>{url}</span>")
        phones = self.win.phone_info().get("phones", [])
        if phones:
            import time
            last = time.strftime("%m/%d %H:%M", time.localtime(phones[0]["last"]))
            names = "、".join(dict.fromkeys(p["label"] for p in phones))
            self.phones.setText(f"つないだスマホ: {names}（最後は {last}）")
        else:
            self.phones.setText("まだスマホはつながっていません")

    def _auto_changed(self, i: int):
        self.win.phone_info()["auto"] = self.auto.itemData(i)
        self.win.phone_save()

    def _copy(self):
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setText(self.current)
        self.win.statusBar().showMessage("URL をコピーしました", 4000)

    def _revoke(self):
        from PySide6.QtWidgets import QMessageBox
        ok = QMessageBox.question(self, "合言葉を取り消す",
                                  "今までにつないだスマホは、つながらなくなります。新しい QR を読み直したスマホだけがつながります。取り消しますか？")
        if ok != QMessageBox.Yes:
            return
        url = self.win.phone_revoke()
        if url:
            self.set_url(url)
        self.win.statusBar().showMessage("合言葉を取り消しました。新しい QR を読んでください", 6000)

    def _stop(self):
        action = getattr(self.win, "phone_action", None)
        if action is not None and action.isChecked():
            action.setChecked(False)   # 入り切りの口（toggle_phone）を通し、メニューの印と揃える
        else:
            self.win.stop_phone()
        self.accept()
