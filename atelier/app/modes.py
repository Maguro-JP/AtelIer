"""起動したときに選ぶモード（イラストレーター、ロゴ・エンブレム・スタンプ。拡張がモードを足せる）。

全部の機能を 1 つの画面に並べると、メニューが 13 本になり、どこに何があるか分からなかった。
モードごとに、その仕事に要るメニュー・欄・AI のプリセットだけを出す。モードを替えても、作業中の絵とレイヤーはそのまま
（隠すのはメニューと欄だけで、キャンバスには触らない）。
選んだモードは覚え、「次から聞かない」を付けたら次からは窓を出さずにそのモードで開く。表示のメニューからいつでも替えられる。
拡張（atelier/extensions.py）は register でモードを足し、add_menus で既にあるモードに自分のメニューを足す。
ここには本体のモードだけを書く。
"""
from __future__ import annotations

from atelier.ui.tour import Step

# どのモードでも出すメニュー
COMMON_MENUS = ("ファイル", "編集", "表示", "AI", "設定", "選択範囲", "レイヤー", "ウィンドウ", "配置", "ヘルプ")

# 鍵: 名前、ひとこと、出すメニュー（COMMON_MENUS の外の物）、隠す欄、出す AI のプリセット。
# 拡張が足すモードは、ツアーの 3 枚を作る関数を tour に持てる（引数は窓）
MODES = {
    "illustrator": dict(
        name="イラストレーター", sub="場面の絵、背景、加工",
        tip="場面の 1 枚や背景を描き、綺麗にする・拡大・画風などの加工をかけます",
        menus=("加工",), hide_panels=(),
        presets=("標準", "イラスト", "背景美術", "ラフを清書", "ラフから自由に", "モノクロ")),
    "logo": dict(
        name="ロゴ・エンブレム・スタンプ", sub="透過、単色、線の太さ、正方形、LINE スタンプの大きさ",
        tip="ロゴ・エンブレムのマークやスタンプを描き、背景を抜いて決まった大きさで書き出します",
        menus=("ロゴ・スタンプ",), hide_panels=("brushes", "talk"),
        presets=("標準", "ロゴ", "スタンプ")),
}
DEFAULT = "illustrator"


def all_menus() -> tuple[str, ...]:
    """モードで出し分けるメニューの名前。ここに無いメニューには触らない"""
    return COMMON_MENUS + tuple(m for v in MODES.values() for m in v["menus"])


def register(key: str, spec: dict, after: str | None = None):
    """モードを足す（同じ鍵があれば入れ替える）。after の鍵のすぐ後ろに並べ、無ければ最後に置く"""
    rest = [(k, v) for k, v in MODES.items() if k != key]
    at = next((i + 1 for i, (k, _v) in enumerate(rest) if k == after), len(rest))
    rest.insert(at, (key, spec))
    MODES.clear()
    MODES.update(rest)


def unregister(key: str):
    """足したモードを外す。本体の初めのモード（DEFAULT）は外さない"""
    if key != DEFAULT:
        MODES.pop(key, None)


def add_menus(key: str, menus: tuple[str, ...]):
    """既にあるモード（ロゴ・エンブレム・スタンプなど）に、拡張のメニューを足す。
    register は同じ鍵を丸ごと入れ替えるので、本体のモードに拡張のメニューだけを足す口が無く、モードを持たない
    拡張のメニューはどのモードでも出て、メニューの数が増え続けた（このモジュールが避けた形に戻った）"""
    if key not in MODES:
        return
    have = MODES[key]["menus"]
    MODES[key] = dict(MODES[key], menus=have + tuple(m for m in menus if m not in have))


def remove_menus(key: str, menus: tuple[str, ...]):
    """add_menus で足したメニューを外す（拡張の unload で呼ぶ）"""
    if key in MODES:
        MODES[key] = dict(MODES[key], menus=tuple(m for m in MODES[key]["menus"] if m not in menus))


def stored(store) -> tuple[str, bool]:
    """覚えたモードと、「次から聞かない」か"""
    key = str(store.value("mode/current", "") or "")
    # 既定は聞かない。初めての起動で確かめの窓が 3 枚続いたため、モードは既定で開き「表示」の「モード」で替える
    ask = int(store.value("mode/ask", 0) or 0)
    return (key if key in MODES else ""), not ask


def remember(store, key: str, dont_ask: bool | None = None):
    store.setValue("mode/current", key)
    if dont_ask is not None:
        store.setValue("mode/ask", 0 if dont_ask else 1)


def visible_menus(key: str) -> tuple[str, ...]:
    return COMMON_MENUS + MODES[key]["menus"]


def apply(w, key: str):
    """モードに合わせてメニュー・欄・プリセットを出し分ける。キャンバスとレイヤーには触らない"""
    if key not in MODES:
        key = DEFAULT
    m = MODES[key]
    w.app_mode = key
    show = set(visible_menus(key))
    managed = all_menus()
    from atelier.ui import i18n
    for a in w.menuBar().actions():
        # 英語を選ぶと見出しが英語になるので、日本語の名前に戻してから引く（戻さないと、どのモードでも全部のメニューが出た）
        name = i18n.ja(a.text().replace("&", ""))
        if a.menu() is not None and name in managed:
            a.setVisible(name in show)
    hidden = set(m["hide_panels"])
    before = getattr(w, "_mode_hidden", set())
    for k, (dock, _area) in getattr(w, "panels", {}).items():
        if k in hidden:
            dock.hide()
        elif k in before:
            dock.show()   # 前のモードで隠した欄だけを戻す（利用者が自分で閉じた欄は開かない）
    w._mode_hidden = hidden
    panel = getattr(w, "ai_panel", None)
    if panel is not None and hasattr(panel, "fill_presets"):
        panel.mode_presets = m["presets"]
        panel.fill_presets()
    for k, act in getattr(w, "mode_actions", {}).items():
        act.setChecked(k == key)
    w.setWindowTitle(f"AtelIer — {m['name']}")


def tour(w, key: str) -> list[Step]:
    """モードごとの短いツアー（3 枚）"""
    bar = lambda: w.menuBar()
    chat = lambda: w.panels["chat"][0]
    steps = {
        "illustrator": [
            Step(lambda: None, "イラストレーターのモード", "場面の絵や背景を描き、加工をかけるためのモードです。"),
            Step(chat, "描く", "AI の欄に描きたい場面を書いて「描く」を押します。プリセットで横長のイラスト・背景美術を選べます。"),
            Step(bar, "加工", "描いた絵は「加工」のメニューで綺麗にする・拡大・画風を替える、ができます。\nモードは「表示」の「モード」で替えられます。"),
        ],
        "logo": [
            Step(lambda: None, "ロゴ・エンブレム・スタンプのモード", "マークやスタンプを描いて、決まった形で書き出すモードです。"),
            Step(chat, "描く", "プリセットの「ロゴ」「スタンプ」を選び、描きたい物を書いて「描く」を押します。"),
            Step(bar, "書き出し", "「ロゴ・スタンプ」の「書き出しの形を選ぶ…」で、透過・単色・線の太さ・正方形・LINE スタンプの大きさを選んで書き出します。"),
        ],
    }
    own = MODES.get(key, {}).get("tour")
    if own is not None:
        return own(w)
    return steps[key if key in steps else DEFAULT]


def show_tour(w, key: str, force: bool = False) -> bool:
    """そのモードのツアーを、初めてのときだけ出す（force で何度でも）"""
    from atelier.ui.tour import Tour
    done = f"mode/tour_{key}"
    if not force and int(w.layout_store.value(done, 0) or 0):
        return False
    w.layout_store.setValue(done, 1)
    w.mode_tour = Tour(w, tour(w, key))
    w.mode_tour.start()
    return True


class ModeDialog:
    """起動したときにモードを選ぶ窓。大きなボタン 3 つと「次から聞かない」"""

    def __init__(self, parent, current: str = ""):
        from PySide6.QtWidgets import QCheckBox, QDialog, QLabel, QPushButton, QVBoxLayout
        self.d = QDialog(parent)
        self.d.setWindowTitle("モードを選ぶ")
        lay = QVBoxLayout(self.d)
        lay.addWidget(QLabel("何を作りますか。あとから「表示」の「モード」で替えられます。"))
        self.choice = ""
        self.buttons = {}
        for key, m in MODES.items():
            b = QPushButton(f"{m['name']}\n{m['sub']}")
            b.setToolTip(m["tip"])
            b.setMinimumHeight(64)
            b.clicked.connect(lambda _=False, k=key: self.pick(k))
            if key == current:
                b.setDefault(True)
            lay.addWidget(b)
            self.buttons[key] = b
        self.dont_ask = QCheckBox("次から聞かない")
        self.dont_ask.setToolTip("次の起動から、この窓を出さずに選んだモードで開きます")
        lay.addWidget(self.dont_ask)

    def pick(self, key: str):
        self.choice = key
        self.d.accept()

    def exec(self) -> str:
        self.d.exec()
        return self.choice
