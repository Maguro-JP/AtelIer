# 画素の数で決め打ちした閾値と、絵の大きさ

閾値の多くは、試験の小さな絵（短い辺 64〜256 画素、Pro の試験は 228×280）で決めている。利用者の絵は、AI の欄の既定
（`atelier/app/main_window.py` の size_pick の初めの項目、縦 832×1216）で描き、起動したときのキャンバス
（`Canvas.new_canvas` の既定、1200×1600）へ置く。線の太さ・塊の大きさ・縁のぼけは、試験の絵の 3〜6 倍になる。
画素の数のままの閾値は、大きな絵では効き方が変わる（小さな絵で消えていたゴミが大きな絵で残る、など）。

## 洗い出し方

`atelier/ai/` と `atelier/paint/` の全部の行から、次の形を機械で拾い、拾った行を読んで分けた。

- ぼかし（`GaussianBlur(n)`、`gaussian_filter(x, n)`、`BoxBlur(n)`）
- 窓（`MedianFilter`・`MaxFilter`・`MinFilter`・`ModeFilter`、`*_filter(size=n)`）
- 太らせ・削り（`binary_dilation`・`binary_erosion`・`binary_opening`・`binary_closing` の `iterations=n`）
- 構造要素（`np.ones((n, n))`、`disk(n)`）
- 面積・塊の大きさ（`sizes < n`、`area > n`、`min_size=n`）と距離（`distance_transform_edt(...) <= n`）
- モジュールの定数のうち、注に「画素・半径・幅・距離・窓・太さ・ぼかし・塊・縁」があり、割合・倍・明るさ・色の差でない物

拾った 261 行の分け方:

| 大きさで効き方が | 行 |
|---|---|
| 変わる | 208 |
| 変わらない（隣どうしのつながり） | 25 |
| 変わらない（1 画素の隣） | 24 |
| 変わらない（決まった作業の大きさに縮めて測る） | 4 |

「変わらない」は、3×3 のつながり（隣どうし）、1 画素の隣、決まった作業の大きさ（`WORK_SIDE` など）に縮めてから測る物。
「変わる」の多いファイル: `ai/phase_tools.py`（20）、`ai/scene_strokes.py`（16）、`ai/trace_lines.py`（16）、`ai/rough_strokes.py`（14）、`ai/finishers.py`（13）、`paint/brush_reveal.py`（12）、`ai/engine.py`（9）、`paint/detail_inset.py`（8）。

機械で拾った候補なので、取りこぼし（式の中の数、変数を経た数）と、拾いすぎ（数を数える定数）がある。
直すときは、その行を読んで、閾値が「模型の描いた絵の中の物（塊・縁のぼけ）の大きさ」を表すか、「道具が引いた線」
（太さは mm と画素の下限で決まり、絵の大きさに比例しない）を表すか、「画素の処理の単位（隣の 1 画素、3×3 のつながり、
粒の窓）」を表すかを決める。比例させるのは 1 つめだけにする（下の「比例させて試し、戻した物」）。検品の閾値を比例させるときは、
大きな絵で緩くならない向きだけにする（検品を緩めない）。

## 担当外の行

段差（`light_steps`・`STEP_FLAT`・`REF_PULL_MOST` まわり）と、線の斑点（`keep_lines`、`flat_color` の縁、目のハイライト）は
別の担当が直している。その行は表に「担当」を書き、触っていない（段差の担当（light_steps） 9 行、線の斑点の担当（keep_lines・線の欠片） 8 行、線の斑点の担当（目のハイライト） 6 行、線の斑点の担当（flat_color の縁） 3 行）。

## 比例させて試し、戻した物

| 閾値 | 試した形 | 結果 |
|---|---|---|
| `phase_tools.DUST_MAX_PIXELS`（ゴミとみる塊の面積の上限。`_dust_labels` と `edge_leftovers`） | 64 ×（短い辺 / 256）²（256 画素以下は 64 のまま。832×1216 で 676） | 戻した。黒い丸だけの確かめでは良くなったが、窓の経路の品質台で、清書の右の眉と、マフラーの短い線を「ゴミ」として消した |

黒い丸だけの確かめ（剣士の絵を白い紙に置き、直径を短い辺に比例させた黒い丸を 3 つ置いて `pt.dust` で数えた）:

| 絵の大きさ | 丸の直径 | 64 のままで見つけた丸 | 比例させて見つけた丸 |
|---|---|---|---|
| 256×384 | 3 | 3 / 3 | 3 / 3 |
| 832×1216 | 10 | 0 / 3 | 3 / 3 |
| 1200×1600 | 14 | 0 / 3 | 3 / 3 |

戻した理由: Pro の線の太さは、絵の大きさに比例しない。清書の G ペンは mm で太さを決め（`scene_strokes.GPEN_*_MM`）、
画素の下限（`GPEN_FLOOR`）を持つので、832×1216 の絵の線の塊の面積は、短い辺の 2 乗ではなく、ほぼ 1 乗で増える。
面積の上限を 2 乗で広げると、`_dust_labels` の「主役の中」の元（面積が上限より大きい塊の穴埋め）から眉のような中くらいの
線の塊が外れ、主役の外の孤立した塊として消された（清書の 486 画素が消えた）。ゴミの面積を比例させるなら、色の塊（模型の描いた
点）と、道具で引いた線の塊を分けて測る。そこで `phase_tools._dust_dots` が丸い点だけを選び、上限を 2 乗で広げる
（丸い点は、面積が中に入る一番大きい円の `DUST_DOT_ROUND` 倍までの塊）。線の塊は 64 のまま（B-445）。

閾値を比例させるかは、その閾値が測る物が「模型の描いた絵の中の物」（大きさに比例する）か、「道具が引いた線」（mm と画素の
下限で決まり、比例しない）か、「画素の処理の単位」（比例しない）かで決める。どれか決めずに比例させると、上の眉のように壊す。

## 利用者と同じ経路の品質台

`atelier/bench/hires_bench.py`（Actions の `hires-bench`、手で回す）。窓を開き、AI の欄の既定の大きさのまま Pro で描くを押し、
描き終わるまで待ち、キャンバスに見えている絵の黒い斑点・白い線・段差・塗り残しを、模型が初めに描いた土台と比べて数える。
物差しは短い辺に対する割合で持つ。数字の記録は下に足していく。

### 記録

2026-12-20、手元、偽の模型（剣士の絵を返す。描き重ねと直しは絵を少し明るくするだけ）と崩れを返さない偽の検品。AI の欄の既定の
大きさは 832×1216、起動したときのキャンバスは 1200×1600 だった。Pro で描くと、キャンバスは描いた絵の大きさ（832×1216）に
置き換わる（`pro_tool_draw` の `new_canvas(*img.size)`）。道具の再生を 20 倍の速さ（`BENCH_TOOL_RATE=20`）にしても、
仕上げの工程の道具が描き終わるまでに 100 分を超えた（手元の 4 コアの機械。2 本を同時に流した）ので、描き終わる前の
キャンバス（110 分の時点）で数えた。工程の絵は描き終わっていて、キャンバスは土台と平均 1.26（0〜255）しか違わなかった。

| 絵 | 黒い斑点（個 / 画素） | 白い線（画素） | 段差（画素） | 塗り残し（画素） |
|---|---|---|---|---|
| キャンバス（110 分の時点） | 0 / 0 | 0 | 1 | 0 |
| 下塗りの工程の絵 | 3 / 7 | 115 | 774 | 33 |
| 下塗りの直しの工程の絵 | 4 / 10 | 763 | 806 | 33 |
| 影の工程の絵 | 4 / 10 | 0 | 166 | 1 |
| 明暗の工程の絵 | 3 / 6 | 0 | 47 | 0 |
| ハイライト・仕上げの工程の絵 | 0 / 0 | 0 | 1 | 0 |

偽の模型は毎回同じ絵を返すので、利用者の環境で出る崩れ（模型が描き重ねで作る斑点や段）はこの回には出ない。
利用者の崩れは、本物の模型の回（Actions の hires-bench）で数える。本物の模型の回はまだ流していない
（workflow_dispatch の workflow は、既定のブランチに入るまで手で回せない）。



## 表

| ファイル:行 | 関数 | 種類 | 値 | 大きさで効き方が | 担当 | 直し |
|---|---|---|---|---|---|---|
| `ai/atari_guides.py:40` | `（モジュール）` | 定数 | 2 | 変わる |  |  |
| `ai/atari_guides.py:64` | `_outline` | 構造要素 | 3 | 変わる |  |  |
| `ai/atari_guides.py:304` | `_regions_from_mask` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/atari_guides.py:338` | `find` | 太らせ・削り（回数） | 3 | 変わる |  |  |
| `ai/atari_guides.py:550` | `alignment` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `ai/atari_strokes.py:583` | `_figure` | 定数 | 1.1 | 変わる |  |  |
| `ai/atari_strokes.py:1183` | `_skin_arm` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/atari_strokes.py:1296` | `_thin_arm` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/atari_strokes.py:2197` | `_objects` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `ai/body_frame.py:22` | `（モジュール）` | 定数 | 3 | 変わる |  |  |
| `ai/body_frame.py:82` | `local_mask` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `ai/border_lines.py:22` | `（モジュール）` | 定数 | 4.0 | 変わる |  |  |
| `ai/edit_tools.py:26` | `_labels` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/edit_tools.py:65` | `despeckle` | 窓（中央値・最大・最小） | 9 | 変わる |  |  |
| `ai/engine.py:1072` | `seams` | 窓（中央値・最大・最小） | 9 | 変わる |  |  |
| `ai/engine.py:1073` | `seams` | 窓（中央値・最大・最小） | 9 | 変わる |  |  |
| `ai/engine.py:1086` | `grad` | 窓（中央値・最大・最小） | 2 | 変わる |  |  |
| `ai/engine.py:1097` | `erase` | 窓（中央値・最大・最小） | 9 | 変わる |  |  |
| `ai/engine.py:1134` | `detail` | ぼかし | 3 | 変わる |  |  |
| `ai/engine.py:1140` | `detail` | 窓（中央値・最大・最小） | 9 | 変わる |  |  |
| `ai/engine.py:1141` | `detail` | 窓（中央値・最大・最小） | 15 | 変わる |  |  |
| `ai/engine.py:1142` | `detail` | 窓（中央値・最大・最小） | 15 | 変わる |  |  |
| `ai/engine.py:2108` | `hires_inpaint` | ぼかし | 3 | 変わる |  |  |
| `ai/eye_strokes.py:56` | `（モジュール）` | 定数 | 2 | 変わる | 線の斑点の担当（目のハイライト） | 表だけ（担当外） |
| `ai/eye_strokes.py:64` | `（モジュール）` | 定数 | 4.0 | 変わる | 線の斑点の担当（目のハイライト） | 表だけ（担当外） |
| `ai/eye_strokes.py:66` | `（モジュール）` | 定数 | 1.5 | 変わる | 線の斑点の担当（目のハイライト） | 表だけ（担当外） |
| `ai/eye_strokes.py:67` | `（モジュール）` | 定数 | 10.0 | 変わる | 線の斑点の担当（目のハイライト） | 表だけ（担当外） |
| `ai/eye_strokes.py:188` | `_find_holes` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） | 線の斑点の担当（目のハイライト） | 表だけ（担当外） |
| `ai/face_features.py:185` | `keep` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `ai/face_features.py:191` | `keep` | ぼかし | 2 | 変わる |  |  |
| `ai/figure_details.py:12` | `（モジュール）` | 定数 | 1024 | 変わる |  |  |
| `ai/figure_details.py:14` | `（モジュール）` | 定数 | 2.6 | 変わる |  |  |
| `ai/figure_details.py:34` | `skin` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/figure_details.py:52` | `regions` | 太らせ・削り（回数） | 3 | 変わる |  |  |
| `ai/figure_details.py:108` | `lines` | 構造要素 | 3 | 変わる |  |  |
| `ai/figure_details.py:117` | `lines` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/figure_guess.py:51` | `apart` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/figure_ink.py:263` | `paths` | 距離 | 1.3 | 変わる |  |  |
| `ai/figure_ink.py:305` | `_pen_paths` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/finish_recipes.py:106` | `_states` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/finish_recipes.py:115` | `_states` | ぼかし | 1.5 | 変わる |  |  |
| `ai/finish_recipes.py:187` | `render_pass` | 太らせ・削り（回数） | 3 | 変わる |  |  |
| `ai/finish_recipes.py:197` | `render_pass` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `ai/finishers.py:52` | `_remove_dust` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/finishers.py:63` | `_remove_dust` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/finishers.py:74` | `_clean_apply` | 窓（中央値・最大・最小） | 3 | 変わる |  |  |
| `ai/finishers.py:93` | `_clean_apply` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/finishers.py:180` | `_detail_apply` | ぼかし | 2 | 変わる |  |  |
| `ai/finishers.py:186` | `_detail_apply` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/finishers.py:189` | `_detail_apply` | ぼかし | 4.0 | 変わる |  |  |
| `ai/finishers.py:201` | `_detail_apply` | 定数 | 6 | 変わる |  |  |
| `ai/finishers.py:427` | `flaw_pixels` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/finishers.py:447` | `repair` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `ai/finishers.py:504` | `is_line_sketch` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `ai/finishers.py:692` | `structural_lines` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/finishers.py:704` | `color_edges` | ぼかし | 1.0 | 変わる |  |  |
| `ai/finishers.py:726` | `preserve_lines` | 太らせ・削り（回数） | 3 | 変わる |  |  |
| `ai/finishers.py:729` | `preserve_lines` | ぼかし | 3.0 | 変わる |  |  |
| `ai/finishers.py:733` | `fill` | ぼかし | 3.0 | 変わる |  |  |
| `ai/finishers.py:886` | `_mask_box` | 定数 | 24 | 変わる |  |  |
| `ai/finishers.py:943` | `breakage` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/finishers.py:988` | `guard` | ぼかし | 3 | 変わる |  |  |
| `ai/finishers.py:1121` | `limit` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/finishers.py:1125` | `limit` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `ai/finishers.py:1135` | `limit` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/finishers.py:1141` | `limit` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/garment_finish.py:115` | `correct` | ぼかし | 1.1 | 変わる |  |  |
| `ai/hair_strokes.py:18` | `（モジュール）` | 定数 | 320 | 変わる |  |  |
| `ai/hair_strokes.py:55` | `mask` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/hair_strokes.py:84` | `mask` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/hair_strokes.py:119` | `_edge_at_full` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/ink_order.py:25` | `（モジュール）` | 定数 | 4 | 変わる |  |  |
| `ai/ink_source.py:14` | `（モジュール）` | 定数 | 6 | 変わる |  |  |
| `ai/ink_source.py:16` | `（モジュール）` | 定数 | 24 | 変わる |  |  |
| `ai/light_steps.py:29` | `（モジュール）` | 定数 | 2 | 変わる | 段差の担当（light_steps） | 表だけ（担当外） |
| `ai/light_steps.py:114` | `highlight` | 定数 | 16 | 変わる | 段差の担当（light_steps） | 表だけ（担当外） |
| `ai/light_steps.py:121` | `highlight` | 定数 | 1.0 | 変わる | 段差の担当（light_steps） | 表だけ（担当外） |
| `ai/light_steps.py:190` | `from_reference` | 定数 | 7 | 変わる | 段差の担当（light_steps） | 表だけ（担当外） |
| `ai/light_steps.py:208` | `_smooth_rest` | ぼかし | 1.5 | 変わる | 段差の担当（light_steps） | 表だけ（担当外） |
| `ai/light_steps.py:209` | `_smooth_rest` | 窓（中央値・最大・最小） | 5 | 変わる | 段差の担当（light_steps） | 表だけ（担当外） |
| `ai/light_steps.py:210` | `_smooth_rest` | 窓（中央値・最大・最小） | 5 | 変わる | 段差の担当（light_steps） | 表だけ（担当外） |
| `ai/light_steps.py:313` | `split_finish` | 構造要素 | 3 | 変わらない（隣どうしのつながり） | 段差の担当（light_steps） | 表だけ（担当外） |
| `ai/light_steps.py:549` | `apart` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） | 段差の担当（light_steps） | 表だけ（担当外） |
| `ai/logo_maker.py:110` | `remove_background` | 窓（中央値・最大・最小） | 3 | 変わる |  |  |
| `ai/logo_maker.py:264` | `outline` | 窓（中央値・最大・最小） | 2 | 変わる |  |  |
| `ai/morphology.py:3` | `（モジュール）` | 窓（中央値・最大・最小） | 2 | 変わる |  |  |
| `ai/phase_dirt.py:18` | `（モジュール）` | 定数 | 14 | 変わる |  |  |
| `ai/phase_dirt.py:19` | `（モジュール）` | 定数 | 2 | 変わる |  |  |
| `ai/phase_dirt.py:50` | `speck_mask` | 窓（中央値・最大・最小） | 7 | 変わる |  |  |
| `ai/phase_dirt.py:60` | `speck_mask` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/phase_dirt.py:100` | `dirt` | 構造要素 | 3 | 変わる |  |  |
| `ai/phase_dirt.py:102` | `dirt` | 構造要素 | 5 | 変わる |  |  |
| `ai/phase_dirt.py:106` | `dirt` | ぼかし | 2.0 | 変わる |  |  |
| `ai/phase_dirt.py:115` | `dirt` | ぼかし | 2.0 | 変わる |  |  |
| `ai/phase_tools.py:18` | `（モジュール）` | 定数 | 12 | 変わる | 線の斑点の担当（keep_lines・線の欠片） | 表だけ（担当外） |
| `ai/phase_tools.py:28` | `（モジュール）` | 定数 | 64 | 変わる |  | 丸い点だけ比例させる（`_dust_dots`。B-445） |
| `ai/phase_tools.py:30` | `（モジュール）` | 定数 | 8 | 変わる |  |  |
| `ai/phase_tools.py:32` | `（モジュール）` | 定数 | 24 | 変わる |  |  |
| `ai/phase_tools.py:52` | `（モジュール）` | 定数 | 18 | 変わる | 線の斑点の担当（keep_lines・線の欠片） | 表だけ（担当外） |
| `ai/phase_tools.py:83` | `（モジュール）` | 定数 | 2.5 | 変わる | 線の斑点の担当（目のハイライト） | 表だけ（担当外） |
| `ai/phase_tools.py:202` | `_erode` | 窓（中央値・最大・最小） | 2 | 変わる |  |  |
| `ai/phase_tools.py:210` | `_dilate` | 窓（中央値・最大・最小） | 2 | 変わる |  |  |
| `ai/phase_tools.py:307` | `_outline_bridges` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/phase_tools.py:510` | `weight_lines` | 構造要素 | 3 | 変わらない（隣どうしのつながり） | 線の斑点の担当（keep_lines・線の欠片） | 表だけ（担当外） |
| `ai/phase_tools.py:523` | `weight_lines` | 構造要素 | 3 | 変わらない（隣どうしのつながり） | 線の斑点の担当（keep_lines・線の欠片） | 表だけ（担当外） |
| `ai/phase_tools.py:635` | `ink_levels` | 窓（中央値・最大・最小） | 5 | 変わる | 線の斑点の担当（keep_lines・線の欠片） | 表だけ（担当外） |
| `ai/phase_tools.py:643` | `ink_levels` | 構造要素 | 3 | 変わらない（隣どうしのつながり） | 線の斑点の担当（keep_lines・線の欠片） | 表だけ（担当外） |
| `ai/phase_tools.py:941` | `_components` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/phase_tools.py:1107` | `_speck_components` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/phase_tools.py:1118` | `_bump_components` | 窓（中央値・最大・最小） | 5 | 変わる |  |  |
| `ai/phase_tools.py:1119` | `_bump_components` | 窓（中央値・最大・最小） | 5 | 変わる |  |  |
| `ai/phase_tools.py:1148` | `revert_new_specks` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/phase_tools.py:1193` | `grain` | 窓（中央値・最大・最小） | 3 | 変わる |  |  |
| `ai/phase_tools.py:1201` | `flatten_base` | 窓（中央値・最大・最小） | 5 | 変わる |  |  |
| `ai/phase_tools.py:1221` | `blotch_mask` | 窓（中央値・最大・最小） | 9 | 変わる |  |  |
| `ai/phase_tools.py:1251` | `blotch_mask` | 面積・塊の大きさ | 1024 | 変わる |  |  |
| `ai/phase_tools.py:1545` | `edge_leftovers` | 太らせ・削り（回数） | 3 | 変わる |  |  |
| `ai/phase_tools.py:1588` | `line_pixels` | 面積・塊の大きさ | 16 | 変わる | 線の斑点の担当（keep_lines・線の欠片） | 表だけ（担当外） |
| `ai/phase_tools.py:1614` | `restore_missing_lines` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） | 線の斑点の担当（keep_lines・線の欠片） | 表だけ（担当外） |
| `ai/phase_tools.py:2084` | `pick` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/phase_tools.py:2883` | `_dark_blobs` | 面積・塊の大きさ | 50 | 変わる |  |  |
| `ai/phase_tools.py:3218` | `smooth_streaks` | 定数 | 1.5 | 変わる |  |  |
| `ai/phase_tools.py:3246` | `outline_legs` | 太らせ・削り（回数） | 3 | 変わる |  |  |
| `ai/phases.py:309` | `phase_texts` | 定数 | 12 | 変わる |  |  |
| `ai/phases.py:869` | `_grow` | 窓（中央値・最大・最小） | 2 | 変わる |  |  |
| `ai/phases.py:2262` | `cleanup_flaws` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `ai/plus_ink.py:7` | `_main_mask` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `ai/plus_ink.py:62` | `separate_cast_lines` | 太らせ・削り（回数） | 4 | 変わる |  |  |
| `ai/plus_pipeline.py:451` | `_legacy_trace_ops` | 面積・塊の大きさ | 217 | 変わる |  |  |
| `ai/plus_pipeline.py:475` | `_clean_legacy_ink` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/plus_pipeline.py:484` | `_clean_legacy_ink` | 窓（中央値・最大・最小） | 2 | 変わる |  |  |
| `ai/plus_retouch.py:38` | `repair_dark_mark` | 太らせ・削り（回数） | 3 | 変わる |  |  |
| `ai/post_effects.py:62` | `pixel_art` | 窓（中央値・最大・最小） | 3 | 変わる |  |  |
| `ai/post_effects.py:82` | `lineart` | ぼかし | 3 | 変わる |  |  |
| `ai/post_effects.py:84` | `lineart` | 窓（中央値・最大・最小） | 3 | 変わる |  |  |
| `ai/restyle.py:62` | `（モジュール）` | 定数 | 128 | 変わる |  |  |
| `ai/restyle.py:144` | `lines` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `ai/rough_blocks.py:565` | `leg_sides` | ぼかし | 1.5 | 変わる |  |  |
| `ai/rough_forms.py:633` | `overlap` | 定数 | 2 | 変わる |  |  |
| `ai/rough_forms.py:822` | `body_width` | 構造要素 | 3 | 変わる |  |  |
| `ai/rough_strokes.py:39` | `（モジュール）` | 定数 | 3.0 | 変わる |  |  |
| `ai/rough_strokes.py:662` | `add` | 定数 | 1100 | 変わる |  |  |
| `ai/rough_strokes.py:665` | `add` | 定数 | 1.8 | 変わる |  |  |
| `ai/rough_strokes.py:719` | `subject_mask` | 太らせ・削り（回数） | 3 | 変わる |  |  |
| `ai/rough_strokes.py:744` | `outline_edges` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `ai/rough_strokes.py:853` | `nbrs` | 定数 | 2.5 | 変わる |  |  |
| `ai/rough_strokes.py:898` | `join_lines` | 定数 | 2.5 | 変わる |  |  |
| `ai/rough_strokes.py:901` | `join_lines` | 定数 | 2 | 変わる |  |  |
| `ai/rough_strokes.py:927` | `silhouette_lines` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/rough_strokes.py:1126` | `make` | 定数 | 7.0 | 変わる |  |  |
| `ai/rough_strokes.py:1148` | `_atari_lines` | 定数 | 1800 | 変わる |  |  |
| `ai/rough_strokes.py:1149` | `_atari_lines` | 定数 | 1.4 | 変わる |  |  |
| `ai/rough_strokes.py:1158` | `_atari_lines` | 定数 | 1.2 | 変わる |  |  |
| `ai/rough_strokes.py:1176` | `_atari_lines` | 定数 | 1 | 変わる |  |  |
| `ai/rough_strokes.py:1282` | `_detail_lines` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `ai/rough_strokes.py:1411` | `_tone_lines` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/rough_strokes.py:1428` | `blobs` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/scene_still_forms.py:38` | `singles` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `ai/scene_strokes.py:25` | `_scene_planes` | 距離 | 22 | 変わる |  |  |
| `ai/scene_strokes.py:47` | `_scene_planes` | 太らせ・削り（回数） | 4 | 変わる |  |  |
| `ai/scene_strokes.py:77` | `_compact_regions` | 窓（中央値・最大・最小） | 9 | 変わる |  |  |
| `ai/scene_strokes.py:96` | `_chromatic_regions` | 距離 | 42 | 変わる |  |  |
| `ai/scene_strokes.py:125` | `_foreground_edges` | ぼかし | 1.25 | 変わる |  |  |
| `ai/scene_strokes.py:169` | `points` | 窓（中央値・最大・最小） | 5 | 変わる |  |  |
| `ai/scene_strokes.py:188` | `visible_edges` | 窓（中央値・最大・最小） | 9 | 変わる |  |  |
| `ai/scene_strokes.py:215` | `visible_edges` | 窓（中央値・最大・最小） | 5 | 変わる |  |  |
| `ai/scene_strokes.py:309` | `guides` | 定数 | 1.8 | 変わる |  |  |
| `ai/scene_strokes.py:334` | `guides` | 定数 | 3.0 | 変わる |  |  |
| `ai/scene_strokes.py:335` | `guides` | 定数 | 1.2 | 変わる |  |  |
| `ai/scene_strokes.py:350` | `guides` | 定数 | 1.4 | 変わる |  |  |
| `ai/scene_strokes.py:429` | `_outer_contour` | 距離 | 1.0 | 変わる |  |  |
| `ai/scene_strokes.py:561` | `_gpen_ink` | ぼかし | 2 | 変わる |  |  |
| `ai/scene_strokes.py:1064` | `detail_strokes` | 太らせ・削り（回数） | 4 | 変わる |  |  |
| `ai/scene_strokes.py:1065` | `detail_strokes` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/scene_strokes.py:1069` | `detail_strokes` | 面積・塊の大きさ | 12 | 変わる |  |  |
| `ai/seam_fix.py:20` | `（モジュール）` | 定数 | 1.0 | 変わる |  |  |
| `ai/to_3d.py:30` | `cutout` | 窓（中央値・最大・最小） | 3 | 変わる |  |  |
| `ai/to_3d.py:42` | `_depth` | 窓（中央値・最大・最小） | 3 | 変わる |  |  |
| `ai/trace_lines.py:22` | `（モジュール）` | 定数 | 7 | 変わる |  |  |
| `ai/trace_lines.py:25` | `（モジュール）` | 定数 | 1 | 変わる |  |  |
| `ai/trace_lines.py:29` | `（モジュール）` | 定数 | 2 | 変わる |  |  |
| `ai/trace_lines.py:38` | `（モジュール）` | 定数 | 1.5 | 変わる |  |  |
| `ai/trace_lines.py:42` | `（モジュール）` | 定数 | 3.0 | 変わる |  |  |
| `ai/trace_lines.py:50` | `（モジュール）` | 定数 | 4.0 | 変わる |  |  |
| `ai/trace_lines.py:59` | `（モジュール）` | 定数 | 55.0 | 変わる |  |  |
| `ai/trace_lines.py:62` | `（モジュール）` | 定数 | 12 | 変わる |  |  |
| `ai/trace_lines.py:98` | `（モジュール）` | 定数 | 3 | 変わる |  |  |
| `ai/trace_lines.py:99` | `（モジュール）` | 定数 | 7 | 変わる |  |  |
| `ai/trace_lines.py:100` | `（モジュール）` | 定数 | 3 | 変わる |  |  |
| `ai/trace_lines.py:159` | `_source` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `ai/trace_lines.py:755` | `_cut_light` | 窓（中央値・最大・最小） | 2 | 変わる |  |  |
| `ai/trace_lines.py:976` | `_inside` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `ai/trace_lines.py:977` | `_inside` | 太らせ・削り（回数） | 4 | 変わる |  |  |
| `ai/trace_lines.py:1057` | `agreement` | 定数 | 3 | 変わる |  |  |
| `ai/trace_lines.py:1059` | `agreement` | 定数 | 6 | 変わる |  |  |
| `ai/trace_lines.py:1061` | `agreement` | 定数 | 5 | 変わる |  |  |
| `ai/two_stage.py:351` | `fix_hands` | ぼかし | 4 | 変わる |  |  |
| `ai/underpaint_mend.py:96` | `mend` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `paint/adjust.py:45` | `blur_background` | ぼかし | 1.5 | 変わる |  |  |
| `paint/brush.py:155` | `_dry_tip` | 面積・塊の大きさ | 1 | 変わる |  |  |
| `paint/brush.py:159` | `_dry_tip` | 面積・塊の大きさ | 1 | 変わる |  |  |
| `paint/brush.py:188` | `_dry_tip` | 面積・塊の大きさ | 1 | 変わる |  |  |
| `paint/brush.py:208` | `_dry_tip` | 面積・塊の大きさ | 1 | 変わる |  |  |
| `paint/brush.py:409` | `put` | 定数 | 128 | 変わる |  |  |
| `paint/brush.py:485` | `granule_map` | 構造要素 | 2 | 変わる |  |  |
| `paint/brush_reveal.py:41` | `（モジュール）` | 定数 | 5 | 変わる |  |  |
| `paint/brush_reveal.py:44` | `（モジュール）` | 定数 | 900.0 | 変わる |  |  |
| `paint/brush_reveal.py:51` | `（モジュール）` | 定数 | 14.0 | 変わる |  |  |
| `paint/brush_reveal.py:52` | `（モジュール）` | 定数 | 24.0 | 変わる |  |  |
| `paint/brush_reveal.py:53` | `（モジュール）` | 定数 | 7.0 | 変わる |  |  |
| `paint/brush_reveal.py:57` | `（モジュール）` | 定数 | 4 | 変わる |  |  |
| `paint/brush_reveal.py:370` | `__init__` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `paint/brush_reveal.py:372` | `__init__` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `paint/brush_reveal.py:386` | `__init__` | 太らせ・削り（回数） | 2 | 変わらない（決まった作業の大きさに縮めて測る） |  |  |
| `paint/brush_reveal.py:401` | `__init__` | 窓（中央値・最大・最小） | 5 | 変わらない（決まった作業の大きさに縮めて測る） |  |  |
| `paint/brush_reveal.py:425` | `ridge_of` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `paint/brush_reveal.py:439` | `ridge_of` | 太らせ・削り（回数） | 3 | 変わる |  |  |
| `paint/brush_reveal.py:445` | `ridge_of` | 太らせ・削り（回数） | 3 | 変わる |  |  |
| `paint/brush_reveal.py:446` | `ridge_of` | 太らせ・削り（回数） | 1 | 変わらない（1 画素の隣） |  |  |
| `paint/brush_reveal.py:530` | `run_zig` | 太らせ・削り（回数） | 2 | 変わる |  |  |
| `paint/brush_reveal.py:531` | `run_zig` | 太らせ・削り（回数） | 4 | 変わる |  |  |
| `paint/brush_reveal.py:625` | `trace` | 窓（中央値・最大・最小） | 7 | 変わる |  |  |
| `paint/brush_tip.py:12` | `（モジュール）` | 定数 | 9.0 | 変わる |  |  |
| `paint/brush_tip.py:13` | `（モジュール）` | 定数 | 64.0 | 変わる |  |  |
| `paint/brush_tip.py:14` | `（モジュール）` | 定数 | 5.0 | 変わる |  |  |
| `paint/canvas.py:36` | `（モジュール）` | 定数 | 7 | 変わる |  |  |
| `paint/detail_inset.py:20` | `（モジュール）` | 定数 | 6.0 | 変わる |  |  |
| `paint/detail_inset.py:21` | `（モジュール）` | 定数 | 64.0 | 変わる |  |  |
| `paint/detail_inset.py:22` | `（モジュール）` | 定数 | 180.0 | 変わる |  |  |
| `paint/detail_inset.py:23` | `（モジュール）` | 定数 | 20.0 | 変わる |  |  |
| `paint/detail_inset.py:28` | `（モジュール）` | 定数 | 28.0 | 変わる |  |  |
| `paint/detail_inset.py:30` | `（モジュール）` | 定数 | 200 | 変わる |  |  |
| `paint/detail_inset.py:32` | `（モジュール）` | 定数 | 12 | 変わる |  |  |
| `paint/detail_inset.py:34` | `（モジュール）` | 定数 | 9.0 | 変わる |  |  |
| `paint/drawing_assist.py:113` | `ruler_guides` | 定数 | 3.0 | 変わる |  |  |
| `paint/drawing_assist.py:233` | `recognize` | 面積・塊の大きさ | 12 | 変わる |  |  |
| `paint/fill_ops.py:36` | `（モジュール）` | 定数 | 90 | 変わる |  |  |
| `paint/line_ops.py:184` | `line_ops` | 定数 | 1.0 | 変わる |  |  |
| `paint/plus_reveal.py:143` | `_crumbs_near` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `paint/plus_reveal.py:218` | `_remaining_lines` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `paint/plus_reveal.py:267` | `_remaining_lines` | 構造要素 | 3 | 変わらない（隣どうしのつながり） |  |  |
| `paint/pro_layers.py:467` | `layer_target` | 窓（中央値・最大・最小） | 3 | 変わる | 線の斑点の担当（flat_color の縁） | 表だけ（担当外） |
| `paint/pro_layers.py:643` | `_fill_from_one_neighbour` | 定数 | 3 | 変わる | 線の斑点の担当（flat_color の縁） | 表だけ（担当外） |
| `paint/pro_layers.py:683` | `rim_plan` | 構造要素 | 3 | 変わる | 線の斑点の担当（flat_color の縁） | 表だけ（担当外） |
| `paint/redpen.py:18` | `（モジュール）` | 定数 | 4 | 変わる |  |  |
| `paint/redpen.py:19` | `（モジュール）` | 定数 | 28 | 変わる |  |  |
| `paint/refine_ops.py:24` | `（モジュール）` | 定数 | 2 | 変わる |  |  |
| `paint/refine_ops.py:27` | `（モジュール）` | 定数 | 3 | 変わる |  |  |
| `paint/refine_ops.py:29` | `（モジュール）` | 定数 | 2.0 | 変わる |  |  |
| `paint/refine_ops.py:30` | `（モジュール）` | 定数 | 9 | 変わる |  |  |
| `paint/refine_ops.py:31` | `（モジュール）` | 定数 | 1 | 変わる |  |  |
| `paint/refine_ops.py:221` | `refine_fill` | 定数 | 1.0 | 変わる |  |  |
| `paint/refine_ops.py:223` | `refine_fill` | 定数 | 16 | 変わる |  |  |
| `paint/stroke_marks.py:163` | `line_half` | 定数 | 16 | 変わる |  |  |
| `paint/stroke_paths.py:307` | `gap` | 定数 | 16 | 変わる |  |  |
| `paint/timelapse.py:160` | `reconstruct` | 窓（中央値・最大・最小） | 5 | 変わらない（決まった作業の大きさに縮めて測る） |  |  |
| `paint/timelapse.py:164` | `reconstruct` | 窓（中央値・最大・最小） | 7 | 変わらない（決まった作業の大きさに縮めて測る） |  |  |
| `paint/tool_fit.py:127` | `fit_ops` | 定数 | 1.0 | 変わる |  |  |
| `paint/tool_fit.py:128` | `fit_ops` | 定数 | 1.0 | 変わる |  |  |
| `paint/tool_fit.py:157` | `steer` | 定数 | 4.0 | 変わる |  |  |
| `paint/tool_motion.py:112` | `speed_px` | 定数 | 1.0 | 変わる |  |  |
