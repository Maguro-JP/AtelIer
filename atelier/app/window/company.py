"""Company から頼む: 起動したら、この PC の中だけの MCP の口を開いて共有の登録簿に書き、Company の役職の AI から描けるようにする"""
from __future__ import annotations

from PySide6.QtCore import QObject
from PySide6.QtCore import QTimer
from PySide6.QtCore import Qt
from PySide6.QtCore import Signal

from atelier.app import company_link

LINK_KEY = "company/link"


class CompanyAsks(QObject):
    """口の糸から届いた頼みを、画面の糸へ渡す橋。窓と同じだけ生きる"""
    asked = Signal(str)


class CompanyMixin:
    """「ファイル」→「Company から頼めるようにする」。既定は入れてある（口は 127.0.0.1 だけで、家の中のほかの機械からも届かない）"""

    def company_on(self) -> bool:
        link = getattr(self, "_company", None)
        return link is not None and link.running()

    def start_company_link(self) -> str:
        """口を開いて登録簿に書く。書けなかったときは理由を返す（口は開いたまま。登録簿を直せば Company の側で足せる）"""
        if self.company_on():
            return ""
        if getattr(self, "_company_bridge", None) is None:
            self._company_bridge = CompanyAsks(self)
            self._company_bridge.asked.connect(self._company_asked, Qt.QueuedConnection)
            self._company_timer = QTimer(self)
            self._company_timer.setInterval(1000)
            self._company_timer.timeout.connect(self._company_status)
        self._company = company_link.CompanyLink(self._company_bridge.asked.emit)
        base = self._company.start()
        self._company_status()
        self._company_timer.start()
        return company_link.register(base)

    def stop_company_link(self):
        link = getattr(self, "_company", None)
        if link is not None:
            self._company_timer.stop()
            link.stop()
            company_link.unregister()
        self._company = None

    def toggle_company_link(self, on: bool):
        self.settings.store.setValue(LINK_KEY, bool(on))
        if not on:
            self.stop_company_link()
            self.statusBar().showMessage("Company から頼む口を閉じました", 4000)
            return
        try:
            why = self.start_company_link()
        except OSError as e:
            self.company_action.setChecked(False)
            self.notify("Company から頼めません", "error", f"口を開けませんでした: {e}")
            return
        if why:
            self.notify("Company に知らせられません", "error", why)
        else:
            self.statusBar().showMessage("Company から頼めるようにしました", 4000)

    def company_link_wanted(self) -> bool:
        v = self.settings.store.value(LINK_KEY, True)
        return v not in (False, "false", "0", 0)

    def _company_asked(self, text: str):
        """Company の頼みを、チャットに書いた頼みと同じ入口で描く。言葉は足さず・変えずに渡す"""
        self.say(text, "Company")
        self.send(once=text)
        self._company_status()

    def _company_status(self):
        link = getattr(self, "_company", None)
        if link is not None:
            title, text, busy, paths = self.remote_snapshot()
            link.put_status(title, text, busy, paths[::-1])   # Company の道具の説明どおり、出来た絵は新しい順で渡す
