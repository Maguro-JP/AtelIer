# 構成

モデルの呼称、Proでの分担とデバッグ限定の導入条件は、[モデルの呼称と分担](knowledge/model-roles.md)を参照。

## 3 つの柱と置き場

| 柱 | 意味 | 置き場 |
|---|---|---|
| 人が使う | 人がペンやマウスで描く | `atelier/paint`、`atelier/panels`、`atelier/ui`、`atelier/app` |
| AI を使う | 絵のモデルで描く・直す・選ぶ | `atelier/ai`、`atelier/models`、`atelier/words`、`atelier/qc` |
| AI が使う | AI がこのソフトを道具として操作する | `atelier/agent`。入口は `Canvas.draw_stroke`（人の筆と同じ経路で描く）と `atelier/agent/commands.py`（言葉での操作） |

## ディレクトリ

| 場所 | 役割 |
|---|---|
| `atelier/app/` | 窓と起動。設定、キーの割り当て、モード、更新、落ちたときの記録、スマホから頼む受け口（`phone_server.py` とスマホのページ `phone_page.py`、合言葉などの控え・QR・名前で見つける mDNS の口 `phone_link.py`、ホーム画面のアイコン `atelier/assets/phone/`）、Company から頼む口（`company_link.py`） |
| `atelier/app/window/` | 窓（`main_window.py` の `Window`）を役目ごとに分けた mixin と部品。ファイルの開閉と保存（`files.py`）、AI の描画（`ai_drawing.py`）と結果（`ai_results.py`）、チャット（`chat.py`）、描く言葉（`prompts.py`）、赤ペン（`redpen.py`）、キャンバスの右クリック（`canvas_menu.py`）、レイヤーと選択（`layers_and_selection.py`）、画像の加工（`image_editing.py`）、模型（`models.py`）、履歴（`history.py`）、モードとロゴ（`modes_and_logos.py`）、設定とデバッグ（`settings_and_debug.py`）、AtelIer Dev の入口（`dev_entry.py`）、保存先の引っ越しとライブラリーの突き合わせ（`storage_move.py`）、結果の置き方と進み（`results_and_progress.py`）、欄と帯の配置（`layout.py`）、ツアー（`tour.py`）、スマホから頼む（`phone.py`）、Company から頼む（`company.py`）。補助は `jobs.py`、`widgets.py`、`image_convert.py`、`process_check.py`、`constants.py`。`main_window.py` には起動の準備、`Window.__init__`、`main` が残り、前の名前を再輸出する |
| `atelier/paint/` | 作画の中核。キャンバス、ブラシ、描く補助、赤ペンの印、タイムラプス |
| `atelier/panels/` | 欄。カラー、ブラシの見本、レイヤー、AI、チャット、ライブラリー、進みと履歴 |
| `atelier/ui/` | 見た目と操作の土台。テーマ、アイコン、ロゴ、言語、欄の配置、メニューの編集、知らせ、ツアー、ヘルプ |
| `atelier/files/` | 置き場とファイル。作業ファイル、ごみ箱、ライブラリー、描いた絵の保存先（`storage.py`。保存・一覧・引っ越しの 1 か所）、取得、一時停止の記録 |
| `atelier/ai/` | AI を使う。絵のモデルで描く・直す・加工する・拡大する・画風を替える・自動選択。`phase_dirt.py` は Pro モードの汚れの物差しと、前より汚い絵を次へ渡さない門。`flat_shapes.py` は Pro の下塗りの面を元の絵の縁のとおりに分けて塗る |
| `atelier/models/` | モデルの一覧と管理。目録、初回の取得、お気に入り、評価 |
| `atelier/words/` | 頼みの言葉。日本語の語の表、単語辞書、学び |
| `atelier/qc/` | 検品。手・体・左右・頼んだ物・数字の検品と、人物以外の題材の検品（subject_check）、その場で調べて検品する形（research_check）、絵の面の崩れ（透け・頼んでいない文字・左右の目の色・端の縦の筋、picture_flaws） |
| `atelier/agent/` | AI が使う。チャット、言葉での操作、予約、音声 |
| `atelier/dev/` | AtelIer Dev の試験の中身。設定のデバッグと「AtelIer Dev を使う」がオンで、入口（`atelier/app/window/dev_entry.py`。設定のメニューの「描画モデル（Dev）…」）を開いたときだけ読む。描画モデルの置き場を探す（`draw_model_find.py`。共通の置き場の `draw\`）、問い合わせる相手を選んで頼む（`draw_advisor.py`。描画モデル、無ければ言語モデルによる補助）、答えを一筆・保留・助言に読み分ける（`draw_proposal.py`）、見せた絵の状態の識別子（`draw_state.py`）、照らしてから一筆を足す（`stroke_apply.py`）、作画ログ（`draw_log.py`）、窓（`draw_model_dialog.py`）、元の絵を広げて描き足し質を上げる試し（`base_quality.py`）と、その比べの台（`base_bench.py`。Actions の precise-fast で ways に base を入れて流す）。通常の Pro・Plus・Select・AI はここを読まない |
| `atelier/dev/pro_flow/` | 新しい Pro の試作（AtelIer Dev）。設定のメニューの「新しい Pro（Dev）…」を開いたときだけ読む。完成した絵 1 枚から構図ラフ〜仕上げの全工程のレイヤーを計算で一度に作る（`stages.py`。画面も模型も使わない）、小さく写った手・足・顔の線の道をそろえる（`fine_lines.py`）、手・足・顔で下塗りの面を細かく分ける所（`part_shape.py`）、体の点・部位分け・囲みを手元の模型で読む（`read_parts.py`）、体の点の模型が無いときに人物の目を色と形で探す（`find_eyes.py`）、線を読む網と広げる網の重みを初めて使うときに取り、確かめて読む（`line_net.py`）、線を 1 回だけ読み、描き込みラフ・線画・清書に同じ形で渡す（`read_lines.py`。本物の重みでの確かめは `tools/line_models/check.py`）、広げた絵の暗い筋のうち網が線と読んだ所を線の道に選ぶ（`model_lines.py`。道の計算は `line_paths.py`、人が引かない線を外すのは `line_sort.py`、ぼけた境は `line_borders.py`、まっすぐな線は `line_rule.py`、切れた端のつなぎは `line_join.py`、人物の外の輪郭は `figure_edge.py`、まつ毛と瞳の形は `eye_shape.py`、その塗りと目・眉・鼻のまわりの線は `line_eyes.py`、線の太さは `line_pens.py`）、線画の影の斜線（`shade_lines.py`）、描き込みラフの鉛筆の影（`pencil_tone.py`）、工程の絵を順に並べる窓（`stages_window.py`。「キャンバスに描く」を押すまでキャンバスには触らない）、並べた工程を窓の道具で最後まで描く頼み（`brush.py`）、色の工程を 1 色ずつの所と濃さに分ける計算（`coats.py`）、その 1 か所を筆の運びにする計算（`carry.py`） |
| `atelier/bench/` | モデルを動かして確かめる台本（Actions から流す）。`paint_quality_bench.py` はモデルを使わず、人が描く道具の描き味（線の折れ、縁、筆圧、塗りつぶしの縁、軽さ）を数字で測る。`hires_bench.py` は窓の Pro を既定の大きさで描き切り、黒い斑点・白い線・段差・塗り残しを数える。`undercoat_bench.py` は下塗りの縁のずれ・髪の色の抜け・元に無い境目を、モデルを使わずに数える。`continued.py` は 1 ジョブで描き終わらない回を、途中を残して止め、次のジョブで続ける。`face_bench.py` は小さい顔か崩れた手の描き直しだけを、強さと言葉を変えて比べる。`with_without.py` は拡張の有無で、同じ絵のアタリと線画、秒を並べて比べる |
| `atelier/person/`、`garment/`、`logo/`、`solid/`、`machine/`、`interior/` | 各 Designer の拡張の部品を読む差し込み口（人物・服・ロゴ・立体・機械と乗り物・室内）。中身は持たない。部品は拡張の `atelier_parts/` にある |
| `atelier/specialties.py`、`atelier/without_parts.py` | どの拡張のどの部品を読むかを決める所と、拡張が無いときの答え（測れない・していない）。工程は止めない |
| `atelier/pillow_crop.py` | numpy の数の囲みのまま、絵を切り出せるようにする（Pillow の版の違いを吸収する） |
| `atelier/moved.py` | 置き場を移した部品を、前の名前でも読めるようにする |
| `atelier/figure.py` | 何でも描く工程の中に残っている、人物と服の関数の口。拡張が渡した物があれば替える |
| `atelier/extensions.py` | 拡張の登録口。外の部品が、窓にメニュー・モード・欄・ファイルの種類を足す入口 |
| `atelier/assets/` | ロゴとアイコン（SVG）。`extensions.json` は確かめた拡張の版、`extension_files.json` はそのファイルの sha256 |
| `scripts/extensions.py` | 拡張の部品を取り、AtelIer と合わせて確かめる（部品が拡張から読まれているか、写しが戻っていないか、無い名前を読んでいないか、拡張の側の試験） |
| `tools/gen/`、`tools/engine/` | アプリが読む道具の台本（仕上げ、検品の測り方、3D）。置き場を `sys.path` に足して読む |
| `styles/`、`casts/`、`config/` | 道具が読む基準と設定 |
| `android/` | スマホから頼むアプリ（APK）。PC に出た URL を覚えて開く WebView だけを持つ。atelier-e2e の apk の段で組み、Release に付ける。ホーム画面のアイコンは `android/app/src/main/res/mipmap-*/` に置く |
| `packaging/` | Windows の Setup.exe の組み方（CharacterDesigner のまま。AtelIer 用にはまだ直していない） |
| `tests/` | テスト。見本の絵は `tests/fixtures/`。モデルの部品（torch、diffusers）の無い機械で、部品の有無だけを埋める空の部品は `tests/stubs/`（使い方と、本物の部品との見分け方は `tests/model_parts.py`） |
| `scripts/run_tests.py` | テストをファイルごとに別の処理で流す。Actions の 4 組（`--shard I/4`）は `tests/shard_seconds.json` の秒の合計が釣り合うように分ける |
| `scripts/no_worse.py` | マージ先の版と今の版で、同じ絵を Pro の工程に最後まで流し、悪くなった所（消えた線、元の絵から離れた色、増えた点）の塊があれば止める（atelier-e2e の PR の段 no-worse が呼ぶ）。絵の一覧・出典と、わざと変えた所の記録は `tests/fixtures/no_worse/` |
| `scripts/ci_gate.sh` | Actions の作業ブランチの回で、中身が main に入っている commit の試験と組み立てを飛ばす（atelier-e2e が呼ぶ） |
| `scripts/apk_signer.py` | APK の署名の証明書を前の Release の APK と比べる。違うとスマホで上から入れられない（atelier-e2e の apk の段が呼ぶ） |
| `scripts/unmerged_fixes.py`、`scripts/validate.sh` | 作業ブランチで直した不具合のうち main に無い物を注意に出す（precheck と Actions の unmerged-fixes が呼ぶ） |
| `docs/` | 決めたこと（knowledge/decisions.md）、この地図、モデルの一覧（models.md）、画像 |

## CharacterDesigner との分け方

- AtelIer は道具の本体で、キャラクターデザインを知らない形にする
- CharacterDesigner はキャラクターデザイン（設定資料、三面図、表情差分、キャラクターファイル）だけを持ち、AtelIer の上に載る
- 本体はキャラクターデザインのパッケージを読まない。読んでいないことは `tests/test_extensions.py` が見張る
- キャラクターデザインは CharacterDesigner のリポジトリの `character_designer` パッケージにあり、拡張として窓に付く。CharacterDesigner の `pyproject.toml` が entry points の `atelier.extensions` の組に `character_designer.extension:EXTENSION` を書き、起動のときに `atelier/extensions.py` の `load_entry_points` が読む
- 同梱の拡張（`BUNDLED`）はいまは無い。CharacterDesigner を入れていなければ、本体だけの形で起動する
- キャラクターデザインの資料（`bible/`、`designs/`、`templates/`）とキャラクターデザインのテストも CharacterDesigner にある

### 拡張が使う窓の口

| 口 | 何を足すか |
|---|---|
| `menuBar()`、`logo_menu` など | メニュー。`insertMenu` で位置を決める |
| `file_menu`、`file_extension_anchor` | ファイルのメニューの項目。保存と書き出しの間の区切り（anchor）の前に足す |
| `add_mode(key)` と `modes.register(key, spec, after=)` | モード。`modes.MODES` の順に「表示」の「モード」へ入る |
| `studio_hooks` | 描く仕組み（Studio）を作り直すたびに呼ぶ関数 |
| `expression_sources` | 表情差分の絵を返す関数（ロゴ・スタンプの「表情差分をまとめてスタンプにする」が使う） |
| `library_panel.tabs`、`library_panel.refresh_hooks` | ライブラリーの欄のタブと、並べ直しのときに呼ぶ関数 |

拡張を付けるのは `Window.__init__` の、メニューと欄を作り終えたあとで、メニューの言葉の引き換え・欄の並びを戻す・キーの割り当て・メニューの編集より前。

## まだ直していない所

- `tools/gen/` は置き場に頼って読む平らな台本のまま。キャラクターデザイン専用の台本（bible、charsheet、design など）も、ほかの台本と服飾の資料が読むので残している
- `characters/`（ドット絵のキャラクターの部品）は `tools/build.py`・`tools/body.py`・`tools/faces.py` と `tests/test_build.py` が読むので残している
- `atelier/app/migrate.py` は CharacterDesigner からの引き継ぎと、前の版が写した物の片付けの中身。窓は `atelier/app/migrate_dialog.py`
- モデルの部品（torch、diffusers）を入れた環境では、テストを流していない。本物の部品の中身を使うテスト（`tests/model_parts.py` の `needs_real` と `tests/test_draw.py` の `needs_models` を付けた物）は、部品の無い機械では飛ばしている

## CharacterDesigner からの対応表

流用元は `Maguro-JP/CharacterDesigner` の `chatdraw/`（2026-11-21 時点の main、コミット 4a9e809）。
中身は、import の先と、製品名・設定の置き場・環境変数（`CD_*` を `ATELIER_*` に）を替えただけで移している。

| 流用元（chatdraw/） | AtelIer（atelier/） |
|---|---|
| `app.py` | `app/main_window.py`（起動と `Window.__init__`）と `app/window/`（役目ごとの mixin と部品） |
| `settings.py` | `app/settings.py` |
| `keys.py` | `app/key_bindings.py` |
| `modes.py` | `app/modes.py` |
| `crashlog.py` | `app/crash_log.py` |
| `debuglog.py` | `app/debug_log.py` |
| `updater.py` | `app/updater.py` |
| `migrate.py` | `app/migrate.py` |
| `canvas.py` | `paint/canvas.py` |
| `brush.py` | `paint/brush.py` |
| `assist.py` | `paint/drawing_assist.py` |
| `redpen.py` | `paint/redpen.py` |
| `timelapse.py` | `paint/timelapse.py` |
| （AtelIer で足した） | `paint/brush_reveal.py`（筆の運びの計算。タイムラプスと動画が使う。窓の Pro モードは使わない。`Player` は試験だけが使っている） |
| （AtelIer で足した） | `paint/tool_player.py`（Pro モードの工程を、アプリの道具で 1 本ずつ描く。手本と比べて描き足し・消しを繰り返す） |
| （AtelIer で足した） | `paint/draft_line_job.py`（あとに清書が来る Pro の線画を、初めの描き込みだけで終える道具の頼み。描き足しは清書に任せる） |
| （AtelIer で足した） | `paint/added_line_job.py`（引き終えた線の上へ、新しい線だけを足す道具の頼み。線画の最後に引く影の斜線） |
| （AtelIer で足した） | `paint/line_aim.py`（線の直しの 1 本が、手本と合っている画素を変えないように、画素ごとの濃さの上限を決める） |
| （AtelIer で足した） | `paint/mend_order.py`（線の直しの順。間違えた線を 1 本ぶん消したら、すぐそこを引き、次の 1 本へ進む） |
| （AtelIer で足した） | `paint/tool_queue.py`（Pro モードで届いた工程を、届いた順に 1 つずつ道具で描く順番待ち。窓が 1 つ持つ） |
| （AtelIer で足した） | `paint/tool_ops.py`（AI が道具で描く操作（道具・1 色・太さ・点と筆圧の列）の形） |
| （AtelIer で足した） | `paint/line_ops.py`（線の手本を 1 本ずつのストロークに分ける） |
| （AtelIer で足した） | `ai/valley_lines.py`（絵に描かれた線の芯を、絵を拡大して 1 本ずつたどる。線画の道の元で、trace_lines.py が読む） |
| （AtelIer で足した） | `ai/scene_joins.py`（人物のいない場面の線画の道の仕上げ。弱い縁で切れた端を、元の絵の同じ縁に沿ってつなぐ） |
| （AtelIer で足した） | `ai/mend_joins.py`（直した所と囲みの外の続きの食い違いを、線の切れ・色の段・消えた模様・古い形の残りに分けて数える） |
| （AtelIer で足した） | `ai/edge_joins.py`（直した絵を、囲みの外の続きとつなぐ。赤ペンと Pro の囲みの直しが使う） |
| （AtelIer で足した） | `ai/mend_target.py`（赤ペンの囲みと検品の場所から、直す対象の形を選ぶ。描けた絵から、対象の新しい形だけを取り出し、後ろの地は元のまま残す） |
| （AtelIer で足した） | `ai/line_steps.py`（線の絵 1 枚から、途中で横へずれて食い違った線を見つけてつなぐ。Pro の線画と清書の検品が使う） |
| （AtelIer で足した） | `ai/ink_splice.py`（線の道の組を、囲みの中だけ別の組に差し替えて境目でつなぐ。直した線画の清書が使う） |
| （AtelIer で足した） | `paint/line_spine.py`（線の手本を、線の真ん中を通る 1 本のストロークで、手本の太さのままなぞる） |
| （AtelIer で足した） | `paint/fill_ops.py`（色の手本を 1 色ずつの塗りのストロークに分ける） |
| （AtelIer で足した） | `paint/fill_plan.py`（Pro の色の工程の筆の通り道を、Plus の塗りと同じ決め方で作る） |
| （AtelIer で足した） | `paint/refine_ops.py`（描いたレイヤーと手本を比べ、近さを数え、描き足し・消しの操作を作る） |
| （AtelIer で足した） | `paint/stroke_marks.py`（手本の画素を、消す・線（インクの色の系統ごと）・面（1 色ずつ）の跡に分ける） |
| （AtelIer で足した） | `paint/stroke_paths.py`（跡ごとの通り道（線をなぞる・面を往復する・点を置く）を決める） |
| （AtelIer で足した） | `paint/tool_motion.py`（画材ごとの穂先の太さ・入り抜き・速さ） |
| （AtelIer で足した） | `paint/stroke_pressure.py`（AI のストロークの筆圧の列。入りで上がり、途中に強弱、抜きで下がる人の手の形） |
| （AtelIer で足した） | `paint/tool_fit.py`（描いてはいけない所までの距離を測り、穂先が届かない太さに操作を合わせる） |
| （AtelIer で足した） | `paint/brush_tip.py`（AI が使っている道具の先と柄を画面に出す） |
| （AtelIer で足した） | `paint/detail_inset.py`（AI の描く様子の再生で、細かい所を描いている間だけ、枠と筆の大きさの円と、隅の拡大の小窓を出す） |
| （AtelIer で足した） | `paint/pro_guard.py`（Pro モードが描いている間に、設計に反する操作（筆を通さない画素、表示の切り替え、選択の変更）を例外にする見張り） |
| （AtelIer で足した） | `paint/pro_layers.py`（Pro モードの 1 枚を紙・構図ラフ・アタリ・描き込みラフ・線画・清書・塗り・細部ほか工程ごとのレイヤーに分ける計算と、工程ごとの画材） |
| （AtelIer で足した） | `paint/tone_layer.py`（Pro の「トーン」レイヤーの模様と配置量を、あとから別々に変えて描き直す計算と、作業ファイルに書く形） |
| （AtelIer で足した） | `paint/layer_groups.py`（レイヤーのグループの形。平らな並びのまま、グループの表示・不透明度・ロックを合成のときに掛ける） |
| （AtelIer で足した） | `paint/group_ops.py`（キャンバスのグループの操作。作る・解く・名前・開く閉じる・隠す・ロック・不透明度・動かす・複製・消す） |
| （AtelIer で足した） | `paint/layer_mask.py`（レイヤーマスクの画素の計算。隠す量の絵を作る・掛ける・焼き込む・白黒の濃淡で保存する形にする） |
| （AtelIer で足した） | `paint/hand_ink.py`（Pro のアタリのレイヤーと、描く前からあったレイヤーに、利用者が描き足した画素の覚え。筆が置いた絵か描き始めの絵を控え、筆の外で変わった画素を利用者の物とする。描き足した分だけの絵も取り出す） |
| （AtelIer で足した） | `paint/mask_ops.py`（キャンバスのレイヤーマスクの操作。足す・消す・一時的に無効にする・適用する・マスクに描くかの切り替えと、筆が変える絵（絵かマスク）の選び） |
| （AtelIer で足した） | `paint/adjust.py`（色・明るさ・背景のぼかしを模型なしで少し変える） |
| （AtelIer で足した） | `paint/coats.py`（Pro の色の工程の絵を、面を塗り切る並べたストロークと、薄い絵の具の長いストロークの並びにする計算。口の形は `dev/pro_flow/coats.py` から移し、中身は通り道を先に決める形に作り直した） |
| （AtelIer で足した） | `paint/carry.py`（coats のストロークを、画面でたどる筆の運びにする計算） |
| （AtelIer で足した） | `paint/brushwork.py`（1 本のストロークの筆圧・跡・形の向きと、足りない色のまとまりの真ん中をたどる計算。coats が使う） |
| （AtelIer で足した） | `paint/undercoat.py`（完成した絵 1 枚を、重ねるとその絵になる下塗り・細部・影・明暗・ハイライトに分ける計算。`dev/pro_flow/stages.py` の _colors から移した） |
| （AtelIer で足した） | `paint/patch_job.py`（coats と carry の筆を画面でたどる頼み） |
| （AtelIer で足した） | `paint/stroke_render.py`（ストロークの並びを、窓なしで筆の部品で 1 本ずつ順に描く。Pro モードのラフ画とアタリ） |
| `colorpanel.py` | `panels/color_panel.py` |
| `layerpanel.py` | `panels/layer_panel.py` |
| （AtelIer で足した） | `panels/layer_group_rows.py`（レイヤーの欄のグループの見出しの行・字下げ・まとめて選ぶ・ドラッグでの出し入れ・右クリック・帯のボタン） |
| （AtelIer で足した） | `panels/layer_mask_rows.py`（レイヤーマスクの入口。窓の「レイヤー」→「レイヤーマスク」と欄の「◐」ボタン・右クリックの項目、行の縮小の絵に重ねるマスクの絵と、マスクに描いているかの表示） |
| `brushpreview.py` | `panels/brush_preview.py` |
| `activity.py` | `panels/activity_panel.py` |
| `aipanel.py` | `panels/ai_panel.py` |
| `chatpanel.py` | `panels/chat_panel.py` |
| `librarypanel.py` | `panels/library_panel.py` |
| `wordpanel.py` | `panels/word_panel.py` |
| `favpanel.py` | `panels/favorite_models_panel.py` |
| `civitaipanel.py` | `panels/civitai_panel.py` |
| `presetdialog.py` | `panels/preset_dialog.py` |
| `userstats.py` | `panels/user_stats.py` |
| `loradialog.py` | `panels/lora_dialog.py` |
| （AtelIer で足した） | `panels/recolor_dialog.py`（今のレイヤーの 1 色だけを別の色に置き換える窓） |
| （AtelIer で足した） | `panels/margin_dialog.py`（絵の周りに余白を足す窓） |
| `themes.py` | `ui/themes.py` |
| `themeedit.py` | `ui/theme_editor.py` |
| `icons.py` | `ui/icons.py` |
| `i18n.py` | `ui/i18n.py` |
| （AtelIer で足した。英語の表だけを置く） | `ui/i18n_english.py` |
| （AtelIer で足した。スマホのページの英語の表） | `app/phone_words.py` |
| `fit.py` | `ui/window_fit.py` |
| `wheelguard.py` | `ui/wheel_guard.py` |
| `typeguard.py` | `ui/type_guard.py` |
| `flowlayout.py` | `ui/flow_layout.py` |
| `popup.py` | `ui/popup.py` |
| `motion.py` | `ui/motion.py` |
| `notice.py` | `ui/notice.py` |
| `ribbon.py` | `ui/ribbon.py` |
| `backdrop.py` | `ui/backdrop.py` |
| `look.py` | `ui/look.py` |
| `menuedit.py` | `ui/menu_editor.py` |
| `tabdock.py` | `ui/tab_dock.py` |
| `layouts.py` | `ui/layouts.py` |
| `confirm.py` | `ui/confirm.py` |
| `tour.py` | `ui/tour.py` |
| `tours.py` | `ui/tours.py` |
| `helpview.py` | `ui/help_view.py` |
| `share.py` | `ui/share.py` |
| `paths.py` | `files/paths.py` |
| `project.py` | `files/project_file.py` |
| `workkeep.py` | `files/work_keep.py` |
| `trash.py` | `files/trash.py` |
| `folders.py` | `files/folders.py` |
| `library.py` | `files/library.py` |
| （AtelIer で足した） | `files/storage.py`（描いた絵の保存先・保存・一覧・引っ越し） |
| `fetchfile.py` | `files/fetch_file.py` |
| `sent.py` | `files/sent.py` |
| `pausekeep.py` | `files/pause_keep.py` |
| `redpenclean.py` | `files/redpen_clean.py` |
| `engine.py` | `ai/engine.py` |
| `membudget.py` | `ai/memory_budget.py` |
| `twostage.py` | `ai/two_stage.py` |
| `phases.py` | `ai/phases.py` |
| `phasetools.py` | `ai/phase_tools.py` |
| （AtelIer で足した） | `ai/pro_design.py`（Pro モードの工程の設計の表。名前・順番・画材・レイヤー・下敷き・清書から後に残すか。phases.py と pro_layers.py が読む） |
| （AtelIer で足した） | `person/body_frame.py`（土台の体の 17 点から、ラフ画とアタリの骨組みの目印を測る。点が無ければ主役の塊の目印） |
| （AtelIer で足した） | `person/figure_guess.py`（体の点の模型が使えないとき、顔の肌と主役の形から人物の体の 17 点の見当を測る） |
| （AtelIer で足した） | `ai/rough_strokes.py`（ラフ画を鉛筆のストロークの並びとして作る） |
| （AtelIer で足した） | `ai/rough_blocks.py`（土台からラフ画に描く大きな塊と背景の一番大きな線を読む） |
| （AtelIer で足した） | `ai/rough_forms.py`（ラフ画の塊を部位ごとの決まった形にする。髪の弧、上着の台形と袖の筒、マフラーの帯、スカートの台形、凸包の輪と辺） |
| （AtelIer で足した） | `ai/atari_strokes.py`（アタリを色鉛筆のストロークの並び。骨組みの線とパースの線として作る） |
| （AtelIer で足した） | `ai/atari_follow.py`（先に引いたアタリの線を、裏で直した元の絵に合わせて、変わった所の線だけ新しくする） |
| （AtelIer で足した） | `ai/base_paint.py`（Pro の塗り以降で崩れた形を、元の絵の色で上から塗り重ねて直す計算。模型は呼ばない） |
| （AtelIer で足した） | `ai/hand_color.py`（描き直した手が、頼んでいない手袋などに変わっていないかを、関節の点の色で見分ける） |
| （AtelIer で足した） | `app/window/pro_atari_lines.py`（アタリの線を、レイヤーに見えている画素で数え、足りない線だけを引き、引き終えてから要らない線を隠して、直しのレイヤーを「アタリ」にまとめる） |
| （AtelIer で足した） | `person/hair_gloss.py`（黒い髪のつやの粒を見つけ、線画の線の元から外す） |
| （AtelIer で足した） | `person/head_fit.py`（アタリの頭の丸と十字を、元の絵の髪の外の縁と顔の傾きに合わせる） |
| （AtelIer で足した） | `ai/vanish_point.py`（背景の奥へ向かう線が集まる消失点を測り、アタリの目の高さと奥へ向かう線、物の奥行きに使う） |
| （AtelIer で足した） | `person/limb_check.py`（元の絵の腕と脚の骨の長さの食い違いを見つけ、アタリで描き直す帯と、直ったかの判定を作る） |
| （AtelIer で足した） | `ai/object_scale.py`（人物の背と地平線から奥行きの物差しを作り、物の大きさが本物とあり得ないほど違う所を見つけて、アタリで描き直す囲みを作る） |
| （AtelIer で足した） | `ai/ink_order.py`（線画・清書のストロークを人が描く順に並べ直す。部位ごとに顔・髪・胴・腕・脚、部位の中は今のペン先に近い線から） |
| （AtelIer で足した） | `person/hair_strokes.py`（人物の絵の髪の形と根元の見当。線画と清書の髪の線を根元から毛先へ引き、毛先を尖らせるために scene_strokes.ink が読む） |
| （AtelIer で足した） | `person/eye_strokes.py`（人物の絵の目の位置と形の見当。線画と清書の目の線（太い上まぶた・まつ毛の束・細い下まぶた・瞳）と、塗りの目の順（白目から瞳、ハイライトは最後）を作る。scene_strokes.ink と plus_reveal.ColorReplay が読む） |
| （AtelIer で足した） | `person/eye_fit.py`（髪の束が目に触れて `eye_strokes.find` で目が読めない絵で、体の点の目の場所から、瞳の楕円・上まぶた・下まぶたを測る。確かでなければ None を返し、線画は前のなぞり方のまま引く） |
| （AtelIer で足した） | `person/bangs_lines.py`（前髪の毛先の形を、目の上を大きくして額の肌と髪の境から測り、線画の線にする。髪の中の切れ端と置き換える） |
| （AtelIer で足した） | `ai/focus_lines.py`（線ごとに元の絵の縁の幅を測り、ぼけた背景の形にならない線を外す） |
| （AtelIer で足した） | `ai/process_frames.py`（描く過程の模型が出した途中のコマを、隣のコマの差ごとに線（鉛筆・ペン）と塗り（筆）の工程に分け、tool_player が再生する ToolJob にする） |
| （AtelIer で足した） | `ai/reference_restore.py`（Pro の仕上げで、前の工程が手本から崩した目・指・縁を手本の色に寄せて戻す。縁の無い広い面は変えない） |
| （AtelIer で足した） | `ai/finer_picture.py`（描き終えた Pro の絵の画素を 2 倍に増やす計算）、`app/window/finer_result.py`（増やした絵をキャンバスとライブラリーに置く） |
| （AtelIer で足した） | `app/window/pro_line_tone.py`（清書のあと、下塗りの前に、漫画のトーンを清書の下のレイヤーに貼る）、`paint/line_gaps.py`（線の切れと段差を見つけ、直す 1 本の道を作る計算）、`paint/tone_shade.py`（面ごとのトーンの濃さを決める計算）、`paint/tone_rub_job.py`（トーンを 1 枚ずつこすって貼る筆の運び） |
| （AtelIer で足した） | `ai/edge_level.py`（元の絵の、物と背景の境のぎざぎざを、縁に沿ってだけならす計算） |
| （AtelIer で足した） | `ai/source_polish.py`（Pro の原画を高画質にする計算を、工程を描いている間に別の糸で進める部品と、良くなった部位だけを採る計算） |
| （AtelIer で足した） | `ai/stroke_shapes.py`（ストロークの辞書の形と、楕円・なめらかな曲線・筆圧の部品） |
| `omakase.py` | `ai/omakase.py` |
| `choose.py` | `ai/choose.py` |
| `composition.py` | `ai/composition.py` |
| `director.py` | `ai/director.py` |
| `variety.py` | `ai/variety.py` |
| `lora.py` | `ai/lora.py` |
| `refs.py` | `ai/references.py` |
| `restyle.py` | `ai/restyle.py` |
| `upscale.py` | `ai/upscale.py` |
| `postfx.py` | `ai/post_effects.py` |
| `seamfix.py` | `ai/seam_fix.py` |
| `finishers.py` | `ai/finishers.py` |
| `edittools.py` | `ai/edit_tools.py` |
| `autosel.py` | `ai/auto_select.py` |
| `facefeat.py` | `person/face_features.py` |
| `fixmenu.py` | `ai/fix_menu.py` |
| `fixrequests.py` | `ai/fix_requests.py` |
| `shortcuts.py` | `ai/shortcuts.py` |
| `ownstyle.py` | `ai/own_style.py` |
| `to3d.py` | `ai/to_3d.py` |
| `logo.py` | `ai/logo_maker.py` |
| `batch.py` | `ai/batch.py` |
| `models.py` | `models/catalog.py` |
| `setup.py` | `models/first_setup.py` |
| `manager.py` | `models/manager.py` |
| `hfadd.py` | `models/hugging_face_add.py` |
| `civitai.py` | `models/civitai.py` |
| `favmodels.py` | `models/favorites.py` |
| `ratings.py` | `models/ratings.py` |
| `popular.py` | `models/popular.py` |
| `modeldoc.py` | `models/model_doc.py` |
| `jaterms.py` | `words/japanese_terms.py` |
| `worddict.py` | `words/dictionary.py` |
| `wordlearn.py` | `words/learning.py` |
| `chatwords.py` | `words/chat_words.py` |
| `childsafe.py` | `words/child_safety.py` |
| `body.py` | `words/body_words.py` |
| `handcheck.py` | `person/hand_check.py` |
| `bodycheck.py` | `person/body_check.py` |
| `mirrorcheck.py` | `qc/mirror_check.py` |
| `origqc.py` | `qc/original_qc.py` |
| `sanity.py` | `person/sanity.py` |
| `requestcheck.py` | `qc/request_check.py` |
| `qcmanual.py` | `qc/manual_check.py` |
| `qcparts.py` | `qc/parts.py` |
| `assistant.py` | `agent/assistant.py` |
| `chatplan.py` | `agent/chat_plan.py` |
| `commands.py` | `agent/commands.py` |
| `scheduler.py` | `agent/scheduler.py` |
| `intent.py` | `agent/intent.py` |
| `voice.py` | `agent/voice.py` |
| （AtelIer で足した） | `agent/chat_ops.py`（チャットの一言を決まった形の操作に読む） |
| `adherebench.py` | `bench/adherence_bench.py` |
| `autoselbench.py` | `bench/auto_select_bench.py` |
| `bench_finish.py` | `bench/finish_bench.py` |
| `perfbench.py` | `bench/performance_bench.py` |
| `phasebench.py` | `bench/phase_bench.py` |
| `verify_models.py` | `bench/verify_models.py` |
| `fix_verify.py` | `bench/fix_verify.py` |
| `restyle_verify.py` | `bench/restyle_verify.py` |
| `e2e.py` | `bench/end_to_end.py` |
| `windraw.py` | `bench/windows_draw.py` |
| `draw_one.py` | `bench/draw_one.py` |
| `charadesign.py`、`charafile.py`、`app.py` のキャラクターデザインの操作、`batch.py` の `chara_jobs` と `run_charas`、`logo.py` の `expressions`、`library_panel.py` のキャラクターのタブ、`modes.py` の designer | AtelIer には無い。CharacterDesigner の `character_designer/`（`chara_design.py`、`chara_file.py`、`window_part.py`、`chara_batch.py`、`extension.py`） |
| `catalog.json` | `models/catalog.json` |
| `fixrequests.json` | `ai/fixrequests.json` |
| `help` | `ui/help` |
| `icon` | `ai/icon` |
| `styleprev` | `app/styleprev` |
| `tests/` | `tests/`（ファイル名は同じ） |
