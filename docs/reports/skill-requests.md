# スキルの要請

Ciel に作ってほしい・直してほしいスキル。1 件 1 節で、Ciel の skill-upkeep が週 1 回拾う（skill-request）。
急ぐときは Ciel のセッションに「要請を見て」と言う。状態は 未対応・対応中（Ciel #N）・対応済み（Ciel #N）・見送り（理由）。

## 2026-12-05 content-audit の自己試験を、手元の名前の一覧に左右されない形にする
- 何が欲しいか: content-audit の test_audit.py が、試験の間だけ HOME（か CONTENT_AUDIT_NAMES）を空の置き場に向け、手元の ~/.config/content-audit/names.txt を読まないようにする
- 場面: precheck.py を流したとき、content-audit の自己試験が動くとき
- 今どう困るか: 手元に ~/.config/content-audit/names.txt がある環境では、test_names_list と test_tree_finds_each_rule の 2 件が落ち、precheck が NG を返す。変更に関わりの無い NG なので、毎回読み分けることになる
- 例: names.txt のある環境で python3 .claude/skills/content-audit/scripts/test_audit.py を流すと 8 件中 2 件が落ちる。直したあとは、names.txt の有無に関わらず 8 件とも通る
- 完成条件: names.txt のある環境と無い環境の両方で、test_audit.py の 8 件が通る
- 状態: 未対応
