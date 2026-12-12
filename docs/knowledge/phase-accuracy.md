# 工程ごとの精度（ラフ画・アタリ・線画・清書・塗り）

`tools/phase_accuracy.py` が、精度優先（Pro）と Plus を偽の模型で最後まで流して書く表です。偽の模型は手本の絵をそのまま返すので、
各工程のレイヤーは「手本をどれだけ正しく写せたか」で測れます。模型の出来に左右されず、工程の仕組みだけを前の版と同じ条件で比べます。
物差しと点の決め方はスクリプトの冒頭に書いています。点は 0〜100 で、高いほど良い値です。物差しを良さに直す境目の値は私の推測です。

手本は、背景が単色かなだらかな、服を着た人物の全身の絵 3 枚（knight、trench、armsup。実寸 832×1216）です。種は 7 です。
基準の数字は `docs/knowledge/phase-accuracy.json` にあります。流すたびにこの数字と比べ、点が 0.5 より下がった工程と、悪い向きへ 2% より動いた物差しを出します。
下がった所があると終了コードは 1 になります。直したあとに `--save` で基準を書き直します。

```bash
QT_QPA_PLATFORM=offscreen python3 tools/phase_accuracy.py            # 測って比べる（.cache/phase-accuracy/ に JSON と表）
QT_QPA_PLATFORM=offscreen python3 tools/phase_accuracy.py --images   # 工程ごとのレイヤーの絵も残す
QT_QPA_PLATFORM=offscreen python3 tools/phase_accuracy.py --save     # 基準を今の数字で書き直す
```

## main の数字（0.1.267）

測った日時: 2026-12-13 00:25 JST　版: 0.1.267　種: 7

| 形 | 工程 | 点 | 物差し（手本の平均） |
|---|---|---|---|
| pro | ラフ画 | 98.1 | cover 0.9685、extra 0.0072 |
| pro | アタリ | 42.7 | hit 0.4339、cover 0.1791、stray 0.6667 |
| pro | 線画 | 87.3 | core_px 11.9333、off 0.0621、doubled 0.0011、gap 0.0247、wobble 0.0163、fragments 0.1012 |
| pro | 清書 | 67.3 | drift_px 0.0167、covered 1.0、weight_cv 0.2811、levels 3.0、taper 0.1043、shade_px 6222.3333 |
| pro | 塗り | 96.9 | diff_px 16432.3333、diff 0.0727、unpainted 0.0069、overflow 0.0295、seam 0.044、repaint 0.0 |
| plus | ラフ画 | - | この形では描かない |
| plus | アタリ | - | この形では描かない |
| plus | 線画 | 85.1 | core_px 19.0833、off 0.1089、doubled 0.0051、gap 0.1448、wobble 0.0041、fragments 0.1487 |
| plus | 清書 | 75.8 | drift_px 5.8933、covered 0.9678、weight_cv 0.6553、levels 3.6667、taper 0.9364、shade_px 5467.0 |
| plus | 塗り | 98.3 | diff_px 12435.0、diff 0.0514、unpainted 0.0092、overflow 0.0004、seam 0.022、repaint 0.0 |

一番低い工程: pro の アタリ（42.7 点）

前回から下がった所:
- ありません

| 形 | 手本 | ラフ画 | アタリ | 線画 | 清書 | 塗り | 秒 |
|---|---|---|---|---|---|---|---|
| pro | knight | 98.3 | 18.6 | 91.8 | 66.3 | 97.1 | 32.3 |
| pro | trench | 96.8 | 45.3 | 77.0 | 69.3 | 95.8 | 33.6 |
| pro | armsup | 99.1 | 64.1 | 93.2 | 66.4 | 97.8 | 26.6 |
| plus | knight | - | - | 91.6 | 78.6 | 97.7 | 21.5 |
| plus | trench | - | - | 72.3 | 72.3 | 98.4 | 19.8 |
| plus | armsup | - | - | 91.5 | 76.5 | 98.9 | 8.1 |

## 読み方

- Plus は、ラフ画とアタリのレイヤーを描きません（窓へ出す下絵なぞりは線画・清書・塗り・影・明暗・ハイライトです）。
- Pro のアタリは、knight では地面の線 1 本だけでした（hit 0.04、cover 0.01）。trench と armsup も 4 本で、人物の輪郭の 2d の内側に届く線は 2〜3 割です。
- 清書の shade_px は、影や斜線（ハッチング）のストロークの墨の画素です。Pro と Plus のどちらも、清書に線画の影の斜線が残っています（手本ごとに 1,900〜13,900 画素。trench が一番多い値です）。
- Pro の清書は、線画からのずれ（drift_px 0.02）がほぼ 0 で、太さの段と入り抜き（taper 0.10）は Plus（0.94）より少ない値です。
- Plus の線画は、手本の縁からの芯のずれ（core_px 19.1）と輪郭の切れ（gap 0.14）が Pro より大きい値です。
