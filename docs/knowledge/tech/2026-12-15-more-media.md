# 画材を足す: 重ね方が今の画材と違う物だけを足す

- 日付: 2026-12-15
- 語: 画材,鉛筆の硬さ,H,2B,木炭,パステル,ソフトパステル,筆ペン,墨,かすれ,練り消し,こすれ,頭打ち,クレヨン,ボールペン,丸ペン,油彩,アクリル,ガッシュ,不透明水彩,マーカー

## 情報

- 鉛筆の芯は黒鉛と粘土を混ぜた物で、粘土が多いほど硬く（H）、紙に付く黒鉛が少なく薄い線になる。柔らかい芯（B）ほど黒鉛が多く付いて暗い。硬い芯だけでは本当の黒は出ず、暗い所は柔らかい芯で描く（Winsor & Newton「how to understand pencil grades」https://winsornewton.com/blogs/guides/how-to-understand-pencil-grades 、Blick「How to Choose a Drawing Pencil」https://www.dickblick.com/learning-resources/how-to/choose-drawing-pencil/ 。2026-12-15 に検索の要約で確かめました。本文は読んでいません。硬い芯で磨いて光る（burnish）ことは、検索の結果に根拠が無く、確かめていません）
- 木炭は粉が紙に乗るだけで、こすると伸びてぼけ、練り消しで持ち上げやすい。柳・ぶどうの木炭は練った木炭（compressed）より伸びやすく消しやすい（Wikipedia「Charcoal (art)」https://en.wikipedia.org/wiki/Charcoal_(art) ほか。2026-12-15 に検索の要約で確かめました。棒の太さの数字は見つかっていません）
- ソフトパステルは不透明な粉で、明るい色が暗い色の上に乗る。紙の目に粉が溜まり、層を重ねるほど目が埋まって乗らなくなる。上の層を重ねると下の層の粉がこすれて取れる（Jackson's「A Guide to Pastel Painting」https://www.jacksonsart.com/en-us/a-guide-to-pastel-painting 、Michael Newberry「Pastel on Dark Paper – Just Add Light」https://michaelnewberry.com/2015/11/15/pastel-on-dark-paper-just-add-light/ 。2026-12-15 に検索の要約で確かめました）
- 練り消しは押し当てて粉を持ち上げる消しゴムで、濃い所は 1 回では消えきらず、軽く何度か押して薄くする。汚れると吸わなくなる（Wikipedia「Kneaded eraser」https://www.wikipedia.org/wiki/Kneaded_eraser 、RapidFireArt「What is a kneaded eraser」https://rapidfireart.com/2015/05/14/what-is-a-kneaded-eraser-and-how-do-you-use-one/ 。2026-12-15 に検索の要約で確かめました）
- 筆ペンの毛筆の穂先は柔らかく、筆圧と速さで線の太さとかすれが変わる（マイナビおすすめナビ「筆ペンのおすすめ」https://osusume.mynavi.jp/articles/1216/ 。2026-12-15 に検索の要約で確かめました。入り抜きの形を比べた資料は見つかっていません）
- ガッシュ（不透明水彩）は顔料が多く下を覆う（前の調べ: docs/knowledge/tech/brush-media.md）

## 知識

- 足すかどうかは、重ね方（下の色と混ざるか、覆うか、紙の目でかすれるか、重ねて濃くなるか、入り抜き）が今のブラシと違うかで決めた。数値だけ違う物は、ブラシの欄の硬さ・流量で作れるので足さない
- 足した物: 鉛筆（H）は「重ねても濃くならない頭打ち」、木炭は「前の粉を引きずる」、パステルは「不透明で明るい色が乗り、粗い紙の凹に下の色が残る、下の粉を拾う」、筆ペンは「墨が減っても薄まらずに途切れる（かすれ）」、練り消しは「1 回で半分ほど持ち上げる」。どれも今のブラシに無い
- 足さなかった物と理由: 2B などの柔らかい鉛筆（今の鉛筆と濃さの数値だけの違い）、シャープペンシル（鉛筆の芯の太さの違い）、丸ペン（細いペンと同じ、筆圧の効き方の数値の違い）、ボールペン（細い線の掛け算で、色鉛筆とマーカーの組み合わせで出せる）、油彩・アクリル（筆の塗り込みと同じ）、ガッシュ・不透明水彩（ペンキと同じ）、マーカーの種類（水性の筋むらは 1 本の中で濃くなる build-up で、今の鉛筆と同じ描き方になる）、クレヨン（違いの本体は水彩をはじくこと（ろうの抵抗）で、画素ごとに画材を覚える仕組みが要る。今は入れていない）
- 頼みの言葉では、パステルカラー（淡い色）は色の語で、画材の指定ではない

## アルゴリズム

`atelier/paint/brush.py` と `atelier/paint/canvas.py` の `_paint`・`end_stroke` に足した。値はどれも私の推測。

1. 頭打ち（鉛筆（H）、layer_cap）: 手を離して重ねる前に、レイヤーの濃さ la と線の濃さ sa（不透明度を掛けた物）で、重ねた濃さ la + sa·(1 − la) が cap を超えない sa' = clip((cap − la)/(1 − la), 0, 1) まで線を薄める（cap_layer）。前に描いた所は薄めない
2. こすれ（木炭、smear）: 区切りごとに、a の所のレイヤーの絵を b へ、縁のやわらかい丸 × 強さで混ぜる。混ぜるのは a の方が濃い画素だけ（空の所で引きずると、前の線を白く抜いた）。人の手の線だけ（道具の作業（AI）は手本の色で置く。筆の塗り込みと同じ決まり）。選択範囲の外は手を離したときに戻す
3. 粗い紙の目（木炭・パステル、coarse）: 紙の目の上限を、水彩の粒と同じ 2 倍の模様（granule_map）で決める。点ごとの乱数の抜けは使わない（どの点も同じ抜け方で、間隔ごとに線の縁に点線の列が出た）
4. かすれ（筆ペン、dry_fade）: 水彩と同じ wash（1 本の中は濃い方を取る）で描き、水の残りが減ったときの上限を max_alpha·(1 − dry_fade·(1 − 残り)) にする。dry_fade 0.15 では濃さはほぼ保ったまま、紙の目の上限（grain + 0.9·乾き）で凹が抜ける
5. 持ち上げ（練り消し、blend "erase"）: wash で 1 本の線の濃さを max_alpha（0.5）までにし、手を離したときに DestinationOut でレイヤーへ重ねる。1 本では残り 1 − 0.5、2 本では 0.25

## 技術

- `atelier/paint/brush.py`: Brush の項目（coarse・smear・layer_cap・dry_fade、blend の erase）、PRESETS の後ろの 5 つ、cap_layer、smear、tooth_cap と apply_tooth の coarse、stamp の粗い紙の目の点
- `atelier/paint/canvas.py`: BLEND_MODES の erase、_paint（こすれ・かすれの上限・粗い紙の目）、end_stroke（頭打ち・こすれの選択範囲）
- 道具の名前: `tool_ops.BRUSH_OF`・`stroke_render.BRUSH_OF`・`tool_motion.TOOLS`・`brush_reveal.TOOL_STYLES` に hard_pencil・charcoal・pastel・brush_pen（練り消しは tool_ops と tool_motion だけに kneaded_eraser）
- 頼みの語: `phases.request_tool_medium`（TOOL_MEDIUM_WORDS を request_medium より先に見る）。窓の線の工程の筆だけを替え、模型に渡す言葉は request_medium のまま
- 試験: `tests/test_brush_more_media.py`

## 実装

- 2026-12-15: 上の技術を入れた。工程の既定の画材の表（ラフ画は鉛筆、アタリは色鉛筆、線画はペン、清書は G ペン、色の工程は筆）は変えていない
- 測った数字（atelier/bench/paint_quality_bench の canvas、太さ 24〜30、draw_stroke）
  - 同じ所を 3 回なぞった濃さ: 鉛筆（H） 0.34・0.42・0.42、鉛筆 0.81・0.96・0.99、木炭 0.75・0.96・0.99、パステル 0.69・0.87・0.94
  - 暗い青（ペンキ）の上に明るい黄: 明るさの平均（ばらつき）はパステル 144（24）、鉛筆 183（16）、色鉛筆 42（1）、ペンキ 214（0.3）
  - こすれ（暗い線を明るい灰色でまたいだあと、線の右と遠くの明るさの差。x 165〜205）: 木炭 5.1、鉛筆 0.2、パステル −2.0
  - 1,360 画素の線の頭と尾の濃さ: 筆ペン 0.97 → 0.62（尾の 21% が 0.5 未満で抜け、7% が 0.85 を超える黒）、G ペン 1.0 → 1.0、水彩 0.43 → 0.15
  - 黒い面を練り消しで 1 回・2 回なぞったあとの濃さ: 0.50・0.25（消しゴムは 0）
