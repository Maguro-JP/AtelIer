# 調べ物から作った知識と技術

調べ物を 情報 → 知識 → アルゴリズム → 技術 → 実装 の段で残した一覧。`knowledge.py --index` が書き直す。手で直さない。
調べる前に `knowledge.py --find <語>` でここを探す。

| 題 | 段 | 技術の場所 | 日付 |
|---|---|---|---|
| [画材を足す: 重ね方が今の画材と違う物だけを足す](2026-12-15-more-media.md) | 実装 | `atelier/paint/brush.py` | 2026-12-15 |
| [白い肌の顔の目を読み、Pro の線画・清書の顔の線とインクだまりを直す](2026-12-15-pale-face-ink.md) | 実装 | `atelier/ai/eye_strokes.py` | 2026-12-15 |
| [線画・清書・ラフ画の目と眉を、元の大きさの線にする](2026-12-13-face-lines.md) | 実装 | `atelier/ai/trace_lines.py` | 2026-12-13 |
| [清書の外の輪郭の G ペンに、筆圧の強弱・入り抜き・影の側の太さを持たせる](2026-12-13-gpen-weight.md) | 実装 | `atelier/ai/scene_strokes.py` | 2026-12-13 |
| [線画と清書の線に、入り抜き・強弱・途切れの無さを持たせる](2026-12-13-line-appeal.md) | 実装 | `atelier/ai/scene_strokes.py` | 2026-12-13 |
| [Pro の塗りの工程を、人と同じく下の色を残したまま上のレイヤーに重ねて塗る](2026-12-13-paint-layers.md) | 実装 | `atelier/paint/human_paint.py` | 2026-12-13 |
| [清書の G ペンの線を、太らせるだけでなく入り抜きと強弱のある線にする](2026-12-12-gpen-line.md) | 実装 | `atelier/ai/scene_strokes.py` | 2026-12-12 |
| [人の絵師のようにストロークで描く: 髪の線を根元から毛先へ払い、毛束の先を尖らせる](2026-12-12-human-like-drawing.md) | 実装 | `atelier/ai/hair_strokes.py` | 2026-12-12 |
| [Pro モードの工程を、アプリの道具で 1 本ずつ描く](2026-12-06-drawing-tools.md) | 実装 | `atelier/paint/canvas.py` | 2026-12-06 |
| [ブラシごとに実在の画材の性質を持たせ、役目と描き味を分ける](brush-media.md) | 実装 | `atelier/paint/brush.py` |  |
| [Pro モードの描き終わるまでの時間を、描き直しと直しの回し方で延ばさない](pro-time-restore.md) | 実装 | `atelier/ai/phases.py` |  |
| [固有名詞を名前のまま絵の模型へ渡し、描く前に調べる](proper-names.md) | 実装 |  |  |
| [ラフ画とアタリを、鉛筆と色鉛筆のストロークの並びとして描く](rough-and-atari.md) | 実装 | `atelier/ai/body_frame.py` |  |
| [ラフ画を、描き終わりの絵の輪郭から少し荒い鉛筆の線で描く](rough-outline.md) | 実装 | `atelier/ai/rough_strokes.py` |  |
| [ラフ画を、鉛筆だけで描き上げる鉛筆画にする](rough-pencil.md) | 実装 |  |  |
