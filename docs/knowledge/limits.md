# 上限の考え方

回数・工程の数・秒では切りません。止めるのは、利用者が止めたとき、進みが止まったとき、壊れそうなときだけです。
表示の長さは機械の力に合わせ、内容は削りません。

## 進みで止める見張り（atelier/ai/stall.py）

崩れの重さが、それまでの一番軽い所より `MIN_DROP`（0.5）以上下がった回だけを「進んだ」と数えます。
進まなかった回（同じ崩れが続く、絵が変わらない、崩れが増えた）が `PATIENCE`（3）回続いたら、替える手が無くなったとして止め、
残った崩れを利用者に見せます。重さは 0 より下がらず、進むたびに 0.5 ずつ下がるので、回数の上限が無くても必ず終わります。
下がっては戻る揺れは、進みとして数えません。数えると、直しが終わらなくなるからです。

この形に替えた所は次のとおりです。

| 場所 | 前 | 今 |
|---|---|---|
| Pro モードの囲みの直し（phases.py） | MENDS = 3 回で次の工程へ進む | 進まなかった直しが NO_PROGRESS 回続いたら止める |
| AI モードの直し（engine.py の draw） | REDRAW_TRIES = 1 | Stall |
| 言葉の模型の生成（engine.py の Words.chat・Words.stream） | 生成全体で 180〜900 秒（gen_timeout）。そのあとは言葉の模型のトークンだけを見ていた | 模型の中の進み（Llama.n_tokens）も、届く断片も、回のほかの進み（progress_watch.beat）も無い間が GEN_STALL_SECONDS（180 秒）続いたら止める |
| メモリの空きを待つ（pause_keep.wait_memory、engine.py の MEMORY_WAIT_S） | 待ち始めから 120 秒で一時停止 | 空きが増えた回と回のほかの進みで数え直し、増えなくなってから 120 秒で一時停止 |
| 工程の遅さ（director.py の Plan.slow） | 工程に入った時から 600 秒 | 工程に入った時と最後に進んだ時の新しい方から 600 秒 |
| 2 段の描き直し（engine.py） | REDRAW_TRIES = 1 | Stall |
| 手の直し（engine.py の _fix_hands、two_stage.fix_hands） | FIX_ROUNDS = 6 | Stall |
| 構図の描き直し（two_stage.py） | COMPOSE_TRIES = 6 | Stall |
| おまかせ（omakase.py） | tries 12、rounds 6 | 数を渡さなければ Stall |
| 描く工程の数（settings.py） | 4〜80 | 4〜1000 |
| チャットの枚数（chat_plan.py） | MAX_REPEAT = 20 | 頼んだ数のまま |
| 構図の意図（composition.py） | 先の 2 つまで | 全部。見る向きが逆の組だけ、先に書かれた方に合わせる |

## 止まってから測る見張り（atelier/ai/progress_watch.py）

描く回を終わらせてよいのは、進みが止まったときだけです。測るのは最後に進んだ時からで、動いたら 0 秒へ戻します。
進みの合図は `progress_watch.beat()` の 1 か所に集めます。拡散の 1 歩（engine.py の callback_on_step_end）、
工程の知らせと途中の絵（jobs.py の Job）、道具の 1 筆（tool_player.py）、言葉の模型の 1 トークン（engine._run_watching）が合図を出します。
見張り（`StallClock`）はみなこの合図を見るので、どれかが動いていれば、ほかの見張りも止まったと数えません。

## 安全の上限（残す。今は数で決めていて、実際の状態で決める形に替えられる案）

| 場所 | 今 | 替える案 |
|---|---|---|
| canvas.py の UNDO_BYTES | 1.5GB | 空きのメモリの割合（memory_budget.budget()） |
| work_keep.py の KEEP_UNDO | 絵 4 枚 | ディスクとメモリの空き |
| timelapse.py の MAX_SIDE・MAX_FRAMES | 640・1200 | 出来るファイルの大きさとメモリの空き。コマを捨てずに 1 コマを短くする |
| references.py の SCAN_LIMIT | 5000 件 | 裏の糸で全部を見て、画面を止めない |
| models/popular.py の MAX_GB | 30GB | ディスクとメモリの空き |
| fetch_file.py などの timeout・retries | 8〜60 秒・3 回 | 届いた量が増えない回が続いたら止める |
| voice.py の MAX_SEC | 60 秒 | 無音が続いたら止める |
| assistant.py の CONTEXT_CHARS・MAX_TOKENS | 1600 字・300 | 模型の n_ctx の残りから決める |

memory_budget.py と auto_select.py の空きのメモリによる止めは、既に実際の状態で決めています。

## CI の時間の枠

`.github/workflows/` の `timeout-minutes` は開発の機械の都合です。アプリの工程や回数を、CI の時間に合わせて縮めません。
時間が足りないときは、ジョブを分けて途中から続けます。
