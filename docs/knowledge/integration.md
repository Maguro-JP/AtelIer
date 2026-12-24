# AtelIer ↔ CharacterDesigner ↔ FashionDesigner の連携

AtelIer は道具（ペイントソフト）の本体で、キャラクターデザインは CharacterDesigner と、服飾は FashionDesigner と一緒に開発する。
道具の側は、キャラクターデザインと服飾の中身を知らない形を保つ。

## 役目

| リポジトリ | 持つ物 | AtelIer との関係 |
|---|---|---|
| AtelIer | 描く・直す・加工する道具、AI で描く仕組み、作業ファイル、配布（Setup.exe） | 本体 |
| CharacterDesigner | 設定資料、三面図、表情差分、キャラクターファイル（.chara）。拡張のパッケージ `character_designer` | AtelIer の拡張として載る（entry points の `atelier.extensions`） |
| FashionDesigner | 服の輪郭の抽出、型紙の図面（SVG・JSON・OBJ）、服の画像生成の窓口 | 当面はファイルで受け渡す。あとで拡張として載せる |

## AtelIer が今できること（コードで確かめた物）

- 開ける形: PNG、JPEG、WebP、作業ファイル（`.atelier`、CharacterDesigner の `.cdproj`）。`atelier/files/project_file.py`
- 書き出せる形: PNG（重ねた 1 枚）、PSD（レイヤーごと）、作業ファイル。`atelier/app/main_window.py` の `save_as`、`export_psd`
- 外から開く: `python -m atelier --open <ファイル>`（起動して、そのファイルを開く）。`atelier/app/main_window.py` の `main`
- 拡張の登録口: `atelier/extensions.py`。拡張は `name` と `attach(window)` を持ち、`register()` か entry points（`atelier.extensions`）で足す。窓の口は `docs/STRUCTURE.md` に書いた
- 人の筆と同じ経路で線を引く入口: `Canvas.draw_stroke`（`atelier/paint/canvas.py`）

SVG・JSON・OBJ（FashionDesigner の出力）は、まだ開けない。

## 進め方

1. CharacterDesigner: 拡張は CharacterDesigner の `character_designer/` にあり、AtelIer を依存として読む。AtelIer を入れてから CharacterDesigner を入れ（`pip install -e .`）、`python -m atelier` で起動すると「キャラクターデザイン」のメニューが出る。AtelIer の側はキャラクターデザインの中身を持たない
2. FashionDesigner: PNG を受け渡す（AtelIer で描いた絵を FashionDesigner で開き、輪郭を取る）。次に、FashionDesigner の SVG の輪郭を AtelIer のレイヤーとして開けるようにする
3. 3 つで同じ作業ファイルを読めるようにする形（FashionDesigner の `fashiondesigner.project.v1` の案と、AtelIer の `.atelier`）は、それぞれの開発者で合わせて決める

## 分野の部品の口

AtelIer は分野の部品を持たず、各 Designer の拡張の部品を読む。人物は CharacterDesigner、服は FashionDesigner、ロゴ・スタンプは LogoDesigner、立体は 3DDesigner。口は 2 つある。窓の無い試験の台でも同じ口を通る。

### ファイルごと読む口

`atelier/specialties.py` の `FIELDS` に、分野ごとの拡張のパッケージ・部品の名前・口の版（`api`）がある。拡張の `<パッケージ>/atelier_parts/` を `atelier.<分野>` の置き場にする。

- 拡張の `atelier_parts/__init__.py` に `API`（口の版。AtelIer の `api` と同じ数だけを読む）、`REVISION`（中身の版。部品を変えたら上げる）、`NEEDS`（要る AtelIer の版）を書く。AtelIer は動かさずにこの 3 行を読む。使える置き場が 2 つあれば、`REVISION` の大きい方を読む
- 部品が 1 つでも欠ける、口の版が違う、AtelIer が古いときは、訳を stderr に出して、拡張が無いときと同じに動く
- 拡張が無いときは `atelier/without_parts.py` の答え（目は読めない、検品していない、など）で工程が続く。ロゴと立体のメニューは、入れる拡張の名前を出す
- 部品は `atelier.person.<名前>` のように読まれる。前の名前（`atelier.ai.eye_strokes`、`atelier.qc.hand_check` など）でも同じ物が返る（`atelier/moved.py`）
- 開発と試験では `ATELIER_PERSON_DIR` のように `ATELIER_<分野>_DIR` に置き場を入れる（使えない置き場なら止まる）。`none` を入れると、拡張があっても読まない

### 入れ方と版

- 利用者は「ヘルプ」→「拡張（各 Designer）」から入れる。`atelier/assets/extensions.json` の版のファイルを GitHub から取り、`extension_files.json` の sha256 と照合し、全部そろってから拡張の置き場へ置く（`atelier/app/extension_setup.py`）
- 0.1.511 までから上げた人には、AtelIer の中にあった 4 つの分野の部品を、初めの起動で 1 回だけ入れる
- 置いた物の印（`.from-atelier.json`）を残し、AtelIer を上げた起動で、この版の一覧と違えば置き直す（`refresh`）。印と中身が違う物は、利用者が書き換えた物なので触らない
- 絵を作る拡張は、`window.place_svg(svg, 名前)` で一番上の新しいレイヤーに置ける（0.1.513 から。前の版には無いので `hasattr` で確かめる）
- 拡張の版を上げるときは、`extensions.json` の `ref` を直し、`python3 scripts/extensions.py fetch`、`pin`、`check`、`tests` の順に流す

### 関数ごとに替える口（何でも描く工程の中に残っている物）

`atelier/figure.py` の `PARTS`。

| 部品 | 役目 |
|---|---|
| `figure_ink.paths` | 人物の線をなぞる |
| `trace_lines.closer` | 小さい顔と手を拡大してなぞる |
| `trace_lines.face_lines` | 顔の線 |
| `rough_strokes.face_marks` | 描き込みラフの目・眉・鼻・口の線 |
| `trace_lines.mouth_lines` | 口の線 |
| `phases.fix_words` | 手・足・顔を描き直すときに模型へ渡す言葉 |
| `phase_tools.wear_mask` | 服・髪・持ち物を描いてよい範囲（FashionDesigner） |

- 拡張は `figure_parts()` で `{部品の名前: fn(base, *args, **kwargs)}` を返す。`base` は本体の部品で、本体の結果を直して返しても、まるごと置き換えてもよい。返す物の形は本体の部品と同じにする
- 拡張の部品が例外を出したら、訳を stderr に出して本体の部品で続ける。利用者の「止める」はそのまま通す
- 本体に無い名前の部品は入れずに知らせる（新しい拡張と古い本体の組でも、残りの部品とメニューは動く）
- 描き始めに「人物が写る絵は、〜の部品 N 個を使って描きます」と知らせる
- 拡張の有無を比べるときは、手元では `python3 -m atelier.bench.with_without <出力>`（1 分ほど、絵の模型なし）、本物の模型では Actions の hires-bench を同じ種で `extensions` の「あり」と「なし」の 2 回動かす。開発中の CharacterDesigner で描くときは `character_designer` にブランチ名を入れる

## 服飾の資料の置き場

CharacterDesigner から移した服飾の資料（`casts/fashion*.json`、`casts/fashion-zukan/`、`docs/knowledge/` の服の資料、`library/feedback/fashion/`、`tools/gen/` の服の台本、`tests/test_fashion.py`、`tests/test_zukan.py`）は、FashionDesigner と相談して置き場を決めるまで AtelIer に置いておく。

## インストーラーどうしの連携

### AtelIer の入っている場所を見つける

AtelIer の Setup.exe は `HKLM\Software\AtelIer` の `InstallDir` に入れた場所（既定は `C:\Program Files\AtelIer`）を書く。
アンインストールの情報は `HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\AtelIer`（`DisplayVersion` に版）。
データの置き場は `C:\ProgramData\AtelIer`（`%ProgramData%\AtelIer`。開発中は `ATELIER_HOME` で替えられる）。

### 拡張の置き場

AtelIer の Python は Setup.exe の中にあるので、ほかのアプリのインストーラーは pip で拡張を入れられない。
そのかわり、次の形で置けば、AtelIer が起動のときに読む（`atelier/extensions.py` の `load_dropins`）。

```
C:\ProgramData\AtelIer\extensions\<名前>\extension.json
C:\ProgramData\AtelIer\extensions\<名前>\<パッケージ>\__init__.py ...
```

`extension.json` の形（`version` などほかの鍵は読まずに置いておける）:

```json
{"module": "character_designer.extension", "attr": "EXTENSION", "path": "."}
```

- `path` は sys.path に足す所で、`<名前>\` からの道（既定は `.`）。AtelIer はそこを sys.path の後ろに足し（AtelIer と同じ名前の物は AtelIer の物が先に読まれる。CharacterDesigner の `tools/gen` は AtelIer の `tools/gen` と同じ名前の台本が多いので、拡張の中からは `character_designer` の下の道で読む）、`module` を import して `attr` を取る
- `attr` は `name` と `attach(window)` を持つ物か、そのクラス（引数なしで作る）。既定は `EXTENSION`
- 読めない拡張は stderr に理由を出して飛ばし、本体とほかの拡張は動く
- 開発で `ATELIER_HOME` をほかへ向けても、この決まった置き場は読む。`ATELIER_HOME\extensions` も後から読み、同じ名前の拡張は `ATELIER_HOME` の物を使う（`dropin_roots`。インストーラーは決まった置き場にしか置かないので、見ないと導入が成功と出てもメニューに出なかった）
- 消すときは `<名前>\` を丸ごと消す。CharacterDesigner のアンインストーラーは自分の置いた `<名前>\` だけを消す
- 拡張の依存は `<名前>\` の中に一緒に置く（AtelIer の Python に無い物は読めない）

CharacterDesigner の Setup.exe は、AtelIer の `InstallDir` が見つかったときに、この置き場へ自分の拡張を置く。

### AtelIer の Setup.exe から CharacterDesigner を入れる

コンポーネントのページに「CharacterDesigner も入れる（ネットから取る）」がある（既定で選ぶ。外せば入れない）。
選ぶと、`Maguro-JP/CharacterDesigner` の最新の Release から名前に `Setup` を含む `.exe` を取り、`/S` で静かに入れる
（`packaging/get-characterdesigner.ps1`）。AtelIer を入れたあとに動くので、CharacterDesigner の Setup.exe は AtelIer を見つけられる。
Release に Setup.exe が無いとき・取れないときは知らせて先へ進む。

### データの引き継ぎ

インストーラーは引き継がない。AtelIer の初めての起動で CharacterDesigner の置き場（`%ProgramData%\CharacterDesigner`）が
見つかったときだけ「CharacterDesigner から引き継ぐ」窓を出し、利用者が選んだ組だけを写す（`atelier/app/migrate.py`）。

拡張だけの Setup が Release にある拡張は、AtelIer のインストーラーで既定で入れる（外すこともできる）。静かに入れるとき（/S）も既定どおり入れ、取れないときは理由を出して飛ばし、AtelIer の入れ方は止めない。
