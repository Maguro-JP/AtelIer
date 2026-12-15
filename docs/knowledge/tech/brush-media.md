# ブラシごとに実在の画材の性質を持たせ、役目と描き味を分ける

- 日付: 2026-12-13
- 語: ブラシ,馴染ませ,色混ぜ,指先,ぼかし,水彩,透明水彩,wet edge,にじみ,縁の溜まり,粒,granulation,マーカー,アルコールマーカー,色鉛筆,Gペン,入り抜き,wash,掛け算

## 情報

- 水彩の効果は、ドライブラシ・縁の溜まり（edge darkening）・バックラン・粒（granulation）・にじみ・グレーズ（重ね塗り）に分けられる。縁の溜まりは、乾いた紙に置いた線で、紙のサイジングと表面張力が広がりを止め、乾くにつれて顔料が線の中から縁へ移って濃い跡を残すことで起きる。粒は顔料が紙の凹凸を強調する粒状の質で、紙が濡れているほど強い。グレーズは乾いた塗りの上に薄い透明な層を重ねることで、色は混ぜたのではなく重なりで見える（Curtis ほか「Computer-Generated Watercolor」SIGGRAPH 1997、https://grail.cs.washington.edu/projects/watercolor/paper_tiny.pdf 。2026-12-13 に本文の 2.2 節を読んで確かめました）
- ドライブラシは、ほとんど乾いた筆を浅い角度で当てると、荒い紙の凸だけに絵の具が付き、途切れた不揃いな跡になる（同じ論文の 2.2 節）
- 粒は、顔料が結合剤から離れて、目の荒い紙の凹に溜まる性質で、荒い紙ほど強く出る（Winsor & Newton「granulation techniques watercolour」https://uk.winsornewton.com/blogs/guides/granulation-techniques-watercolour 。作り手の解説。2026-12-13 に検索で確かめました）
- ガッシュは顔料が多く不透明で、紙と下の色を覆うので、平らな色面に使う。透明水彩はその逆で透ける（Winsor & Newton「difference between watercolour and gouache whites」https://eu.winsornewton.com/en-row/blogs/guides/difference-between-watercolour-and-gouache-whites 。2026-12-13 に検索で確かめました）
- アルコールマーカーは、同じ色を重ねるほど濃くなる。濃い色に薄い色を重ねると 2 つの色が混ざる（Copic「The Basics: Layering Colors」https://www.copicmarkers.com/blogs/educational/the-basics-layering-colors と「Nature, Coloring Leaves」。作り手の解説。2026-12-13 に検索で確かめました）
- 色鉛筆（Faber-Castell）は、明るい色は透け、暗い色は覆う。色を重ねるほど鮮やかさが増す。紙によって重ねられる層の数と跡の見え方が大きく変わる（Faber-Castell「Coloring Techniques」https://fabercastell.com/pages/coloring-techniques 。2026-12-13 に検索で確かめました）
- Krita の描き方には build-up（不透明度を点ごとに掛ける）と wash（不透明度を 1 本の線にまとめて掛けてから重ねる）がある（Krita の文書「Opacity and Flow」https://docs.krita.org/en/reference_manual/brushes/brush_settings/opacity_and_flow.html 。2026-12-13 に読んで確かめました）
- Procreate の Brush Studio には、塗りの重なり方（Rendering の Glaze と Blending）と、縁を濃くする Burnt edges、縁をぼかす Wet edges がある（Procreate Handbook「Brush Studio」https://help.procreate.com/procreate/handbook/brushes/brush-studio 。2026-12-13 に検索で確かめました。設定の幅の数字は確かめていません）
- CLIP STUDIO PAINT のブラシには「入り抜き」の設定があり、入れると描き始めと終わりが細くなる（CLIP STUDIO ASSETS の素材の説明 https://assets.clip-studio.com/en-us/detail?id=2183868 。公式ヘルプの該当の頁は検索で見つからず、読んでいません）
- Krita の Color Smudge のブラシは、筆に色を持たせ、なぞった所の色を取り込みながら塗る（smudge length・dulling。Krita の文書「Color Smudge Brush Engine」https://docs.krita.org/Color_Smudge 。2026-12-13 に検索の結果に出た頁の名前だけ確かめました。本文の数値は読んでいません）
- G ペンは筆圧で強弱が出て、丸ペンは細い線、ミリペンはミリ単位の均一な線に向き、主線は G ペン、細部は丸ペンと使い分ける（前の調べ: docs/knowledge/tech/2026-12-12-gpen-line.md、docs/knowledge/tech/2026-12-06-drawing-tools.md）

## 知識

- 画材の違いは、太さや濃さの数値より「重ね方」に出る。透明な画材（水彩・アルコールマーカー・色鉛筆）は下の色が透け、重なりは光を 2 回吸うので掛け算で暗くなる。不透明な画材（ガッシュ・ペンキ）は下を覆う
- 1 回の塗りの中と、重ねた所は別物。水彩とマーカーの 1 回の塗りは中が均一で、乾いた上に重ねた所だけ濃くなる。点ごとに濃さを足すデジタルの描き方（build-up）では、筆圧や速さで点の重なりが変わるたびに 1 本の中にむらが出る。1 本の中は濃い方を取り、重ねるのは線の単位にすると、この性質になる（Krita の wash と同じ考え）
- 紙の凹凸は 2 つの向きで効く。鉛筆・色鉛筆・ドライブラシ・水の尽きた筆は凸にだけ付く（凹が白く残る）。水彩の粒は凹に溜まる（凹が濃い）
- 縁の溜まりは、乾くときに起きる。描いている間ではなく、線を描き終えた（手を離した）ときに掛けるのが、実物の順番と合う
- 筆（油彩・アクリル）は、塗った先の色を筆に取り込み、混ぜながら塗り進む。これが不透明に覆うペンキとの役目の違いになる
- 色を馴染ませる道具は、役目で 3 つに分かれる。ぼかしは形ごとぼかす、指先は絵をつまんで引きずる、馴染ませ（色混ぜ）は色を運びながら境目を色の移り変わりにする。点の中の平均の 1 色へ寄せるだけでは、境目の両側が同じ 1 色の帯になり、移り変わりにならない
- G ペンの入りは、筆圧の無いマウスでも描き始めを細くすると出る。抜きは線の終わりが分からないと作れないので、筆圧に任せる

## アルゴリズム

入力は 1 本の線の区切り（a から b、筆圧）。ブラシの性質ごとに次を足す（`atelier/paint/canvas.py` の `_paint`・`end_stroke`、`atelier/paint/brush.py`）。

1. wash（水彩・マーカー）: 区切りの点を、線の下書きとは別の下書きに流量 1 で描き、上限（max_alpha × 水の残り）と紙の模様で抑えてから、線の下書きへ「透明度の大きい方を取る」で重ねる（wash_merge。上限で抑える処理と写す処理を 1 回の配列の読みにまとめた）。1 本の中は濃さを足さないので均一で、上限を区切りごとに変えても前に塗った所は薄くならない
2. 水の残り（水彩）: 線の長さ L、太さ s、尽きるまでの長さ D·s で、k = L / (D·s) を smoothstep に通し、残り = 1 − 0.65·k。残りが減るほど上限を下げ、紙の凸だけに付く紙の目（grain）を最大 0.9 足す（かすれ）
3. 粒（水彩）: 紙の模様を 2 倍に広げてならした高さ t（0〜1）で、上限に 1 + 1.2·g·(0.5 − t) を掛ける（凹ほど濃い）
4. 縁の溜まり（水彩）: 手を離したとき、線の透明度 a と、半径 max(1.5, 0.12·s) でぼかした透明度 b から、縁 e = max(0, a − b)。新しい透明度 = a·(1 − 0.35·w) + 2.2·w·e（w は強さ）。色は前乗算のまま同じ割合で直す
5. 掛け算（水彩・マーカー・色鉛筆）: 線の下書きをレイヤーへ Multiply で重ねる。描いている途中の見せ方も、同じ式でそのレイヤーの絵とだけ掛ける（下のレイヤーまで掛けると、手を離したときに色が変わる）
6. 塗り込み（筆）: 区切りの終わりの下（半径 0.35·s）の色を、濃さで重みを付けて平均し、筆の色へ pickup × 塗ってある濃さ × 動いた長さの割合だけ混ぜ、選んだ色へ 0.12 × 同じ割合だけ戻す。色は 1/64 刻みにそろえて点の作り置きを膨らませない。取り込むのは人の手の線だけで、道具の作業（AI）は手本の色を 1 色で置く（取り込んでずれた色を、道具の作業が誤りとみて消しゴムで削り、前の工程の塗りまで欠けたため）
7. 入り（Gペン）: 描き始めから L の所で、筆圧に smoothstep(L / (1.2·s)) を掛ける
8. 芯（細いペン）: 点の濃さの一番濃い所が 1 に届かない細い点（1〜2 画素）は、一番濃い所で割って芯を 1 にする
9. 馴染ませ: 点ごとに、点の中の各画素を、まわり（点の 1/6 の幅の Gaussian）でならした色と筆が運んできた色を mix の割合で混ぜた色へ、強さ × 点の形だけ寄せる。筆の色は点の中の平均を mix の割合で取り込む。前乗算の RGBA のまま混ぜ、色は置かない（mix_dab）
10. 指先: つまんだ絵を縁のやわらかい丸（mix_mask）で置く所へ重ねる。縁のくっきりした丸で重ねると、引きずった跡が丸の縁の縞になった

## 技術

- `atelier/paint/brush.py`: Brush の項目（role・blend・wash・wet_edge・granulation・dry_out・pickup・taper・crisp）、wash_merge、water_load、taper_gain、wet_edge、granule_map、picked_color、apply_tooth の上限が 1 つの数のときの近道、Dabs の crisp、Brush.copy
- `atelier/paint/canvas.py`: _paint（wash・入り・塗り込み）、end_stroke（縁の溜まり・掛け算）、with_buffer と LayerItem.paint・flatten（描いている途中の掛け算の見せ方）、_picked
- 試験: `tests/test_brush_media.py`（水彩の透けと重ね・縁・水の尽き、マーカーの均一と重ね、鉛筆の紙の目、色鉛筆の混ざり、Gペンの入り、細いペンの芯、筆の塗り込み、全ブラシの見分け、穂先の画像、ツールチップ、消しゴムが変わらないこと、馴染ませの境目の色の差が人の入力と AI の道具の経路で 3 割未満になること、色を置かないこと、元に戻せること）

## 実装

- 2026-12-13: 上の技術をブラシに入れた。各ブラシの役目は `PRESETS` の role に書き、ブラシの欄のツールチップに出す（`atelier/app/main_window.py`）
- 直す前に見つけた不具合: キャンバスのブラシは `Brush(**b.to_dict())` で写していて、to_dict が穂先の画像を落とすため、ペンキ・スプレー・ドライブラシがアプリでは丸い点で描いていた。`Brush.copy` で穂先ごと写すよう直した
- 2026-12-13: 馴染ませのブラシを足し、指先の縁をやわらかくした。境目の色の差（y 80〜120 の列ごとの縦の隣の差の一番大きい所の平均、RGB の差の和）は、なぞる前 464、馴染ませ 37 前後、ぼかし 83、指先 123（直す前の指先。同じジグザグ、太さ 40）
- 数字（Canvas.draw_stroke、1200×900、1000 画素の曲線、太さ 24、5 回の中央値）は、直す前と後を同じ条件で測り、下に書く
- 2026-12-15: 重ね方の違う画材（鉛筆（H）・木炭・パステル・筆ペン・練り消し）を足した。調べたことと数字は docs/knowledge/tech/2026-12-15-more-media.md
