"""スマホで開くページの英語。PC の画面の言語（設定の「言語」）に合わせて、渡す直前に引き換える。
ページ（phone_page.py）には日本語を書き、ここには英語だけを置く。利用者の書いた頼みの言葉は換えない"""
from __future__ import annotations

import re

from atelier.ui import i18n

WORDS = {
    "下に引いて更新": "Pull down to refresh",
    "離すと更新します": "Release to refresh",
    "更新しています": "Refreshing",
    "更新中": "Refreshing",
    "更新": "Refresh",
    "更新しました（": "Refreshed (",
    "PC の AtelIer から、今の進み具合と絵を取り直します（画面を下に引いても更新できます）":
        "Gets the progress and pictures from AtelIer on the PC again (you can also pull the screen down)",
    "テーマ: 自動": "Theme: Auto",
    "テーマ: ダーク": "Theme: Dark",
    "テーマ: ライト": "Theme: Light",
    "描いてほしい絵を書きます（例: 海辺で麦わら帽子の女の子）": "Describe the picture (e.g. girl in a straw hat at the beach)",
    "描いてほしい絵を書いてください": "Please describe the picture you want",
    "描き方": "Drawing",
    "PC の AtelIer の描き方を選びます（PC の窓の描き方の欄も同じに替わります）": "Chooses how AtelIer on the PC draws (the PC window changes too)",
    "描く": "Draw",
    "並べて頼む": "Add to Queue",
    "止める": "Stop",
    "止めています": "Stopping",
    "元に戻す": "Undo",
    "やり直す": "Redo",
    "保存": "Save",
    "PC のキャンバスで、最後の操作を元に戻します（Ctrl+Z と同じ）": "Undoes the last action on the PC canvas (same as Ctrl+Z)",
    "PC のキャンバスで、元に戻した操作をやり直します（Ctrl+Y と同じ）": "Redoes the undone action on the PC canvas (same as Ctrl+Y)",
    "PC のキャンバスの絵を、PC の描いた絵の置き場に保存し、ライブラリーに足します。保存した絵はスマホに受け取れます":
        "Saves the PC canvas to the pictures folder on the PC and adds it to the Library. You can then get it on your phone",
    "ホーム画面に入れると、アプリのように開けます（iPhone は Safari の共有から「ホーム画面に追加」、Android はメニューから「ホーム画面に追加」）。":
        "Add this page to your home screen to open it like an app (iPhone: Share in Safari, then \"Add to Home Screen\"; "
        "Android: menu, then \"Add to Home screen\").",
    "今の進み具合": "Progress",
    "待っています": "Waiting",
    "描いています": "Drawing",
    "今の頼み: ": "Current request: ",
    "待ちの頼み（終わると順に描きます）": "Waiting requests (drawn in order)",
    "今描いている絵": "Picture being drawn",
    "今描いている絵（描きかけ）": "Picture being drawn (unfinished)",
    "前に頼んだ言葉（押すと書く欄に入ります）": "Earlier requests (tap to put in the box)",
    "書く欄に入れます": "Puts it in the box",
    "もう一度描く": "Draw Again",
    "この言葉で、PC の AtelIer にもう一度描くことを頼みます": "Asks AtelIer on the PC to draw again with these words",
    "出来た絵（押すと大きく見られます）": "Finished pictures (tap to enlarge)",
    "出来た絵": "Finished picture",
    "まだありません": "None yet",
    "← 一覧へ戻る": "← Back to List",
    "← 前の絵": "← Previous",
    "次の絵 →": "Next →",
    "この絵は一覧から外れました": "This picture is no longer in the list",
    "送っています": "Sending",
    "PC に送っています": "Sending to the PC",
    "しました": "Done",
    "できませんでした": "Could not do it",
    "スマホに受け取る（": "Get on Phone (",
    "絵": "picture",
    "）": ")",
    "最終更新 ": "Last updated ",
    "最後に届いたのは ": "Last received ",
    "PC の AtelIer に届きません": "Cannot reach AtelIer on the PC",
    "PC の AtelIer に届きませんでした": "Could not reach AtelIer on the PC",
    "PC の AtelIer に届きませんでした。同じ Wi-Fi か確かめてください": "Could not reach AtelIer on the PC. Check that both use the same Wi-Fi",
    "PC の AtelIer に届きませんでした。同じ Wi-Fi か、PC の AtelIer が起動しているか確かめてください":
        "Could not reach AtelIer on the PC. Check that both use the same Wi-Fi and that AtelIer is running",
    "同じ Wi-Fi か、PC の AtelIer で「スマホから頼む」が入っているか確かめてください":
        "Check that both use the same Wi-Fi and that \"Request from Phone\" is on in AtelIer on the PC",
    # 合言葉が無いときのページ
    "このページは、そのままでは使えません。PC の AtelIer とつなぐための": "This page cannot be used as it is. The URL you opened has no ",
    "合言葉": "passphrase",
    "が、開いた URL に入っていない（か、合っていません）。": " for connecting to AtelIer on the PC (or it does not match).",
    "使うには:": "To use it:",
    "PC の AtelIer で「ファイル」→「スマホから頼む」を入れます": "On the PC, turn on \"Request from Phone\" in the File menu of AtelIer",
    "出た QR コードを、スマホのカメラで読みます（開いた画面が、そのまま AtelIer-Remote です）":
        "Scan the QR code with your phone camera (the page that opens is AtelIer-Remote)",
    "スマホと PC が同じ Wi-Fi につながっていることも確かめてください": "Check that the phone and the PC use the same Wi-Fi",
    "ホーム画面のアイコンから開いてこの画面が出たときは、PC で合言葉が取り消されています。新しい QR コードを読み直してください。":
        "If you opened this from the home screen icon, the passphrase was revoked on the PC. Scan the new QR code.",
    # 受け口の返事
    "同じ Wi-Fi の中からだけ受けます": "Only requests from the same Wi-Fi are accepted",
    "合言葉が違います。PC の AtelIer に出ている URL を開いてください": "Wrong passphrase. Open the URL shown in AtelIer on the PC",
    "今描いている絵はまだありません": "No picture is being drawn yet",
    "その絵は一覧から外れました": "That picture is no longer in the list",
    "その絵はありません": "There is no such picture",
    "今はつなげません。PC の AtelIer で QR を出してつないでください": "Cannot connect now. Show the QR code in AtelIer on the PC and connect with it",
    "頼みの言葉が空か、長すぎます": "The request is empty or too long",
    "頼みの言葉が空です": "The request is empty",
    "受けました。PC の AtelIer が描きます": "Received. AtelIer on the PC will draw it",
    "この受け口では PC を操作できません": "The PC cannot be controlled from here",
    "操作の中身が空か、長すぎます": "The action is empty or too long",
    "知らない操作です": "Unknown action",
    "PC の AtelIer が答えませんでした。PC の画面を確かめてください": "AtelIer on the PC did not answer. Check the PC screen",
    "止める物がありません（描いていません）": "Nothing to stop (not drawing)",
    "この受け口では止められません": "Cannot stop from here",
    "止めます。": "Stopping.",
    "元に戻しました": "Undone",
    "やり直しました": "Redone",
    "戻せる操作がありません": "Nothing to undo",
    "やり直せる操作がありません": "Nothing to redo",
    "保存する絵がありません": "There is no picture to save",
    "その描き方は PC の窓にありません": "The PC window does not have that drawing mode",
    "PNG に書けませんでした": "Could not write the PNG",
}
FORMS = (
    (re.compile(r"並べる頼みがいっぱいです（(\d+) 件まで）。終わってから頼んでください"), "The queue is full (up to {}). Ask again when one finishes"),
    (re.compile(r"並べました（(\d+) 番目に描きます）。今の絵が終わると始めます"), "Added to the queue (number {}). Starts when the current picture finishes"),
    (re.compile(r"止めます。並べた頼み (\d+) 件も取り消しました"), "Stopping. Also canceled {} waiting requests"),
)
# ページの中の文字: タグの間、読み上げ・ツールチップ・入力の例、JavaScript の文字列。コメントは見えないので換えない
_BETWEEN = re.compile(r'(?<=>)[^<>{}]+(?=<)|(?<=")[^"<>{}]+(?=")')
STATE_WORDS = ("title", "text", "eta", "message")   # 進み具合のうち、アプリが作った文。頼みの言葉（current、queue など）は利用者の物


def say(text: str, lang: str | None = None) -> str:
    """受け口の返事と進み具合の文を、画面の言語にする。英語の無い文は日本語のまま返す"""
    lang = lang or i18n.current()
    if lang == "日本語" or not text:
        return text
    if text in WORDS:
        return WORDS[text]
    for form, english in FORMS:
        m = form.fullmatch(text)
        if m:
            return english.format(*m.groups())
    return i18n.t(text, lang)


def page(html: str, lang: str | None = None) -> str:
    """ページの中の日本語を、画面の言語にする"""
    lang = lang or i18n.current()
    if lang == "日本語":
        return html
    def put(m):
        new = WORDS.get(m.group(0))
        return m.group(0) if new is None else new.replace('"', "&quot;" if m.string[m.start() - 1] == ">" else "'")
    return _BETWEEN.sub(put, html).replace('<html lang="ja">', '<html lang="en">')


def state(got: dict, lang: str | None = None) -> dict:
    """進み具合の中の、アプリが作った文だけを画面の言語にする"""
    lang = lang or i18n.current()
    if lang == "日本語":
        return got
    out = {k: say(v, lang) if k in STATE_WORDS and isinstance(v, str) else v for k, v in got.items()}
    if isinstance(out.get("ways"), list):   # value は描き方を選ぶときに送り返す名前なので換えない
        out["ways"] = [{**w, "label": say(w.get("label", ""), lang), "tip": say(w.get("tip", ""), lang)} for w in out["ways"]]
    return out
