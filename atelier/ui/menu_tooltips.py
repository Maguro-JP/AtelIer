"""メニューの項目に付けたツールチップを出す。

QMenu は既定ではツールチップを出さない（toolTipsVisible が False）。ボタンの説明はボタンの中に書かずツールチップに出す
決まりなのに、AI・設定・選択範囲・ウィンドウ・配置・ヘルプのメニューとその下のメニュー、拡張のメニューでは、項目に付けた
説明が出ていなかった。メニューごとに 1 行ずつ足すと、新しく足したメニューや、開くたびに中を作り直すメニューで漏れるので、
メニューバーの下を全部たどって当てる。説明を付けていない項目には何も出ない（Qt は項目の名前をツールチップに出さない）。
"""
from __future__ import annotations

from PySide6.QtWidgets import QApplication, QMenu

HOOKED = "menu_tooltips_hooked"   # 開くたびに当て直す関数を、1 つのメニューに 2 回つながないための印


def _submenus() -> dict:
    # QAction.menu() は呼ばない。PySide6 6.9 では呼ぶと別の包みが作られ、窓が持っていたメニューが「消えた」扱いになった
    # （atelier/ui/i18n.py の translate_menus と同じ理由）。見出しの操作からメニューを引く表を作る
    return {m.menuAction(): m for m in QApplication.allWidgets() if isinstance(m, QMenu)}


def show_all(container) -> int:
    """container（メニューバーかメニュー）の下の全部のメニューでツールチップを出す。当てたメニューの数を返す。
    開くたびに中を作り直すメニュー（AI など）は、開く直前にもう一度たどる"""
    subs = _submenus()
    seen: set[int] = set()

    def walk(parent) -> int:
        n = 0
        for a in parent.actions():
            menu = subs.get(a)
            if menu is None or id(menu) in seen:
                continue
            seen.add(id(menu))
            menu.setToolTipsVisible(True)
            n += 1
            if not menu.property(HOOKED):
                menu.setProperty(HOOKED, True)
                # 中を作り直す関数（aboutToShow）より後につなぐので、作り直したあとの下のメニューにも当たる
                menu.aboutToShow.connect(lambda m=menu: show_all(m))
            n += walk(menu)
        return n

    return walk(container)
