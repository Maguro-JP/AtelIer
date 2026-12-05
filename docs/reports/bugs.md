# バグの帳簿

直していないバグと、直した記録です。1 件 1 節で、`.claude/skills/bug-first/scripts/bugs.py` が読み書きします（bug-first）。
重さは 致命的・重い・軽い、状態は 未修正・修正中・確認待ち・修正済み・対象外 です。致命的は、今の作業を止めて修正版を出します。
漏洩のバグでは、漏れた値そのものを書きません。場所と種類だけを書きます。

<!-- 節の形（bugs.py --add が作ります。手で足すときも同じ形にし、B-NNN は次の番号にします）

## B-NNN 保存のあとに起動しない
- 重さ: 致命的
- 状態: 未修正
- 見つけた日: 2026-01-01 09:00
- 知った所: ユーザーの発言
- 症状: 設定を保存して閉じると、次の起動でウィンドウが出ない
- 再現の手順: 設定を開く、保存を押す、閉じる、起動する
- 直したコミット:
- 修正版:
- 直した日:
-->

## B-001 tests.test_confirm の 5 件が落ちる（F23 の確かめの窓の試験。窓から描いた・直した結果が出ず、w.images が 0 件、last_text が空、Window に origin_prompt が無い）
- 重さ: 重い
- 状態: 未修正
- 見つけた日: 2026-12-05 09:53
- 知った所: main で落ちているテスト（origin/main の ba54dad と claude/FIX-rg-E7 で同じ 5 件）
- 症状: 試験の組み（tests.test_uifix の draw）の壊れか、窓の直しの道の壊れかは、まだ切り分けていない。アプリで直しの頼みが食い違ったときの窓が出るかは確かめていない
- 再現の手順: QT_QPA_PLATFORM=offscreen python3 -m unittest tests.test_confirm（ERROR test_conflict_asks_and_each_choice、FAIL test_batch_asks・test_default_never_asks_three_times・test_no_conflict_no_window・test_once_then_remembered）
- 直したコミット:
- 修正版:
- 直した日:

## B-002 0.1.11〜0.1.14 で残した Pro モードの一時停止を今の版で再開すると、IndexError で止まる（計画が 12 の工程の番号で書かれ、今は 10 の工程。phase_plan.Plan.load が版を確かめない）
- 重さ: 軽い
- 状態: 未修正
- 見つけた日: 2026-12-05 09:53
- 知った所: 改悪の直し（Pro モードの説明）の確かめ
- 症状: Job.run が例外を受けて failed を出すので、アプリは落ちず、描けなかった理由を出す（コードを読んだだけで、アプリでは確かめていない）。まれな場面: 0.1.11〜0.1.14 で残した一時停止が要る
- 再現の手順: 0.1.14 の phases.draw で聞く工程に着いた一時停止を作り（pause_key 付き）、今の phases.draw を同じ鍵・resume=True・answer=GO_ON で呼ぶ。phase_plan.Plan.shown の names[s["phase"]] で IndexError（工程 4 は今の名前では「下塗り」に当たる）
- 直したコミット:
- 修正版:
- 直した日:
