# 検品の部品（模型）の表

検品が読む模型の一覧。目録は `chatdraw/qcparts.py` の 1 か所にあり、初回の取得（`chatdraw/setup.py` の `Fetcher.run`）と、
AI のメニューの「検品の部品を取り直す」が、無い物だけを取る。取れなかった物は、初回の取得の最後の画面に 1 行で名前を出す。
大きさは Hugging Face の配布の大きさ（2026-11-14 に API で数えた）。

| 部品 | 模型 | 読む所 | 置き場 | 大きさ | ライセンス |
| --- | --- | --- | --- | --- | --- |
| 部位分け（顔・腕・脚・髪・服の塗り分け、`.parts.png`） | `sayeed99/segformer_b3_clothes`（config.json、model.safetensors） | `tools/gen/edit.py` の `parts`、`chatdraw/sanity.py`、`chatdraw/facefeat.py`、`chatdraw/origqc.py` | HUB（Hugging Face の置き場） | 約 189MB | MIT |
| 人の枠（人数を数える） | `PekingU/rtdetr_r50vd_coco_o365` | `chatdraw/sanity.py` の `count_people` | HUB | 約 172MB | Apache-2.0 |
| 顔と頼んだ物のタグ（顔の外の目、頼んだのに無い物、人数） | `SmilingWolf/wd-vit-tagger-v3`（model.onnx、selected_tags.csv） | `chatdraw/requestcheck.py`、`tools/gen/tagger.py`、`chatdraw/sanity.py`、`tools/gen/facecheck.py` | HUB | 約 380MB | Apache-2.0 |
| 体の点（手の振り分け、顔の向き、2 段で描く姿勢） | `usyd-community/vitpose-base-simple` | `chatdraw/twostage.py` の `keypoints`、`chatdraw/handcheck.py`、`tools/gen/facecheck.py` | HUB | 約 344MB | Apache-2.0 |
| 手（指の数と形） | MediaPipe の `hand_landmarker.task`（中の hand_landmarks_detector.tflite と hand_detector.tflite） | `chatdraw/handcheck.py`、`tools/gen/hands.py` | データの置き場の `gen/mediapipe` | 約 8MB | Apache-2.0 |
| 足（足の指の点） | `yzd-v/DWPose` の `dw-ll_ucoco_384.onnx` | `chatdraw/handcheck.py` の `check_feet`、`tools/gen/feet.py` | データの置き場の `gen/pose` | 約 134MB | Apache-2.0 |
| 手の見比べ（描き直した手が元の手より良いか） | `onnx-community/dinov2-small` の `onnx/model.onnx`（元は `facebook/dinov2-small`） | CharacterDesigner の `atelier_parts/hand_judge.py`、`atelier/ai/phases.py` の `Checks.hand_change` | データの置き場の `gen/hand-judge` | 約 89MB | Apache-2.0 |
| 文字の読み | PyPI の `rapidocr_onnxruntime`（中に OCR の模型を持つ） | `atelier/qc/subject_check.py` の `read_text` | データの置き場の `gen/lib`（描く部品と同じ） | 約 60MB（opencv を含む。私の推測） | Apache-2.0 |
| 目の場所の確かめ（光と色を直してよい目か） | MediaPipe Face Landmarker の `face_landmarks_detector.tflite` | `atelier/ai/eye_witness.py`、`atelier/ai/eye_judge.py` | リポジトリの `atelier/assets/face/`（AtelIer と一緒に配る。取りに行かない） | 約 2.5MB | Apache-2.0 |

目の場所の模型を動かす部品 `ai-edge-litert` は、手の検品と同じ物で、初回の設定が `gen/lib` に入れる。無いときは、人物の絵の目には
光も色も 1 画素も描かず、「目の場所を確かめる部品（ai-edge-litert）が無いので、目の光と色は見ていません」を読めなかった検品に出す。
1 つの探し方だけで描く形へは戻さない（ひげ・眉・前髪を瞳とするため。帳簿 B-717）。

合わせて約 1.3GB。`chatdraw/qcmanual.py` は上の検品を呼ぶだけで、自分の模型は持たない。
自動選択（キャンバスの選択）は、確かめた範囲では模型を読まない。

## 任意の部品: 物の検出器（物の重複と架空の物の検品の補助）

- 模型: `google/owlv2-base-patch16-ensemble`（約 600MB、Apache-2.0）。読む所は `tools/gen/pieces.py`。
- 物の重複の数え（頼んだ物が離れた 2 か所以上に無いか）と、タガーが知らない頼んだ物（架空の物）が
  描かれているかの確かめに使う。置き場は Hugging Face の置き場（`gen/hf/hub`、pieces.ready() が見る所）。
- アプリの部品目録（`atelier/qc/parts.py`）には入れていない。約 600MB を初回の設定で全員に取らせないため。
  取ってあれば `atelier/qc/request_check.py` が使い、無ければタグの読みだけで検品し、
  架空の物は「確かめられていない物」として結果と知らせに残す（描けたことにしない）。

## 部位分けが毎回落ちていた訳

- 名前: `sayeed99/segformer_b3_clothes` は Hugging Face にあり（API が 200 を返す）、名前は正しかった。
- 道: アプリは起動のときに Hugging Face の置き場を HUB（`chatdraw/paths.py`）にそろえる。開発の手元の取得（`sh tools/gen/setup.sh`）は `.cache/gen/hf` に入れるので、アプリの HUB には入らない。
- 取り方: `tools/gen/edit.py` は読み込みのときに取らない設定（`HF_HUB_OFFLINE=1`）を入れる。アプリの取得はどこも部位分けの模型を取らなかったので、HUB に無いまま取らずに読み、毎回 `OSError: We couldn't connect to 'https://huggingface.co'` で落ちた。網の不具合に見える文言なので、原因が分かりにくかった。
- 直し: 初回の取得で HUB に取る（`chatdraw/qcparts.py`）。取る間だけ取らない設定を外す（検品を先に読んでいると、取る時も取れなかった）。置き場に無いときの文言は、何がどこに無いかと取り直しの入口を書く。
