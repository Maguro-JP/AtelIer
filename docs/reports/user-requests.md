# 利用者の依頼の一覧（CharacterDesigner のアプリ）

依頼を受けたら、まずこの表に 1 行足し、直したら状態を書き換える。会話の記録は要約で落ちるので、指示はここで管理する。

2026-11-14 に、origin/main（9af2c00e、0.5.28）のコードと試験に照らして全部の行を見直した。
集めた所: `git log --all` の全コミットのメッセージ（マージした PR の題と本文を含む）、CLAUDE.md の「ユーザーの決めたこと」、docs/knowledge/decisions.md、docs/reports/requests-20261113.md、docs/reports/deliverables.md、CHANGELOG.md、.claude/skills/lessons/LESSONS.md、origin の各ブランチにある前の版のこの表。

状態の意味:

- 済み: origin/main のコードと試験に根拠がある（ファイル:行と試験のファイルを書く）
- 一部: コードの一部だけがある、または試験が無い・実機で確かめていない
- 消えた: 前の版にあったのに今の main に無い（消えた版を書く）
- 未着手: コードに根拠が無い
- 作業中: 未マージのブランチがある（ブランチ名。origin に無い手元だけのブランチは「手元のみ」と書く）

見方の限り: 根拠はファイルと語の検索で確かめた。試験は流していない。Windows の実機と GPU では何も確かめていない。

## 数

| 状態 | 数 |
|---|---|
| 済み | 35 |
| 一部 | 80 |
| 消えた | 29 |
| 未着手 | 15 |
| 作業中 | 0（未マージのブランチは、消えた・未着手・一部の行の根拠の欄に書いた。消えた 29 件のうち、origin のブランチで戻す物は 6 件、手元だけのブランチの物は 12 件） |
| 合計 | 159 |

消えた 29 件のうち 23 件は 0.5.23（#409、fca48949）で消えた。0.5.23 は描けなくなった不具合を直すために chatdraw を 0.5.18 に戻し、0.5.19〜0.5.22 で入れた機能のファイル 46 本（autosel.py、lora.py、charafile.py、modes.py、director.py、typeguard.py、batch.py、debuglog.py、persist.py、refs.py、seamfix.py など）と試験をまとめて外した。11-07〜11-08 の依頼（C・B・A の行）のほとんどは、このとき消えた。
戻す作業は origin/claude/FIX-backui-20261114 と、それを取り込んだ origin/claude/FIX-rel529-20261114（0.5.29、未マージ）にある。LoRA・モード・担当編集者・加工の直し・自動選択・チャットと描くワードの分け方を戻すコミットは、手元のブランチ claude/FIX-backchara-20261114 と claude/FIX-backredpen-20261114 にだけあり、origin に push されていない。

なぜ完成しないか（記録から分かること）: 0.5.19〜0.5.22 で一度に多くを足して描けなくなり、0.5.23 で全部を外した。外すときにこの表と照らさなかったので、済んだ依頼が黙って消えた。0.5.24〜0.5.28 は 11-13 の順番の 1〜11 を進めたが、消えた物を戻す作業は未マージのまま残っている。

## 作業の順番（消えた・未着手の物）

壊れていて使えない物を先、頼まれた回数の多い物を先に並べた。回数は、この表・前の版の表・コミットに出た回数（私の数え方）。

| 順 | # | 依頼 | 状態 | 回数 | 理由 |
|---|---|---|---|---|---|
| 1 | A11 | 文字入力中にショートカットに取られない（アプリ全体） | 消えた（0.5.23） | 3 | 急ぎ。打った文字が消える。rel529 にある |
| 2 | N2 | 描くボタンで落ちない（閉じた窓の裏の糸） | 消えた（0.5.23） | 2 | 落ちる。rel529 にある |
| 3 | A12 | 落とさない。メモリの使い方を選ばせる | 消えた（0.5.23） | 3 | 落ちる。rel529 にある |
| 4 | 36 | 進捗のポップアップが出なくなる | 未着手 | 1 | 進みが見えない |
| 5 | 9 | フリーズする言葉がある | 未着手 | 1 | 固まる |
| 6 | 29 | 追加ダウンロードが要る模型が動かない | 未着手 | 1 | 使えない。origin/claude/FIX-partsmodels-20261114 が検品の部品を初回に取る |
| 7 | A1 | 枚数と種をまとめない | 消えた（0.5.23） | 4 | 72・A1・0.5.18・0.5.21 で 4 回。rel529 にある |
| 8 | B5 | マウスの戻る・進む | 消えた（0.5.23） | 2 | rel529 にある |
| 9 | B3 | ライブラリーの右クリックから「一覧から外す」を除く | 消えた（0.5.23） | 1 | 1 行の直し |
| 10 | C1 | AI の自動選択（選択と赤ペン） | 消えた（0.5.23） | 3 | 手元の backredpen のみ |
| 11 | C4 | チャットと描くワードを分ける | 消えた（0.5.23） | 3 | CLAUDE.md の決まりにもある。手元の backredpen のみ |
| 12 | A2〜A5 | ディテール追加・画風を加工のメニューに・拡大の文言・奇麗にする | 消えた（0.5.23） | 2 | 手元の backchara のみ |
| 13 | A13 | LoRA（Civitai・Hugging Face）とキャラクターシート・学習セット | 消えた（0.5.23） | 2 | 手元の backchara のみ |
| 14 | N1 | デバッグモード | 消えた（0.5.23） | 1 | 描けない理由を見るのに要る。rel529 にある |
| 15 | N3 | 模型に本当に渡した言葉をツールチップに出す | 消えた（0.5.23） | 1 | 頼んだ通りに描かない原因を見るのに要る。rel529 にある |
| 16 | A14 | 工程ごとの秒・並べて比べる（Ctrl+Shift+K）・操作を探す（Ctrl+K） | 消えた（0.5.23） | 1 | |
| 17 | B4 | 技能（加工・仕上げ・組み合わせ）が全部効く | 消えた（0.5.23） | 2 | 359 件押した試験（test_function_check）ごと消えた |
| 18 | A7 | プリセットを精査する | 消えた（0.5.23） | 2 | 手元の backchara のみ |
| 19 | C2 | 自動選択の印にも境目の確かめ、加工のあと全体を確かめる | 消えた（0.5.23） | 2 | 手元の backredpen のみ |
| 20 | K5 | 赤ペンの指示の欄の確定のボタン、印の右クリックから囲みの中だけ加工 | 消えた（0.5.23） | 2 | 手元の backredpen のみ |
| 21 | 88 | 参考画像を探させる、参考先を保存 | 消えた（0.5.23、refs.py） | 2 | |
| 22 | K3 | キャラデザモード（設定資料集・三面図・表情差分がそろうまで場面の絵を描かない） | 消えた（0.5.23、charafile.py・modes.py） | 2 | 手元の backchara のみ |
| 23 | 86 | チャットで繰り返し・予定の依頼、アップロードの自動化 | 未着手 | 1 | |
| 24 | 87 | ワードではなく文で依頼・修正・加工 | 未着手 | 2 | 11-14 の fixprompt が直しの訳を作る |
| 25 | 2・13 | 描けるまで描き直す・何回も回す | 消えた（0.5.25） | 4 | 11-13 の順 5（繋げて無限ループにしない）で外した。CLAUDE.md の「工程の数や回数に上限を決めない」と食い違うので、どちらにするか利用者に聞く |
| 26 | 33 | 好みの絵を学習した模型のように使う | 未着手 | 1 | いずれ |
| 27 | 93 | アプリ版とウェブサービス版の準備 | 未着手 | 1 | 後で |

残りの未着手（65・92・K-行の 3 件など）は表の中に書いた。

## 2026-11-14 の決まり（未マージのブランチ）

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| D1 | 基本は性能向上（確認・精査・改善）。機能の追加は指示があったときだけ | 未着手 | origin/claude/FIX-rule-20261114（CLAUDE.md の 1 行。未マージ） |
| D2 | 絵は工程（構図・線画・塗り・仕上げ）に分けて描き、工程ごとに検品して 1 回だけ直す | 未着手 | origin/claude/FIX-flow-20261114（決まり）、origin/claude/FIX-phases-20261114（比べの台）。main のコードに工程分けは無い |
| D3 | 直しの指示（赤ペン・加工）を模型に確実に届ける。訳せない語は黙って描かずに出す | 一部 | main: engine.py の untranslated の知らせ（「模型に伝わらない言葉があります」）。直しの訳は origin/claude/FIX-fixprompt-20261114 |
| D4 | 依頼を受けたらこの表に 1 行足し、直す前に消える機能が無いか照らす | 未着手 | origin/claude/FIX-flow-20261114。0.5.23 はこれをしなかった |
| D5 | 修正依頼の一覧と、模型を使わない整える・揃える・消す | 未着手 | origin/claude/FIX-fixrequests-20261114 |
| D6 | 画風の加工が本物の模型で変わらなかった 7 つを直し、画風を足す | 未着手 | origin/claude/FIX-restyle-20261114 |

## 2026-11-13 の依頼と順番（requests-20261113.md）

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| R1 | 頼みを正確に伝える（勝手に変えない・消さない・足さない） | 一部 | chatdraw/engine.py:1455（vary_background は頼みをそのまま返す、0.5.24）。試験: chatdraw/tests/test_variety.py。adhere-bench（chatdraw/adherebench.py）で前の版と比べた数字は記録に無い。origin/claude/FIX-noextra-20261114 が 2 段の構図の足し言葉を外す（未マージ） |
| R2 | 直しをまともに（赤ペン修正のバグ、赤ペンのレイヤーを履歴に載せない） | 一部 | chatdraw/layerpanel.py:124-235（印ごとの行、消す・全部消す）、chatdraw/redpen.py:98（元に戻す）。試験: test_redpenfix.py、test_redpeninput.py。履歴に載せない・消したら何も残さない（0.5.22）は 0.5.23 で消え、手元の backredpen のみ |
| R3 | 加工をまともに | 一部 | chatdraw/finishers.py。試験: test_finish_quality.py、test_nobreak.py。0.5.22 の直し（A2〜A5）は消えた |
| R4 | 「描けませんでした」と出さない | 一部 | engine.py:105（メモリ不足で 1 回だけ設定を下げてやり直す）。0.5.22 の段を下げて描き続ける形は消えた |
| R5 | 検品と直しを個別に動かす（繋げて無限ループにしない） | 済み | chatdraw/engine.py:1793（REDRAW_TRIES = 1）、engine.py:1583-1585 の注。0.5.25。試験: test_qcmanual.py |
| R6 | 検品単体の精度を上げる | 一部 | chatdraw/tests/test_qcbench.py、0.5.28（人の判定 103 枚で取りこぼし無しの割合 93.2% → 95.1%）。origin/claude/FIX-qcaccuracy2-20261114 が台を直す（未マージ） |
| R7 | 検品の手動実施（右クリック、人が描いた絵にも、結果を赤ペンで） | 済み | chatdraw/qcmanual.py、0.5.25。試験: chatdraw/tests/test_qcmanual.py |
| R8 | 赤ペンで指示が無いときは範囲を検品して直す | 済み | chatdraw/app.py:2284。試験: test_qcmanual.py |
| R9 | 正確な図形のアシスタント、AI 補正、線対称・点対称 | 済み | chatdraw/canvas.py:28（対称）、commands.py:111（正多角形）、0.5.26・0.5.27。試験: test_layertools.py、test_shapeassist.py、test_brushtools.py。「AI 補正」は形を整える補正（模型は使わない） |
| R10 | レイヤーのコピー・切り取りなど | 済み | chatdraw/canvas.py:441（copy_layer）、0.5.26。試験: test_layertools.py |
| R11 | 芸術の知識を調べてアルゴリズムに（迫力なら遠近法など） | 一部 | chatdraw/composition.py、engine.py:1546。試験: test_composition.py。構図の言葉を足すだけで、ほかの知識は無い |
| R12 | 急ぎ、加工と直しが出来る版を Release | 一部 | 0.5.24〜0.5.28 を CHANGELOG.md に書いた。Release が出たかは GitHub で見ていない |

## CLAUDE.md「ユーザーの決めたこと」のうち、アプリの機能になる物

作業の進め方の決まり（PR の前に聞く、散らかさない、日本時間で書く など）はコードでは測れないので、この表には入れていない。フックがあるもの（pr_gate.py、reread_check.py、precheck.py、docs_check.py、measure_hooks.py）は .claude/skills/ の下にある。

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| K1 | AI の欄の「指示」のタブを、模型・描くワード・登録・禁止ワード・登録の順に詰めて並べ、登録のボタンは折り返す | 一部 | chatdraw/aipanel.py:139-149、chatdraw/wordpanel.py:90（FlowLayout）。並びの順を確かめる試験は見つけていない |
| K2 | 赤ペンの印をレイヤーの欄に「赤ペン」として出し、隠す・全部消す・1 つずつ消す・元に戻す・やり直す | 一部 | chatdraw/layerpanel.py:124-235、chatdraw/redpen.py:32、98。試験: test_redpenfix.py。隠すの試験は見つけていない |
| K3 | キャラデザモードで設計し、そろうまで場面の絵を描かない | 消えた | 0.5.23 で modes.py・charafile.py が消えた。chatdraw/charadesign.py は残る。手元の backchara のみ |
| K4 | AI の結果は一番上の新しいレイヤーに置いて選ぶ | 済み | chatdraw/app.py:5180、finishers.py:184。試験: chatdraw/tests/test_toplayer.py |
| K5 | 赤ペンの指示の欄に確定のボタン、印の右クリックから囲みの中だけ加工 | 消えた | 0.5.22 で入れ、0.5.23 で消えた。手元の backredpen のみ |
| K6 | 赤ペンのレイヤーを消したら、絵・履歴・ライブラリー・作業の保存に何も残さない | 消えた | 0.5.22 で入れ、0.5.23 で消えた（workkeep.py、persist.py）。手元の backredpen のみ |
| K7 | 描く前に止めるのは子どもを性的に描く頼みだけ（childsafe.py の 1 か所） | 一部 | chatdraw/childsafe.py、engine.py:381。専用の試験 test_childsafe.py は 0.5.23 で消えた |
| K8 | 日本語の頼みを、そのまま絵の模型に渡さない | 一部 | chatdraw/jaterms.py、engine.py の untranslated の知らせ。試験: test_words.py、test_chatplan.py。全部の経路は確かめていない |
| K9 | 新しく描いた絵はキャンバスを置き換え、頼んだ言葉を履歴に残す | 一部 | chatdraw/app.py:3457（履歴から頼みを戻す）。試験: test_chatdraw.py。置き換えの試験は見つけていない |
| K10 | 描くのも直すのも、工程の数や回数に上限を決めない | 消えた | 0.5.19 で上限をなくし、0.5.25 で描くのを 1 回にした（engine.py:1793）。R5 と食い違う |
| K11 | 模型の評価は数値 1 つ、推奨は点の順、タグで探す、点の届いた物だけ推奨、削除は管理画面で選んだときだけ | 済み | chatdraw/manager.py:7-8、313、chatdraw/ratings.py。試験: test_folders_ratings.py、test_modelblock.py |
| K12 | 全部の機能の精度を数字で測って上げ続け、前と後の数字を docs/knowledge/ に残す | 一部 | 検品だけ（test_qcbench.py、docs/knowledge/accuracy.md）。自動選択は消えた。ほかの機能の台は無い |
| K13 | 描く言葉・打ち消し・既定・検品に触る変更は adhere-bench で前の版と比べる | 一部 | chatdraw/adherebench.py。0.5.24〜0.5.28 で比べた数字は CHANGELOG と docs/knowledge に見つけていない |
| K14 | 入れた機能はアプリから押して最後まで動くか確かめてから出す | 消えた | 359 件を押す試験（test_function_check.py、test_menuaudit.py）が 0.5.23 で消えた |
| K15 | 実在の道具は調べてから描く | 未着手 | 描く仕組みに調べる工程は無い（docs/knowledge の記録だけ） |

## 0.5.23 で消え、前の版の表にあった行

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| N1 | デバッグモード（記録の欄、例外の全文、制限を外す項目） | 消えた | 0.5.20 で入れ、0.5.23 で debuglog.py ごと消えた。origin/claude/FIX-rel529-20261114（e69dd852）で戻す |
| N2 | 描くボタンで落ちない（閉じた窓の裏の糸、アプリ全体のキー） | 消えた | 0.5.22 で直し、0.5.23 で消えた。rel529（b7f1baef）で戻す |
| N3 | 模型に本当に渡した言葉を、頼みの欄とチャットの欄のツールチップに出す | 消えた | 0.5.20 で入れ、0.5.23 で sent.py ごと消えた。rel529（c03fcdc8）で戻す |

## 11-07〜11-08 の依頼

| # | 依頼 | 状態 | 根拠・担当 |
|---|---|---|---|
| D1 | 模型に本当に渡した言葉を、頼みの欄とチャットの欄のツールチップに出す（0.5.20 で入れ、0.5.18 に戻したときに消えた） | 作業中 | claude/FIX-backui-20261114: chatdraw/sent.py（記録するだけで言葉は足さない）、test_sent |
| D2 | デバッグモード（記録の欄と記録のファイル、例外の全文、描けなかった理由の窓、制限を外す項目）（0.5.20 で入れ、0.5.18 に戻したときに消えた） | 作業中 | claude/FIX-backui-20261114: chatdraw/debuglog.py。外せる制限は今の main で効く 2 つ（メモリの予算による止め、工程の上限）だけにした（test_backui.DebugModeTest） |
| D3 | 描くボタンで落ちない。閉じた窓の裏の糸とアプリ全体のキーを外す（0.5.20 で直し、0.5.18 に戻したときに消えた） | 作業中 | claude/FIX-backui-20261114: 今の main の send は引数を取らないので描くボタンでは落ちない（試験で押して確かめる）。閉じるときに緊急停止のキーと保存の糸を外す（test_backui.CloseTest） |
| D1 | 起動時にモードを選ぶ（イラストレーター、キャラクターデザイナー、ロゴ・エンブレム・スタンプ）。モードごとのメニュー | 作業中 | claude/FIX-backchara-20261114: chatdraw/modes.py、test_modes.ModeTest |
| D2 | キャラクターデザインのメニュー（一括生成、キャラクターシートの PSD、追加資料、使う人物） | 作業中 | claude/FIX-backchara-20261114: chatdraw/batch.py・charadesign.py、test_modes |
| D3 | キャラクターファイル（.chara）とキャラデザを作る流れ | 作業中 | claude/FIX-backchara-20261114: chatdraw/charafile.py、test_charafile |
| D4 | 担当編集者（サボりの検品と工程の記録）。描き直しには繋げず、記録と知らせだけ | 作業中 | claude/FIX-backchara-20261114: chatdraw/director.py、test_director |
| D5 | プリセットを編集・作成できるようにし、設定できる項目を増やし、描くワードなどお気に入りの指示をプリセットに固定する | 作業中 | claude/FIX-backchara-20261114: chatdraw/presetdialog.py、test_menuaudit.PresetEditTest |
| D6 | おまかせがおまかせになっていない（毎回同じ模型になる） | 作業中 | claude/FIX-backchara-20261114: choose.choose_image の種での選び直し、test_omakase.ReselectTest。作風のおまかせは言葉を足さない決まりのため選び直していない |
| C1 | AI の自動選択（選択と赤ペン）。丸・四角・全選択・自動選択の赤ペン | 作業中 | claude/FIX-autosel-20261108 |
| C2 | 自動選択の印にも境目の確かめを通し、加工のあとは全体を確かめる | 作業中 | claude/FIX-autosel-20261108 |
| C1 | AI の自動選択（選択と赤ペン）。丸・四角・全選択・自動選択の赤ペン | 作業中 | claude/FIX-backredpen-20261114: 0.5.23 で消えた物を戻した（chatdraw/autosel.py、帯の「囲み方」、test_autosel） |
| C2 | 自動選択の印にも境目の確かめを通し、加工のあとは全体を確かめる | 作業中 | claude/FIX-backredpen-20261114: seamfix.settle で境目を合わせ、seamfix.whole_check で全体を 1 回だけ測って知らせる（繰り返しに繋げない） |
| C3 | 自動選択を含め、全部の機能の精度を上げ続ける | 決まり | CLAUDE.md「ユーザーの決めたこと」 |
| C4 | チャットは言語の模型への指示、描くワードは描画の模型への設定として分ける | 作業中 | claude/FIX-backredpen-20261114: chatdraw/chatwords.py、send の once（test_autosel.test_chat_*） |
| C6 | 赤ペンの直しのレイヤーを消したら、絵・画面・履歴・ライブラリー・作業の保存に何も残さない。前の版の直しの絵はごみ箱へ | 作業中 | claude/FIX-backredpen-20261114: chatdraw/redpenclean.py、Library._drop_redpen_results（test_redpen3） |
| C7 | 赤ペンの指示の欄に確定のボタン | 作業中 | claude/FIX-backredpen-20261114: note_ok（test_redpen3.test_confirm_button） |
| C8 | 赤ペンの印の右クリックから、その囲みの中だけに加工を掛ける。登録した言葉の指示を並べ、その印だけを直す | 作業中 | claude/FIX-backredpen-20261114: _mark_menu、MARK_OK、fix_with_text(mark=)（test_redpen3） |
| C5 | 描く前に止めるのは子どもを性的に描く頼みだけ。ほかの制限を足さない | 済み（未 Release） | chatdraw/childsafe.py、claude/FIX-integ5-20261108 |
| B1 | 前の版より絵の質が下がった。好みは質にだけ効かせ、構図や色を引っ張らない | 作業中 | claude/FIX-quality2-20261108 |
| B2 | 効いていないフィルターを直すか外す | 作業中 | claude/FIX-quality2-20261108 |
| B3 | ライブラリーの右クリックから「一覧から外す」を除く（履歴にはあってよい） | 作業中 | claude/FIX-integ5-20261108: librarypanel._menu |
| B4 | 技能（加工・仕上げ・組み合わせ）が全部効くようにする。効かない物は出さない | 作業中 | claude/FIX-qc3-20261108 |
| B5 | マウスの戻る・進むボタンを使えるようにする | 作業中 | claude/FIX-backui-20261114: 0.5.18 に戻したときに消えたのを v0.5.22 から戻した。戻るで元に戻す、進むでやり直す、打っている欄ではその欄の元に戻す（test_typeguard.MouseSideButtonTest） |
| B6 | 絵に矛盾が無いように、まともに効く検品を入れる | 作業中 | claude/FIX-qc3-20261108 |
| A1 | 枚数と種をまとめない。枚数の入力欄を用意する | 作業中 | claude/FIX-backui-20261114: v0.5.22 から戻した。描くボタンの左に「枚数」の欄（幅 0 に潰れない）、詳しい設定に枚数を置かない、見出しは「絵の模型」、一括生成はファイルのメニュー、複数枚の 1 枚が失敗しても残りを描く（test_backui） |
| A2 | ディテール追加が効かない | 作業中 | claude/FIX-finish2-20261108 |
| A3 | 画風を加工のメニューに入れる | 作業中 | claude/FIX-finish2-20261108 |
| A4 | 拡大の文言を直す | 作業中 | claude/FIX-finish2-20261108 |
| A5 | 奇麗にするを直す（崩さない・速く） | 作業中 | claude/FIX-finish2-20261108 |
| A6 | 右クリックメニューを編集できるようにする・充実させる・精査する | 作業中 | claude/FIX-menus-20261108 |
| A7 | プリセットを精査する | 作業中 | claude/FIX-menus-20261108 |
| A8 | チャットを有効活用する（チャットで描く・直す・加工する・設定を変える） | 作業中 | claude/FIX-obey-20261108 |
| A9 | 訳の分からない制限で「描けませんでした」にしない | 作業中 | claude/FIX-obey-20261108 |
| A10 | 頼んだ指示を模型が無視しない | 作業中 | claude/FIX-obey-20261108、前の版の claude/FIX-adhere-20261108 |
| A11 | 文字入力中にショートカットに取られない（急ぎ） | 作業中 | claude/FIX-backui-20261114: v0.5.22 から戻した。chatdraw/typeguard.py（アプリ全体）、test_typeguard.TypeGuardTest・WindowFieldsTest |
| A12 | 落とさない。メモリの使い方を選ばせる（自動が既定、優先して動かす、控えめに動かす） | 作業中 | claude/FIX-backui-20261114: v0.5.22 から戻した。membudget.MODES、設定の「メモリの使い方」、見張りのメモリの解放は 30 秒に 1 回まで（test_membudget.MemModeTest・WatchTest、test_backui.MemModeWindowTest）。読み込みの見積もりの倍率は 0.5.18 の 1.1 のまま |
| A13 | キャラクターシートと LoRA を入れる。模型ごとの参考画像・学習セット、外部共有サイト（Civitai・Hugging Face）から取る | 作業中 | claude/FIX-lora-20261108 |
| A1 | 枚数と種をまとめない。枚数の入力欄を用意する | 作業中 | claude/FIX-integ5-20261108: 詳しい設定で「枚数」と「種」の見出しを分け、描くボタンの左の欄に「枚数」の名前を付けた（test_typeguard.CountFieldTest） |
| A2 | ディテール追加が効かない | 作業中 | claude/FIX-backchara-20261114（0.5.22 から今の main に戻した） |
| A3 | 画風を加工のメニューに入れる | 作業中 | claude/FIX-backchara-20261114（0.5.22 から今の main に戻した） |
| A4 | 拡大の文言を直す | 作業中 | claude/FIX-backchara-20261114（0.5.22 から今の main に戻した） |
| A5 | 奇麗にするを直す（崩さない・速く） | 作業中 | claude/FIX-backchara-20261114（0.5.22 から今の main に戻した） |
| A6 | 右クリックメニューを編集できるようにする・充実させる・精査する | 作業中 | claude/FIX-backchara-20261114（0.5.22 から今の main に戻した） |
| A7 | プリセットを精査する | 作業中 | claude/FIX-backchara-20261114（0.5.22 から今の main に戻した） |
| A8 | チャットを有効活用する（チャットで描く・直す・加工する・設定を変える） | 作業中 | claude/FIX-obey-20261108 |
| A9 | 訳の分からない制限で「描けませんでした」にしない | 作業中 | claude/FIX-obey-20261108 |
| A10 | 頼んだ指示を模型が無視しない | 作業中 | claude/FIX-obey-20261108、前の版の claude/FIX-adhere-20261108 |
| A11 | 文字入力中にショートカットに取られない（急ぎ） | 作業中 | claude/FIX-integ5-20261108: chatdraw/typeguard.py（アプリ全体）、test_typeguard |
| A12 | 落とさない。メモリの使い方を選ばせる（自動が既定、優先して動かす、控えめに動かす） | 作業中 | claude/FIX-integ5-20261108: membudget.MODES、設定の「メモリの使い方」、test_membudget.MemModeTest |
| A13 | キャラクターシートと LoRA を入れる。模型ごとの参考画像・学習セット、外部共有サイト（Civitai・Hugging Face）から取る | 作業中 | claude/FIX-backchara-20261114（0.5.22 から今の main に戻した） |
| A14 | ComfyUI を参考に、インテュイティブで見やすい画面にする | 作業中 | claude/FIX-comfyui-20261108（工程ごとの秒、並べて比べる、操作を探す）を integ5 に統合 |
| A15 | 作画監督を早く完成させる | 作業中 | claude/FIX-qc2-20261108 を integ5 に統合 |
| A16 | 機能が足されたら Release、急ぎの直しは急いで Release | 決まり | CLAUDE.md「ユーザーの決めたこと」 |
| C1 | AI の自動選択（選択と赤ペン）。丸・四角・全選択・自動選択の赤ペン | 消えた | 0.5.22 で入れ、0.5.23 で autosel.py ごと消えた。手元の claude/FIX-backredpen-20261114（9857c60e、origin に無い） |
| C2 | 自動選択の印にも境目の確かめを通し、加工のあとは全体を確かめる | 消えた | 0.5.23 で seamfix.py が消えた。手元の backredpen のみ |
| C3 | 自動選択を含め、全部の機能の精度を上げ続ける | 一部 | K12 と同じ |
| C4 | チャットは言語の模型への指示、描くワードは描画の模型への設定として分ける | 消えた | 0.5.22 で入れ、0.5.23 で chatwords.py・chatintent.py が消えた。手元の backredpen（9b834552）のみ |
| C5 | 描く前に止めるのは子どもを性的に描く頼みだけ | 一部 | K7 と同じ |
| B1 | 前の版より絵の質が下がった。好みは質にだけ効かせる | 一部 | 0.5.24 で足す言葉を止めた（engine.py:1455）。好みの効かせ方の 0.5.22 の直しは消えた。origin/claude/FIX-noextra-20261114（未マージ） |
| B2 | 効いていないフィルターを直すか外す | 一部 | docs/knowledge/filter-audit.md。0.5.24 で決まり文句と打ち消しを外した。試験は見つけていない |
| B3 | ライブラリーの右クリックから「一覧から外す」を除く | 消えた | 0.5.22 で除き、0.5.23 で戻った。今も chatdraw/librarypanel.py:157 にある |
| B4 | 技能（加工・仕上げ・組み合わせ）が全部効くようにする | 消えた | K14 と同じ。手元の backchara（163a1865）のみ |
| B5 | マウスの戻る・進むボタン | 消えた | 0.5.22 で入れ、0.5.23 で消えた（main に BackButton の扱いが無い）。origin/claude/FIX-backui-20261114、rel529 |
| B6 | 絵に矛盾が無いように、まともに効く検品 | 一部 | chatdraw/qcmanual.py、test_qcmanual.py、test_qcbench.py。0.5.22 の矛盾の検品（test_qc3.py）は消えた |
| A1 | 枚数と種をまとめない。枚数の入力欄 | 消えた | 描くボタンの左の作成枚数の欄はある（app.py:683-686）。詳しい設定はまだ「枚数と種」の 1 つの見出し（aipanel.py:195）。0.5.23 で戻った。rel529（2a67255a） |
| A2 | ディテール追加が効かない | 消えた | 0.5.22 の直し（変わりの平均 0.79 → 1.84）が 0.5.23 で消えた。手元の backchara のみ |
| A3 | 画風を加工のメニューに入れる | 消えた | メニューバーに「加工」が無い（app.py:816-1285）。手元の backchara のみ |
| A4 | 拡大の文言を直す | 消えた | 0.5.22 の文言が 0.5.23 で消えた。手元の backchara のみ |
| A5 | 奇麗にするを直す（崩さない・速く） | 消えた | 0.5.22（4 枚で 93〜114 秒 → 50〜65 秒）が 0.5.23 で消えた。手元の backchara のみ |
| A6 | 右クリックメニューを編集できるようにする | 一部 | chatdraw/menuedit.py はメニューと帯の編集だけで、右クリックの編集は 0.5.23 で消えた。手元の backchara（3afbf4e9）のみ |
| A7 | プリセットを精査する | 消えた | 0.5.22 のまとめが 0.5.23 で消えた。手元の backchara のみ |
| A8 | チャットを有効活用する（チャットで描く・直す・加工・設定を変える） | 一部 | chatdraw/chatplan.py、app.py:2082（枚数を読む）。試験: test_chatplan.py |
| A9 | 訳の分からない制限で「描けませんでした」にしない | 一部 | R4 と同じ。止めるのは childsafe.py だけ |
| A10 | 頼んだ指示を模型が無視しない | 一部 | R1 と同じ |
| A11 | 文字入力中にショートカットに取られない | 消えた | 赤ペンの指示の欄だけは守る（test_redpeninput.py）。アプリ全体の typeguard.py は 0.5.23 で消えた。rel529（5cd8ea1d） |
| A12 | 落とさない。メモリの使い方を選ばせる | 消えた | membudget.py に MODES が無い（置き方の選択 PLACEMENTS だけ）。0.5.23 で消えた。origin/claude/FIX-backui-20261114（352ca7cd） |
| A13 | キャラクターシートと LoRA、学習セット、Civitai・Hugging Face から取る | 消えた | 0.5.23 で lora.py・loradialog.py が消えた。残るのは自分の作風の LoRA の入口（ownstyle.py、test_ownstyle.py）。手元の backchara（2932633f）のみ |
| A14 | ComfyUI を参考に見やすい画面（工程ごとの秒、並べて比べる、操作を探す） | 消えた | 0.5.20 で入れ、0.5.23 で消えた（test_comfyui_ui.py ごと） |
| A15 | 作画監督を早く完成させる | 一部 | R6 と同じ |
| A16 | 機能が足されたら Release、急ぎの直しは急いで Release | 一部 | R12 と同じ。0.5.29 は未マージ |

## 描く（10-25〜10-31）

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| 1 | 頼んだ通りの絵を描かせる | 一部 | engine.py:1455、1461（emphasize）。R1 と同じ。実際の模型で効くかは確かめていない |
| 2 | 手足・目など細かい所をきちんと描く。描けるまで描き直す | 消えた | 描き直しは 0.5.25 で外した（engine.py:1793、REDRAW_TRIES = 1）。11-13 の順 5 に従った。直すのは手で呼ぶ検品と赤ペン |
| 3 | 質が先。時間をかけてよいので奇麗で正しい絵 | 一部 | chatdraw/twostage.py。工程分け（D2）は未マージ |
| 4 | 頼んでいない物を描かせない | 一部 | engine.py:1567-1572（頼んでいない物を描かない物に足す）。描き直しが 1 回になったので次の回が無い。試験: test_variety.py |
| 5 | 標準的な体型で描く | 一部 | chatdraw/body.py、bodycheck.py。試験名は確かめていない |
| 6 | 背景がワンパターンで魅力が無い | 消えた | vary_background は 0.5.24 で頼みをそのまま返すようにした（engine.py:1455）。R1 に従った |
| 7 | 日本語の頼みをそのまま絵の模型に渡さない | 一部 | K8 と同じ |
| 8 | 3D のキャラデザも出来るようにする | 一部 | chatdraw/to3d.py（入口だけ）。試験: test_features.py |
| 9 | フリーズする言葉がある | 未着手 | 原因の言葉の記録が無い |

## 検品

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| 10 | 手・足の指の数を数える | 一部 | tools/gen/hands.py の count_fingers。小さな絵ではほとんど数えられない |
| 11 | 検品で崩れを逃がさない。読めない絵は崩れとして扱う | 一部 | 0.5.28 で片目の隠れを足した（test_qcbench.py）。0.5.22 の「検品できなかった物も崩れ」は消えた |
| 12 | AI の不出来な絵を AI 自身が直す | 一部 | 赤ペンの直しと app.py:2284（指示の空の囲みを検品して 1 回直す）。自動では直さない（0.5.25） |
| 13 | 模型とのやり取りを 1 回で終えず何回も回す | 消えた | 0.5.25 で 1 回にした（engine.py:1793）。K10 と同じ食い違い |
| 14 | モデルの外の処理を引き続き開発する | 一部 | 0.5.26〜0.5.28 |

## 模型

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| 15 | 優秀な絵画モデルを早急に用意 | 一部 | chatdraw/catalog.json。目録の見直しは origin/claude/FIX-partsmodels-20261114（未マージ） |
| 16 | 動かせるモデルをまとめて GitHub に載せる | 済み | chatdraw/help/install.md、chatdraw/modeldoc.py。試験: test_modeldoc.py |
| 17 | 模型のダウンロード先と導入方法 | 済み | chatdraw/help/install.md。試験: test_modeldoc.py |
| 18 | 模型を精査し、選択肢を増やす | 一部 | chatdraw/manager.py、hfadd.py。実際に動かした点が足りない |
| 19 | 評価は数値 1 つ、都度見直し、推奨をソート | 済み | chatdraw/ratings.py、manager.py:7。試験: test_folders_ratings.py |
| 20 | タグで管理 | 済み | chatdraw/manager.py、ratings.py。試験: test_folders_ratings.py |
| 21 | 評価の低い模型を推奨に出さない | 済み | chatdraw/models.py。試験: test_chatdraw.py |
| 22 | 取得済みの模型は表示する | 済み | chatdraw/manager.py:8、237。試験: test_modelmgr.py |
| 23 | 取得済みを一覧の上に | 済み | chatdraw/manager.py:8（手元にある模型はどの絞り込みでも先頭）。試験: test_modelmgr.py（前の版では未着手） |
| 24 | ★でお気に入りの模型 | 済み | chatdraw/manager.py:8（その中で ★ を先に）、paths.py:133（favorites.json）。試験: test_modelmgr.py |
| 25 | 使いたくない模型を非表示 | 済み | chatdraw/manager.py:311-329（set_hidden）。試験: test_modelblock.py |
| 26 | メニューの AI に使える模型が更新される | 済み | chatdraw/app.py（開くたびに作り直す）。試験: test_chatdraw.py |
| 27 | おまかせが機能していない | 一部 | chatdraw/omakase.py、choose.py。試験: test_omakase.py。「機能していない」原因は記録に無い |
| 28 | 世間の評価の高い模型を優先して評価試験 | 一部 | chatdraw/popular.py（config/verify-models.txt を人気順に書く）。試験: test_chatdraw.py。Actions が使っているかは確かめていない |
| 29 | 追加ダウンロードが要る模型が動かない | 未着手 | main に根拠無し。origin/claude/FIX-partsmodels-20261114 |
| 30 | 大容量の模型も動くように | 一部 | chatdraw/membudget.py:34（置き方 4 つ）。実機で確かめていない |
| 31 | 模型によって絵が描けなくなる | 一部 | 0.5.23 で 0.5.18 に戻した。GPU で確かめていない |
| 32 | 高性能な言語模型の方が時間がかかる | 一部 | engine.py:443（同じ模型は読み直さない） |
| 33 | 好みの絵をオリジナルの学習モデルのように使う | 未着手 | ownstyle.py は ★ の絵を集める入口だけ。学習は無い |

## UI

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| 34 | 全体的に使いやすく。優れた UI を学ぶ | 一部 | docs/knowledge/ui-design.md、chatdraw/layouts.py |
| 35 | 進みはポップアップに | 済み | chatdraw/notice.py。試験: test_chatdraw.py、test_confirm.py |
| 36 | 進捗のポップアップが出なくなる不具合 | 未着手 | 再現と直しの記録が無い |
| 37 | ボタンの説明はツールチップに。AI タブは枠を取りすぎない | 済み | chatdraw/aipanel.py（setToolTip 21 か所）。試験: test_aiui.py |
| 38 | 右ボタンでつかんで動かす。右クリックの機能を充実 | 済み | chatdraw/canvas.py。試験: test_chatdraw.py（RightButton） |
| 39 | カーソルが邪魔にならない | 一部 | chatdraw/layouts.py、canvas.py。試験名は確かめていない |
| 40 | 描いたあと新しい絵が出ない。表示の選択・固定・解除 | 一部 | chatdraw/app.py。試験名は確かめていない |
| 41 | 完成した絵が表示されない | 一部 | 試験: test_uifix.py。本物の模型で確かめていない |
| 42 | デフォルトのプリセット、リセット | 一部 | chatdraw/aipanel.py。試験: test_presetui.py。リセットの試験は確かめていない |
| 43 | スクロールでシード値などが変わる | 済み | chatdraw/wheelguard.py、app.py:576。試験: test_presetui.py |
| 44 | ツアーなどでフリーズする | 一部 | chatdraw/tour.py、tours.py:112（5 枚まで）。試験: test_freeze.py。Windows で確かめていない |
| 45 | フリーズのあと 1 度正しく閉じないと戻らない | 済み | chatdraw/app.py:254（crashed_before）。試験: test_chatdraw.py |
| 46 | 全体表示のタブに表示領域、動かせる | 済み | chatdraw/app.py:355（view_rect）。試験: test_presetui.py |
| 47 | 模型の管理が開けない | 一部 | 試験: test_modelmgr.py。CUDA 版の Windows では確かめていない |
| 48 | 関係するディレクトリを開くボタン | 一部 | chatdraw/folders.py:27、app.py:829。試験: test_folders_ratings.py にあるかは確かめていない |
| 49 | 増えた機能はプルダウンで整理 | 一部 | chatdraw/layerpanel.py、aipanel.py |
| 50 | 音声入力 | 一部 | chatdraw/voice.py。試験: test_voicechat.py。本物のマイクでは確かめていない |

## チャット

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| 51 | チャットの下に頼んだ言葉の履歴 | 済み | chatdraw/app.py。試験: test_chatdraw.py |
| 52 | お気に入りの言葉・指示を固定・保存 | 済み | chatdraw/app.py:698、721。試験: test_keepsettings.py |
| 53 | チャットとして使えるよう設計 | 一部 | chatdraw/chatpanel.py。試験: test_uifix.py |
| 54 | 描く言葉の指示を AI タブに統合、禁止ワードの欄 | 済み | chatdraw/aipanel.py:147-149、283。試験: test_aitabs.py |

## レイヤー

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| 55 | 真ん中の画像が重なる | 済み | chatdraw/app.py:5180（一番上の新しいレイヤーに置く）。試験: test_toplayer.py |
| 56 | レイヤーの使い方が意図した動きでない | 一部 | chatdraw/layerpanel.py、canvas.py。試験: test_layertools.py、test_layercrash.py。利用者が使って確かめていない |

## ライブラリ

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| 57 | ライブラリが開けなくなった | 済み | 試験: test_uifix.py |
| 58 | 履歴から SNS 連携 | 一部 | chatdraw/share.py。試験: test_features.py。Windows で確かめていない |
| 59 | タイムラプス、録画・GIF | 一部 | chatdraw/timelapse.py。試験: test_works.py、test_features.py |

## リリースと検証

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| 60 | Setup.exe を組む | 済み | .github/workflows、packaging。CHANGELOG.md 0.5.x |
| 61 | Windows を主に検証する | 一部 | chatdraw/windraw.py。実機は利用者待ち |
| 62 | 土日に実機で確かめるので、動く物をリリース | 一部 | 0.5.28 が実機で動くかは確かめていない |
| 63 | Actions を並列で使い、待たずに開発を進める | 一部 | 運用の決まり |
| 64 | リリースと Actions にゴミを残さない | 一部 | 未マージの FIX-*-20261114 のブランチが 19 本ある（rel526〜rel528 はマージ済みで残っている） |

## その他

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| 65 | バグだけでなく設計を見直す | 未着手 | 設計の見直しの文書が無い。0.5.23 で一度に外したことが、設計を見直さずに戻した例 |
| 66 | 遅い原因を調べて直す | 一部 | engine.py:143（bf16 を測る）。0.5.21 の 18 倍の遅れの直しは 0.5.23 で消え、backui で戻す |
| 67 | 未実装の機能を全部やる | 一部 | この表 |
| 68 | その他のバグも直す | 一部 | 一覧が無い |

## 11-06 の依頼

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| 69 | 赤ペンの項目ごとにレイヤー、指示はそのレイヤーのコメント | 済み | chatdraw/layerpanel.py:124-128（「赤ペン n: 指示」の行）。試験: test_redpenfix.py |
| 70 | 赤ペンの直しを右クリックからも | 一部 | chatdraw/app.py:3137、3205（右クリックから囲む道具へ）。右クリックから直しを掛けるのは 0.5.23 で消えた（K5） |
| 71 | レイヤーの重ね順（透明、AI の絵、足したレイヤーと赤ペン） | 一部 | layerpanel.py:124（赤ペンは一番上）。透明のレイヤー 1 の試験は見つけていない |
| 72 | 描く枚数を指定する欄 | 済み | chatdraw/app.py:683-686（count_spin）。試験: test_aitabs.py |
| 73 | レイヤーを消したら、そのレイヤーの絵も消す | 済み | chatdraw/canvas.py:615（delete_layer）。試験: test_canvasfix.py、test_uifix.py |
| 74 | レイヤーごとの保存 | 済み | chatdraw/project.py:3（zip の中にレイヤーごとの PNG）、app.py:5358（PSD）。試験: test_canvasfix.py。ORA は 0.5.23 で消えた |
| 75 | 絵を日付のディレクトリに分けて置く | 一部 | chatdraw/app.py:2533（日付のディレクトリ）。描いた絵の置き場の全部の経路かは確かめていない |
| 76 | 加工の精度を上げ、崩れを防ぎ、崩れを検品 | 一部 | 試験: test_nobreak.py（目と髪の色が変わったら戻す） |
| 77 | 拡大した後の加工が重くて止まる | 一部 | finishers.py:557、573（tiled、at_work_size）。試験: test_finish_big.py |
| 78 | 加工を直感的に、組み合わせをお気に入りに | 一部 | finishers.py:1064（組み合わせを順に掛ける） |
| 79 | アプリのウィンドウにもテーマ | 済み | chatdraw/themes.py:288、app.py:1609。試験: test_menuedit.py |
| 80 | メニューの最適化・表示の編集・並べ替え | 一部 | chatdraw/menuedit.py、app.py:4343。試験: test_menuedit.py |
| 81 | リボンの最適化・並べ替え・区切り・固定 | 一部 | chatdraw/ribbon.py。試験: test_viewtools.py |
| 82 | メニューとタブで共通の項目は同じ機能、タブで右クリック | 一部 | chatdraw/commands.py |
| 83 | よく使う物はボタンに | 一部 | chatdraw/layouts.py |
| 84 | ブラシのデモ表示 | 済み | chatdraw/brushpreview.py、app.py:1014。試験: test_brushtools.py |
| 85 | 特殊な色、カラーパレット、描く道具の充実 | 一部 | chatdraw/colorpanel.py、0.5.26〜0.5.27 の道具。palette.py は 0.5.23 で消えた |
| 86 | チャットで繰り返しや予定の依頼、アップロードの自動化 | 未着手 | chatdraw/scheduler.py は模型の scheduler の設定で、予定の依頼ではない |
| 87 | ワードではなく文で依頼・修正・加工 | 未着手 | main に根拠無し。origin/claude/FIX-fixprompt-20261114 が直しの指示の訳を作る |
| 88 | 参考画像を探させる、参考先を保存 | 消えた | 0.5.23 で refs.py が消えた。参考画像を使う欄（aipanel.py:224）は残る |
| 89 | プリセットの充実 | 一部 | chatdraw/aipanel.py:18 |
| 90 | 多言語に対応 | 一部 | chatdraw/i18n.py:15。試験: test_usability.py |
| 91 | 全ての文言を見直す | 一部 | 0.5.18 以降の直しだけ |
| 92 | 今までのフィードバックを活かす | 未着手 | 0.5.23 で前のフィードバックの直しが消えた |
| 93 | アプリ版とウェブサービス版の準備 | 未着手 | 後で |
| 94 | その他のバグを見つけて直し、最適化を進める | 一部 | 0.5.26（ロック・非表示のレイヤーが変わっていた直し） |

## 成果物（deliverables.md）

| # | 依頼 | 状態 | 根拠 |
|---|---|---|---|
| E1 | アプリのウィンドウで起動する CharacterDesigner | 一部 | deliverables.md は app/start.sh と app/launch.py を挙げるが、app/ は #381（e508cf29）で外れ、今は chatdraw のアプリ。deliverables.md の完成条件が今のリポジトリに合っていない |
| E2 | 仕事の進み具合の表示（経過と何回目か） | 消えた | 0.5.20 の工程ごとの秒（A14）が 0.5.23 で消えた。描いています（i/n）の知らせだけ残る（engine.py:1580） |
| F1 | キャラクターデザインは CharacterDesigner と、服飾は FashionDesigner と一緒に開発する（2026-11-21） | 一部 | docs/knowledge/integration.md に役目と進め方を書いた。CharacterDesigner は atelier/extensions.py の拡張で載る。FashionDesigner との受け渡しは PNG までで、SVG はまだ開けない |
| F2 | CharacterDesigner から移行できない、描けない（2026-11-22） | 直した（未確認） | 部品・設定の引き継ぎを足した。Windows で描く確かめは atelier-e2e |
| F3 | 液タブの画面全体を、全画面の描く領域として使えるようにする。そのために、すべての窓（欄・帯）を窓として独立できるようにする（2026-11-22） （欄・帯・チャットは独立させた窓どうしで組み替え・統合もできる） | 着手 | |
| F4 | Edge が IE からお気に入りを引き継ぐような、CharacterDesigner からの引き継ぎにする。AtelIer を入れるときに CharacterDesigner も入れられ、CharacterDesigner を入れるときに AtelIer があれば拡張も入れる。0.1.1〜0.1.4 が利用者の機械に作った余計な物を片付ける（2026-11-22） | 着手 | |
| F5 | 精度優先は工程の数で打ち切らない。直しがあれば工程を足し、要る工程の数と累計の工程の数を出す。時間や工程切れで通っていない絵で終えない（2026-11-22） | 着手 | |
| F6 | CharacterDesigner のリポジトリが無くても AtelIer の開発と動きが成り立つところまで引き継いで完成させる（2026-11-22） | 着手 | |
| F7 | 精度優先で描いている途中にアタリを表示しない（前に指示したのにデグレした。2026-11-22） | 直した | atelier/ai/phases.py の NO_PREVIEW |
| F7 | 精度優先で描いている途中にアタリを表示しない（前に指示したのにデグレした。2026-11-22） | 直した（F87・F89・F91 の依頼で置き換え） | atelier/ai/phases.py の NO_PREVIEW |
| F8 | 精度優先の設計の見直し: 描いている途中で別の絵にしない、ゼロに戻っていきなり最後の工程へ飛ばない、同じ絵を続けて描いて工程の数を稼がない（2026-11-22） | 着手 | |
| F9 | 窓と欄を中身と画面の大きさに合わせて自動で整える。特に進みの欄（大きすぎる・小さすぎる・文字が切れる・空きが多い）（2026-11-22） | 直した | atelier/panels/activity_panel.py の _fit、atelier/ui/window_fit.py の fit_dock_height |
| F10 | 通知のポップアップが出たまま消えない。種類ごとに「出さない / 数秒で消す（秒を選ぶ）/ 押すまで残す」を設定で選べるようにする（2026-11-22） | 直した | atelier/ui/notice_rules.py、設定の「通知」、進み具合の欄の「知らせ」 |
| F11 | 精度優先の表示に描かない工程「目的」を出さない。描く工程だけを 1 から数え、N も描く工程の数にする（2026-11-22） | 直した | atelier/ui/phase_display.py |
| F12 | 精度優先の工程の管理を見直し、細かく分ける。1 つの工程で描く・測る・直すを全部していたのを、描く・確かめる（項目ごと）・直す（崩れごと）・確かめ直す（直した項目だけ）の工程に分け、計画の表で持つ（2026-11-22） | 直した | atelier/ai/phase_plan.py、atelier/ai/phase_items.py、atelier/ai/phases.py |
| F13 | ストレスになる所の洗い出し。初めて使う人として主な作業を歩き、待ち時間・手数・覚えない設定・出たまま邪魔な物・答えの無い操作・戻せない操作・確かめの窓・文字の切れ・分からないエラー・落ちる所を一覧にし、不具合は直す（2026-11-22） | 直した | docs/reports/stress-audit.md、atelier/app/window/files.py の new_blank |
| F14 | 普通のペイントソフトとしても魅力的にする。全部の欄と帯（ツールバー）を独立したウィンドウにでき（最小化・前面固定・タスクバー・モニターの間で動かせる）、キャンバスを選んだモニターの全画面にでき、外した物を組み替えて戻せ、モニターの組ごとに配置を名前で保存・呼び出しでき、無いモニターの窓は今の画面へ戻し、欄ごとにタッチ向けを選べるようにする。全ウィンドウ化を売りにする。レイアウトは縛らず全て自由に置けるようにし、自動で整える処理が手で置いた配置を上書きしないようにする。外した窓の置き場所を閉じるときに自動で残し、開き直してもずれないようにする（2026-11-22） | 直した | atelier/app/window/group_window.py、atelier/ui/screens.py、atelier/ui/touch.py、atelier/ui/layouts.py |
| F15 | 精度優先で直せない崩れ（アタリの人数など）が出ても聞いて止まらず、前の工程の絵を土台に種を替え強さを上げて描き直す（ゼロから描かない、前と同じ絵は数えない、回数に上限なし）。聞いて止まったときも止めたときも、検品を通っていない絵（とくにアタリ）はキャンバスに出さず隠したレイヤーにだけ置き、最後まで通ったときだけ出して「描けました」と知らせる（2026-11-23） | 直した | atelier/ai/phases.py、atelier/app/window/ai_results.py、atelier/bench/end_to_end.py、tests/test_phases.py |
| F15 | 精度優先で直せない崩れ（アタリの人数など）が出ても聞いて止まらず、前の工程の絵を土台に種を替え強さを上げて描き直す（ゼロから描かない、前と同じ絵は数えない、回数に上限なし）。聞いて止まったときも止めたときも、検品を通っていない絵（とくにアタリ）はキャンバスに出さず隠したレイヤーにだけ置き、最後まで通ったときだけ出して「描けました」と知らせる（2026-11-23） | 直した（F87・F89・F91 の依頼で置き換え） | atelier/ai/phases.py、atelier/app/window/ai_results.py、atelier/bench/end_to_end.py、tests/test_phases.py |
| F16 | 落ちていないのに起動のたびに出る「前に落ちたときの記録があります」の窓を止める。本当に落ちた次の起動だけ出し、一度見せた記録・前の版が積み上げた古い記録・正しく閉じた回の記録は出さない（2026-11-23） | 直した | atelier/app/crash_log.py、atelier/app/main_window.py、tests/test_crashlog.py |
| F17 | CharacterDesigner から引き継いだライブラリーが「ファイルが無い」と出るのを直す。絵のファイルも AtelIer の置き場へ写して道を直し、引き継ぎ済みの人の一覧も起動のときに直す。本当に無い物だけを「無い」と出し、選び直す・外すを残す。引き継ぐ物を項目ごとに確かめ、壊れている物を直す（2026-11-23） | 直した | atelier/app/migrate.py、atelier/app/main_window.py、tests/test_nojson.py |
| F18 | CharacterDesigner を、AtelIer の拡張として入れられるようにする（拡張だけの Setup、インストーラーの部品）（2026-11-23） | 直した | packaging/get-characterdesigner.ps1、tests/test_extensions.py |
| F19 | 精度優先の全体の描き直しのループを無くす。どの工程でも絵の全体を描き直さず、囲めない崩れは余分な人の枠・読めなかった部位の枠で囲み、それでも直らない崩れは絵を前のまま残して残った崩れとして次の工程へ進み、最後に知らせる。聞いて止まらない。試験に「囲みの外の差が 0」を入れる（2026-11-23） | 直した | atelier/ai/phases.py、atelier/ai/engine.py、tests/test_phases.py |
| F20 | 精度優先で描き続けると、ライブラリーに途中の絵が溜まるのを直す。1 回描くごとに増えるのは最後の絵 1 枚だけにし、溜まった分は起動のときに 1 回聞いてごみ箱へ移す（戻せる）（2026-11-23） | 直した | atelier/ai/engine.py、atelier/app/window/ai_results.py、atelier/files/library.py、atelier/app/window/layers_and_selection.py、tests/test_phase_library.py |
| F21 | 作業ブランチで直して利用者に「直した」と伝えた不具合の直しのうち、main と配った版に無い物を洗い出して main に入れ、作業ブランチの直しが main に無いままになるのを検査で止める（2026-11-23） | 直した | scripts/unmerged_fixes.py、scripts/validate.sh、.github/workflows/unmerged-fixes.yml、tests/test_carryover_fixes.py |
| F21 | main に続けてマージすると、前の回の precise-real が終わるまで次の版の Release が出ないのを直す。precise-real と windows-heavy を別の workflow と別の組に分け、古い回は取り消す（2026-11-23） | 直した | .github/workflows/atelier-e2e.yml、.github/workflows/precise-real.yml、.github/workflows/windows-heavy.yml |
| F22 | 加工で色の境界に頼んでいない線（ゴミの線）を引かないようにする。線を足す加工は結果が正しいかを見直す（2026-11-23） | 直した | atelier/ai/finishers.py、tests/test_no_edge_lines.py |
| F22 | 精度優先で「描いています」のまま何も見えず、工程も飛んで見える。線画から先の工程は描けたら筆で描き込む様子をキャンバスに見せ、アタリより前は出さず、進み具合の欄に「工程 i/N」と累計を出し続ける（2026-11-23） | 直した | atelier/ai/phases.py、atelier/app/window/results_and_progress.py、atelier/paint/brush_reveal.py、atelier/panels/activity_panel.py、tests/test_phases.py |
| F22 | 精度優先で「描いています」のまま何も見えず、工程も飛んで見える。線画から先の工程は描けたら筆で描き込む様子をキャンバスに見せ、アタリより前は出さず、進み具合の欄に「工程 i/N」と累計を出し続ける（2026-11-23） | 直した（F87・F89・F91 の依頼で置き換え） | atelier/ai/phases.py、atelier/app/window/results_and_progress.py、atelier/paint/brush_reveal.py、atelier/panels/activity_panel.py、tests/test_phases.py |
| F23 | 直す・赤ペン・加工・描き直すのたびに直し方や進め方を選ばせる窓を出さない。食い違いは今書いた頼みを正として聞かずに直し、状態の帯に 1 行だけ出す。聞く窓は初めの 1 回だけにして「次から聞かない」を初めから入れ、設定の「描き方」で決め方を変えられるようにする（2026-11-23） | 直した | atelier/ui/confirm.py、atelier/app/window/ai_drawing.py、atelier/app/window/ai_results.py、atelier/app/settings.py、tests/test_confirm.py |
| F24 | 拡張だけの Setup が Release にある拡張は、AtelIer のインストーラーで既定で入れる（外すこともできる）（2026-11-23） | 直した | packaging/installer.nsi、tests/test_extensions.py |
| F25 | 精度優先が人を描ける模型で一度も通らない。下塗りで色がほとんど乗らない不具合を直す（線画の紙が灰色だと、線画と読まれず、描き重ねも灰色の絵から始まっていた）（2026-11-28） | 直した | atelier/ai/phase_tools.py、atelier/ai/phases.py、tests/test_phases.py |
| F26 | 精度優先が人を描ける模型で壊れた絵（灰色の紙、破線、色は一部だけ）しか出さない。絵を目で見て直ったと確かめてから出す。描く工程を速く確かめる Actions を作る（2026-11-28） | 直した | atelier/ai/phases.py、atelier/ai/phase_tools.py、atelier/bench/phase_bench.py、.github/workflows/precise-fast.yml、tests/test_phases.py |
| F27 | 指示が模型に適切に伝わっていない。いきなりワードに出来ないなら、翻訳してからワードにする。「学校」で工場のような絵になる（2026-11-28） | 直した | atelier/ai/engine.py、atelier/words/japanese_terms.py、tests/test_words.py |
| F28 | 思考の模型が描く模型を補佐する。全部の工程の直しで、利用者の指示とは別の「AI の補完の指示」として渡す。間違いの直しだけにし、頼みに書いてある物を変えず、好みを足さず、同じ絵に寄せない（2026-11-28） | 直した | atelier/ai/thinker.py、atelier/ai/phases.py、atelier/bench/thinker_bench.py、.github/workflows/thinker-bench.yml、tests/test_thinker.py |
- 2026-11-28 アタリのずれを絵をずらす・回す・切り貼りで直す。消してから描く。消しゴムで線をなぞって消す。ストロークで何度も重ねて完成まで描く
- 2026-11-28 線は下絵として扱い、色で消えてよい。線を残し強めるのは漫画やイラストなど線を強調する画風のときだけ
- 2026-11-28 アンインストールでインストール先にアプリの物（README.md）が残る不具合を直し、何が残ったかを試験の出力に出す
- 2026-11-28 配る一覧を語の文字列の一致ではなく import の解析で辿り、余分な README.md と tools/gen/bench.py を配らない
| F29 | AtelIer は人物だけを描くツールではない。検品と描く道具を人物以外（動物、乗り物、建物と街、風景、室内、物、文字とロゴ、模様、背景だけの絵）に広げ、表に無い題材は思考の模型がその場で調べて確かめる項目を作り、それで検品する（2026-11-28） | 一部 | atelier/qc/subject_check.py、atelier/qc/research_check.py、atelier/ai/subject_parts.py、tests/test_subject_check.py |
| F30 | 題材の検品で、読めない絵は崩れとして直し、部品が無い検品は利用者に見える形で出す。残りの 7 題材の絵を見て見逃しを検品に足し、馬の足に尾が入っていないかを確かめる（2026-11-28） | 直した | atelier/qc/subject_check.py、atelier/ai/phases.py、atelier/models/first_setup.py、tests/test_subject_check.py |
| F30 | チャットからも適切に操作を指示できるようにする。一言を決まった形の操作に読んで行い、行ったことを 1 行で知らせ、元に戻すで戻せるようにし、分からない頼みには何が分からなかったかを返す。描くワードは頼まれたときだけ変える（2026-11-28） | 直した | atelier/agent/chat_ops.py、atelier/paint/adjust.py、atelier/app/window/chat.py、atelier/app/window/canvas_menu.py、atelier/agent/commands.py、tests/test_chat_ops.py |
| F31 | 前に描く部品を入れた利用者にも文字の読みの部品が入るようにし、足りない部品はアプリが入れ直す。林檎の数の数え方を直す。自転車の枠の溶けと多すぎる車輪を検品に足す（2026-11-28） | 一部 | atelier/qc/parts.py、atelier/models/first_setup.py、atelier/app/window/models.py、atelier/qc/subject_check.py、tests/test_subject_check.py（自転車の 2 件はまだ測れない） |
| F32 | チャットの相談の答えが行っていない操作を約束しないようにする（言うこととやることを食い違わせない）。案内の札がレイヤーの欄に重なって読めないのを直す（2026-11-28） | 直した | atelier/agent/assistant.py、atelier/ui/tour.py、atelier/ui/tours.py、tests/test_chat_ops.py、tests/test_tour_card.py |
| F34 | 誤った検品（窓の並び、ばらまきの模様の周期）が正しい絵を描き直させる不具合を直す。閾値を動かさず測り方を直し、種 3 つで誤りが 0 になるのを確かめる。20 枚を全部見て表を作り直す（2026-11-28） | 直した | atelier/qc/subject_check.py、tests/test_subject_check.py、atelier/bench/subject_bench.py |
| F33 | 筆の動きを絵に合わせ、同時に描かない・同時に消さない。消しゴムを大きくし、塊ごとに近い順にこする（走査の動きにしない）。色塗り・加工・修正の見せ方も同じにする（2026-11-28） | 直した（加工・修正の結果を筆で見せる所は F86 で置き換えた。筆で見せるのは Pro モードで描いている回だけ） | atelier/paint/brush_reveal.py、tests/test_brush_motion.py、tests/test_brush_reveal.py、tests/test_no_fade.py |
| F35 | 色塗りの大きな面を、上からの帯ではなく面の形に沿って太い筆で塗る。加工・修正の結果を置くときも筆の見せ方を通す。本物の AI の絵で動きを確かめる（2026-11-28） | 直した（加工・修正の結果を筆で見せる所は F86 で置き換えた。筆で見せるのは Pro モードで描いている回だけ） | atelier/paint/brush_reveal.py、atelier/app/window/results_and_progress.py、atelier/ai/fix_menu.py、atelier/app/window/canvas_menu.py、atelier/app/window/modes_and_logos.py、tests/test_brush_motion.py |
| F36 | 加工と修正をメニューから押して筆で見せる流れを本物の窓で確かめる。色塗りの線の段を短くし、線は同時に 1 本のまま手数を減らす（2026-11-28） | 直した（加工・修正の結果を筆で見せる所は F86 で置き換えた。筆で見せるのは Pro モードで描いている回だけ） | atelier/paint/brush_reveal.py、tests/test_brush_motion.py |
| F37 | 見せ方の長さの上限を外し、描き進んでいる筆を最後まで描き切って見せる。遅さが機械の力か手数かを数で分ける（2026-11-28） | 直した | atelier/paint/brush_reveal.py、atelier/app/window/results_and_progress.py、tests/test_brush_motion.py、tests/test_brush_reveal.py |
| F38 | 処理速度とメモリの使用量を最適化する。出る絵は変えず、前と後の秒とメモリを測って残す（2026-11-28） | 直した | atelier/ai/morphology.py、atelier/ai/phases.py、atelier/ai/seam_fix.py、atelier/ai/post_effects.py、atelier/ai/to_3d.py、atelier/ai/two_stage.py、atelier/ai/face_features.py、atelier/paint/canvas.py、tests/test_speed_same.py、docs/knowledge/speed-memory.md |
| F39 | 工程ごとに全部消して描き直さず、変わった所だけを描き足す。大きい物（形を取る線・大きな面）から描き、細部は最後。アタリの線を点々でなく、つながった線で描く（2026-11-29） | 直した | atelier/paint/brush_reveal.py、tests/test_brush_motion.py、tests/test_brush_reveal.py |
| F40 | 下塗りで線画の線を崩さない（線は塗りの上、塗りは線の内側）。仕上げとディテールで絵を汚さない（2026-11-29） | 直した | atelier/ai/phases.py、atelier/ai/phase_tools.py、tests/test_phase_clean.py |
| F41 | 描く・塗る・消すの動きをプリンターのようにしない。出た画素を筆先の帯の中だけにし、緩急を付け、顔の線を外形から切り離して後に描く（2026-11-29） | 直した | atelier/paint/brush_reveal.py、tests/test_brush_motion.py |
| F42 | 目の光の点を前髪や眉の上に置かない（2026-12-01、本物の工程の絵で見つけた） | 直した | atelier/ai/phase_tools.py、tests/test_shine_soft.py |
| F43 | 検品が、描けている物を「描かれていない」「頼んでいない」と言わない（線の絵の色の付いた物、制服の一部。2026-12-01、本物の工程の絵で見つけた） | 直した | atelier/ai/phases.py、tools/gen/tagger.py、tests/test_extra_items.py |
| F44 | 検品が、線で 1 本ずつ描かれた指と絵の端の背景を「体から離れている物」と言わない（2026-12-01、本物の工程の絵で見つけた） | 直した | atelier/ai/phase_tools.py、tests/test_phases.py |
| F45 | 線画の線が弱くて指が消えるのを直す（2026-12-01） | 直した | atelier/ai/phase_tools.py、tests/test_phases.py |
| F46 | 案を複数描いて利用者が選び、選んだ絵に赤ペンで指示してまた案を出す流れ（Select モード。提案数は枚数と別で Select モードのときだけ出す。窓は描き方で使う欄だけを出す。2026-12-01） | 入れた | atelier/panels/proposal_dialog.py、atelier/app/window/ai_results.py、tests/test_proposals.py |
| F47 | 描く様子の見せ方を人の筆の動きにし（機械的な動きをやめる）、見せている間も裏で次の工程を描き進める。塗りは大きい所・主役・多い色から。ハイライトは後の工程で足す（2026-12-01） | 直した（ハイライトを後の工程で足す所は、この行の変更に入っていない） | atelier/paint/brush_reveal.py、atelier/app/window/results_and_progress.py、tests/test_reveal_human.py、tests/test_brush_reveal.py |
| F50 | 描いている途中にレイアウトが変わって止まる不具合を直す。ショートカットキーなどで描いている最中にレイアウトが変わっても、描くのが止まらないようにする（2026-12-01） | 直した（窓の試験で再現した止まり方は、配置が変わってキーの受け手が緊急停止のボタンに移り、Space で止まる形。配置を変える操作そのものでは止まらなかった。Windows の実機では確かめていない） | atelier/app/window/layout.py、atelier/app/main_window.py、tests/test_layout_while_drawing.py、tests/test_layout_entrances.py |
| F51 | 「精度優先」の呼び名を「Pro モード」にする（2026-12-01） | 入れた | atelier/app/settings.py、atelier/app/main_window.py |
| F52 | AI が描く様子で、線を下から上へ引かない（線は上の端から。2026-12-01） | 直した | atelier/paint/brush_reveal.py、tests/test_reveal_human.py |
| F55 | Select モードが遅いのを直す（案は描くだけにして、検品と直しは採用のあと。2026-12-01） | 直した | atelier/ai/engine.py、atelier/app/window/jobs.py、tests/test_proposals.py |
| F57 | 描き方の欄の並びを Pro、Select、AI の順にする（2026-12-01） | 直した | atelier/app/main_window.py、tests/test_phases.py |
| F56 | Select モードの案は、小さく粗くてよいので速く描き、出来た物から順に見せる。採用した案だけを元の大きさに仕上げる（2026-12-01） | 入れた（偽の描き手で窓から通した。本物の模型での速さと案の出来は確かめていない） | atelier/ai/engine.py、atelier/panels/proposal_dialog.py、atelier/app/window/ai_results.py、atelier/app/window/ai_drawing.py、atelier/app/window/results_and_progress.py、tests/test_proposals.py、tests/test_layout_while_drawing.py |
| F53 | Pro モードの途中の工程で絵を汚さない。どの工程・直しも、前より汚い絵を次へ渡さない（汚すことが無くなれば、工程が進むほど奇麗になるだけになる。2026-12-01） | 直した（本物の模型での確かめは Actions で。影から仕上げが絵を足していない件は docs/knowledge/phase-dirt.md に一覧） | atelier/ai/phase_dirt.py、atelier/ai/phases.py、atelier/ai/phase_tools.py、tests/test_phase_dirt.py、docs/knowledge/phase-dirt.md |
| F54 | Pro モードが工程を飛ばして未完成で終わるのを直し、検品を通って完成するところまで描けるようにする（2026-12-01） | 進めている（崩れた土台の描き直し、目の囲みの置き直しと目の光、手の崩れの項目の分け方、知らせの言い方を入れた。偽の描き手と本物の最後の絵 4 枚で確かめた。本物の模型で最後まで通るかは確かめていない） | atelier/ai/phases.py、atelier/ai/phase_tools.py、atelier/ai/phase_items.py、tests/test_finish_base.py、tests/test_finish_eyes.py、tests/test_finish_steps.py、tests/test_phases.py |
| F60 | 下塗りの「色の差」の直しで絵を汚さない。必要な分だけ変え、壊さない（2026-12-01） | 直した | atelier/ai/phase_tools.py、tests/test_posterize_clean.py |
| F58 | Pro モードの検品はサムネイルからアタリの段階で済ませる。アタリを描き始める前に、確かめる物を一覧にする（間違いをアタリで直さないまま後へ持ち越して、絵を崩さない。2026-12-01） | 直した（偽の描き手と偽の検品で確かめた。本物の模型でアタリが直りきるまで描き直して完成するかは確かめていない） | atelier/ai/phases.py、atelier/ai/phase_items.py、atelier/ai/phase_plan.py、tests/test_atari_first.py、tests/test_phases.py |
| F59 | 透明は描かないが、白は描く。白い物（白い服・白い靴下・白目など）を紙や透明と同じに扱わず、色として描く・塗る・見せる（2026-12-01） | 直した（塗り残しの検品と埋める直し、主役の形、描く様子の筆。本物の絵での確かめは Actions で） | atelier/ai/phases.py、atelier/ai/phase_tools.py、atelier/paint/brush_reveal.py、tests/test_white_not_paper.py |
| F61 | Pro モードは、後で直す前提にせず、最初から奇麗な線を描く。奇麗な線を後の工程で壊さない。塗って汚してから塗り直す流れにしない（2026-12-01） | 進めている（線の強弱は足りないときだけ、線を消した工程の出力は採らない、下塗りの粒は増えた分だけ消す、を入れた。ペンでなぞる描き重ねそのものが汚す分は模型の中で、まだ直していない。数字は docs/knowledge/line-keep.md） | atelier/ai/phases.py、atelier/ai/phase_tools.py、tests/test_line_keep.py、docs/knowledge/line-keep.md |
| F62 | スマホから AtelIer に依頼を出す仕組み（手が空いたときに作る。2026-12-01） | 入れた（受け口とメニューからの経路を試験で確かめた。本物の模型で描いてスマホに絵が届くところと、実機のスマホでは確かめていない） | atelier/app/phone_server.py、atelier/app/phone_page.py、atelier/app/window/phone.py、tests/test_phone_request.py |
| F64 | Pro モードのサムネイルで形・構図・数を全部確かめ、崩れていれば種を替えて描き直し、崩れの無いサムネイルになってからアタリへ進む。アタリで直りが止まったらサムネイルへ戻る。形・数の崩れをアタリより後へ持ち越さない（2026-12-01） | 直した（偽の描き手と偽の検品で確かめた。本物の模型で何枚目のサムネイルで通るかは確かめていない） | atelier/ai/phases.py、atelier/ai/phase_items.py、tests/test_atari_first.py、tests/test_finish_base.py |
| F47 | 描く様子の見せ方を人の筆の動きにし（機械的な動きをやめる）、見せている間も裏で次の工程を描き進める。塗りは大きい所・主役・多い色から。ハイライトは後の工程で足す（2026-12-01） | 直した（ハイライトを後の工程で足す所は、この行の変更に入っていない） | atelier/paint/brush_reveal.py、atelier/app/window/results_and_progress.py、tests/test_reveal_human.py、tests/test_reveal_brush.py、tests/test_brush_reveal.py |
| F49 | AI が描く様子の見せ方を本物の筆で描く形にする（2026-12-01） | 入れた | atelier/paint/brush_reveal.py、tests/test_reveal_brush.py |
| F48 | ツールそのもの（線、塗り、消しゴム、動きの軽さ）の質を、市販のペイントソフトに近い水準まで上げる（2026-12-01） | 進めている | atelier/paint/brush.py、atelier/paint/canvas.py、atelier/paint/drawing_assist.py、atelier/bench/paint_quality_bench.py、tests/test_paint_quality.py、docs/knowledge/paint-quality.md |
| F63 | Pro モードの仕上げで「骨組みの比」を直して絵を壊さない（2026-12-01） | 直した | atelier/ai/phases.py、tests/test_phases.py |
| F65 | 直したと言った物を、配る版（main と Release）に入れないまま止めない。指示されたのに直していない物を全部調べて直す（2026-12-01） | 進めている | 全体 |
| F66 | 監査で見つかった穴（持ち越しの数え、アタリの表示、黙って捨てる崩れ、読めない検品、透け・文字・目の色・筋の検品、試験の網、main に無い直しの一覧）を直す（2026-12-01） | 直した（目の色の物差しは、本物の絵の陰で暗くなった目と分けられず、まだ本物の崩れを見つけていない） | atelier/ai/phases.py、atelier/ai/phase_items.py、atelier/qc/picture_flaws.py、atelier/app/window/results_and_progress.py、atelier/app/window/ai_results.py、scripts/run_tests.py、scripts/unmerged_fixes.py、.claude/hooks/test.sh、.github/workflows/atelier-e2e.yml、tests/test_audit_holes.py、tests/test_phases.py、tests/test_thinker.py、tests/test_stall.py、tests/test_record_policy.py、docs/knowledge/picture-flaws.md |
| F67 | Pro モードで目の光が置けずに残る・見失った目を光ありと通す・目の色が読めない不具合を直す（2026-12-02、本物の確かめ 46681410138 から） | 直した | atelier/ai/phase_tools.py、atelier/ai/phases.py、atelier/qc/picture_flaws.py、tests/test_finish_eyes.py |
| F68 | Pro モードで土台を選び直す回数を減らす（サムネイルの頼んだ物で落ちる土台を、土台を選ぶときに落とす。2026-12-02、本物の確かめ 46681410138 から） | 直した | atelier/ai/phases.py、tests/test_finish_base.py、tests/test_atari_first.py |
| F69 | Pro モードで、サムネイルの位置ずれ・画角で落ちて土台探しをやり直すのを、土台を選ぶときに落として防ぐ（2026-12-02、本物の確かめ 46735353281 から） | 直した（0.1.79） |
| F70 | Pro モードで、左右の目の色の違いを直す手が無く残った崩れになるのを直す（2026-12-02） | 直した（0.1.80） |
| F71 | Pro モードで、画面の端の縦の筋を直す手が無く残った崩れになるのを直す（2026-12-02） | 直した（0.1.81） |
| F72 | Pro モードで、頼んでいない物で落ちた土台が同じ物で落ち続けるのを、次の土台で打ち消して減らす（2026-12-02、本物の確かめ 46735353281 から） | 直した（0.1.82） |
| F73 | Company から AtelIer に頼めるようにする（2026-12-02） | 入れた（本物の Company の partners から口を見つけて draw を呼び、頼みが届くことを確かめた。Company から頼んで本物の模型で描き終えるところは確かめていない） | atelier/app/company_link.py、atelier/app/window/company.py、tests/test_company_link.py |
| F74 | スマホから頼む仕組みを AtelIer 単体でも入れ、APK も Release に付ける（2026-12-02） | 入れた（APK は Actions で組む。実機の Android に入れて開くところは確かめていない） | android/、.github/workflows/atelier-e2e.yml、atelier/app/phone_server.py |
| F75 | iPhone でもスマホから頼めるようにする（ホーム画面に入れる形）。AdaptiveAIStudio にも同じ物を入れる（2026-12-02） | AtelIer に入れた（試験とスマホ幅の写しで確かめた。実機の iPhone では確かめていない） | atelier/app/phone_page.py、atelier/app/phone_server.py、atelier/assets/phone/、tests/test_phone_request.py |
| F76 | AtelIer のアイコンを作り直す（前のアイコンは CharacterDesigner の物）。もっとお洒落に。絵画の道具を組み合わせ、AtelIer で描く。土台はペンキをぶちまけたアートで色を多く、字は黒い帯に italiana（2026-12-02） | 入れた（PC は 6-11、スマホは 5-11 の元の色。512・128・48・16 画素で見た。Windows の実機のタスクバーとスマホの実機では見ていない） | tools/icon/draw_tools.py、tools/icon/atelier_icon.py、atelier/ai/icon/app.png、atelier/ai/icon/mobile.png、atelier/assets/phone/、android/app/src/main/res/mipmap-*/、library/feedback/icon/2026-12-02/splash/ |
| F77 | サムネイルの段階の検品で落としまくって進めない。改悪（2026-12-02） | 直した（頼みの一部かを判断できなかった物と、種を替えても 3 枚続けて描かれた物では、土台を落とさない。直しを外した試験は終わらずに止まり、直すと通る。本物の模型では確かめていない） （AI モードと 2 段で描く形も同じに直した） | atelier/ai/phases.py、atelier/ai/engine.py、atelier/ai/two_stage.py、atelier/qc/request_check.py、tests/test_finish_base.py、tests/test_request_belong.py |
| F78 | 0.1.85 でもサムネイルから進まない（2026-12-02） | 直した（サムネイルと土台の描き直しは、崩れが続けて減らなくなったら止めて先へ進む。やり直しても通した物を忘れない。直しを外すと試験が落ち、直すと通る。本物の模型では確かめていない） | atelier/ai/phases.py、tests/test_atari_first.py、tests/test_finish_base.py |
| F79 | AtelIer の改悪。今ある問題を全て直して（2026-12-02） | 進めている（頼んでいない物の数え落とし2件を戻した: 判断できなかった物を全部通す門と、土台で2枚続けて描かれた物を通す extra_ok。試験で修正前は落ち・修正後は通ることを確かめた。開いたままの PR #106（兜の騎士の人数と土台の検品の範囲）は別の作業の分として残し、物の重複・架空の物の検品は設計の確認が要るため未着手のまま） | atelier/ai/phases.py、atelier/qc/request_check.py、atelier/ai/engine.py、tests/test_finish_base.py、tests/test_request_belong.py |
| F80 | 0.1.93 でもサムネイルとアタリを行き来して完成しない。改悪した所を直す（2026-12-02） | 直した（0.1.94: 土台の検品を手・足・顔だけに戻す、兜の騎士を 1 人と数える、アタリから戻る見張りを 1 つにする。未リリース（PR #107）: 担当 4 本の直し 26 件。偽の描き手の試験で確かめた。本物の模型では確かめていない） | atelier/ai/phases.py、atelier/qc/request_check.py、tests/test_atari_first.py、tests/test_thumb_loop.py、tests/test_phase_restart.py |
| F81 | バグを全部調べて全部直す。1 か所に 1 本の担当を着ける（2026-12-02） | 直している（担当 4 本の 26 件は PR #107。残りの 7 区分は探して直している途中） | tests/test_qc_thresholds.py、tests/test_finish_guard.py ほか |
| F82 | メニューを直す。拡張機能を整える（2026-12-02） | 直している（メニューの全部の項目と拡張 6 つを動かして調べ、1 か所 1 本の担当が直している途中） | atelier/app/main_window.py、atelier/extensions.py、atelier/bundled/ |
| F86 | 筆で描き込む様子を見せるのは Pro モードだけにする。AI モード・加工・修正は、生成した結果を筆を通さずにそのまま表示する（2026-12-05） | 直した（0.1.132。偽の模型と画面の無い窓の試験で確かめた。本物の模型と本物の窓の写しでは確かめていない） | atelier/app/window/results_and_progress.py（_pro_drawing、put_result、show_preview、place）、atelier/app/window/jobs.py、atelier/app/window/canvas_menu.py、atelier/app/window/modes_and_logos.py、atelier/ai/fix_menu.py、tests/test_reveal_pro_only.py |
| F87 | Pro モードの最初に描く工程は「ラフ画」と呼ぶ。アタリを描かせ、描いている間にキャンバスへ筆で描かれていくようにする。ラフ画・アタリ・線画・塗りをそれぞれ新規レイヤーに描き、下のレイヤーは透かす。線画の前にレイヤーを白で塗らない（2026-12-05） | 直している（claude/FIX-atari-layers-20261205） |
| F87 | AI モードは一発で表示する。筆や途中の様子を魅せるのは Pro モードだけで、ほかは普通の生成 AI として結果をそのまま出す（同じ指示が何回も出ている）（2026-12-05） | 直した（未リリース。途中の絵をキャンバスにもポップアップにも出さない、手と指の検品の 2 度測りを外す。描き方は今までのまま。偽の描き手と画面の無い窓の試験で確かめた。本物の模型では確かめていない） | atelier/app/window/results_and_progress.py（show_preview）、atelier/ai/omakase.py（Omakase.run、paint_once、draw、_default_check）、atelier/ai/engine.py（_draw）、tests/test_ai_mode_oneshot.py、tests/test_reveal_pro_only.py |
| F88 | 「新規」で全く違う絵を頼んだら、前の絵に重ねずに白紙から描く。描けなかった回は前の絵に戻す（2026-12-05） | 直した（偽の模型と画面の無い窓の試験と窓の写しで確かめた。本物の模型では確かめていない） | atelier/app/window/files.py（blank_for_new_drawing、back_from_blank）、atelier/app/window/ai_drawing.py の _start_job、atelier/app/window/results_and_progress.py の stop と _fail、atelier/app/window/ai_results.py の _finish、tests/test_new_draw_blank.py |
| F89 | AI モードで「新規」に描くと、キャンバスは白紙のまま進みだけを出し、仕上がった絵を 1 回で置く（F87 と F88 を合わせた動き）（2026-12-05） | 直した（未リリース。偽の模型と画面の無い窓の試験で、描いている間に重ね絵が無く画面が白紙のままで、描き終えたら元に戻すの手が 1 つだけ増えることを確かめた。本物の模型では確かめていない） | tests/test_new_draw_blank.py、tests/test_brush_reveal.py |
| F90 | Pro モードで描いている様子（筆）と描いた絵が出るように、全部の版を見直して直す（2026-12-05） | 直している（窓の側: 崩れが残って終わった回の絵を一番上に置いて筆で見せる、工程のレイヤーを足すときに結果の筆を打ち切らない、ノイズの多い途中の絵の運びの後ろに工程の絵を溜めない。偽の模型と画面の無い窓の試験で確かめた。本物の模型と本物の窓の写しでは確かめていない） | atelier/app/window/ai_results.py（on_one、show_final、_put_phases）、atelier/app/window/results_and_progress.py（place）、atelier/paint/brush_reveal.py（Player.show）、tests/test_pro_undone_reveal.py |
| F91 | Pro モードは、指定が無ければ次の画材と順で、工程ごとの新しいレイヤーに描き、描く所を筆で見せる。ラフ画は鉛筆、アタリは色鉛筆（線を引く・パースを引く）、線画は細いペン、清書は G ペン。清書は線画のあとの工程。頼みに画材の指定があればそちらで描く（2026-12-05。前からの指示で、一覧に書いていなかった） | 直した（0.1.138） | `atelier/ai/phases.py`、`atelier/paint/pro_layers.py`、`atelier/paint/brush_reveal.py`、`atelier/app/window/results_and_progress.py` |
| F92 | 同じことを何度も言わせない。「新規」で白紙から描く直しで入った改悪（前の絵へ戻ったときに作業の鍵が外れて描いた線が残らない、再開で白紙にしない、Pro モードで絵が出る前に止めると白紙が残る、選ぶ窓をほかの作業で片付けると白紙が残る）を直す（2026-12-05） | 直した（0.1.134。偽の模型と画面の無い窓の試験と窓の写しで確かめた。本物の模型では確かめていない） | atelier/app/window/files.py（new_blank、blank_for_new_drawing、resume_paused）、atelier/app/window/results_and_progress.py の stop、atelier/app/window/ai_results.py（_put_stopped_phases、_work_layer_shown、_dismiss_pick）、tests/test_new_draw_blank.py |
| F93 | 前の版で出来ていたのに消した・壊した物（Pro モードのラフ画・アタリを描いて見せる、画材、清書、筆、レイヤー）を、前の版のコードを見て戻す（2026-12-05） | 戻した（0.1.138）。戻した物: ラフ画・アタリ・線画・清書を工程ごとのレイヤーに筆で見せる形（F91）、確かめる窓のアタリの絵、進みのポップアップの縮小図（筆が描き終えた工程の絵）、ラフ画を模型がラフの画材（既定は鉛筆、頼みの画材の指定が勝つ）で描き重ねる形、線画の細いペン（ペンなぞり・線の暗さの戻し・ink_levels）と清書の G ペンの描き重ねを門に通さずに採る形、仕上げの直しを採るたびに筆で見せる形、一時停止から再開したときの工程のレイヤー、変化の薄い工程の筆、むらのある紙の線のレイヤー。戻さなかった物: ラフ画の描き直しの輪（時間を使うのでやめた）、拡散の途中のノイズの絵を筆で見せる形、清書の線を色の上に乗せる形、Pro モード以外で筆を見せる形、デバッグの重ね表示、清書の線の強弱（weight_lines）を門なしで毎回掛ける形（線が太って荒れた）、白紙からラフの言葉だけでラフ画を描く形（灰色の紙と別の構図になった） | atelier/ai/phases.py（SHOW_FROM、NO_PREVIEW、clean_lines）、atelier/app/window/results_and_progress.py、atelier/paint/brush_reveal.py、atelier/paint/pro_layers.py、atelier/app/window/ai_results.py、atelier/app/window/files.py |
| F97 | ラフ画とアタリを正しく描く。ラフ画は鉛筆のラフにし、出来上がった絵の線の抜き出しにしない。アタリは色鉛筆で引く骨組みの線とパースの線にし、部位の輪郭の色分けにも点々にもしない（2026-12-06） | 直した（0.1.138。偽の描き手の試験と、手元の本物の土台 2 枚に目で打った体の点で描いて確かめた。本物の体の点の模型と本物の窓では確かめていない。窓の筆の動きは前の絵と区切りの絵の差から作っていて、線を 1 本ずつなぞる形は次の版で直す） | atelier/ai/body_frame.py、atelier/ai/rough_blocks.py、atelier/ai/rough_forms.py、atelier/ai/rough_strokes.py、atelier/ai/atari_strokes.py、atelier/ai/stroke_shapes.py、atelier/paint/stroke_render.py、atelier/ai/atari_guides.py（regions_of、measure_perspective）、atelier/ai/phases.py（base_points、stroke_frame、d_thumbs、d_atari、show_phase、save_img）、tests/test_rough_atari_strokes.py、atelier/app/window/results_and_progress.py |
| F99 | 利用者の打った文から語を拾って止める言語フィルターを外す。止めるのは、絵の模型に渡す言葉が子どもを性的に描く言葉のときだけにする（2026-12-06） | 直した（0.1.137。判定は、訳したあとの絵の模型に渡る英語だけを見る。一覧の日本語の語は、1 語として立っているときだけ一覧の英語の語に訳す。本物の経路で、普通の頼み 23 件は止まらず、一覧から組んだ止めるはずの頼み 332 件は全部止まった） | atelier/words/child_safety.py、atelier/words/japanese_terms.py、atelier/ai/engine.py、atelier/ai/omakase.py、atelier/ai/two_stage.py、atelier/ai/restyle.py、tests/test_model_words_check.py |
| F94 | Pro モードの描く様子を、筆がなぞった所に出来上がった絵が現れる作りから、本当に描く形に直す。線は 1 本ずつ描き、まとめて描かない。人の手に出来ない動きをしない。塗りは 1 色ずつにする。色鉛筆は色鉛筆として使い、道具（鉛筆・色鉛筆・細いペン・G ペン・筆）を正しく使う。筆先を画面に出す。線をなぞるときに周りの色を出さない（2026-12-05） | 直している（道具と、手本から道具の操作を作る所まで。窓への組み込みは次の担当。試験 tests/test_pro_draw_with_tools.py） | atelier/paint/brush_reveal.py、atelier/paint/stroke_marks.py、atelier/paint/stroke_paths.py、atelier/paint/tool_motion.py、atelier/paint/brush_tip.py、atelier/paint/pro_layers.py、atelier/app/window/results_and_progress.py、tests/ |
| F94 | Pro モードの描く様子を、筆がなぞった所に出来上がった絵が現れる作りから、本当に描く形に直す。線は 1 本ずつ描き、まとめて描かない。人の手に出来ない動きをしない。塗りは 1 色ずつにする。色鉛筆は色鉛筆として使い、道具（鉛筆・色鉛筆・細いペン・G ペン・筆）を正しく使う。筆先を画面に出す。線をなぞるときに周りの色を出さない（2026-12-05） | 直している（道具と、手本から道具の操作を作る所と、窓への組み込みまで。窓の Pro モードは工程の絵を手本にして道具で描き、模型の絵を見える所に出さない。試験 tests/test_pro_draw_with_tools.py。本物の大きさの塗りは遅く、利用者の確かめはまだ） | atelier/paint/tool_queue.py、atelier/paint/tool_player.py、atelier/paint/brush_reveal.py、atelier/paint/stroke_marks.py、atelier/paint/stroke_paths.py、atelier/paint/tool_motion.py、atelier/paint/brush_tip.py、atelier/paint/pro_layers.py、atelier/app/window/results_and_progress.py、tests/ |
| F95 | 指示した設計になっているかを見直し、指示と違う設計を全部直す（2026-12-06） | 見直している（Pro モードの描き方から照らし、違う所を帳簿に載せて直す） | docs/reports/bugs.md、atelier/paint/brush_reveal.py、atelier/ai/phases.py |
| F96 | Pro モードは、出来上がった絵をのぞかせる窓ではなく、アプリの道具（鉛筆・色鉛筆・細いペン・G ペン・筆）を使って描かせる。指示に沿わない作りを指示どおりに直す（2026-12-06） | 直している（F94 と同じ。窓への組み込みまで入れた） | atelier/paint/tool_queue.py、atelier/paint/brush_reveal.py、atelier/paint/brush.py、atelier/app/window/results_and_progress.py |
| F97 | Pro と Plus の全工程を設計どおりに完成させる。Pro はラフ画（鉛筆）→アタリ（色鉛筆）→線画（細いペン）→清書（G ペン）→塗り→仕上げを道具で 1 本ずつ別レイヤーに描く（2026-12-11） | Pro の工程を道具で描く経路を窓に配線した。Plus の未完成の工程と 42 分の時間合わせは未着手 |
| F98 | 評価の段階を増やす。好き・いまいちに、嫌い・不快を足し、好みとは別に「壊れてる」の印を一緒に付けられるようにする（2026-12-12） | 入れた（一覧の表示、右クリック、チャットの言葉、好みの集計、試験） | atelier/files/library.py、atelier/panels/library_panel.py、atelier/agent/commands.py、tests/test_rating_levels.py |
| F100 | 評価を全部、絵文字のスタンプ形式にする。一覧では絵の隅に小さなスタンプを重ね、意味はツールチップで出し、場所を取らない（2026-12-12） | 入れた（一覧のスタンプ、ツールチップ、右クリック、選んだ時だけのスタンプの帯、試験） | atelier/panels/library_panel.py、tests/test_rating_levels.py |
| F100 | ラフ画を速くし、線画に近い設計図にする。線画より荒くてよいが、人形・中心の線・ごみの線は描かない（2026-12-12） | 入れた（輪郭からの鉛筆の線、筆の運びを速く、試験） | atelier/ai/rough_strokes.py、atelier/ai/phases.py、atelier/paint/stroke_render.py、tests/test_rough_outline.py |
| F101 | ライブラリーの欄から好みのタブと設定を外す。好みは裏で読み取り設定の窓で見る。作品の右クリックからキャラクターとして登録する。フォルダなどの設定は見出しの歯車から設定の「保存」へ飛ばす（2026-12-12） | 入れた（好みのタブを外し設定の「好み」へ、右クリックの登録・名前を直す・登録を外す、歯車、試験） | atelier/panels/library_panel.py、atelier/panels/library_folders.py、atelier/app/settings.py、atelier/ai/references.py、tests/test_library_panel_settings.py |
| F99 | アタリは、ラフ画に計算した正しい情報（頭の丸と十字、肩と腰の線、関節の位置、パースの線）だけを足す工程にし、当て推量の線を描かず、短い時間で終える（2026-12-12） | 入れた（測った線だけにした、頭と肩を絵から測る、4.8 秒から 1.8 秒、試験） | atelier/ai/atari_strokes.py、atelier/ai/atari_guides.py、tests/test_atari_measured.py |
| F102 | 作品の右クリックのメニューを縦に短くする。評価のスタンプを横 1 列のボタンに並べ、名前はツールチップに出す（2026-12-12） | 入れた（横 1 列のスタンプ、左右のキーで選ぶ、重なっていた「評価を外す」の行を外す、試験。メニューの高さ 353 px から 247 px） | atelier/panels/library_panel.py、tests/test_rating_levels.py |
| F102 | Plus の色塗りで、塗るための枠線を引くところを見せない。枠線を引く時間も掛けない（Pro はそのまま）（2026-12-12） | 入れた（枠線の筆を外し、中を埋める筆が縁まで置く、試験） | atelier/paint/plus_reveal.py、tests/test_plus_path_replay.py |
| F102 | Plus の塗りの結果で、境目が線のように残り、塗り残しが見えるのを直す。人が描いたとしても残さない（2026-12-12） | 入れた（固有色を面ごとに測り、境目のぼけの画素を隣の面の色で塗る、試験。手本で境目の帯 971 画素 → 0） | atelier/ai/light_steps.py、tests/test_plus_fill_gaps.py |
| F103 | Pro モードで AI が描いている間、キャンバスに筆の印（道具の先の丸と柄）を出さない。線はそのまま描く（Plus は別の経路なのでそのまま）（2026-12-12） | 入れた（道具の先を出さない、試験） | atelier/paint/tool_player.py、tests/test_pro_draw_with_tools.py |
| F103 | 清書の G ペンの質を上げる。太くするだけで汚く見えるので、入り抜き・くっきりした縁・迷いの無い線・外の輪郭は太く中の線は細く、にする（2026-12-12） | 入れた（線画の道のならし、太さの 3 段、離れた端の入り抜き、試験） | atelier/ai/scene_strokes.py、tests/test_gpen_clean_quality.py |
| F103 | Pro モードの塗りは、塗り上がりではなく塗り方が汚い。Plus の方が人が塗っている感じがするので、Pro の色の工程を Plus の塗り方（色ごと・広い所から・形に沿って・その色を整えてから次へ）にそろえる（Plus は変えない）（2026-12-12） | 入れた（Plus の計画で筆の通り道を作り、色ごとに整えてから次の色へ、試験） | atelier/paint/fill_plan.py、atelier/paint/fill_ops.py、atelier/paint/tool_player.py、tests/test_pro_paint_order.py |
| F103 | AI が人の絵師のように線のストロークで描く動画の水準に、Pro と Plus の描き方を近づける。髪の描き方（毛の流れ・毛束・毛先の入り抜き・髪の線と塗り）と目の描き方（輪郭・瞳・ハイライト・まつ毛・描き順）を中心にする（2026-12-12） | 一部（髪の線を根元から毛先へ引き、毛束の先を尖らせる。描く過程の模型のコマを道具の工程にする入口。目と髪の塗り、髪の流れの線は未実装） | atelier/ai/hair_strokes.py、atelier/ai/scene_strokes.py、atelier/ai/process_frames.py、tests/test_hair_strokes.py、tests/test_process_frames.py |
| F103 | Pro と Plus の道具の再生で、ペンの線の伸び方がカクカクしているので、なめらかにする。描き上がる絵の画素は変えず、動きの見せ方だけを直す（2026-12-12） | 入れた（タイマーを PreciseTimer に、ToolPlayer のコマの秒を均して跳びを分ける、試験）。Windows の実機では見ていない | atelier/paint/tool_player.py、atelier/paint/brush_reveal.py、tests/test_tool_player_smooth_frames.py |
| F103 | AI が人の絵師のように線のストロークで描く動画の水準に、Pro と Plus の描き方を近づける。髪の描き方（毛の流れ・毛束・毛先の入り抜き・髪の線と塗り）と目の描き方（輪郭・瞳・ハイライト・まつ毛・描き順）を中心にする（2026-12-12） | 一部（髪の線を根元から毛先へ引き、毛束の先を尖らせる。目は上まぶたを太く・まつ毛を束で・下まぶたを細く引き、白目 → 瞳 → 瞳孔 → 下の光 → ハイライトの順に塗る（目が読めない絵は前のまま）。描く過程の模型のコマを道具の工程にする入口。髪の塗り、髪の流れの線は未実装） | atelier/ai/hair_strokes.py、atelier/ai/eye_strokes.py、tests/test_eye_strokes.py、atelier/ai/scene_strokes.py、atelier/ai/process_frames.py、tests/test_hair_strokes.py、tests/test_process_frames.py |
| F105 | Pro の線画と清書が「ナメクジが描いた絵」なので、人の線画のように物の形の輪郭と部位の境を迷いの無い長い線で引く（真っ直ぐな縁は真っ直ぐ、曲がる所はなめらかな弧、色の段の雫と小さな輪は描かない）。内側の線（髪の流れ、しわ、鎧の継ぎ目、装飾、指）は減らさずしっかり描き、線画は 1 本ずつ時間をかけて引く速さにする（2026-12-12） | 一部（波打ちを 38〜40% 減らし、照りと色の塊の小さな輪を捨て（trench は目の輪を残して 7 → 8）、線の数を 6〜18% 増やし、線画・清書の再生を約 2.1 倍の時間にした。鎧の照りの塊の縁をなぞる線と、目や穴の小さな輪はまだ残る。Windows の実機の窓では見ていない） | atelier/ai/trace_lines.py、atelier/paint/tool_player.py、atelier/paint/stroke_render.py、atelier/app/window/results_and_progress.py、tests/test_trace_lines.py、tests/test_careful_line_pace.py |
| F104 | Pro と Plus の描く様子の再生で、細かい所を描いたり塗ったりしているときは分かりづらいので、ある程度の枠と筆の大きさを二重で見せる（全体の絵の上の枠と筆の大きさの円、隅の拡大の小窓。太い筆・広い塗りでは出さない。筆の印は戻さない）（2026-12-12） | 入れた（offscreen の本物の窓の写しで確かめた。Windows の実機では見ていない） | atelier/paint/detail_inset.py、atelier/paint/canvas.py、atelier/paint/tool_player.py、atelier/paint/brush_reveal.py、tests/test_detail_inset.py |
| F103 | ラフ画、アタリ、線画、清書、塗りの各工程の精度を上げる。まず工程ごとの精度を同じ物差しで測る台を作り、Pro と Plus を偽の模型で実寸の人物の絵 3 枚で流して点を出し、前回と比べて下がった所を示し、main の数字を docs/knowledge/ に残す（2026-12-12） | 入れた（測る台。アプリのコードは変えない） | tools/phase_accuracy.py、docs/knowledge/phase-accuracy.md、docs/knowledge/phase-accuracy.json |
| F103 | Pro と Plus の線画が落書きでラフの水準なので、ラフ画を元に形の正しい 1 本の線で描き直す（ガタつき・二重線・切れ・はみ出し・毛羽を残さない）。清書は線画の太さを上げただけの線にせず、G ペンの入り抜きと強弱を付ける（2026-12-12） | 一部（線画の線をつなぎ・2 本目を切り・毛羽を落とし・スプラインで合わせ直す。清書の太さの段を広げ、重なりの所を太らせる、試験。影や塊の形の線はまだ残る） | atelier/ai/trace_lines.py、atelier/ai/scene_strokes.py、tests/test_trace_lines.py、tests/test_gpen_clean_quality.py |
| F106 | ラフ画は鉛筆画にする。鉛筆だけで絵を全部描く水準で、外形だけでなく形の全体と内側の形・物ごとの面・斜線と塗り込みの明暗を、当たり・大きい形・細部・調子の順に筆圧を上げながら重ね、手本を灰色にした明暗の配置と大まかに合わせる（2026-12-12） | 入れた（明暗の相関 0.14〜0.75 → 0.87〜0.99。顔の細部と斜線の境目の崩れが残る） | atelier/ai/rough_strokes.py、atelier/ai/phases.py、atelier/paint/stroke_render.py、tests/test_rough_pencil_drawing.py、docs/knowledge/tech/rough-pencil.md |
| F105 | 描いた直後しか描いていたレイヤーを見られず、ライブラリーに入るとただの画像ファイルになるので、ほかのペイントソフトのようにレイヤーもまとめて管理する（Pro と Plus の工程、赤ペン、利用者が描いたレイヤーを作業ファイルに残し、ライブラリーから開くと名前・表示・順番・不透明度ごと戻す。絵だけの前の項目も開ける）（2026-12-12） | 入れた（offscreen の本物の窓の写しで確かめた。Windows の実機では見ていない） | atelier/files/project_file.py、atelier/files/library.py、atelier/app/window/history.py、atelier/panels/library_panel.py、atelier/files/storage.py、tests/test_library_layers.py |
| F106 | Pro と Plus の塗り（下塗りを含む）のレイヤーは、影・明暗・ハイライトを外しても塗りとして完成させる。物ごとの固有色で、穴も抜けも無く塗り上げ、陰影の色を塗りに入れない。影・明暗・ハイライトは塗りの上に重ねて合成を手本に近づける（2026-12-12） | 一部（固有色の塗りと、影・明暗の手本の分け方、試験。鎧の金属・淡い肌と白い服・濃い色の影は、色だけでは物を分けきれない。Windows の実機と実寸の道具の描画では見ていない） | atelier/ai/light_steps.py、atelier/paint/pro_layers.py、atelier/paint/tool_player.py、atelier/app/window/pro_tool_draw.py、tests/test_shade_layers.py |
| F107 | AtelIer Dev の中身を実装する。Dev がオンのときだけ「描画モデル（Dev）」を出し、選択範囲とレイヤーを示して次の一筆を提案させ、採用したときだけ照らしてから既存の筆で一筆を足す（元に戻すで戻せる）。描画モデルが無ければ言語モデルによる補助で提案だけを受け、どちらも無ければ原因を出す。#328 の作画ログを「記録を開始」のあとだけ書く（2026-12-13） | 一部（Linux の offscreen の本物の窓と、命令で動かす試験の台本で確かめた。本物の描画モデルは無く、実イラストの比較・Windows は見ていない） | atelier/app/window/dev_entry.py、atelier/dev/、tests/test_dev_draw_model.py |
| F109 | AI が描いている間の進みのポップアップが、細かい所の拡大の小窓に重なっていたので、重ならないようにする。小窓は右下・左下・右上・左上の順に、ポップアップにも描いている所にもかからない隅へ置き、筆が動いたときとポップアップが出た・動いたときに置き直す（2026-12-13） | 入れた（offscreen の本物の窓の写しで確かめた。Windows の実機では見ていない） | atelier/paint/detail_inset.py、atelier/ui/popup.py、tests/test_popup_inset_overlap.py |
| F110 | アプリをアンインストールしないと新しい版をインストールできないので、上書きで入れられるようにし、データと設定（スマホの接続情報を含む）を残す（2026-12-13） | 一部（APK の署名の鍵を Actions から Gradle に渡し、前の Release と証明書を比べる手順を足した。鍵の secrets は利用者が入れるまで無く、それまでは上から入れられない。Windows の Setup.exe の上書きは Actions で通っている。実機では見ていない）。スマホの接続情報は、署名が変わって入れ直しになっても、同じ Wi-Fi の PC を探してつなぎ直す形にした（B-427、F120 の mDNS の口を使う。実機では見ていない） | .github/workflows/atelier-e2e.yml、scripts/apk_signer.py、tests/test_workflows.py、tests/test_keepsettings.py |
| F110 | 既存のキャラクター・作品・製品・建物などの固有名詞からでも絵が描けるようにする。名前は英語の正式な名前（作品名つき）のまま絵の模型へ渡し、知らない模型に備えて見た目の説明で補い、利用者が名前と説明を登録できるようにする。描く前に言葉の模型が調べ物をし（ウェブ）、説明の文と参考の絵を資料として集めて描く（2026-12-13） | 一部（名前を残す訳・登録・ウィキペディアの調べ物・資料の保存と試験。本物の言葉の模型と、つながったウィキペディアの答え、Windows の実機では見ていない） | atelier/words/proper_names.py、atelier/words/research.py、atelier/words/dictionary.py、atelier/words/japanese_terms.py、atelier/ai/engine.py、atelier/panels/word_panel.py、atelier/app/window/ai_results.py、tests/test_proper_names.py |
| F120 | スマホから頼むを、同じ Wi-Fi ならワンボタンでつながるようにする。メニュー 1 つで受け口が立って QR が大きく出て、スマホのカメラで読めば開く。一度つないだスマホは次から開くだけでつながる（合言葉を端末に覚え、ホーム画面のアイコンから開く。PC の名前 atelier-xxxx.local で開き直し、IP が変わっても見つける）。起動したときに自動で立てるかを選べ（既定は前につないだ人だけ）、同じ Wi-Fi の中だけで受け、合言葉の取り消しを置く。合言葉・番号・つないだスマホは利用者のデータの置き場の phone.json に残し、アンインストールと入れ直しのあとも同じ合言葉でつながる（変わるのは取り消したときだけ）（2026-12-13） | 入れた（offscreen の本物の窓の写しと、Playwright のスマホの大きさの写しで確かめた。実機の iPhone・Android、Windows の mDNS、.local の開き直しは見ていない）。2026-12-20 に B-427 で、同じ mDNS の口が DNS-SD でも受け口を知らせ、スマホアプリが NsdManager で探して自動でつなぎ直すようにした（合言葉が無いときは PC で「つなぐ」を押す。実機では見ていない） | atelier/app/phone_link.py、atelier/app/phone_server.py、atelier/app/phone_page.py、atelier/app/window/phone.py、android/app/src/main/java/jp/maguro/atelier/remote/PcFinder.java、android/app/src/main/java/jp/maguro/atelier/remote/PcLink.java、tests/test_phone_request.py、tests/test_remote_carryover.py |
| F108 | ブラシの特徴を確り実装する。水彩用のブラシで色が重なって濃くなる・透明度を持たせ、各ブラシの役目を分け、有用性と特色（そのブラシにしか出せない描き味）を出す（2026-12-13） | 入れた（offscreen で各ブラシの線を描いた見本と、試験で確かめた。Windows の実機と、人の手のペンタブレットでは見ていない） | atelier/paint/brush.py、atelier/paint/canvas.py、atelier/app/main_window.py、docs/knowledge/tech/brush-media.md、tests/test_brush_media.py |
| F109 | 色を馴染ませるツールも用意する（2026-12-13） | 入れた（ブラシの欄の「馴染ませ」。人の入力・draw_stroke・AI の道具の経路で、境目の色の差が 464 から 37 前後になることを試験で確かめた。Pro・Plus の工程が自動で選ぶ配線は無い。Windows の実機では見ていない） | atelier/paint/brush.py、atelier/paint/canvas.py、atelier/paint/tool_ops.py、atelier/paint/tool_motion.py、tests/test_brush_media.py |
| F121 | Pro の線画はペンだけなので細部まで描き込まず、浮いた時間を清書以降に回す。ただし線を減らしすぎず、何の絵か一目で分かる情報量（顔の目鼻口、髪の大きな流れ、服の形と大きいしわ、手と指、持ち物、背景の物の形）は線画にも残し、清書は線画をなぞるだけで終わらせず何を描いた絵か分かる線の量にする（2026-12-13） | 入れた（実寸の騎士・狐の子・立った人物の 3 枚で、清書を線画まで流して数えた。窓で最後まで描く実寸の 1 回は 28 分で終わらず、見ていない。Windows の実機では見ていない） | atelier/ai/phases.py、atelier/ai/trace_lines.py、atelier/paint/tool_player.py、tests/test_trace_lines.py、tests/test_careful_line_pace.py |
| F122 | 清書は全部の線を太くせず、輪郭と手前の物は G ペンで太く、顔の中・髪の流れ・服のしわ・細かい所は細いペンで細く引く。1 つの工程で 2 つの道具を使えるようにし、細いペンで短い線も足して再現率を上げる（2026-12-13） | 入れた（library の 3 枚を元の大きさで清書まで流して測った。窓の全工程の実時間と Windows は見ていない） | atelier/ai/scene_strokes.py、atelier/paint/pro_layers.py、atelier/app/window/pro_tool_draw.py、tests/test_clean_ink_tools.py |
| F123 | Pro の色の工程の筆の運びを効率よくする。細かいストロークを積み上げて合わせず、大きい筆で大きく塗ってから残りや行き過ぎた所だけを少ない手数で直す（10 を 1×10 ではなく 5×2、9+1、11 に 1 修正）。色の量も同じ考え方にする（2026-12-13） | 入れた（256×384 の試しの絵を窓で塗り、ストロークは工程ごとに 191→125、171→38、311→94、145→13、867→104、手本との差 8 超えは前と同じ。実寸と Windows の実機では見ていない） | atelier/paint/human_paint.py、tests/test_pro_paint_few_strokes.py、tests/test_pro_paint_keeps_lines.py |
| F124 | Pro の線画・清書の線の質を上げる。入り抜きのある線、輪郭は太く内側は細い強弱、途切れや震えの無い長いストローク、顔・目・髪の流れが手本どおり、余計な線やノイズが無いこと。描いた物を消す処理は入れない。模型が描いた実寸の人物の絵で前と後を確かめる（2026-12-13） | 一部入れた（入り抜き・線画の強弱・途切れ。実寸の剣士の絵 2 体を元の大きさで流して測った。眉と目、外の輪郭の一様な太さはまだ。窓と Windows の実機では見ていない） | atelier/ai/scene_strokes.py、atelier/ai/trace_lines.py、tests/test_line_appeal.py |
| F125 | Pro の塗り（flat_color）を元の解像度で面を分け、縁を滑らかにし、目・口・指・靴の模様が残るように直す。大きく塗ってから小さく直す方針は守る（2026-12-13） | 入れた（実寸の剣士 2 枚と tee4k で前と後を測った。顔の手本と違う画素は 9.3%→4.7%、16.3%→7.8%、17.4%→7.9%。影・明暗・ハイライトの工程は変えていない。窓と Windows の実機では見ていない） | atelier/ai/scene_strokes.py、tests/test_pro_flat_color_quality.py |
| F125 | Pro の線画・清書とラフで顔の線を直す。眉が前髪の縁に重なる所で切れない、目の形（上まぶたの線、瞳、ハイライトの抜き）が線になる、ラフでも横顔の目と正面の眉が線になる。test_pro_line_layers の目の二重線も直す。描いた線を消す処理は入れない（2026-12-13） | 入れた（剣士の正面と横を元の大きさで流して測り、顔を 3 倍で並べて見た。窓と Windows の実機では見ていない） | atelier/ai/trace_lines.py、atelier/ai/eye_strokes.py、atelier/ai/rough_strokes.py、tests/test_face_lines.py |
| F125 | Pro の清書で、外の輪郭の G ペンを人の G ペンの線にする。筆圧の強弱（曲がり角や重なりの手前で太く、伸びる所で細く）、入りと抜き、影になる側を太く。手本の線との一致を下げず、線を消す処理を入れない（2026-12-13） | 入れた（実寸の剣士の絵 2 体を元の大きさで流し、外の輪郭の太さの 90 分位 ÷ 10 分位 1.41→2.50・2.24、再現率 0.977→0.978・0.977。窓と Windows の実機では見ていない） | atelier/ai/scene_strokes.py、atelier/ai/phases.py、tests/test_line_appeal.py |
| F126 | Pro の仕上げの工程で、それまでの工程で手本から崩れた所（顔・目・指・縁）を手本に寄せて直す。仕上げのあとで手本との違いが減ることを実寸の絵で測って試験に足す（2026-12-14） | 入れた（tests/fixtures の 2 枚を元の大きさで、塗りから手本との差 30 超えが swordswoman 1.16%→0.00%、yukionna 5.21%→0.15%。本物の Pro の流れで 0.08%→0.01%（0.1.327 の土台では 3.59%→0.15%）。窓と Windows の実機では見ていない） | atelier/ai/reference_restore.py、atelier/ai/phases.py、tests/test_pro_detail_restore.py |
| F127 | Pro の線画・清書の質を直す。白い肌の剣士で eye_strokes.find が目を読む、目のハイライトを線にする、横顔の清書で目の線が切れない、前髪の先と手の小さな曲がりにインクだまりを作らない。速さ（PRO_SPEED）には触らない（2026-12-15） | 一部（剣士の 2 枚を元の大きさで流して測り、顔と髪の先を拡大して見た。剣士の正面の目は読めるが、形が手本の縁に合わない（0.42・0.47）ので線画・清書はなぞった線のままにした（一致を下げないため）。設定画の全体（3 人並び）と横顔の目は読めない。ハイライトは剣士に粒が無く、合成の顔でだけ確かめた。窓と Windows の実機では見ていない） | atelier/ai/eye_strokes.py、atelier/ai/scene_strokes.py、atelier/ai/trace_lines.py、atelier/ai/rough_strokes.py、tests/test_eye_strokes.py、tests/test_clean_ink_tools.py |
| F131 | Plus の工程が全然細分化されていないので、Pro と同じ人の描き方の工程（下描き・線・塗り・影・ハイライト・仕上げなど）に分け、工程ごとに別のレイヤーに描き、工程ごとに確かめ、「工程 i/N 名前」を出す。Plus は Pro より速い順を守る（2026-12-15） | 入れた（Pro の設計の表の 9 工程・段ごとの確かめ・N を初めに数える、試験。窓の筆の再生の秒と Windows の実機では見ていない） | atelier/ai/plus_pipeline.py、atelier/ai/light_steps.py、atelier/ai/engine.py、tests/test_plus_phase_split.py |
| F128 | 画材の種類を増やす（2026-12-15） | 入れた（鉛筆（H）・木炭・パステル・筆ペン・練り消し。試験の絵で重ね方の数字を測り、offscreen で描いた絵を拡大して見た。窓と Windows の実機では見ていない） | atelier/paint/brush.py、atelier/paint/canvas.py、atelier/ai/phases.py、tests/test_brush_more_media.py |
| F132 | Pro の線画から影・明暗・トーンの線（ペンの斜線）が無くなったのを戻す（2026-12-15） | 入れた（0.1.270 で外した線画の影の斜線 ink_shadow を線画の工程にだけ戻した。実寸の剣士の絵で 0.1.269 は 78 本 5004 画素、main は 0、直した後 80 本 6622 画素。清書には載せない。窓と Windows の実機では見ていない） | atelier/ai/ink_shadow.py、atelier/ai/phases.py、tests/test_pro_ink_shadow.py、tests/test_shade_layers.py |
| F133 | Pro の下塗りが超高速で見えない・線も塗りで現れる・筆も見えない（出てない）・止まっては高速で描くのを繰り返すのを直す。描く速さは人の手の 4 倍（tool_motion.PRO_SPEED）より速くしない。描いている間に道具の先に画材の絵を出す部分は取り消し（F103 の「筆の印を出さない」が正しい設計で、0.1.355 で AI が誤って取り消した。0.1.358 で F103 に戻した）（2026-12-15） | 入れた（色の工程の筆は経った秒の分だけ進み、溜まった秒を一度に取り戻さない、筆先が通った所までの画素を置く、筆の置いた四角だけを画面に写す、塗りの手本から線を除く、試験）。画材の絵を出す部分は取り消して F103 に戻した（筆の印を出さない試験）。Windows の実機では見ていない | atelier/paint/tool_player.py、atelier/paint/replay_job.py、atelier/paint/pro_layers.py、atelier/paint/pro_guard.py、tests/test_pro_fill_visible.py |
| F134 | 質を下げずに速くする。描いている間に窓が止まる所を減らす（2026-12-15） | 一部（Plus の塗りの初めの 77 秒の止まりを 5.2 秒に、0.1 秒を超える止まりを 60 分で 13,837 回から 983 回にした。Pro の通しは揺れの中で差が見えない。絵は Pro の通しの md5 と、Plus のコマごとの比べで同じ。Windows の実機と窓の写しでは見ていない） | atelier/paint/plus_reveal.py、atelier/app/window/results_and_progress.py、atelier/app/window/image_convert.py、atelier/paint/brush.py、atelier/paint/tool_motion.py、tests/test_replay_frame_by_box.py |
| F135 | Pro のラフ画とアタリの線を綺麗にしようとしない（時間の無駄）。線画で清書しない。整えるのは清書だけ。アタリの意味の無い丸と線を外す。速さ（PRO_SPEED）には触らない（2026-12-15） | 入れた（ラフ画のならしを外し、線画のつなぎ・ゴミと途切れの直し・目の強弱を清書へ寄せ、アタリの人物の骨組みを人物の頼みだけにし、絵全体の寄せ集めの物の当たりを外した。清書の数字は前と同じ。窓と Windows の実機、タガーの読む本物の Pro の回では見ていない） | atelier/ai/rough_strokes.py、atelier/ai/atari_strokes.py、atelier/ai/trace_lines.py、atelier/ai/scene_strokes.py、atelier/ai/phases.py、tests/test_line_appeal.py |
| F136 | Pro のラフ画を、点を並べて打つ動きでなく、鉛筆で線を 1 本ずつ引いていく動きに戻す。描き上がりの線（画素）は変えない（2026-12-15、「また点で描いてる」「ラフ画の質は良くなったのに動きが違う」） | 直した（0.1.355 で固定した速め方を線の工程だけ 0.1.349 の形に戻した。紙に付けて線を引く速さは人の手の 4 倍のまま。192 画素の高さのラフ画で、点を打つ描き足しの回が 5,478 コマから 1,711 コマ、描き上がりの画素の差 0。実寸の窓では確かめていない） | atelier/paint/tool_player.py（ToolPlayer._set_pace）、tests/test_pro_rough_no_dots.py |
| F137 | Pro の描く様子がまたプリンターのように上から（端から）帯状・行ごとに現れるのを直す。前の直しを戻し、プリンターのような現れ方をしないことを試験で固定する（2026-12-15） | 入れた（0.1.348〜0.1.357 を窓の経路で版ごとに測り、行の順に現れたのは 0.1.352 で戻した線画の影の斜線だけだった。斜線を引く順を暗い線から粗く置いて間を埋める順にした。Windows の実機と模型の実寸の回では見ていない） | atelier/ai/ink_shadow.py、tests/test_pro_hatch_not_printer.py |
| F138 | Pro がプリンターのように、絵の左上から右下へ 1 行ずつ点で描かない。描き上がりは変えず、筆の流れに沿った順にだけ直す（2026-12-15） | 入れた（ラフ画の描き足しの点を近い順に引く。実寸 768×1152 の窓の経路で、行の順に進んだコマの割合を 0.85 から 0.55 に、続いた一番長い所を 53 コマから 21 コマにした。ほかの工程は偽の模型の絵で長い続きが線をなぞる動きだけだった。本物の模型の絵と Windows の実機では見ていない） | atelier/paint/line_ops.py、tests/test_pro_rough_refine_not_printer.py |
| F139 | Plus の仕上げ: 速すぎる工程を遅く、遅すぎる工程を速くして、どの工程も人が見て描いているのが分かるそろった速さにする。筆の周りの円（F104）が出ない所を直す。塗りは Pro のように太い筆で少ない道のりで塗る（2026-12-15） | 入れた（offscreen の本物の窓で 9 工程を流して工程ごとの秒と筆の円を数え、描き終わりが生成した絵と 0 画素違いを確かめた。窓の写しを目で見ていない、Windows の実機では見ていない） | atelier/paint/brush_reveal.py、atelier/paint/plus_reveal.py、atelier/paint/detail_inset.py、atelier/paint/tool_motion.py、atelier/app/window/results_and_progress.py、tests/test_plus_pace.py |
| F140 | 描いた絵の完成・未完成を利用者が手で付けられるようにする。AI が完成とした未熟な絵は未完成に、AI が未完成とした完成の絵は完成にする（2026-12-18） | 入れた（ライブラリーの右クリックと詳細の窓で付け替え、利用者の判定を AI の判定より優先し、AI の元の判定は別の欄に残す。未完成にした絵は「再開」の一覧に入り、完成にすると外れる。元に戻す・AI の判定に戻すができる。判定は検品の学びと verdicts.jsonl に残す。Pro が一時停止で残した件と絵の対応は取れないので、AI が未完成にした絵を完成にしても、その一時停止の件は消さない。Windows の実機では見ていない） | atelier/files/library.py、atelier/panels/library_panel.py、atelier/panels/work_detail.py、atelier/app/window/files.py、tests/test_manual_verdict.py |
| F142 | Pro と Plus の描く様子で、どこを描いているかが分かるようにする。筆が紙に付いている間は筆の大きさの円（外縁）を出し続ける（筆の印は出さない F103、Plus の枠線は見せない F102、枠と小窓は細かい所だけ F104 はそのまま）（2026-12-19） | 入れた（Pro の道具の再生で描いているコマの円 646/10738 → 10738/10738。offscreen の窓の写しを前と後で見た。Windows の実機と実寸の絵では見ていない） | atelier/paint/detail_inset.py、atelier/paint/canvas.py、tests/test_detail_inset.py、tests/test_plus_pace.py |
| F143 | 筆の中央と回りに今の色を表示する。Pro と Plus の描く様子で、筆の大きさの円の輪と筆の中央の点を、今のストロークの色で出す（筆の穂先と柄の印は出さない F103）（2026-12-19） | 入れた（円の輪は今の色の幅 2 の線の外に明暗の逆の縁、中央は画面で直径 6 画素の今の色の点。消しゴムは白と濃い灰の輪のまま。offscreen の窓の写しを Pro の線画・Pro の塗り・Plus の塗りで撮った。Windows の実機では見ていない） | atelier/paint/detail_inset.py、atelier/paint/canvas.py、atelier/paint/tool_player.py、atelier/paint/brush_reveal.py、tests/test_detail_inset.py |
| F145 | ライブラリーの一覧をホイールで一段ずつずらし、上側に揃えて表示する（2026-12-19） | 直した（B-385。1 目盛りで格子の 1 段、細かい量のホイールはためて 1 段ずつ、止まった所・スクロールバーを放したあと・大きさを変えたあとも一番上の行の上端をそろえる。offscreen の窓の一覧の写しで見た。Windows の実機では見ていない） | atelier/panels/library_panel.py、tests/test_library_scroll.py |
| F144 | レイヤーを確かめたいときに、特定のレイヤーを「ピックアップ」して画面の一番上に重ねて見せる。レイヤーの順番は動かさない。行にピックアップのチェックボックスを 1 つ置き、入れると一番上に重ね、外すと元の見え方に戻す（2026-12-19） | 入れた（レイヤーの行の右端に「ピックアップ」のチェックボックス、右クリックにチェックの付く「ピックアップ」1 つ、説明はツールチップ。1 枚だけで、別のレイヤーに入れると入れ替わる。隠したレイヤーも見える。レイヤーの順番・作業ファイル・書き出し・合成した絵・元に戻すの履歴は変えず、描く先は選んでいるレイヤーのまま。offscreen の本物の窓の写しで、隠れた太陽のレイヤーが家の上に出ること、外すと前と 0 画素違いに戻ることを見た。Windows の実機では見ていない） | atelier/paint/canvas.py、atelier/panels/layer_panel.py、tests/test_layer_front.py、docs/images/main-window.png |
| F152 | Pro の下塗りの直しは、無限ループを止める（保留）のではなく直しきって先へ進む。直しきれない崩れを後ろの工程（とくに仕上げ）へしわ寄せせず、その工程の中で直しきり、最後は完成した絵まで描き切る（2026-12-20） | 直した（B-395。直し方の段を「元の色を置く」「描き直す」「元絵を写す」まで足し、段は必ず上がる。保留にせず、捨てた回の崩れを持ち越さない。偽の模型の試験で、同じ崩れ・1 画素ずつ違う崩れのどちらも影へ進み、left 0・complete 真。本物の模型では見ていない） | atelier/ai/phases.py、atelier/ai/underpaint_mend.py、tests/test_pro_underpaint_no_progress.py、tests/test_pro_underpaint_stall.py |
| F169 | 下塗りの検品の読み違いとして先へ進む補いではなく、原因を直す。陰と光の語は影・明暗・ハイライトの出口で求め、崩れを後ろの工程へ回さず、最後まで描き切る（2026-12-20） | 直した（B-408・B-403・B-404・B-409・B-406、F170 で下塗りの色の差も直した） |
| F148 | 直しに関しては最低速度をすこし上げる（Pro・Plus の直しの工程の筆の一番遅い速さ）（2026-12-20） | 入れた（F149 の表の直しの段に含めた。直しの 1 回目は Pro 4 倍・Plus 6 倍、2 回目から 8 倍。Windows の実機では見ていない） | atelier/paint/tool_motion.py、atelier/paint/tool_player.py、atelier/paint/replay_job.py、atelier/app/window/pro_tool_draw.py、atelier/app/window/results_and_progress.py、tests/test_tool_paper_speed_cap.py |
| F149 | 描く様子の速さを、工程ごと・直しの回数ごとの倍率にする。Plus は初回 4 倍・直しの 1 回目 6 倍・2 回目から 8 倍、Pro は初回 2 倍・4 倍・8 倍。Pro と Plus で別の表にし、工程ごとの上書きは表に置ける形だけ作る（2026-12-20） | 入れた（tool_motion.PRO_ROUNDS・PLUS_ROUNDS・*_STAGE_SPEEDS。Pro の線の工程も例外にせず 2・4・8 倍。数字は docs/knowledge/speed-memory.md。Windows の実機では見ていない） | atelier/paint/tool_motion.py、atelier/paint/tool_player.py、atelier/paint/replay_job.py、atelier/app/window/pro_tool_draw.py、atelier/app/window/results_and_progress.py、tests/test_tool_paper_speed_cap.py、tests/test_plus_pace.py、tests/test_pro_brush_human_speed.py |
| F150 | 設定のデバッグに「高速モード」を足す。オンなら Pro・Plus のどの工程も直しも 16 倍、オフなら F149 の表。保存して次の起動でも残し、描いている途中の切り替えは次の工程から効く（2026-12-20） | 入れた（debug_fast、tool_motion.FAST・FAST_SPEED。offscreen の設定の窓の写しで項目が見えることを見た。Windows の実機では見ていない） | atelier/app/settings.py、atelier/paint/tool_motion.py、atelier/app/window/pro_tool_draw.py、tests/test_tool_paper_speed_cap.py |
| F151 | 確かめ（窓の経路で描かせる試験、Release の前に流す試験）を高速モードの 16 倍で流せるようにする。速さそのものを測る試験だけは表の倍率で流す（2026-12-20） | 入れた（tests/fast_mode.py の use() を 9 本で呼ぶ。環境変数 ATELIER_FAST=1 でも入り、ATELIER_FAST=0 で表の倍率に戻せる。速さを測る試験は setUp で高速モードを外す。9 本の合計は表の倍率 1,011 秒 → 高速モード 672 秒） | atelier/paint/tool_motion.py、tests/fast_mode.py、tests/test_plus_pace.py、tests/test_pro_brush_human_speed.py、tests/test_tool_paper_speed_cap.py と 9 本の試験 |
| F147 | AtelIer-Remote（スマホ）の表示が更新されない。手動更新を入れ、画像の更新頻度を上げる（2026-12-20） | 直した（B-395。今の絵は PC のキャンバスに今見えている絵を写し、替わったときだけ読み直す。「更新」ボタン（説明はツールチップ）と、ホーム画面から開いたときの下に引いて更新を足した。描いている間の取り直しは 3 秒 → 1 秒、PC の写しは 1 秒 → 0.25 秒。headless の Chrome で前と後を測った。本物のスマホと Wi-Fi では見ていない） | atelier/app/phone_page.py、atelier/app/phone_server.py、atelier/app/window/phone.py、tests/test_remote_live_picture.py、tests/test_remote_page_refresh.py、docs/knowledge/remote-refresh.md |
| F146 | Pro と Plus の線画・清書で、色の境（同じ物の中の色の切り替え・柄・照りの縁）に線を引きすぎない。色の境は物の境でも輪郭でもないので、引くなら輪郭より細く薄い線にする（B-368） |
| F152 | アタリの精度をもっと上げる。関節ごとのずれを測って一番外れている関節から直し、姿勢の違う手本（横向き、座り、腕を上げる、足を組む）を足して前と後を測り、アタリの線が人物に重なるかも数える（2026-12-20） | 直した（手本 9 体の平均のずれ 0.247 → 0.219、頭の 0.25 倍以内 74.6% → 77.9%、姿勢の違う 4 体は 0.785 → 0.366、12.5% → 53.6%、線が人物に乗る割合は 4 体で 83.8% → 94.3%。Pro と Plus で同じ。上げた腕・影の上の腕・椅子の脚の上の脚は残る。アプリの窓では見ていない） | atelier/ai/atari_strokes.py、tests/test_atari_joints.py、docs/knowledge/atari.md |
| F153 | アタリの残る崩れ（上げた腕、緑の肌、低く小さい頭、椅子の脚の膝と足首、影の上の手首）を原因から直す（2026-12-20） | 直した（9 体の平均のずれ 0.219 → 0.189、姿勢 4 体 0.366 → 0.279。椅子の隠れた左脚と、膝・白いパーカーの左腕の下がりは残る） |
| F154 | アタリの下がった膝（剣士の膝当て）と白いパーカーの左腕を原因から直し、残る崩れ（椅子の隠れた左脚と右肘、歩く人の左腕、剣士の背面の右腕、太った人の右肘、伸びの左肘と右手首）も直す（2026-12-20） | 一部直した（9 体の平均のずれ 0.189 → 0.165、膝 0.223 → 0.213、白いパーカーの左腕・剣士の背面の右腕・太った人の右肘を直した。椅子の右手首が下がり、椅子の左脚・歩く人の左腕・伸びの腕は残る） |
| F155 | アタリの下がった所を原因から直す。椅子の人の右手首（たどる線の向きが急に変わる所と脚の形に重なる所で止める）、エルフの右肘・右手首・右膝、チェックのスカートの左手首、緑の肌の左手首を前の値以下に戻し、椅子の隠れた左脚・歩く人の左腕・伸びの左肘と右手首に手を付ける（2026-12-20） | 一部直した（9 体の平均のずれ 0.165 → 0.161、姿勢 4 体 0.276 → 0.261、椅子の右手首 0.82 → 0.13、下がった 5 か所は前の値以下。太った人とエルフの左腕と戦う構えの肘が 0.01〜0.03 下がり、椅子の左脚・歩く人の左腕・伸びの腕は原因だけ分かって残る） | atelier/ai/figure_guess.py、atelier/ai/atari_strokes.py、tests/test_atari_joints.py、docs/knowledge/atari.md |
| F157 | レイヤーの欄で、今描いているレイヤーと選択しているレイヤーを強調する（2026-12-20） | 入れた（選んだ行はオレンジの地と左端の帯、描いている行は赤い鉛筆の印と明滅する赤い縁。人の手・Pro・Plus で印が移り、欄はその行まで流れる） | atelier/panels/layer_panel.py、atelier/paint/canvas.py、atelier/app/window/results_and_progress.py、tests/test_layer_highlight.py、docs/images/layer-highlight.png |
| F156 | 手の長さの決め打ち（0.25 頭）を外して手の区間から測り、太った人とエルフの左腕と戦う構えの肘を前の値以下に戻す。椅子の隠れた左脚（legs_at の左右の分け方）、伸びの左肘と右手首（頭の上で組んだ手までたどる、肘を曲がりに置く）、歩く人の左腕（隠れた上腕を前腕の向きから推し量る）を原因から直す。ほかを下げない（2026-12-20） | 一部直した（姿勢 4 体の平均のずれ 0.261 → 0.227、歩く人の左腕は肘 1.00 → 0.18・手首 1.00 → 0.33、伸びの左肘 0.54 → 0.14。下がった所は無い。手の長さを測る直しは、手首の正解の位置が手本で揃っておらず、ほかが下がるので入れていない。椅子の左脚と伸びの右手首は残る） | atelier/ai/figure_guess.py、atelier/ai/atari_strokes.py、tests/test_atari_joints.py、docs/knowledge/atari.md |
| F157 | 試験の手首の正解を全部の手本で手の付け根に揃え、手首を手の付け根に置く直しを入れて 0.25 頭の決め打ちを外す。太った人とエルフの左腕と戦う構えの肘を前の値以下に戻す。座った人の脚の決まりを作り、椅子の人の隠れた左脚に印を乗せ、座った姿勢では腰の真下から外れた足首を捨てない。伸びの右手首を組んだ塊の一番上の端で決める。ほかを下げない（2026-12-20） | 一部直した（9 体の平均のずれ 0.164 → 0.152、姿勢 4 体 0.227 → 0.178、戦う構えの肘 0.44 / 0.42 → 0.05 / 0.02、椅子の左膝・左足首 1.00 → 0.13 / 0.04、伸びの右手首 0.40 → 0.24。椅子の右膝は左右の組み替えで 0.37 → 0.82 と出る。0.25 頭は測れない腕の最後の手段として残る） | atelier/ai/figure_guess.py、atelier/ai/atari_strokes.py、tests/test_atari_joints.py、docs/knowledge/atari.md |
| F159 | Pro で AI が描く線が点で描いたようにガタガタで、筆圧（入り抜き）とストロークが出ていないのを原因から直す。なめらかな曲線・入り抜きのある筆圧・長くつながった 1 本で描く（2026-12-20） | 直した（B-400。窓の道具が描く側のストロークの通りに引き、描き足しの切れ端が 線画 314 → 4 本、清書 232 → 5 本、構図ラフ 2,995 → 0 本、描き込みラフ 2,821 → 41 本。線画の細いペンは設計どおり太さ一定で、入り抜きは出ない） | atelier/paint/pro_layers.py、atelier/paint/refine_ops.py、tests/test_pro_line_follows_plan.py |
| F159 | レイヤーのグループ化を出来るようにする。選んだレイヤーをまとめて作る・解く・名前を変える・開く閉じる・まとめて隠す・ロック・不透明度・グループごと動かす・複製・消す・ドラッグで出し入れ。どれも元に戻す・やり直すが効き、作業ファイルに残し、古い作業ファイルも読め、書き出した絵の画素は変えない。右クリックと欄の帯のボタン、Ctrl+G で作り Ctrl+Shift+G で解く（2026-12-20） | 作った（試験 16 件。PSD にはグループを書かず、グループの表示と不透明度を掛けた値で書く。グループの不透明度は中のレイヤーの不透明度に掛ける形で、入れ子のグループは持たない） | atelier/paint/layer_groups.py、atelier/paint/group_ops.py、atelier/panels/layer_group_rows.py、atelier/panels/layer_panel.py、atelier/paint/canvas.py、atelier/files/project_file.py、atelier/files/work_keep.py、tests/test_layer_groups.py |
| F158 | 椅子の人の右膝を、前の脚の腿からすねへ曲がる前の端で測る。試験が左右の取り違えを数えるようにする。手の付け根を測れない 18 本の腕の手首を、前腕の向きと長さから推し量り、手の先の 0.25 頭上に頼らない。座った人の手本を足して確かめる。ほかを下げない（2026-12-20） | 一部直した（椅子の右膝 0.82 → 0.02、姿勢 4 体の平均 0.179 → 0.164、左右の取り違えを数える。前腕から推し量る手首は、椅子の右手首が下がり、胴の前に重なった前腕では逆へ出るので入れていない。しゃがみと片膝立ちは頭の読み違いで脚まで届かず、試験に入れていない） | atelier/ai/atari_strokes.py、tests/test_atari_joints.py、docs/knowledge/atari.md |
| F166 | 手首を肌と袖の境（袖口）か手の甲の向きから測り、前腕をたどれた腕の 0.25 頭の決まりを外す。肘を上腕の帯から測り、肘で止まった前腕の見分けをたどれた腕の縦の長さで決める。9 体の値を下げない（2026-12-20） | 一部入れた（肘で止まった前腕の見分けを、たどりの縦の長さ 0.2 頭にした。値は変わらない。肘を肩と腕の先の真ん中に置く形は、白いパーカーの人の右腕を失いエルフの両肘が 0.47 / 0.24 に下がり、_band_elbow は 9 体の腕で測れないので入れていない。手首の色は、手の甲の向きの色の変わり目と、もう片方の手の長さを試したが、白いパーカーの人の右手首 0.04 → 0.14、チェックの人と緑の肌の人の左肘 0.08 → 0.12、戦う構えの右手首 0.06 → 0.63 に下がった。籠手と腿の上の手は測れない。0.25 頭は 5 本の腕で残る） | docs/knowledge/atari.md |
| F165 | 前腕をたどれた腕の 0.25 頭の決まりを、たどった腕の道筋で切った帯の細い所で測る形にして外す。戦う構えの右手首を 0.25 頭以内に入れる。しゃがみの左腕を直す。ほかの関節を下げない（2026-12-20） | 一部直した（戦う構えの右手首 0.34 → 0.06、しゃがみの左肘 0.45 → 0.05、左手首 1.00 → 0.19、姿勢 4 体の平均 0.143 → 0.138、脚を折った 2 体の平均 0.186 → 0.136。9 体は変わらない。道筋で切った帯の細い所は 9 体の手首を下げた（0.152 → 0.169）ので入れておらず、前腕をたどれた腕の 0.25 頭は残る） | atelier/ai/atari_strokes.py、tests/test_atari_joints.py、docs/knowledge/atari.md |
| F164 | 線を色の差ではなく輪郭の勾配で取り、肌を帯に切って上へ向かう前腕を追い、0.25 頭の決まりを外す。しゃがみの右腰（0.30）も戻す。13 体を下げない（2026-12-20） | 一部直した（歩く人の両手首 0.48 / 0.33 → 0.11 / 0.08、戦う構えの両手首 0.70 / 0.43 → 0.34 / 0.21、しゃがみの右腰 0.30 → 0.09、姿勢 4 体の平均 0.164 → 0.143。9 体は変わらない。肘で止まった前腕は帯から手首を測り 0.25 頭を使わないが、前腕をたどれた腕の手首は 0.25 頭の見当が残る） | atelier/ai/atari_strokes.py、tests/test_atari_joints.py、docs/knowledge/atari.md |
| F163 | 片膝立ちの右肘が 0.18 → 0.36 に下がったのを戻す。上へ向かう前腕を肘から線で囲まれた肌の帯として追い、0.25 頭の決まりを外す。脚を折った人の腰を股から測り、しゃがみの右膝・右足首も直す。ほかの 13 体を下げない（2026-12-20） | 一部直した（片膝立ちの右肘 0.36 → 0.07、片膝立ちの両腰 0.72 / 0.70 → 0.14 / 0.11、しゃがみの左腰 0.82 → 0.12、右膝 1.00 → 0.22、右足首 1.00 → 0.18、脚を折った 2 体の平均 0.350 → 0.195。13 体は変わらない。しゃがみの右腰は 0.25 → 0.30。上へ向かう前腕は肌の塊が線で分かれず追えないので、0.25 頭は残る） | atelier/ai/atari_strokes.py、atelier/ai/figure_guess.py、tests/test_atari_joints.py、docs/knowledge/atari.md |
| F161 | しゃがみと片膝立ちで頭を読み違えている所を原因から直し、2 体を試験の手本に足して、座った人の決まりで脚に印を乗せる。胴の前に重なった前腕を胴の上の線と色の境から測り、手の先の 0.25 頭上に置く決まりを外す。ほかを下げない（2026-12-20） | 一部直した（しゃがみの頭の大きさ 1.00 → 0.00、片膝立ち 0.31 → 0.00、脚を折った 2 体の平均 0.792 → 0.350、片膝立ちの両膝 1.00 → 0.11 / 0.07、しゃがみの左膝 1.00 → 0.14。9 体と姿勢 4 体は変わらない。しゃがみの右膝・右足首・左手首、片膝立ちの腰は残る。胴の前の前腕を測る直しは、肌の胴へ広がるので入れておらず、0.25 頭は残る） | atelier/ai/atari_strokes.py、tests/test_atari_joints.py、docs/knowledge/atari.md |
| F160 | ライブラリーの絵を確かめるときは、キャンバスではなく別の窓で見る（キャンバスに置くも別に用意する）。作品を全部出すと起動が遅いので、フォルダで隠せるようにし、既定は 1 週間以内の物を出す（2026-12-20） | 入れた（ダブルクリック・右クリックの「見る」・フォルダのタブの「見る」は見るだけの窓。拡大・縮小・前と次・閉じる・キャンバスに置く。期間は 1 週間・1 か月・全部、フォルダごとに隠す・出す、設定に覚える。小さな絵は見える所だけ読む。500 枚で起動から一覧まで 4.8〜6.1 秒・読んだ絵 500 枚 → 1.6〜2.5 秒・6 枚） | atelier/panels/image_viewer.py、atelier/panels/library_panel.py、atelier/panels/library_folders.py、tests/test_library_viewer.py、docs/images/library-viewer.png、docs/images/library-panel.png |
| F162 | 人が手で描く道具（ペン・筆・消しゴム・塗り）の質を上げる。筆圧の効き方・入り抜き・手ぶれ補正・点の間の補間・縁のアンチエイリアス・塗り残しを数字で測って原因から直し、手ぶれ補正と筆圧の曲線を道具の欄で変えられるようにする。Issue #558 の合格条件（服の基本色だけを塗り替えても線・影・顔が変わらない、選択範囲と表示を元に戻せる、余白を足しても元の画素が全部同じ）も満たす（2026-12-20） | 直した（ペンのあとのマウスの線の太さ 0.27 → 10.62 画素、マウスの Gペンの終わりの太さ 100% → 3.1%、筆圧の揺れの太さのむら 6.52 → 4.85%、手ぶれ補正 50 の円の縮みのマウスとペンの差 19.3 → 0.01 画素、白い絵の塗りつぶし 1246 → 266〜547 ミリ秒。線の上のレイヤーの塗り残し 278 画素は残る） | atelier/paint/canvas.py、atelier/panels/recolor_dialog.py、atelier/panels/margin_dialog.py、atelier/app/main_window.py、atelier/app/window/image_editing.py、atelier/bench/paint_quality_bench.py、tests/test_paint_tool_settings.py、docs/knowledge/paint-quality.md |
| F170 | 下塗りの色の差を広い面でも直しきり、残った崩れとして次の工程へ進む道を通らずに完成させる。ハイライトと仕上げの「読めるか」が崩れか試験の誤りかを調べて直す（2026-12-20） | 直した（B-410・B-413。色の数え方の誤り。「読めるか」は試験の頼みと偽の絵の食い違いで、試験を直した） |
| F168 | 筆圧は線画だけでなく道具の使い方として当たり前に画質に直結する物なので、全部の道具（鉛筆・ペン・G ペン・丸ペン・筆・筆ペン・消しゴムなど）で、人の手でも AI（Pro と Plus）の筆でも筆圧を効かせる。道具ごとに実物の画材に合わせ、AI のストロークにも入り・抜き・強弱を載せる（2026-12-20） | 入れた（細いペンが筆圧 0.1 で 24 → 6 画素、ペンが 24 → 18 画素、消しゴムの消えた割合が筆圧 0.1 で 1.00 → 0.14。AI の線・塗り・目安の線・消しゴムに入りと抜き、線と塗りに強弱。剣士の絵の窓の描き足しは 描き込みラフ 41 → 39、線画 4 → 4、清書 5 → 5 本。Pro の色の工程も筆の半径を筆圧で変え、剣士の絵で塗った画素 45141 → 45141、半径の最小 5.7 → 4.84） | atelier/paint/stroke_pressure.py、atelier/paint/human_paint.py、atelier/paint/brush.py、atelier/paint/tool_ops.py、atelier/paint/fill_ops.py、atelier/ai/stroke_shapes.py、tests/test_pressure_all_tools.py、docs/knowledge/tech/2026-12-20-pressure-all-tools.md |
| F170 | 下塗りの色の差を広い面でも直しきり、残った崩れとして次の工程へ進む道を通らずに完成させる。ハイライトと仕上げの「読めるか」が崩れか試験の誤りかを調べて直す（2026-12-20） | 直した（B-410・B-411。色の数え方の誤り。「読めるか」は試験の頼みと偽の絵の食い違いで、試験を直した） |
| F171 | スマホアプリ（AtelIer-Remote）に常時表示モードを入れ、入れている間はスマホの画面をスリープさせない。状態は次の起動でも同じにする（2026-12-20） | 入れた（下の帯と URL を打つ画面に「常時表示」の切り替え。Android の実機では確かめていない） | android/app/src/main/java/jp/maguro/atelier/remote/MainActivity.java、tests/test_android_keep_screen_on.py |
| F172 | スマホアプリ（AtelIer-Remote）をちゃんと PC と連動させる。今のスマホ版は見る以外に何もできない。スマホから描くことを頼み（描き方を選べる）、今の工程と進み具合を見て、止め、元に戻す・やり直す、描いた絵を保存して受け取り、前に頼んだ言葉から頼み直せるようにする（2026-12-20） | 入れた（B-428。操作の口 /do と、描き方・元に戻す・やり直す・保存・前に頼んだ言葉の欄。描き方は窓の描き方の欄と同じ名前と並び。offscreen の本物の窓と、スマホの大きさの headless の Chrome で押して確かめた。実機の Android・iPhone では見ていない） | atelier/app/phone_server.py、atelier/app/phone_page.py、atelier/app/window/phone.py、tests/test_remote_control.py |
| F174 | Pro の絵の質を上げる。肌などのなめらかな色の変化が出ない、細部の工程が特に崩す、を数字で測って直す。利用者の環境の大きさ（アプリの既定 832×1216）で測る（2026-12-20） | 直した（B-442。影・明暗・ハイライトの段の筋。細部の筆がなめらかな所に置く色は直していない） | atelier/ai/light_steps.py、tests/test_pro_smooth_all_subjects.py |
| F176 | Pro は裏（言語の模型と絵の模型）が工程の手本を検品し、崩れた所（6 本指の手など）を描き直して完成させ、表（筆）は常に最新の手本へきれいに塗るだけにする。手本が変われば変わった所だけを塗り直す。裏は通常の画質で回し、完成したら高画質にして確かめてから表へ渡す（仕上げまでに高画質）。キャンバスと手本の違いも確かめる。質を落とさない・壊さない | 一部直した（B-455・B-456: 色の工程の手・足・顔を工程の中で描き直す、捨てた工程の膜を外す、キャンバスと手本を塊ごとに確かめる。線画・清書の手の直しと、完成後に高画質にして確かめてから渡す所はまだ） | atelier/ai/phases.py、atelier/app/window/pro_tool_draw.py、atelier/paint/canvas_confirm.py |
| F175 | Pro の窓で見える絵の質を上げる。高画質（アプリの既定 832×1216）で確かめ、利用者の環境で質が落ちないようにする。窓の細部のレイヤー（細部の筆がなめらかな所に足す段）と、明暗のレイヤーの途中の段を、原因を確かめて直す。細部の筆を消して細部を失わない（2026-12-20） | 直した（B-450、B-451。832×1216 で測った。本物の窓では見ていない） | atelier/ai/scene_strokes.py、atelier/paint/stroke_render.py、atelier/paint/replay_job.py、atelier/paint/human_paint.py、tests/test_pro_window_smooth_layers.py |
| F173 | Pro の剣士 228×280（manga）の描き終わりに残る黒い斑点 4 画素と白い点を 0 にする。塗り分けのはみ出しを線として残す所、最終チェックの戻し、目の光の紙の白の 3 つを、検品を緩めず回数や秒で切らずに直す（2026-12-20） | 直した（B-436・B-437・B-438。アプリの既定の 832×1216 の窓の描き終わりで黒い斑点 5 → 0、白い点 30 → 0 画素。228×280 は 4 → 0・1 → 0） |
| F173 | 高画質（利用者の既定の大きさ）で確かめる。画素の数で決め打ちした閾値を atelier/ai と atelier/paint から洗い出して表にし、大きさに比例させるべき物を直す。利用者と同じ経路（窓の Pro、既定の絵とキャンバスの大きさ、本物の絵の模型）で描き切り、黒い斑点・白い線・段差・塗り残しを数えて絵を残す品質台を Actions に置く（2026-12-20） | 表と品質台を入れた（表は docs/knowledge/pixel-thresholds.md。ゴミの面積の上限を比例させる直しは、眉を消したので戻した。B-445 は未修正。品質台は手で回す hires-bench で、本物の模型の回はまだ流していない） | atelier/bench/hires_bench.py、.github/workflows/hires-bench.yml、docs/knowledge/pixel-thresholds.md |
| F177 | マスク処理機能を足す。一般のペイントソフト（CLIP STUDIO PAINT、Photoshop、Krita）と同じレイヤーマスクにする。足す（全部見せる・選択範囲の外を隠す）・消す・一時的に無効にする・適用する、マスクに描く（ブラシで隠し、消しゴムで見せ、濃さで半分隠す）。表示・書き出し・合成・作業ファイルで同じに効き、元に戻すが効く（2026-12-21） | 入れた（本物の窓を offscreen で開いてメニューから足して描く試験。人の手の Windows の実機では見ていない） | atelier/paint/layer_mask.py、atelier/paint/mask_ops.py、atelier/panels/layer_mask_rows.py、atelier/files/project_file.py、atelier/files/work_keep.py、tests/test_layer_mask.py |
| F178 | ライブラリーの「見る」の別の窓を、一般の画像ビューアーと同じ操作にする。ホイールとピンチでカーソルの所を中心に拡大・縮小、ドラッグ（左・中ボタン、スペースを押しながら）で動かす、ダブルクリックで窓に合わせる表示と 100% を切り替える、0・1・+・- のキー、窓の大きさに合わせて付いてくる、倍率を窓の隅に出す、← → で前後の絵、Esc で閉じる。拡大はぼかさず、縮小は滑らかにし、4096 角でもカクつかない（2026-12-21） | 入れた（前は Ctrl を押したときしかホイールが効かず、ドラッグで動かせなかった。4096 角を 8 倍にする 1 回は 2292 ms から、見えている所だけを描く形で、ホイール 1 回と描き直しが平均 0.6 ms。本物の窓を offscreen で開く試験。人の手の Windows の実機とペンタブ・タッチパッドの実機のピンチでは見ていない） | atelier/panels/image_viewer.py、tests/test_library_viewer_zoom.py、docs/images/library-viewer.png |
| F179 | 線画は清書の前段階で、線の太さと色のほかはほぼ完成した絵にする。形・数（指の数、手足、顔、持ち物、体の比）は線画で直しきり、清書は線の太さと色（ときれいさ）だけを変える。清書で形を直さない（2026-12-21） | 入れた（偽の模型で Pro を通す試験と、窓の筆で線画の直しを描く試験。本物の模型の絵では見ていない） | atelier/ai/phases.py、atelier/ai/phase_tools.py、atelier/app/window/pro_tool_draw.py、tests/test_pro_lineart_complete.py、tests/test_pro_line_mend_on_canvas.py |
| F180 | Pro の塗りが太い筆だけで塗っていてリアルでない。塗る場所に合わせて、小さく・細く・細かく塗る（広い面は太い筆、狭い所・細い所・境目・細部は細い筆）（2026-12-21） | 入れた（832×1216 の塗りの工程で、幅 8 画素未満の所を半径 4 より太い筆で塗った画素が 123,384 から 7,696（1024×1536 は 182,625 から 11,365）。手本と 16 より違う画素は 581 から 0、882 から 0。黒い斑点・白い線・段差・塗り残しは前と後とも 0。窓の塗りの工程は 1,957 秒から 2,577 秒（コマ数×0.016 秒）に延びた。Plus は形の幅に合わせる筆（plus_reveal._fit_radius）のままで、変えていない） | atelier/paint/human_paint.py、atelier/paint/replay_job.py、tests/test_pro_paint_brush_size.py、tests/test_pro_paint_few_strokes.py、tests/test_pro_brush_human_speed.py、tests/test_pro_fill_visible.py |
| F181 | アタリに仕事をさせる。人は骨格・肉付き・指の数、物は物理的な大きさ、背景は遠近法を、矛盾が無いようにする。そのほかアタリで出来ることを全部やる（2026-12-23） | 途中（元の絵の手・足・顔・腕・脚の崩れを線の前に直す、指の骨と肉付きの線、人物に比べた物の大きさを直す、背景の消失点から目の高さを決める、床の線を目の高さと取り違えない、まで入れた。床と壁の遠近の食い違いも、元の絵の背景だけを描き直して直す） | atelier/ai/phases.py の settle_limbs・settle_base、limb_check.py、object_scale.py、atari_strokes.py の flesh_lines・finger_lines |
| F182 | 正しい絵を描けるようにする。丸と線を引いてなぞって濃くするだけのアタリをやめる（2026-12-23） | 途中（F181 と同じ） | 同上 |
| F183 | 同じ絵でも、Pro は必ず Plus より上のクオリティにする。元の絵は正解ではなく、目・手・体の崩れを直し、足りない所を補い、加工して、元の絵より良くしてから描く。正しかった所を崩す直しは論外（2026-12-23） | 途中（実寸の絵で直しが 1 つも採られていなかったのを直し、線の前に、小さく写った顔を描き込む段を足した。絵の全部の描き込みは、服の折り目やしわが薄くなり、髪・肌・瞳の色も変わったので、やめて顔だけにし、色は元の絵に戻す。手・足・顔を 1 つずつ比べ、正しかった所が崩れる直しは採らない。体・服・背景を元の絵より良くする直しと、仕上げまで通した絵での確かめはまだ無い。余分な人・頭を消す直しはまだ無い） | atelier/ai/phases.py の settle_base・settle_face・broken_parts・keep_base_color、atelier/ai/phase_dirt.py の spots_added |
| F184 | Pro がアタリから進まないのを直す。動作と工程が合っているか、壊れていないか、改悪していないかを確かめる（2026-12-23） | 途中（アタリの裏の描き直しをまとめ、必ず次へ進む形に直した。利用者の環境での確かめはまだ） | atelier/ai/phases.py の settle_base、B-510 |
| F185 | Pro の下塗りの長い待ちを直す（2026-12-23） | 途中（筆を上げて運ぶ時間を減らし、下塗りの筆は同じ絵で 666 秒から 372 秒。直らない手・足・顔を工程ごとに描き直すのをやめた。本物の模型での下塗りの時間は未計測） | 0.1.505（B-511）、0.1.506（B-513）、0.1.507（B-514）、0.1.508（B-515） |
| F186 | 下塗りで、塗った所を消して回る動きをやめる。描いた物は消さない（2026-12-23） | 入れた（消しゴムの動きを削除し、直す所だけを上から塗る） | 0.1.505（B-512） |
| F187 | 人物は CharacterDesigner、服は FashionDesigner、ほかの特化した部品も各 Designer へ移し、AtelIer には道具だけを残す。拡張を入れれば今までと変わらず、今まで以上にスムーズに動かす（2026-12-24） | 入れた（人物 16、服 1、ロゴ 1、立体 1 の部品を移した。同じ絵 28 件でアタリの線が移す前と同じ） | 0.1.512 |
| F188 | コードが細分化・最適化され、拡張が動いているかを定期的に確かめる。いつの間にか AtelIer に戻さない（2026-12-24） | 入れた（`scripts/extensions.py` を CI の毎回で流す） | 0.1.512 |
| F189 | 拡張の有無を比べる（2026-12-24） | 途中（手元の台と、本物の模型の台を入れた。本物の模型での比べはこれから） | 0.1.512 |
| F190 | 動物・人でない生き物は CharacterDesigner で作る（2026-12-24） | 未着手（決めたことに記録した。部品はこれから） | |
| F192 | 機械的な物と乗り物は MechanicalDesigner で作る。それ以外の物は一旦保留（2026-12-24） | 車輪の部品を MechanicalDesigner に作り、AtelIer 0.1.513 の差し込み口につないだ。本物の模型の絵で確かめてから出す | |
| F193 | 室内は InteriorDesigner で作る（2026-12-24） | 部屋の傾きの部品を InteriorDesigner に作り、AtelIer 0.1.513 の差し込み口につないだ。正しい部屋の絵 8 枚で誤り 0 枚、7 度傾けた 16 枚は全部見つけた | |
| F191 | 漫画と線画・清書の仕上げは画風なので、しばらく AtelIer で作る。風景・建物の外観・街並みは別に分ける。名前は Designer にこだわらない（2026-12-24） | 漫画と線画は AtelIer に残した。風景は利用者のリポジトリの用意を待つ | |
| F194 | 新しい Designer より、AtelIer と CharacterDesigner、拡張を機能させることを先にする（2026-12-24） | 0.1.513 で、CharacterDesigner のメニューが入らない・拡張が新しくならない・作った絵を置けない、を直した。このあとは Pro の絵の質（F181〜F183）へ戻る | |
| F195 | 拡張は Pro の質を上げるために必須にし、Pro は Plus を超える質にする。Plus までは拡張が要らない（2026-12-24） | 途中（0.1.513 で、Pro で描くときに要る拡張を自動で入れ、その場で使えるようにした。拡張で Pro の絵が Plus を超えるかは、同じ種の絵で比べて直し続ける。Plus の検品は、崩れを記録するだけで直さず、手は「手を上げた」頼みでしか見ていない） | F183 と同じ |
| F196 | Designer ごとに分けて、並列で開発を進める（2026-12-24） | 途中（人物・服・3D・機械・室内・ロゴなど 4 つ・AtelIer の「消して壊す動き」に担当を 1 つずつ置いた） | |
| F197 | 消して壊す問題が本当に直ったかを確かめる（2026-12-24） | 途中（下塗りの消しゴムは 0.1.505、線が消える不具合は 0.1.509 で直した。本物の模型で最後まで描き切った絵ではまだ確かめていない） | |
| F198 | 版の番号を 0.2.0 からに変える（2026-12-24） | 0.2.0 で変えた。0.1.518 の次を 0.2.0 にする | |
| F199 | Pro の線画の影は、線を全部引いてから最後に引く。Pro の線画をもっと線画として完成させる（2026-12-25） | 途中（影の斜線は、線の検品と直しが済んだ後にまとめて引く形にした。B-720。線画そのものの仕上がりは別に続ける） | |
| F200 | 塗りが積層のように重なって見え、絵が雑でクオリティが低い。直す（2026-12-26） | 途中（下塗りと影の絵で、脚・壁・上着に斜めの角ばった帯が重なるのを確かめた。B-770 から） |
| F201 | 待ち時間がまだ長すぎる。短くする（2026-12-26） | 途中（本物の模型の記録では、描いた 248 歩のうち 114 歩が、下塗りの手の描き直し。B-780 から） |
| F202 | 塗り漏れと塗りむらがまだ残っているのを直す（2026-12-26） | 途中（窓の筆の経路で、漏れとむらを数えて直す。B-790 から） |
| F203 | 筆の効率の悪い動きを直す（2026-12-26） | 途中（塗らずに動く長さ、同じ所の塗り直し、戻る回数を測って直す。筆の速さは変えない） |
| F204 | 長い時間をかけて質の悪い絵を描いている。クオリティを上げる（2026-12-26） | 途中（本物の模型の記録では、顔の描き込み・目の色・細部・手の直しが 1 つも採られず、元の絵のままだった。採られない原因を直す。B-800 から） |
| F205 | 消しゴムが壊している。描けていた所を消さない（2026-12-26） | 途中（消しの操作を全部の経路で記録し、正しい画素を消した数を 0 にする。B-820 から） |
| F206 | 各工程の 1 回目の精度を上げ、直しや後の工程への悪影響を無くす。特に塗りから後の精度と効率。直しのせいで進まないのを無くす（2026-12-26） | 途中（下塗りの 1 回目で正しく描けていた手を崩れと読み違え、描き直して壊していた。色の工程で同じ形の手・足・顔を描き直さない。B-780） |
| F207 | 進みの欄の、止めた絵の履歴を選ぶプルダウンの位置を直す（2026-12-26） | 直した（左の自分の行に、中身の読める幅で「再開」と並べた。B-756） | 0.2.24 |
| F208 | 「裏で描き直しています」のような、作る側の都合を言う文を画面に出さない（2026-12-26） | 直した（描いている所と進みだけを出す。B-757） | 0.2.24 |
| F209 | Pro の、描いたあとに直しを重ねる仕組みを、設計から見直す（2026-12-26） | 作業中（直しに頼らない工程の設計を作っている） | |
| F210 | 描き方の開発は開発環境（AtelIer Dev）の中で行い、良くなったと確かめた物だけを通常の側に入れる（2026-12-26） | 作業中（新しい Pro を Dev の中に作っている） | |
| F211 | 消して直すのは清書までの線だけにし、間違えた線を 1 本ずつ消してその場で描く。先に全部消さない。塗り以降は消さずに塗り重ねる（2026-12-26） | 作業中（2026-12-27 に線の順番だけを切り出し、今の Pro へ先に入れる。前は塗りの変更と一緒にしていたため、線の直しまで配っていなかった。B-820〜B-822。今の Pro への直しは、線は良くなったが顔の色が 0.2.24 より手本から離れる絵があり、確かめで不合格のため入れない。新しい Pro の筆で行う） | |
| F212 | Pro の仕上がりを、元の絵をなぞる Plus より悪くしない。塗り以降で正しい所を検品の読み違いで捨てない（2026-12-26） | 作業中（B-830〜） | |
| F213 | 塗る前の元の絵の質を上げる（2026-12-26） | 作業中（本物の模型で方法を比べている） | |
| F214 | 1 つ目の描き方を完成させ、そのあと油絵・水彩・墨絵などの描き方を足す（2026-12-26） | 1 つ目を作業中。油絵・水彩・墨絵は未着手 | |
| F215 | Pro の絵を、Plus・元の絵・人の絵より下の、機械で出したような粗い絵にしない（2026-12-26） | 作業中（線画の読み方を作り直している。出してよい基準は、拡大して Plus と元の絵の両方より良く見えること） | |
| F216 | 直しが多すぎる。直しの筆を、1 回ごとに 2 倍ずつ速くする（2026-12-27） | 入れた（Pro は 2・4・8・16 倍…、Plus は 4・8・16 倍…。確かめのあとの塗り直しも回数に数える。塗りから後の模型の描き直しは B-830 で 0 回にした。窓の実機では見ていない） | |
| F217 | 仕上げの効率が悪い。仕上げに負担が集まるのは、それまでの工程が雑だから。全部の工程の質を上げる（2026-12-27） | 一部入れた（0.2.30。仕上げは違いの残った所だけに触れる。B-853）。新しい Pro（Dev の枝）: 作業中（今の Pro はハイライトまで終えても、完成の絵と 3 より違う画素が 52〜63% 残り、仕上げが絵の 78〜83% を塗り直していた。新しい Pro で、下塗りからハイライトまでに描き切る形へ直す） | |
| F218 | 線・色・影の積層、塗り残し、仕上げ残しを無くす。人が拡大して見て 1 か所でもあれば壊れていると判定する（2026-12-27） | 一部入れた（0.2.30）。新しい Pro（Dev の枝）: 作業中（今の Pro と新しい Pro の両方。工程ごとの絵を別の担当が拡大して見る） | |
| F219 | 各工程は 1 回目で完成させる。直しは、本当に間違えた所だけに使う（2026-12-27） | 一部入れた（0.2.30。塗りから後）。新しい Pro（Dev の枝）: 作業中（小さい違いを後の工程へ回す作りを外す） | |
| F220 | 影と明暗のゴミを無くす（仕上げに時間がかかる元）（2026-12-27） | 0.2.30 で直した（B-853）。新しい Pro（Dev の枝）: 作業中（今の Pro で、196×196 の 2 か所に離れた点が影で 79〜162 個、明暗で 212〜399 個。仕上げの時間の 32〜45% が影か明暗の触れた所） | |
| F221 | 筆の動きの効率を上げる（2026-12-27） | 一部入れた（0.2.30）。新しい Pro（Dev の枝）: 作業中（今の Pro は、顔と服の 150×150 で、塗らずに運ぶ時間がハイライトで 42〜57%、塗り・影・明暗で 15〜28%、塗った所をなぞり直す時間が 10〜20%。筆の速さの倍率は変えずに、順番と通り道で減らす） | |
| F222 | 仕上げでほぼ全面を描き直さない（2026-12-27） | 0.2.30 で直した（B-853）。新しい Pro（Dev の枝）: 作業中（8 枚の切り出しで、仕上げの触れる画素が今の Pro で 19〜85%。前の工程を重ねれば完成の絵になるように行き先を決め、仕上げは残った所だけを描く） | |
| F223 | 塗りを点で描かず、ストロークを重ねて塗る。影も形に沿って描く（2026-12-27） | 0.2.30 で直した（B-853）。新しい Pro（Dev の枝）: 作業中（今の Pro は、塗りの本数の 56%・仕上げの 75% が、筆の太さより動かない点。長いストロークを重ねる形に変える） | |
| F224 | 塗りの筆の太さを、筆圧で調節する（2026-12-27） | 0.2.30 で入れた（塗りから後）。新しい Pro（Dev の枝）: 作業中（筆圧が入りと抜きにしか効いていない。塗る所の幅に合わせて、1 本の中で太さを変える） | |
| F225 | 直した所で絵を分断しない。つなぎ目まで直しきる（2026-12-27） | 0.2.32 で入れた（B-863〜B-870）。新しい Pro（Dev の枝）: 作業中（工程の直しが、囲みの内と外のつながりを確かめずに採っていた） | |
| F226 | 元の絵を正しい物として扱わない（F183 の続き。2026-12-27） | 作業中（アタリの直し）。新しい Pro（Dev の枝）: 作業中（直せないときに「元の絵のまま進みます」で終わる所が残っている。正しい形になるまで描き方を替えて直す） | |
| F227 | 赤ペンは、囲みの中を直し、囲みの外とも矛盾の無いように直す（2026-12-27） | 0.2.32 で入れた（B-863・B-868）。新しい Pro（Dev の枝）: 作業中（囲みの外を 1 画素も変えない作りなので、外へ続く線や形が囲みの縁で切れる。Pro の途中の赤ペンは、ゴミと塗り残ししか直していない） | |
| F228 | 線画の直しで段差を作らない。検品が段差を必ず見つける。検品と修正の精度を上げる（2026-12-27） | 0.2.32 で入れた（B-865・B-869）。新しい Pro（Dev の枝）: 作業中（線画に作った 5〜6 画素の段差 12 か所のうち、線画の検品・ゴミの検品・採る前の門が見つけた数は 0） | |
| F229 | 赤ペンの修正は、円の中を丸ごとではなく、対象を選択してその形だけを直す（2026-12-27） | 0.2.32 で入れた（B-874・B-882）。新しい Pro（Dev の枝）: 作業中（囲んだ円の中を全部、直す所にしている。自動選択の仕組みにつなぎ、対象の輪郭を直す所にする） | |
| F230 | 清書の後に、漫画のようにトーンを載せる。崩れを見つけやすくし、次の工程の準備の間も絵を進める（2026-12-27） | 0.2.41 で入れた。線の切れと段差も、貼るときに見つけて直す。新しい Pro（Dev の枝）: 作業中（新しい Pro に、清書と下塗りの間の工程「トーン」を足す） | atelier/app/window/pro_line_tone.py、tests/test_pro_line_tone.py |
| F231 | 表の描画と、裏の原画（元の絵を描く・直す）を同時に進める。工程の検品は、表がその工程を描き終わってから行う（2026-12-27） | 0.2.41 で、直しの間に描き込みラフと線画を先に描く形にした（B-899）。清書と塗りを先に進めるのは作業中。新しい Pro（Dev の枝）: 作業中（原画の直しと同時に表が動くのはアタリの線だけ） | atelier/ai/phases.py、tests/test_front_back_together.py |
| F232 | 序盤は標準の画質で原画を直しながら進め、仕上げの所で高画質にし、精度を上げて完成にする（F176 で決めた流れ。2026-12-27） | 0.2.31 で入れた（B-873）。新しい Pro（Dev の枝）: 作業中（守られていなかった。序盤の直しも 1.5 倍に広げて描いていて、実走 108 分のうち約 89 分が直し。仕上げの前に高画質にする所は未実装） | |
| F233 | 影・落ち影・明暗の工程で絵を壊さない（2026-12-28） | 0.2.30 で直した（B-853。塗り・影・明暗の段と黒いかけらと染み） | |
| F234 | 複数枚を頼んだとき、前の絵に重ねて描かない（2026-12-28） | 0.2.28 で直した（B-880） | |
| F235 | 残っている issue も直す（2026-12-31） | 作業中。0.2.35 で保存・設定・模型まわりを直した（B-886、B-887） | |
| F236 | クオリティアップ（2026-12-31） | 作業中。Pro の完成の絵は原画と同じ（差の平均 0.25）なので、原画の質を上げる。0.2.36 で、高画質の描き込みが捨てられる不具合を直した（B-888）。0.2.37 で、アタリで直った手を捨てる不具合（B-889）と、細部の斑点の数え違い（B-890）を直した。0.2.38 で、良くなった手を線画の工程が捨てる不具合（B-892）を直し、効かない描き直しをやめた。0.2.39 で、手のひらから切れて見える指を検品が見つけて直しに回すようにした（B-893）。残り: 手の採否の見分け、元の絵の白飛び、マフラーの塊 | |
| F237 | 全部の試験に通るまで Release しない設定に戻す（2027-01-01） | 作業中（claude/release-waits-for-tests。`.github/workflows/atelier-e2e.yml` の release、tests/test_workflows.py） | |
| F238 | 画面の言葉を日本語にそろえる。日本語以外（英語）の画面も整える（2027-01-02） | 0.2.40 で直した（B-895、B-896）。スマホの画面も英語で出る | atelier/ui/i18n.py、atelier/app/phone_words.py、atelier/ui/i18n_english.py、tests/test_usability.py の EnglishTest |
| F239 | 手を描いているという知らせと残りの時間を出さない。表を止めない（2027-01-02） | 0.2.41 で直した（B-899）。直しが長いときに筆が待つ所は作業中 | atelier/panels/activity_panel.py、atelier/ai/phases.py |
| F240 | Pro の完成の絵を、本当に高画質（画素の多い絵）にする（2027-01-02） | 0.2.41 で縦横 2 倍にした（B-898） | atelier/ai/finer_picture.py、atelier/app/window/finer_result.py、tests/test_finer_picture.py |
| F241 | 清書まで 1 時間以上かかるのを直し、止まっていた時間を分かるようにする（2027-01-02） | 作業中。0.2.41 で描き直しの遅い計算を直し、止まった秒を front.json に残す（B-900）。直しの間に筆が清書と塗りまで進むのはこれから | atelier/ai/engine.py、atelier/app/window/finer_result.py |
