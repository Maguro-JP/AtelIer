# マージの前の見比べに使う絵

`scripts/no_worse.py` が、マージ先の版と今の版の両方で Pro の工程に流す絵。`pictures.json` が一覧で、`seconds` は両方の版の組分けに使う秒の目安。
絵のモデルは使わず、ここの絵を元の絵として渡す。どれも自作で、実在の作品の絵は使わない。

| 名前 | 見る物 | 出典 |
|---|---|---|
| schoolgirl | 人物の全身、手 | `library/feedback/phases/2026-11-14/schoolgirl/` |
| swordswoman | 顔の大きい人物、鎧 | `tests/fixtures/swordswoman-front.png`。既定の 832×1216 に余白で合わせる |
| swordswoman-fill | 赤い帯の隣の灰の布 | 上の絵を以前の版で流して出来た下塗り（`swordswoman-fill.png`）と清書（`swordswoman-ink.png`）。下塗りの筆の手本だけを作る。今の版の下塗りからは出ない取り違えがあるので、入力ごと固定する |
| knight | 鎧の人物の全身 | `library/feedback/baseline/2026-10-18/knight/` |
| bartender | 背景のある人物、布 | `library/feedback/finish/2026-11-07/nobreak-scene/` |
| bedroom | 部屋 | 室内の測り（`atelier/bench/`）のために AtelIer で描いた絵（種 7） |
| study、library-room | 壁の絵の地平線と、戸棚の板の下の辺が淡い部屋 | `tests/fixtures/room-lines/` の bedroom.jpg と library.jpg |
| hall | 石の広間（建物） | CharacterDesigner の `bible/worlds/citadel/loc-hall.jpg` |
| capybara | 動物 | `library/feedback/stylize/2026-10-19/capybara/` |
| car | 乗り物と街 | 乗り物の測り（`atelier/bench/`）のために AtelIer で描いた絵（種 7） |

## わざと変えた所を認める

止まった塊の比べの絵（左から、元の絵・前の版・今の版・塊の印）を見て、良くするために変えた所なら、出力の「認めるときの記録」を
`accepted.json` に写して `理由` に 1 行書く。1 件で認めるのは、同じ絵・工程・種類・場所・色の塊 1 つだけ。塊が大きくなったり、
記録に無い工程まで続いたりすれば、また止まる。マージのあとは前の版の色が変わるので効かなくなる。「当たる塊の無い記録」と出たら消してよい。
