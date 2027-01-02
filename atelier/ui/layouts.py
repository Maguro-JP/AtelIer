"""欄の配置。おすすめの配置といくつかの決まった配置、寄せ（左・右・真ん中）、等分（3・5）、
自分の配置の保存と読み出し、ファイルへの書き出しと読み込み。

欄の境目は、どの配置でもドラッグで広げ縮めできる（QMainWindow の境目）。
配置の中身は Qt の saveState（欄と帯の位置・大きさ・出し入れ）とウィンドウの大きさで、ファイルには JSON で書く。
"""
from __future__ import annotations

import base64
import json
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt

from atelier.ui.i18n import t as in_language

L, R, T, B = Qt.LeftDockWidgetArea, Qt.RightDockWidgetArea, Qt.TopDockWidgetArea, Qt.BottomDockWidgetArea
VERSION = 1


def same_name(title: str) -> str:
    """欄の見出しとタブの文字を比べる形。英語の画面では、Qt が残した帯の文字だけが日本語のままになるので、英語にそろえる
    （日本語にはそろえない。「カラー」と「色」は英語が同じで、元の名前を決められない）"""
    return in_language(title, "English")



def _reset(w):
    """欄をいったん全部くっつけ直す（別ウィンドウや畳んだ物も戻す）"""
    w.__dict__.pop("_fit_cols", None)
    w.__dict__.pop("_fit_ai", None)
    if hasattr(w, "return_all"):
        w.return_all()   # まとめた窓の欄と帯も主の窓へ戻してから並べる
    for d, _ in w.panels.values():
        d.setFloating(False)
        title = d.titleBarWidget()
        if getattr(title, "collapsed", False):
            title.toggle()
    # 左右の欄を上下の端まで伸ばし、上と下の欄は真ん中だけにする（真ん中の上に進み、下にチャット）
    w.setCorner(Qt.TopLeftCorner, L)
    w.setCorner(Qt.BottomLeftCorner, L)
    w.setCorner(Qt.TopRightCorner, R)
    w.setCorner(Qt.BottomRightCorner, R)


def _column(w, area, keys: list[str], sizes: list[int] | None = None):
    """keys の欄を area に縦に積む。sizes は高さの比"""
    docks = [w.panels[k][0] for k in keys]
    for i, d in enumerate(docks):
        if i == 0:
            w.addDockWidget(area, d)
        else:
            w.splitDockWidget(docks[i - 1], d, Qt.Vertical)
        d.show()
    if sizes and len(docks) > 1:
        h = max(w.height(), 600)
        total = sum(sizes)
        w.resizeDocks(docks, [int(h * s / total) for s in sizes], Qt.Vertical)
    return docks


def need(w, key: str) -> int:
    """欄の中身が流す棒（スクロールバー）を出さずに収まる高さ（見出しを含む）"""
    d = w.panels[key][0]
    body = d.widget()
    inner = body.widget() if hasattr(body, "widget") and body.widget() is not None else body
    title = d.titleBarWidget()
    head = title.sizeHint().height() if title is not None else 24
    if w.tabifiedDockWidgets(d):   # タブで重ねた欄は、タブの見出しの分も要る
        head += d.fontMetrics().height() + 14
    body_h = inner.minimumSizeHint().height()
    # AI の欄は、中身をタブの中で流す形なので最小の高さが小さい。指示のタブが流れずに収まるまでに足りない分を欄に聞いて足す
    from PySide6.QtWidgets import QWidget
    fits = [c for c in [inner] + inner.findChildren(QWidget) if hasattr(c, "fit_height")]
    if fits and fits[0].height() > 0:
        return max(body_h, inner.height() + fits[0].fit_height() - fits[0].height()) + head + 2   # 測った高さなので余りは足さない
    return body_h + head + 12


def _group(w, d) -> list:
    """d と、d にタブで重ねた欄"""
    return [d] + [t for t in w.tabifiedDockWidgets(d) if not t.isHidden()]


def _least(d) -> int:
    """欄の中身が流す棒を出さずに収まる、本当の一番小さい高さ（見出しを含む）"""
    title = d.titleBarWidget()
    body = d.widget()
    inner = body.widget() if hasattr(body, "widget") and body.widget() is not None else body
    return inner.minimumSizeHint().height() + (title.sizeHint().height() if title is not None else 24)


def _tab_bar_height(w, d) -> int:
    """d をタブで重ねた組の、見出しの帯（QTabBar）の高さ。重ねていなければ 0。
    帯は窓の子で、タブの名前が組の欄の見出しと同じ物（前の配置の残りが出ていても、高さは同じ）"""
    from PySide6.QtWidgets import QTabBar
    titles = {same_name(t.windowTitle()) for t in _group(w, d)}
    if len(titles) < 2:
        return 0
    for bar in w.findChildren(QTabBar, options=Qt.FindDirectChildrenOnly):
        if bar.isVisible() and {same_name(bar.tabText(i)) for i in range(bar.count())} == titles:
            return bar.height()
    return 0


def _front(w, d):
    """タブで重ねた欄のうち、前に出ている欄（裏の欄の高さは前の配置のままで当てにならない）"""
    return next((t for t in _group(w, d) if t.isVisible() and not t.visibleRegion().isEmpty()), d)


def fit_heights(w, keys: list[str], final: bool = False):
    """縦に積んだ欄の高さを、中身が収まる高さから先に配る。余りは最後の欄（一覧など伸びて役に立つ欄）に回す。
    比（5:5 など）で配ると、中身の多い欄（色）だけが足りず、欄の中に流す棒が出た。
    並べた直後（final でない）は欄の高さが前の配置のままなので、並べ終わったあと（settle）に final で配り直す"""
    if len(keys) < 2:
        return
    cols = w.__dict__.setdefault("_fit_cols", [])
    if not final and keys not in cols:
        cols.append(list(keys))
    docks = [_front(w, w.panels[k][0]) for k in keys]
    keys_of = {id(d): k for k, (d, _) in w.panels.items()}
    want = [max(need(w, keys_of[id(t)]) for t in _group(w, d)) for d in docks]
    room = sum(d.height() for d in docks)
    if sum(want) > room:
        if final:
            # 全部は収まらない。比で削ると、どの欄にも流す棒が出た。収まらない欄はタブにまとめて、1 つずつ広く見せる
            for d in docks[1:]:
                if d not in w.tabifiedDockWidgets(docks[0]):
                    w.tabifyDockWidget(docks[0], d)
            docks[0].raise_()
        return
    want[-1] += room - sum(want)
    w.resizeDocks(docks, want, Qt.Vertical)


def fit_ai(w, final: bool = False):
    """右の列（上に AI、下に履歴のタブの組）の高さ。AI の欄に指示のタブが流れずに収まる高さを渡し、残りを履歴に回す。
    両方は収まらない低い窓では、比で削るとどちらにも流す棒が出るので、左の列と同じくタブにまとめ、AI を前に出す。
    履歴の組（履歴・表示・ライブラリー）は既にタブで重ねてあり、そこへ AI を重ねる（Qt は組の側を重ねる呼び方を無視した）。
    並べた直後は欄の高さが前の配置のままなので、まとめるのは並べ終わったあと（settle の final）だけにする"""
    w.__dict__["_fit_ai"] = True
    ai, hist = w.panels["chat"][0], w.panels["history"][0]
    if any(d.isHidden() or d.isFloating() for d in (ai, hist)) or ai in w.tabifiedDockWidgets(hist):
        return
    front = _front(w, hist)
    if w.dockWidgetArea(ai) != w.dockWidgetArea(front) or ai.geometry().bottom() > front.geometry().top():
        return   # 利用者が動かした配置（AI が履歴の上に無い）には触らない
    want = need(w, "chat")
    # 履歴の組は一覧なので、目安の余り（need）ではなく、中身の本当の最小で入るかを見る
    least = _least(front) + 2
    room = ai.height() + front.height()
    # 列の本当の高さには、履歴の組のタブの見出しの帯も入る。帯の分を数えずに [want, room - want] を渡すと、Qt が合計を
    # 列の高さに比で合わせ直し、AI は want より伸びて、履歴は残りより縮む。伸びる前の高さで入るかを決めていたので、
    # 境目の窓の高さ（書体で変わる。日本語の書体が無い機械では 1280×720）で履歴が一番小さい高さを割り、流す棒が出た。
    # AI の欄に渡る高さは変えず（書く欄は欄の高さに合わせて伸びるので、伸びた分は指示のタブの余りになっている）、
    # 伸びたあとの AI の高さと履歴の残りで入るかを決め、決めた高さがそのまま付くように帯の分を足して渡す
    bar = _tab_bar_height(w, front)
    grown = round(want * (room + bar) / room) if room else want
    if grown + least <= room:
        w.resizeDocks([ai, front], [grown, room - grown + bar], Qt.Vertical)
    elif final:
        w.tabifyDockWidget(front, ai)
        ai.raise_()


def drop_stale_tab_bars(w) -> int:
    """前の配置のタブの見出し（QTabBar）の残りを隠す。欄を並べ直すと、Qt は前のタブの見出しを窓の子として
    出したまま残し、配置を当てるたびに同じ見出しが重なって（幅の違う物は少しずれて）、履歴の見出しが二重に見えた。
    同じ見出しの組が 2 つ以上出ていたら、今出ている欄の真上にぴったり付いている物だけを残す。隠した数を返す"""
    from PySide6.QtWidgets import QTabBar
    titles = {same_name(d.windowTitle()): d for d, _ in w.panels.values()}
    groups: dict = {}
    for bar in w.findChildren(QTabBar, options=Qt.FindDirectChildrenOnly):
        if bar.isVisible():
            groups.setdefault(tuple(same_name(bar.tabText(i)) for i in range(bar.count())), []).append(bar)
    hidden = 0
    for texts, bars in groups.items():
        if not texts:
            for bar in bars:
                bar.hide()
                hidden += 1
            continue
        if len(bars) < 2:
            continue
        docks = [titles[t] for t in texts if t in titles and not titles[t].visibleRegion().isEmpty()]

        def gap(bar):
            if not docks:
                return 0
            g, d = bar.geometry(), docks[0].geometry()
            return abs(g.x() - d.x()) + abs(g.width() - d.width()) + abs(g.bottom() + 1 - d.y())
        keep = min(reversed(bars), key=gap)   # 同じ所に重なった物は、後ろ（手前に描かれ、押される方）を残す
        for bar in bars:
            if bar is not keep:
                bar.hide()
                hidden += 1
    return hidden


def settle(w):
    """並べ終わったあとと、ウィンドウの大きさが変わったあとに、中身が収まらない欄のある列だけ高さを配り直す。
    ウィンドウを広げると Qt は増えた高さを今の比で配り、色の欄のように中身の多い欄が足りないまま残った。
    収まっている列は動かさない（利用者が境目をドラッグして決めた高さを崩さない）"""
    drop_stale_tab_bars(w)
    if not w.__dict__.get("_fit_cols") and not w.__dict__.get("_fit_ai"):
        # この起動でアプリが配置を当てていない（利用者が保存した並びを戻した）ときは、欄の幅も高さも動かさない。
        # 起動のたびに欄を中身に合わせて広げ直し、利用者の並びを勝手に変えていた
        hide_stale_tabbars(w)
        return
    for keys in list(w.__dict__.get("_fit_cols", [])):
        docks = [w.panels[k][0] for k in keys]
        if not all(not d.isHidden() and not d.isFloating() for d in docks):
            continue
        fronts = [_front(w, d) for d in docks]
        if any(f.height() < need(w, k) - 4 for f, k in zip(fronts, keys) if f is w.panels[k][0]):
            fit_heights(w, keys, final=True)
    if w.__dict__.get("_fit_ai"):
        ai, hist = w.panels["chat"][0], w.panels["history"][0]
        # AI の欄が足りていても、下の履歴が中身より低ければ配り直す。AI の高さだけを見ていたので、窓を少し縮めて
        # 履歴だけが足りなくなったとき（Qt は減った高さを今の比で配る）に、履歴に流す棒が出たまま残った
        short = not hist.isHidden() and not hist.isFloating() and _front(w, hist) is hist and hist.height() < _least(hist)
        if not ai.isHidden() and not ai.isFloating() and (ai.height() < need(w, "chat") - 4 or short):
            fit_ai(w, final=True)
    # 左右の欄の幅も、中身より狭くなった欄だけ広げる
    for k, (d, _) in w.panels.items():
        if d.isHidden() or d.isFloating() or d.visibleRegion().isEmpty() or w.dockWidgetArea(d) not in (L, R):
            continue
        if d.width() < need_width(w, k) - 4:
            w.resizeDocks([d], [need_width(w, k)], Qt.Horizontal)
    hide_stale_tabbars(w)


def hide_stale_tabbars(w):
    """今のタブの組に使われていないタブの帯を隠す。低い窓（1280×720）で AI を履歴の組に重ねたあと並べ直すと、
    Qt は前の組（履歴・表示・ライブラリー・AI）のタブの帯を見えたまま残し、AI の欄の見出しに重なった"""
    from PySide6.QtWidgets import QDockWidget, QTabBar
    # 英語の画面では、残った帯の文字だけが日本語のままになる。名前をそろえて比べる（same_name）。
    # 「記録」の欄は panels に入っていないので、窓の全部の欄から引く（「チャット・記録」の帯が判断できずに残っていた）
    by_title = {same_name(d.windowTitle()): d for d in w.findChildren(QDockWidget)}
    for bar in w.findChildren(QTabBar):
        if bar.parent() is not w or bar.isHidden():
            continue
        docks = [by_title.get(same_name(bar.tabText(i))) for i in range(bar.count())]
        if not docks or None in docks:
            continue   # 欄の名前と合わないタブは判断できないので触らない
        first = docks[0]
        group = set(w.tabifiedDockWidgets(first)) | {first}
        stale = len(docks) < 2 or len(group) != len(docks) or any(d.isHidden() or d.isFloating() or d not in group for d in docks)
        # 組は合っていても、前の幅の場所に残った帯が今の帯と重なり、タブの文字が二重に見えた（1920×1080）。
        # 使われている帯は組の欄と同じ左端・幅に置かれる
        g = first.geometry()
        if stale or abs(bar.x() - g.x()) > 2 or abs(bar.width() - g.width()) > 2:
            bar.hide()


def fit_talk(w, wish: int):
    """下のチャットの高さ。望む高さと、書く欄と吹き出し 1 つが収まる高さの大きい方"""
    w.resizeDocks([w.panels["talk"][0]], [max(wish, need(w, "talk"))], Qt.Vertical)


def _tabs(w, keys: list[str]):
    """keys の欄を 1 か所にタブで重ねる。最初の欄を前に出す"""
    docks = [w.panels[k][0] for k in keys]
    for d in docks[1:]:
        # 別の所に積んである欄は、いったん外してから重ねる。積んだまま tabifyDockWidget を呼ぶと、
        # Qt が何もしないことがあり、おすすめの配置で表示が履歴の裏に入らず AI の上に細く残って流す棒を出した
        if d not in w.tabifiedDockWidgets(docks[0]):
            w.removeDockWidget(d)
        w.tabifyDockWidget(docks[0], d)
        d.show()
    docks[0].raise_()


def _hide(w, keys):
    for k in keys:
        w.panels[k][0].hide()


def need_width(w, key: str) -> int:
    """欄の中身が横に流す棒を出さずに収まる幅（縦の流す棒と枠の分を含む）"""
    body = w.panels[key][0].widget()
    inner = body.widget() if hasattr(body, "widget") and body.widget() is not None else body
    return inner.minimumSizeHint().width() + 60


def _widths(w, left: list, right: list, side: int):
    """左右の欄の幅。決めた幅より中身が広い欄があれば、その幅まで広げる（表示の欄が 300 で横に流す棒を出した）"""
    for keys in (left, right):
        if keys:
            width = max([side] + [need_width(w, k) for k in keys if not w.panels[k][0].isHidden()])
            w.resizeDocks([w.panels[keys[0]][0]], [width], Qt.Horizontal)


# よく使う道具。おすすめの配置では、これだけを道具の帯に出す（ほかはクリエイター向けの配置か、AI に頼めば使える）
ESSENTIAL_TOOLS = ("pen", "eraser", "fill", "eyedropper", "select", "move", "hand", "redpen")


def bars(w, ribbon: bool, tools: tuple | None, options: bool = True, bottom: bool = False, panelbar: bool = True):
    """帯の出し入れと、道具の帯に出す道具（None なら全部）"""
    w.ribbon_bar.setVisible(ribbon)
    w.options.setVisible(options)
    w.bottom_bar.setVisible(bottom)
    w.panel_bar.setVisible(panelbar)
    w.tools.setVisible(tools is None or bool(tools))
    for key, act in w.tool_actions.items():
        act.setVisible(tools is None or key in tools)
    for act in w.tools.actions():
        if act.isSeparator():
            act.setVisible(tools is None)   # 道具を絞ったときは区切りの線だけが並ばないようにする


def _first_tool(w, key: str):
    """配置ごとの初めの道具。デザインツールの配置（クリエイター向け）はペン、ほかは手（絵を動かして見る）"""
    if hasattr(w, "select_tool"):
        w.select_tool(key)


def _progress_idle(w):
    """進みは右下のポップアップに出すので、上の進みの欄は初めは隠す（絵を見る場所を広く取る）"""
    w.panels["progress"][0].hide()
    hide_stale_tabbars(w)


def recommended(w):
    """おすすめ（初めの配置）。絵を広く見せるため、リボンと下の帯は出さず、道具はよく使うものだけにする。
    左に色とレイヤー、右の上に AI の設定、右の下に履歴（裏のタブに表示とライブラリー）、真ん中の上に進み、真ん中の下にチャット"""
    _reset(w)
    bars(w, ribbon=False, tools=ESSENTIAL_TOOLS)
    _column(w, L, ["color", "layers"], [5, 5])
    _hide(w, ["brushes"])
    # 右は AI と履歴の 2 段（表示とライブラリーは履歴の裏のタブ）。表示を AI の上に積むと、1366×768 で
    # AI の欄が描くワードの入れ物も見えないほど潰れ、タブが切れて流す棒が出た（0.1.5 の並びに戻す）
    _column(w, R, ["chat", "history"], [5, 5])
    _tabs(w, ["history", "view", "library"])
    w.panels["history"][0].raise_()
    w.addDockWidget(T, w.panels["progress"][0])
    w.addDockWidget(B, w.panels["talk"][0])
    w.panels["talk"][0].show()
    side = min(320, max(260, int(max(w.width(), 1200) * 0.19)))
    _widths(w, ["color", "layers"], ["chat", "history", "view", "library"], side)
    # 狭い窓（800 など）では、絵の下だけだとチャットが幅 160 に潰れて横に流す棒が出た。
    # 左右の列を除いた幅がチャットの中身より狭いときは、下の左の角をチャットに渡し、左の列の下まで広げる
    cols = sum(max(side, need_width(w, k)) for k in ("color", "chat"))
    if w.width() - cols - 80 < need_width(w, "talk"):
        w.setCorner(Qt.BottomLeftCorner, B)
    # チャットは会話を読み返せる高さにする（200 のままだと 1080 の高さでも吹き出しが 2 つしか見えなかった。低い画面では絵の場所を残す）
    fit_talk(w, 200 if w.height() < 900 else int(w.height() * 0.3))
    fit_heights(w, ["color", "layers"])
    # 右の列も中身から配る。5:5 のままだと、どの窓の大きさでも AI の欄の指示のタブに縦の流す棒が出て、
    # 下の履歴だけが空いた場所を取った
    fit_ai(w)
    _narrow(w)
    _progress_idle(w)
    _first_tool(w, "hand")


NARROW = 1000   # これより狭い窓では、欄を右の 1 列にまとめる（私の推測の境目。800 幅で左右 2 列だと絵が 160 画素に潰れた）


def _narrow(w):
    """狭い窓の初めの配置。左の列（色・レイヤー）を右の AI とタブにまとめ、絵の幅を残す。
    初めの推奨の配置のときだけ当て、利用者が手で置いた配置には当てない"""
    if w.width() >= NARROW:
        return
    ai = w.panels["chat"][0]
    for k in ("color", "layers"):
        d = w.panels[k][0]
        if not d.isHidden():
            w.tabifyDockWidget(ai, d)
    ai.raise_()
    w.__dict__.pop("_fit_cols", None)
    w.__dict__.pop("_fit_ai", None)
    w.setCorner(Qt.BottomLeftCorner, B)
    # 組み替えた直後は前の幅の場所にタブの帯が残り、履歴のタブが二重に見えた。並びが落ち着いてから隠す
    from PySide6.QtCore import QTimer
    QTimer.singleShot(0, lambda: hide_stale_tabbars(w))
    QTimer.singleShot(50, lambda: hide_stale_tabbars(w))


def creator(w):
    """クリエイター向け。リボンと全部の道具、左に色・ブラシ・レイヤー、右に表示と履歴、下に小さくチャット"""
    _reset(w)
    bars(w, ribbon=True, tools=None, bottom=True)
    _column(w, L, ["color", "layers"], [5, 5])
    _tabs(w, ["color", "brushes"])   # 3 つ縦に積むと、ノートの画面（高さ 720）に収まらなかった
    _column(w, R, ["view", "history"], [5, 5])
    _tabs(w, ["history", "chat", "library"])
    w.panels["history"][0].raise_()
    w.addDockWidget(T, w.panels["progress"][0])
    w.addDockWidget(B, w.panels["talk"][0])
    w.panels["talk"][0].show()
    _widths(w, ["color", "brushes", "layers"], ["view", "history", "chat", "library"], 300)
    fit_talk(w, 130)
    fit_heights(w, ["color", "layers"])
    fit_heights(w, ["view", "history"])
    _progress_idle(w)
    _first_tool(w, "pen")


def ai_focus(w):
    """AI 特化。手で描く道具は出さず、左に AI プリセットと作風、右に全体と履歴、下にチャットを大きく。上に進み"""
    _reset(w)
    bars(w, ribbon=False, tools=("redpen", "select", "hand"), options=False)   # 手で描く道具は出さず、AI に直す所を示す道具だけ
    _column(w, L, ["chat"])
    _column(w, R, ["view", "history"], [3, 7])
    _tabs(w, ["history", "library"])
    w.addDockWidget(T, w.panels["progress"][0])
    w.addDockWidget(B, w.panels["talk"][0])
    w.panels["talk"][0].show()
    _hide(w, ["color", "brushes", "layers"])
    _widths(w, ["chat"], ["view", "history", "library"], 320)
    fit_talk(w, 260)
    fit_heights(w, ["view", "history"])
    _progress_idle(w)
    _first_tool(w, "hand")


def simple(w):
    """シンプル。よく使う道具と色、下にチャットだけ。ほかの欄は欄の帯から開く"""
    _reset(w)
    bars(w, ribbon=False, tools=ESSENTIAL_TOOLS)
    _column(w, L, ["color"])
    w.addDockWidget(B, w.panels["talk"][0])
    w.panels["talk"][0].show()
    _hide(w, ["brushes", "layers", "history", "view", "chat", "progress", "library"])
    _widths(w, ["color"], [], 260)
    fit_talk(w, 160)
    _first_tool(w, "hand")


def canvas_only(w):
    """絵だけ。帯も欄も隠して、絵をいちばん広く見せる（Tab でも同じ）"""
    _reset(w)
    bars(w, ribbon=False, tools=(), options=False, panelbar=False)
    _hide(w, list(w.panels))


def drawing_focus(w):
    """作画中心。全部の道具と、左に色・ブラシ・レイヤー、右に表示。AI の欄は隠す"""
    _reset(w)
    bars(w, ribbon=False, tools=None)
    _column(w, L, ["color", "layers"], [5, 5])
    _tabs(w, ["color", "brushes"])   # 3 つ縦に積むと、ノートの画面（高さ 720）に収まらなかった
    _column(w, R, ["view"])
    _hide(w, ["chat", "history", "progress", "talk", "library"])
    _widths(w, ["color", "brushes", "layers"], ["view"], 280)
    fit_heights(w, ["color", "layers"])


PRESETS = {"おすすめ": recommended, "クリエイター向け": creator, "AI 特化": ai_focus, "作画中心": drawing_focus,
           "シンプル": simple, "絵だけ": canvas_only}


def visible(w) -> list[str]:
    return [k for k, (d, _) in w.panels.items() if d.isVisible() and not d.isFloating()]


def align(w, where: str):
    """見えている欄を寄せる。left・right は片側に縦に積み、center は左右に半分ずつ分けて絵を真ん中に置く"""
    keys = visible(w) or list(w.panels)
    _reset(w)
    if where in ("left", "right"):
        _column(w, L if where == "left" else R, keys)
        _widths(w, keys if where == "left" else [], keys if where == "right" else [], 320)
    else:
        half = (len(keys) + 1) // 2
        _column(w, L, keys[:half])
        _column(w, R, keys[half:])
        _widths(w, keys[:half], keys[half:], 300)


def split(w, n: int):
    """ウィンドウの幅を n 等分する。3 なら 左の欄・絵・右の欄 を 1:1:1、5 なら 1:3:1。欄は縦にも等分する"""
    keys = visible(w) or list(w.panels)
    _reset(w)
    half = (len(keys) + 1) // 2
    left = _column(w, L, keys[:half], [1] * half)
    right = _column(w, R, keys[half:], [1] * (len(keys) - half))
    width = max(w.width(), 900) // n
    if left:
        w.resizeDocks([left[0]], [width], Qt.Horizontal)
    if right:
        w.resizeDocks([right[0]], [width], Qt.Horizontal)


# ---- 自分の配置: 保存・読み出し・書き出し・読み込み ----
def snapshot(w) -> dict:
    return {"version": VERSION, "app": "AtelIer",
            "state": base64.b64encode(bytes(w.saveState())).decode(),
            "geometry": base64.b64encode(bytes(w.saveGeometry())).decode(),
            # まとめた窓（別ウィンドウに組んだ欄と帯）と、全画面にした画面
            "groups": w.groups_snapshot() if hasattr(w, "groups_snapshot") else [],
            "fullscreen": w.fullscreen_snapshot() if hasattr(w, "fullscreen_snapshot") else {}}


def _b64(value) -> bytes | None:
    """base64 の文字列を bytes にする。文字列でない・base64 でないなら None"""
    if not isinstance(value, str):
        return None
    try:
        return base64.b64decode(value, validate=True)
    except ValueError:
        return None


def restore(w, data: dict, _undo: bool = True) -> bool:
    # 画面を変える前に中身を確かめる。前は先に欄をくっつけ直してから壊れた state で落ち、
    # 別ウィンドウにした欄やまとめた窓が戻らなかった
    if not isinstance(data, dict) or data.get("app") != "AtelIer":
        return False
    state = _b64(data.get("state"))
    geometry = _b64(data["geometry"]) if data.get("geometry") else b""
    groups = data.get("groups", [])
    if state is None or geometry is None or not isinstance(groups, list) \
            or not isinstance(data.get("fullscreen") or {}, dict):
        return False
    before = snapshot(w) if _undo else None
    _reset(w)
    if not w.restoreState(QByteArray(state)):
        # Qt が受け付けなかった配置は、窓の大きさ・まとめた窓・全画面も当てずに、元の配置へ戻す
        if before is not None:
            restore(w, before, _undo=False)
        return False
    if geometry:
        w.restoreGeometry(QByteArray(geometry))
    # 別の大きさの画面で保存した配置だと、別ウィンドウの欄が画面の外に出て見えなくなった
    for d, _ in w.panels.values():
        if d.isFloating() and hasattr(w, "keep_on_screen"):
            w.keep_on_screen(d)
    # まとめた窓は主の窓の位置を戻したあとに作る。先に作ると、主の窓の restoreState が
    # 子の窓の中の欄まで名前で探して取り戻し、まとめた窓から欄が消えた
    if hasattr(w, "groups_restore"):
        w.groups_restore(groups)
    if hasattr(w, "fullscreen_restore"):
        w.fullscreen_restore(data.get("fullscreen"))
    return True


# QSettings はキーの「/」「\\」を階層の区切りとして読む。利用者の付けた名前をそのままつなぐと、
# 保存できたように見えて childKeys の一覧に出ず、起動し直すと呼び出せなかった（#522）。
# 区切りの文字と「%」だけを置き換え、前の版で保存した普通の名前のキーは変えない。
_KEY_ESCAPES = (("%", "%25"), ("/", "%2F"), ("\\", "%5C"))


def settings_key(group: str, name: str) -> str:
    for a, b in _KEY_ESCAPES:
        name = name.replace(a, b)
    return f"{group}/{name}"


def name_from_key(key: str) -> str:
    for a, b in reversed(_KEY_ESCAPES):
        key = key.replace(b, a)
    return key


def saved_names(store) -> list[str]:
    store.beginGroup("layouts")
    names = sorted(name_from_key(k) for k in store.childKeys())
    store.endGroup()
    return names


def save(w, store, name: str):
    store.setValue(settings_key("layouts", name), json.dumps(snapshot(w)))


def load(w, store, name: str) -> bool:
    raw = store.value(settings_key("layouts", name))
    return bool(raw) and restore(w, json.loads(raw))


def remove(store, name: str):
    store.remove(settings_key("layouts", name))


def export(w, path: str, name: str = ""):
    data = snapshot(w)
    data["name"] = name or Path(path).stem
    # 前のファイルを切り詰めずに済むよう、同じフォルダーの一時ファイルへ書き切ってから置き換える
    target = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=1))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def import_(w, path: str) -> str | None:
    """読み込んで当てる。当てられたら配置の名前を返す"""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data.get("name") or Path(path).stem if restore(w, data) else None
