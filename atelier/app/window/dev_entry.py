"""AtelIer Dev の入口。設定のデバッグと「AtelIer Dev を使う」が両方オンのときだけ、設定のメニューに項目を出す。

通常の経路から試験の描画モデルを探す・読む・問い合わせる・当てることを避けるため、ここでは atelier.dev を import しない。
試験の中身は、利用者が項目を押して窓を開いたときに初めて読む（docs/knowledge/model-roles.md「Devで開発し、合格した機能だけ通常側へ」）。
"""
from __future__ import annotations

from PySide6.QtGui import QAction, QCursor
from PySide6.QtWidgets import QToolTip

LABEL = "描画モデル（Dev）…"
PRO_LABEL = "新しい Pro（Dev）…"


def apply(window) -> None:
    """設定に合わせて Dev の項目を出し入れする。オフにしたら開いている試験の窓も閉じる"""
    menu = getattr(window, "setting_menu", None)
    if menu is None:
        return
    on = window.settings.experimental_enabled("dev")
    action = getattr(window, "_dev_action", None)
    if on and action is None:
        action = QAction(LABEL, window, triggered=lambda: open_dialog(window))
        action.setToolTip("開発中の描画モデルを試します。選択範囲とレイヤーを決めて、次の一筆の提案を受け、採用したときだけ描きます")
        menu.addSeparator()
        menu.addAction(action)
        window._dev_action = action
        pro = QAction(PRO_LABEL, window, triggered=lambda: open_pro(window))
        pro.setToolTip("手元の絵を 1 枚選ぶと、構図ラフから仕上げまでの工程の絵を作って並べます。その窓の「キャンバスに描く」で、筆が最後まで描きます")
        menu.addAction(pro)
        window._dev_pro_action = pro
        # 設定のメニューは説明を出さない作りなので、Dev の項目だけ、カーソルを合わせたときに自分で出す
        for item in (action, pro):
            item.hovered.connect(lambda item=item: QToolTip.showText(QCursor.pos(), item.toolTip(), menu))
    elif not on and action is not None:
        for name in ("_dev_action", "_dev_pro_action"):
            old = getattr(window, name)
            menu.removeAction(old)
            old.deleteLater()
            setattr(window, name, None)
    if not on:
        close(window)


def close(window) -> None:
    """開いている試験の窓を閉じる。問い合わせ中なら、描画モデルの処理も止まる（本体の窓を閉じるときにも呼ぶ）"""
    dialog = getattr(window, "_dev_dialog", None)
    if dialog is not None:
        dialog.close()
        if getattr(window, "_dev_dialog", None) is dialog:   # Esc で隠れていた窓には closeEvent が届かない
            dialog.shut()
    dialog = getattr(window, "_dev_pro_dialog", None)
    if dialog is not None:
        dialog.shut()


def _allowed(window) -> bool:
    if window.settings.experimental_enabled("dev"):
        return True
    window.statusBar().showMessage("AtelIer Dev がオフなので開けません（設定のデバッグでオンにします）")
    return False


def open_pro(window):
    """新しい Pro の工程の絵を並べる窓を開く"""
    if not _allowed(window):
        return None
    dialog = getattr(window, "_dev_pro_dialog", None)
    if dialog is None:
        from atelier.dev.pro_flow.stages_window import StagesWindow
        dialog = StagesWindow(window)
        window._dev_pro_dialog = dialog
    dialog.show()
    dialog.raise_()
    return dialog


def open_dialog(window):
    """試験の窓を開く。開く直前にも設定を確かめ、オフなら開かない"""
    if not _allowed(window):
        return None
    dialog = getattr(window, "_dev_dialog", None)
    if dialog is None:
        from atelier.dev.draw_model_dialog import DrawModelDialog
        dialog = DrawModelDialog(window)
        window._dev_dialog = dialog
    dialog.show()
    dialog.raise_()
    dialog.refresh()
    return dialog
