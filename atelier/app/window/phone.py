"""スマホから頼む: 同じ Wi-Fi のスマホのブラウザから頼みを送り、PC の AtelIer がいつもと同じ経路で描く"""
from __future__ import annotations

from PySide6.QtCore import QObject
from PySide6.QtCore import QTimer
from PySide6.QtCore import Qt
from PySide6.QtCore import Signal

from atelier.app.phone_server import PhoneServer
from atelier.app.phone_server import new_token

TOKEN_KEY = "phone/token"
RECENT_IMAGES = 30   # スマホに出す出来た絵の数（新しい順）。多いとスマホの通信が重くなる


class PhoneAsks(QObject):
    """サーバーの糸から届いた頼みを、画面の糸へ渡す橋。窓と同じだけ生きる"""
    asked = Signal(str)


class PhoneMixin:
    """「ファイル」→「スマホから頼む」。既定は切ってあり、入れたときだけサーバーを立てる（Window が継承する）"""

    def phone_token(self) -> str:
        """合言葉は覚えておき、スマホのブックマークが次の起動でも使えるようにする"""
        store = self.settings.store
        token = str(store.value(TOKEN_KEY, "") or "")
        if not token:
            token = new_token()
            store.setValue(TOKEN_KEY, token)
        return token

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
            self._phone_timer = QTimer(self)
            self._phone_timer.setInterval(1000)
            self._phone_timer.timeout.connect(self._phone_status)
        self._phone = PhoneServer(self._phone_bridge.asked.emit, self.phone_token())
        url = self._phone.start()
        self._phone_status()
        self._phone_timer.start()
        return url

    def stop_phone(self):
        server = getattr(self, "_phone", None)
        if server is not None:
            self._phone_timer.stop()
            server.stop()
        self._phone = None

    def toggle_phone(self, on: bool):
        """メニューの入り切り。入れたら URL を窓に出す"""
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

    def show_phone_url(self, url: str):
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(QMessageBox.Information, "スマホから頼む",
                          "同じ Wi-Fi のスマホのブラウザで、次の URL を開きます。\n"
                          "頼んだ絵は、この PC の AtelIer がいつもと同じように描きます。", parent=self)
        box.setInformativeText(f"<p style='font-size:18px'><b>{url}</b></p>")
        box.setTextInteractionFlags(Qt.TextSelectableByMouse)
        copy = box.addButton("URL をコピー", QMessageBox.ActionRole)
        box.addButton("閉じる", QMessageBox.AcceptRole)
        box.exec()
        if box.clickedButton() is copy:
            QGuiApplication.clipboard().setText(url)
            self.statusBar().showMessage("URL をコピーしました", 4000)

    def _phone_asked(self, text: str):
        """スマホの頼みを、チャットに書いた頼みと同じ入口で描く。言葉は足さず・変えずに渡す"""
        self.say(text, "あなた（スマホ）")
        self.send(once=text)
        self._phone_status()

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
        if server is not None:
            server.put_status(*self.remote_snapshot())
