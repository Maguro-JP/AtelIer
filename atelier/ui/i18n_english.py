"""画面の言葉の英語の表（引き換えの仕組みは i18n.py）。

WORDS は言葉そのまま、FORMS は途中に数や名前の入る言葉。{n} は数、{name} は利用者が付けた名前も入る所（日本語のままでもよい）、
{} はアプリの言葉か英字の入る所（英語にできなければ、混ざらないように全体を日本語のまま残す）。
複数の行の言葉は 1 行ずつ引くので、ここにも 1 行ずつ書く。「（Ctrl+Z）」のような後ろのキーは書かない（i18n.t が残す）。
"""

WORDS = {
    "AI モード（今までの描き方。速い）": "AI Mode (the original way; fast)",
    "Pro モード（工程に分けて描く）": "Pro Mode (draws in stages)",
    "Plus モード（生成した絵をなぞり、検品・修正）":
        "Plus Mode (traces, checks and fixes the generated picture)",
    "Select モード（案を並べて選ぶ）": "Select Mode (choose from several ideas)",
    "精度優先（工程に分けて描く）": "Accuracy First (draws in stages)",
    "工程に分けて描く": "Draw in Stages",
    "1つの模型で描く": "Draw with One Model",
    "デバッグ": "Debug",
    "AI モード: 今までの描き方で、速く描く。中の描き方は下の「AI モードの描き方」で選ぶ。Plus モード: 構図ラフから仕上げまで、工程を追って描いて見せる。検品は結果を知らせるだけで、加工・修正は別機能で行う。Select モード: AI モードと同じ描き方で、A 案、B 案…と提案数の案を描いて並べ、採用する 1 枚を選ぶ。採用した絵に赤ペンで指示すると、直しも案を並べる。どれも採用しないときはやり直せる。Pro モード: 1 つの模型で、人の描き方の 11 の工程（構図ラフ・アタリ・描き込みラフ・線画・清書・下塗り・細部・影・明暗・ハイライト・仕上げ）に分けて描き、影・明暗・ハイライトはそれぞれ別のレイヤーに描き、工程ごとに見る物を数字で測って崩れを直し、崩れが決まった工程へ戻る。時間はかかるが崩れにくい。途中の絵は隠したレイヤーに残る。描くボタンのすぐ上の「描き方」でも切り替えられる":
        "AI Mode: draws quickly in the original way. Choose how under \"How AI Mode Draws\" below. Plus Mode: shows the drawing stage by stage, from sketch to finish. The check only reports its result; edits and fixes are separate features. Select Mode: draws in the same way as AI Mode, shows the chosen number of ideas (A, B…) side by side, and you choose one. Red Pen notes on the chosen picture also show several ideas, and you can start over if you like none. Pro Mode: one model draws in 11 stages, the way people do (Composition Sketch, Rough Guide, Detailed Sketch, Line Art, Inking, Base Colors, Details, Shadows, Light and Dark, Highlights, Finish). Shadows, light and dark, and highlights go on separate layers. Each stage is measured, broken parts are fixed, and it goes back to the stage where they began. It takes time but breaks less. Unfinished pictures stay on hidden layers. You can also switch with \"Drawing\" just above the Draw button",
    "Select モードで一度に並べる案の数。描く枚数とは別の数。描くボタンのすぐ上の「提案数」でも変えられる":
        "Number of ideas shown at once in Select Mode, separate from the number of pictures. You can also change it with \"Ideas\" just above the Draw button",
    "Pro モードで描くとき、工程が終わるたびに止まり、その工程の絵を見せる。「進める」「この工程を描き直す」「言葉を足して描き直す」から選ぶ。切ると止まらずに最後まで描く":
        "In Pro Mode, stops after each stage and shows its picture. Choose \"Continue\", \"Redraw This Stage\" or \"Add Words and Redraw\". When off, it draws to the end without stopping",
    "直しの頼みが元の頼みと食い違ったとき": "When a Fix Conflicts with the Original Prompt",
    "今の頼みにする": "Use the New Request",
    "赤ペン・加工・描き直しの頼みが、元の描くワードや赤ペンの指示と食い違ったときの決め方。既定は今書いた頼みのとおりに直す（聞かない）。直した絵は一番上のレイヤーに置くので、元に戻すで戻せる":
        "What to do when a request from the Red Pen, an edit or a redraw conflicts with the original prompt words or Red Pen notes. By default it follows what you just wrote, without asking. The result goes on the top layer, so Undo brings the picture back",
    "AI モードの描き方": "How AI Mode Draws",
    "AI モードの中の描き方。構図と仕上げを分けて描く: 文で頼める模型（FLUX.2 klein など）が構図を描き、その骨組みと奥行きに沿って SDXL のアニメの模型が白紙から描き直す（2 段の判定）。おまかせは、要る模型と部品がそろっていれば分けて描く":
        "How AI Mode draws. Composition and finish separately: a model that understands sentences (such as FLUX.2 klein) draws the composition, then an SDXL anime model redraws it from blank along that skeleton and depth (judged in two steps). Auto draws separately when the needed models and parts are installed",
    "描く工程の数": "Drawing Steps",
    "多いほど細かく描けて、時間がかかる": "Higher values draw finer detail and take longer",
    "頼みの効き": "Prompt Strength",
    "大きいほど頼みの言葉に寄せる": "Higher values follow the prompt words more closely",
    "大きいほどラフの線の形に沿う。小さいほど AI が形を変える":
        "Higher values keep the shapes of your sketch. Lower values let the AI change them",
    "メモリの使い方": "Memory Use",
    "自動": "Automatic",
    "自動: 空きの 8 割を目安に、足りなければ軽い設定に落として描く。優先して動かす: 空きをほぼ使い切って描く（ほかのアプリが重くなることがある）。控えめに動かす: 空きの 6 割までにとどめ、ほかのアプリに余裕を残す。どれでも危なくなったら途中の絵を残して止まり、アプリは落とさない":
        "Automatic: aims for 80% of free memory and uses lighter settings if it runs short. Performance first: uses almost all free memory (other apps may slow down). Modest: stays within 60% and leaves room for other apps. In every case, if memory becomes dangerously low, drawing stops and keeps the unfinished picture so the app does not crash",
    "デスクトップにも出す": "Also on the Desktop",
    "ほかのウィンドウを見ている間に描き終わったら、デスクトップの通知とタスクバーの点滅で知らせる":
        "If drawing finishes while you are in another window, tells you with a desktop notification and a flashing taskbar icon",
    "起動したときの道具": "Tool at Startup",
    "前に使った道具": "Last Tool Used",
    "起動したときに持つ道具。初めはペン（なぞれば線が出る）で、次からは前に使った道具。右ボタンのドラッグでは、どの道具でも絵を動かせる":
        "The tool held at startup. The first time it is the Pen (drag to draw a line); after that it is the last tool used. Dragging with the right button moves the picture with any tool",
    "ショートカットキー": "Shortcut Keys",
    "使わないにすると、メニュー・道具・欄の操作に付いたキー（Ctrl+S、F5 など）を全部効かなくする。文字の入力欄での入力とコピー・貼り付け、緊急停止（Shift+Esc）は効く。使うに戻すと元のキーに戻る。保存するとすぐ効く":
        "\"Don't Use\" turns off all keys for menus, tools and panels (Ctrl+S, F5 and so on). Typing, copy and paste in text boxes, and Emergency Stop (Shift+Esc) still work. \"Use\" brings the same keys back. Takes effect when saved",
    "カーソルを隠す": "Hide Cursor",
    "止まったら隠す": "Hide When Still",
    "絵の上でマウスを止めて 1.5 秒たつとカーソルを隠す。動かすとすぐ出る":
        "Hides the cursor when the mouse stays still on the picture for 1.5 seconds. It returns as soon as you move",
    "記録する": "Record",
    "線を引くたび、AI が描く工程ごとに写しを撮り、描いた過程を残す":
        "Takes a snapshot at every stroke and every AI stage to keep the drawing process",
    "SNS 連携": "Social Media",
    "オフ": "Off",
    "オンにすると、履歴の右クリックから絵をコピーして投稿の画面を開ける。投稿するのはユーザーで、アプリが勝手に送ることはない":
        "When on, you can copy a picture from the right-click menu of the history and open the posting page. You do the posting; the app never sends anything by itself",
    "AI の結果の置き場": "Where AI Results Go",
    "上のレイヤー": "Layer on Top",
    "AI が描いた・直した・加工した結果を置く所。上のレイヤーは一番上の新しいレイヤーに置く（選んでいるレイヤーはそのまま）。別ファイルは新しい作業ファイルとして別のウィンドウで開く":
        "Where pictures that AI drew, fixed or edited go. Layer on Top: a new top layer (the selected layer stays as it is). Separate File: a new project file in another window",
    "画面の言葉の言語（メニュー・ボタン・欄・ツールチップ・ダイアログ）。次に開いたときから変わる（訳の無い言葉は日本語のまま）":
        "Language of the screen (menus, buttons, panels, tooltips, dialogs). Changes the next time you open the app (words without a translation stay in Japanese)",
    "カーソル": "Cursor",
    "十字と筆の輪": "Crosshair and Brush Ring",
    "絵の上で描くときのカーソルの形": "Shape of the cursor when drawing on the picture",
    "デバッグモード": "Debug Mode",
    "下に「記録」の欄を出し、工程・模型に渡した言葉・例外の全文・空きメモリを流す。記録は HOME の logs にも残し、7 日より古い物は消す。落ちたとき・描けなかったときは理由の全文を窓で出す":
        "Shows the \"Log\" panel at the bottom with stages, words passed to the model, full errors and free memory. Logs are also kept in \"logs\" under HOME and deleted after 7 days. When the app crashes or cannot draw, the full reason is shown in a window",
    "AtelIer Dev を使う": "Use AtelIer Dev",
    "本体の開発中の描画経路や絵画モデルを試す。デバッグモードがオンのときだけ有効。通常の描画は変えない":
        "Tries drawing methods and image models in development. Works only when Debug Mode is on. Normal drawing does not change",
    "高速モード": "Fast Mode",
    "Pro と Plus の描く様子を、どの工程も直しも人の手の 16 倍以上の速さで描く（試すときに待たないため）。オフなら工程と直しの回数の速さ（初回は Pro が 2 倍、Plus が 4 倍。直しは 1 回ごとに 2 倍ずつ速くなる）。描いている途中で切り替えたら、次の工程から効く":
        "Shows Pro and Plus drawing at 16 times hand speed or faster for every stage and fix (so you don't wait when testing). When off, the speed depends on the stage and the number of fixes (first pass: 2 times for Pro, 4 times for Plus; it doubles with each fix). If you switch while drawing, it takes effect from the next stage",
    "AtelIer Labs を使う": "Use AtelIer Labs",
    "Designer連携など、Labsに対応した試験用の拡張を使う。デバッグモードがオンのときだけ有効。既存の拡張は変えない":
        "Uses test extensions made for Labs, such as links with the Designers. Works only when Debug Mode is on. Your existing extensions do not change",
    "通知": "Notifications",
    "この種類の通知を出すか、何秒で消すか、押すまで残すか。消えた通知は進み具合の欄の「知らせ」で見返せる":
        "Whether to show this kind of notice, how many seconds it stays, or whether it stays until clicked. Past notices are under \"Notices\" in the Progress panel",
    "Plus モード（工程を追って描いて見せる）": "Plus Mode (shows the drawing stage by stage)",
    "出さない": "Don't Show",
    "数秒で消す": "Hide After a Few Seconds",
    "押すまで残す": "Keep Until Clicked",
    "できた": "Done",
    "注意・崩れ": "Warnings and Broken Parts",
    "エラー": "Errors",
    "描き終わり（進みのポップアップ）": "Finished Drawing (progress pop-up)",
    "場面の絵、背景、加工": "Scenes, backgrounds, edits",
    "透過、単色、線の太さ、正方形、LINE スタンプの大きさ":
        "Transparent, single color, line width, square, LINE stamp size",
    "イラストレーターのモード": "Illustrator Mode",
    "場面の絵や背景を描き、加工をかけるためのモードです。":
        "This mode is for drawing scenes and backgrounds and editing them.",
    "AI の欄に描きたい場面を書いて「描く」を押します。プリセットで横長のイラスト・背景美術を選べます。":
        "Describe the scene in the AI panel and press \"Draw\". Presets offer landscape illustrations and background art.",
    "描いた絵は「加工」のメニューで綺麗にする・拡大・画風を替える、ができます。":
        "Use the \"Edit Image\" menu to clean up, upscale or change the art style of the picture.",
    "モードは「表示」の「モード」で替えられます。": "You can change the mode with \"Mode\" in the View menu.",
    "ロゴ・エンブレム・スタンプのモード": "Logos, Emblems and Stamps Mode",
    "マークやスタンプを描いて、決まった形で書き出すモードです。":
        "This mode is for drawing marks and stamps and exporting them in fixed formats.",
    "プリセットの「ロゴ」「スタンプ」を選び、描きたい物を書いて「描く」を押します。":
        "Choose the \"Logo\" or \"Stamp\" preset, describe what to draw and press \"Draw\".",
    "書き出し": "Export",
    "「ロゴ・スタンプ」の「書き出しの形を選ぶ…」で、透過・単色・線の太さ・正方形・LINE スタンプの大きさを選んで書き出します。":
        "Use \"Choose Export Format…\" in the \"Logos and Stamps\" menu to export as transparent, single color, chosen line width, square or LINE stamp size.",
    "ナイト": "Night",
    "ペーパー": "Paper",
    "ソウルレッド": "Soul Red",
    "ネオン": "Neon",
    "スチームパンク": "Steampunk",
    "フォレスト": "Forest",
    "地": "Base",
    "帯": "Toolbar",
    "帯のグラデーション": "Toolbar Gradient",
    "欄の見出し": "Panel Title",
    "差し色 1": "Accent 1",
    "差し色 2": "Accent 2",
    "差し色 3": "Accent 3",
    "帯の文字": "Toolbar Text",
    "絵の周り": "Around the Picture",
    "描けなかった": "Could not draw",
    "設定を保存しました": "Saved the settings",
    "キーの設定を保存しました": "Saved the key bindings",
    "変えない": "Don't Change",
    "毎回変える": "Change Every Time",
    "言葉の模型を使いません。日本語の頼みは語の表で英語に直し、チャットは操作だけに答えます":
        "No language model. Japanese prompts are turned into English with a word table, and chat only handles commands",
    "評価:": "Rating:",
    "大きさ:": "Size:",
    "取得済み": "Installed",
    "まだ取っていません": "Not installed",
    "商用:": "Commercial use:",
    "この PC ではメモリが足りないので、退避して動かします（とても遅い）":
        "This PC does not have enough memory, so parts are swapped out while running (very slow)",
    "置き場の外の物は消しません": "Files outside the model folder are not deleted",
    "使わない": "Don't Use",
    "削除": "Delete",
    "自分の点を付ける…": "Set My Rating…",
    "0〜100 の自分の点。目録の点より先に使います":
        "Your own rating from 0 to 100. It is used before the catalog's",
    "自分のタグ…": "My Tags…",
    "好みで探すためのタグを足します": "Adds tags for finding models you like",
    "描いている処理を止める": "Stop Drawing",
    "いま描いている処理を止めます。途中の絵は捨て、キャンバスは元のままです":
        "Stops the current drawing. The unfinished picture is dropped and the canvas stays as it was",
    "メモリから降ろす": "Unload from Memory",
    "読み込んだこの模型をメモリから降ろします。次に描くときに読み直します":
        "Unloads this model from memory. It is loaded again the next time you draw",
    "得意:": "Good at:",
    "点": "points",
    "ブロックを解除": "Unblock",
    "おまかせ・推奨・AI のメニューに戻し、取れるようにします":
        "Returns it to Auto, recommendations and the AI menu, and allows downloading",
    "ブロックする": "Block",
    "非表示に加えて、おまかせ・推奨・AI のメニューのどこからも選ばず、取りにも行きません":
        "Hides it, and also keeps it out of Auto, recommendations and the AI menu, and never downloads it",
    "作る": "Create",
    "新しい編成を作ります": "Creates a new model set",
    "編成の名前を変えます": "Renames the set",
    "役目ごとの模型を選び直します": "Chooses the model for each role again",
    "この編成を消します": "Deletes this set",
    "（自分の点）": "(my rating)",
    "札を確かめる": "Check the Label",
    "手元の模型から、頼みに合い点の高い物を描くたびに選びます":
        "Picks the highest-rated installed model that suits the prompt each time",
    "すべて": "All",
    "表示に戻す": "Show Again",
    "一覧と推奨に戻します": "Returns it to the list and recommendations",
    "非表示にする": "Hide",
    "一覧と推奨に出しません。取ってある物は「非表示にした模型」の絞り込みで出せます":
        "Leaves it out of the list and recommendations. Installed ones can be found with the \"Hidden Models\" filter",
    "模型の置き場を変えられませんでした:": "Could not change the model folder:",
    "消せませんでした:": "Could not delete:",
    "確かめられませんでした:": "Could not check:",
    "前の絵": "Previous Picture",
    "次の絵": "Next Picture",
    "窓に合わせて全体を見る": "Fits the whole picture to the window",
    "元の大きさ（100%）で見る": "Shows the picture at its original size (100%)",
    "見る窓を閉じます": "Closes the viewer",
    "新規: 白紙から描く": "New: draw from a blank page",
    "ラフから: キャンバスの線の形に沿って描く": "From Sketch: follow the lines on the canvas",
    "新規": "New",
    "ラフから": "From Sketch",
    "直す": "Fix",
    "描く絵の大きさ": "Size of the picture to draw",
    "縦 832×1216": "Portrait 832×1216",
    "横 1216×832": "Landscape 1216×832",
    "正方形 1024": "Square 1024",
    "描きたい絵・描かない物と、描く模型を選びます":
        "Choose what to draw, what to leave out, and the model to draw with",
    "AI プリセットと画風。押すだけで描き方・大きさ・画風がそろいます":
        "AI presets and art styles. One click sets the drawing mode, size and art style",
    "描けた絵を直す・綺麗にする・外へ広げる・拡大する・加工する。元の絵は元に戻すで戻せます":
        "Fix, clean up, extend, upscale or edit the finished picture. Undo brings the original back",
    "種・参考画像・ラフに沿う強さ": "Seed, reference image, and how closely to follow the sketch",
    "種を固定すると、同じ頼みと設定で同じ絵になります":
        "With a locked seed, the same prompt and settings give the same picture",
    "種": "Seed",
    "種。前に描いた絵の種が入ります": "Seed. The seed of the last picture is filled in here",
    "固定すると、同じ頼みと設定で同じ絵になります。外すと毎回違う絵になります":
        "Locked: the same prompt and settings give the same picture. Unlocked: a different picture every time",
    "表示の欄の「参考画像」の絵柄や雰囲気を借りて描きます。":
        "Borrows the look and mood of the picture under \"Reference Images\" in the View panel.",
    "初めて使うときに部品（約 3GB）を取ります":
        "The first use downloads the parts it needs (about 3 GB)",
    "寄せる強さ": "Reference Strength",
    "ラフに沿う強さ。大きいほどラフの線の形どおりに描く":
        "How closely to follow the sketch. Higher values keep closer to your lines",
    "描けた絵が気に入らないときに使います": "Use this when you don't like the result",
    "前と同じ頼みを、別の種で描き直します": "Draws the same prompt again with a different seed",
    "一部だけ直すときは、赤ペンで囲んでから「描く」を押します":
        "To fix only one part, circle it with the Red Pen and press \"Draw\"",
    "指を 5 本に・目の高さを揃える などの直しの指示を選びます。":
        "Choose a fix, such as five fingers or level eyes.",
    "赤ペンで囲んだ所の指示に書いて、1 回だけ直します":
        "It is written as the note for the Red Pen area and applied once",
    "修正依頼": "Request a Fix",
    "模型を使わずに、囲んだ所の線を整える・大きさと高さを揃える・物やゴミの点を消す。元に戻すで戻せます":
        "Without a model: smooth lines, match size and height, or remove objects and specks inside the marked area. Undo brings it back",
    "整える・揃える・消す": "Tidy, Match, Remove",
    "線を整える": "Smooth Lines",
    "囲んだ所の線の揺れ・がたつきを滑らかにします。模型は使いません。元に戻すで戻せます":
        "Smooths shaky, jagged lines inside the marked area. No model is used. Undo brings it back",
    "ゴミの点を消す": "Remove Specks",
    "囲んだ所（囲みが無ければ絵全体）の小さな点を周りの色で消します。元に戻すで戻せます":
        "Covers small specks inside the marked area (or the whole picture) with the surrounding color. Undo brings it back",
    "囲んだ物を消す": "Remove Marked Object",
    "囲んだ所の物を、周りの色で埋めて消します。元に戻すで戻せます":
        "Removes the object inside the marked area and fills it with the surrounding color. Undo brings it back",
    "1 つ目に揃える（大きさと高さ）": "Match the First (size and height)",
    "2 つ以上囲むと、2 つ目からを 1 つ目の大きさと高さに揃えます（左右の目・耳など）。元に戻すで戻せます":
        "Mark two or more areas: the others are matched to the size and height of the first (left and right eyes, ears and so on). Undo brings it back",
    "1 つ目に揃える（高さだけ）": "Match the First (height only)",
    "2 つ以上囲むと、2 つ目からの高さを 1 つ目に揃えます。大きさは変えません":
        "Mark two or more areas: the others are matched to the height of the first. Sizes stay the same",
    "綺麗にする・外へ広げるは、キャンバスの右クリックから選びます。元の絵は元に戻すで戻せます":
        "Clean Up and Extend are in the right-click menu of the canvas. Undo brings the original back",
    "仕上げ": "Finish",
    "今の絵を縦横 2 倍にします。レイヤーは分けたまま全部 2 倍にし、元の大きさの絵は置き換わります（元に戻すの履歴は消えるので、先に保存を勧めます）。目安: 512×768 の絵で CPU なら 30 秒ほど":
        "Doubles the width and height of the picture. All layers stay separate and are doubled, and the original size is replaced (the undo history is cleared, so save first). About 30 seconds on a CPU for 512×768",
    "出来た絵から作ります。元の絵は残し、新しいレイヤーに重ねます":
        "Made from the finished picture. The original is kept and the result goes on a new layer",
    "今の絵から線だけを取り出し、白地の線画にします":
        "Takes only the lines from the current picture and makes line art on white",
    "頭の大きなデフォルメに、AI が描き直します": "AI redraws the picture as a big-headed chibi",
    "長い辺 128 ドット・24 色のドット絵にします":
        "Makes pixel art, 128 dots on the long side with 24 colors",
    "押すと描き方・大きさ・画風がそろいます": "One click sets the drawing mode, size and art style",
    "AI プリセット": "AI Presets",
    "標準: 最初の設定に戻す": "Default: back to the first settings",
    "キャラデザ: 全身の立ち絵を縦長で": "Character Design: full-body figure, portrait",
    "キャラデザ": "Character Design",
    "ラフを清書: キャンバスの線を清書": "Clean Up Sketch: inks the lines on the canvas",
    "ラフを清書": "Clean Up Sketch",
    "ラフから自由に: ラフを元に AI が整える":
        "Free from Sketch: AI tidies the picture based on your sketch",
    "ラフから自由に": "Free from Sketch",
    "イラスト: 場面の 1 枚を横長で": "Illustration: one scene, landscape",
    "イラスト": "Illustration",
    "アイコン: 顔まわりを正方形で": "Icon: the face, square",
    "アイコン": "Icon",
    "背景美術: 人のいない風景を横長で": "Background Art: scenery without people, landscape",
    "背景美術": "Background Art",
    "モノクロ: 白黒の線と影で": "Monochrome: black-and-white lines and shadows",
    "モノクロ": "Monochrome",
    "ロゴ: マーク・紋章を正方形で": "Logo: a mark or emblem, square",
    "ロゴ": "Logo",
    "スタンプ: スタンプの絵を正方形で": "Stamp: a stamp picture, square",
    "スタンプ": "Stamp",
    "絵の雰囲気。描く言葉に足します": "The mood of the picture. Added to the prompt words",
    "画風": "Art Style",
    "おまかせ: 画風を足さず、頼みと絵の模型に任せます":
        "Auto: adds no art style and leaves it to the prompt and the image model",
    "アニメ: くっきりした線と影のアニメの塗り": "Anime: crisp lines and cel shading",
    "アニメ": "Anime",
    "厚塗り: 絵の具を重ねたような厚い塗り": "Thick Paint: heavy paint built up in layers",
    "厚塗り": "Thick Paint",
    "水彩: にじみのある淡い水彩": "Watercolor: pale washes that bleed",
    "水彩": "Watercolor",
    "SF: 近未来の光と機械": "SF: near-future light and machines",
    "レトロ: 90 年代のアニメの色合い": "Retro: the colors of 1990s anime",
    "レトロ": "Retro",
    "スチームパンク: 真鍮と歯車の世界": "Steampunk: a world of brass and gears",
    "スチーム…": "Steampunk",
    "自然: 森と日差しのやわらかい光": "Nature: soft light of forests and sunshine",
    "自然": "Nature",
    "白紙から描きます": "Draws from a blank page",
    "キャンバスの線の形に沿って描きます": "Draws along the lines on the canvas",
    "赤ペンで囲んだ所か、四角で選んだ所だけを描き直します":
        "Redraws only the area circled with the Red Pen or selected with a rectangle",
    "縦": "Portrait",
    "横": "Landscape",
    "正方形": "Square",
    "今の描き方・大きさ・画風を、自分の AI プリセットとして残します":
        "Saves the current drawing mode, size and art style as your own AI preset",
    "描き方・大きさ・画風・枚数・種・絵の模型・描くワード・禁止ワードを選んで、自分の AI プリセットを作ります":
        "Choose the drawing mode, size, art style, count, seed, image model, prompt words and negative words to make your own AI preset",
    "プリセットを作る…": "Create Preset…",
    "この模型で描きます。短い頼みは 1 回で速く、細かい頼みとプリセットは工程を分けて描きます。押すと切り替えられます":
        "Draws with this model. Short prompts are drawn quickly in one pass; detailed prompts and presets are drawn in stages. Click to switch",
    "LoRA なし": "No LoRA",
    "LoRA の強さ（0〜1.5）。大きいほど LoRA の作風に寄せます":
        "LoRA strength (0–1.5). Higher values lean more toward the LoRA's style",
    "描きたい絵を言葉で書きます。下のボタンは登録した言葉と、前に頼んだ言葉です":
        "Describe the picture you want. The buttons below are words you registered and prompts you used before",
    "<qt>描いてほしい絵を日本語か英語で書き、Enter か「描く」で描きます（Shift+Enter で改行）</qt>":
        "<qt>Describe the picture in Japanese or English, then press Enter or \"Draw\" (Shift+Enter for a new line)</qt>",
    "描きたい絵を書く（例: 赤いマフラーの女の子 全身）":
        "Describe the picture (e.g. girl with a red scarf, full body)",
    "絵の模型の言葉（英語のタグ）にならなかった語です。このままでは絵に描かれません。押すとタグを付けて直せます":
        "These words did not become words the image model knows (English tags). They will not be drawn as they are. Click to add tags",
    "読めなかった語:": "Words not understood:",
    "☆語": "☆ Word",
    "描くワードの欄の語を 1 語ずつお気に入りに登録します（欄で語を選んでから押すと、その語）":
        "Adds the words in the prompt to your favorites one at a time (select a word first to add just that one)",
    "単語辞書を開きます。今の頼みの語がどのタグになったか、描いて使えた語と訳、学びの様子を見られます":
        "Opens the word dictionary: which tags your words became, words that worked and their translations, and what has been learned",
    "辞書…": "Dictionary…",
    "描かせたくない物を書きます。読点か , で区切ります。日本語は表で英語に直します。":
        "Write what you don't want drawn, separated by commas. Japanese is turned into English with a table.",
    "模型の決まった禁止ワードと、描く内容の「〜なし」に足して渡します":
        "Added to the model's fixed negative words and to the \"no …\" parts of the prompt",
    "禁止ワード（描かない物。例: 帽子、文字、hat）": "Negative Words (what to leave out, e.g. hat, text)",
    "禁止ワードの欄の言葉を登録する（もう一度押すと外す）":
        "Registers the negative words (click again to remove)",
    "描き方。Pro: 工程ごとに検品する。Plus: 構図ラフから仕上げまで、工程を追って描いて見せる。Select: 案を並べて採用する1枚を選ぶ。AI: 今までの描き方で速く描く":
        "Drawing mode. Pro: checks every stage. Plus: shows the drawing stage by stage, from sketch to finish. Select: shows several ideas to choose from. AI: draws quickly in the original way",
    "Pro モード": "Pro Mode",
    "Plus モード": "Plus Mode",
    "Select モード": "Select Mode",
    "AI モード": "AI Mode",
    "提案数。一度に並べる案の数です（描く枚数とは別の数）。赤ペンの直しも同じ数の案を並べます":
        "Number of ideas shown at once (not the number of pictures). Red Pen fixes show the same number of ideas",
    "提案数": "Ideas",
    "作成枚数。一度に描く枚数です（直すときは 1 枚）":
        "Number of pictures to draw at once (one when fixing)",
    "枚数": "Count",
    "AI で描く（Enter）": "Draw with AI (Enter)",
    "声で入力するには faster-whisper と sounddevice を入れてください（pip install faster-whisper sounddevice）。初めて使うときに声を文字にする模型 small（約 470MB）を模型の置き場に取ります":
        "Voice input needs faster-whisper and sounddevice (pip install faster-whisper sounddevice). The first use downloads the small speech model (about 470 MB) to the model folder",
    "書く欄の言葉を描くワードに登録する（もう一度押すと外す）":
        "Registers the words in the input box as prompt words (click again to remove)",
    "置き場所（左・右・下・上・別ウィンドウ）": "Position (left, right, bottom, top, separate window)",
    "畳む（見出しだけにする）": "Collapse (title only)",
    "別ウィンドウにする・戻す": "Detach or reattach the window",
    "隠す（「ウィンドウ」メニューで戻せます）": "Hide (bring it back from the \"Window\" menu)",
    "描く内容のうち、絵の模型に渡る言葉の目安です。言葉の模型が入っていれば、描くときにさらに整えます":
        "A preview of the words passed to the image model. With a language model installed, they are refined further when drawing",
    "話している言葉の途中の読み。離すと確かめた文字が欄に入ります":
        "What has been heard so far. Release to put the confirmed text in the box",
    "<qt>AI に話しかける欄です。描く・直す・加工する・設定を変える、を頼めます</qt>":
        "<qt>Talk to the AI here. Ask it to draw, fix, edit or change settings</qt>",
    "AI に相談する（絵の相談、使い方の質問、「赤ペンで直して」「水彩にして」などの操作）":
        "Ask the AI (advice, how to use the app, or requests such as \"fix with the Red Pen\" or \"make it watercolor\")",
    "書いた言葉を AI に送ります（Enter）": "Sends your message to the AI (Enter)",
    "会話の履歴を消します": "Clears the chat history",
    "待機中": "Idle",
    "動いている AI の処理を今すぐ止めます（Shift+Esc）。キャンバスは元のままです":
        "Stops all running AI work right away (Shift+Esc). The canvas stays as it is",
    "止めた絵": "Stopped Pictures",
    "▶ 再開": "▶ Resume",
    "確かめる": "Check",
    "読む": "Read",
    "置く": "Place",
    "頼みを書いて「AI で描く」を押してください": "Write a prompt and press \"Draw with AI\"",
    "担当編集者が進めている工程と、検品で見つけたこと":
        "The stage the editor AI is working on, and what the check found",
    "一括生成…": "Batch Generate…",
    "頼みの一覧（1 行 1 つ、または CSV）から、枚数と種を付けて順に描き、全部をライブラリーに入れます。止めるは「止める」":
        "Draws a list of prompts in order (one per line, or a CSV) with the count and seed you set, and puts everything in the Library. Press \"Stop\" to stop",
    "白い新しいキャンバスにします（元に戻すで戻せます）":
        "Opens a new blank canvas (Undo brings the old one back)",
    "作業ファイルか絵を開きます": "Opens a project file or a picture",
    "画像を開いて直す…": "Open an Image to Fix…",
    "手元の絵を開き、赤ペンで囲んだ所だけを AI に直させます。囲みの外は変えません":
        "Opens one of your pictures and lets AI fix only the area circled with the Red Pen. Nothing outside it changes",
    "作業ファイルに保存します": "Saves to a project file",
    "ほかのアプリから引き継ぐ…": "Bring Over from Another App…",
    "CharacterDesigner の設定・模型の好み・ライブラリー・描く部品を、選んで引き継ぎます":
        "Choose what to bring over from CharacterDesigner: settings, model preferences, library and drawing parts",
    "スマホから頼む": "Request from Phone",
    "同じ Wi-Fi のスマホから頼みを送り、出来た絵をスマホで見ます。入れると QR コードを出すので、スマホのカメラで読みます":
        "Send prompts from a phone on the same Wi-Fi and see the pictures there. Turning this on shows a QR code to scan with your phone",
    "Company から頼めるようにする": "Allow Requests from Company",
    "Company の役職の AI から、AtelIer に絵を頼めるようにします。口はこの PC の中だけに開きます":
        "Lets the AI staff in Company ask AtelIer for pictures. The connection is open only inside this PC",
    "前の保存先や散らばった置き場に残っている絵を、今の保存先へ全部移します":
        "Moves every picture left in the previous folder or other places to the current folder",
    "消した絵を見て、元に戻すか本当に消します":
        "See deleted pictures, then restore them or delete them for good",
    "PNG（重ねた 1 枚）…": "PNG (flattened)…",
    "PNG（重ねた 1 枚）": "PNG (flattened)",
    "PSD（レイヤーごと）…": "PSD (with layers)…",
    "PSD（レイヤーごと）": "PSD (with layers)",
    "タイムラプスを GIF に…": "Timelapse to GIF…",
    "タイムラプスを GIF に": "Timelapse to GIF",
    "タイムラプスを動画（MP4）に…": "Timelapse to Video (MP4)…",
    "タイムラプスを動画（MP4）に": "Timelapse to Video (MP4)",
    "描いた絵・線画・ドット絵・タイムラプスを保存する所（設定の「保存」で変えられます）":
        "Where pictures, line art, pixel art and timelapses are saved (change it under \"Save\" in Settings)",
    "自動保存の作業ファイル": "Autosaved Project Files",
    "閉じたときや落ちたときに残す作業ファイル": "Project files kept when the app closes or crashes",
    "模型の置き場": "Model Folder",
    "絵と言葉の模型を置く所。ほかの自作アプリと共有します":
        "Where image and language models are kept. Shared with other apps by the same author",
    "手で置く模型": "Models Added by Hand",
    ".safetensors か、model_index.json のあるフォルダーを置くと一覧に出ます":
        "Put a .safetensors file or a folder with model_index.json here and it appears in the list",
    "参考に集めた絵": "Pictures collected for reference",
    "設定と記録": "Settings and Logs",
    "設定、記録（atelier.log、setup.log）。困ったときに中を見たり渡したりします":
        "Settings and logs (atelier.log, setup.log). Look here or share them when something goes wrong",
    "検品する": "Inspect",
    "今の絵の手・足・顔を検品し、崩れた所を赤ペンで囲みます。直しはしません（直すのは「囲んだ所を直す」）":
        "Checks the hands, feet and faces in the current picture and circles broken parts with the Red Pen. It does not fix them (use \"Fix Marked Area\")",
    "結合してコピー": "Copy Merged",
    "見えているレイヤーを重ねた絵の、選択範囲の中をコピーします（選択が無いときは全体）":
        "Copies the selection from all visible layers combined (the whole picture without a selection)",
    "同じ位置に貼り付け": "Paste in Place",
    "コピーした絵を、コピーした所と同じ位置の新しいレイヤーに貼ります":
        "Pastes the copied picture onto a new layer at the position it was copied from",
    "レイヤーを切り取り": "Cut Layer",
    "選んでいるレイヤーをコピーしてから消します": "Copies the selected layer, then deletes it",
    "レイヤーをコピー": "Copy Layer",
    "選んでいるレイヤーを、名前と不透明度ごとコピーします":
        "Copies the selected layer with its name and opacity",
    "レイヤーを貼り付け": "Paste Layer",
    "コピーしたレイヤーを、選んでいるレイヤーのすぐ上に新しいレイヤーとして貼ります":
        "Pastes the copied layer as a new layer just above the selected one",
    "色を置き換える…": "Replace Color…",
    "今のレイヤーの 1 色だけ（服の基本色など）を別の色にします。ほかのレイヤーは変えません":
        "Changes one color of the current layer (such as the base color of clothes) to another. Other layers stay the same",
    "余白を足す…": "Add Margin…",
    "絵の周りに余白を足します。元の絵の画素は変えません":
        "Adds a margin around the picture. The pixels of the picture do not change",
    "等倍で表示": "Actual Size",
    "拡大": "Zoom In",
    "縮小": "Zoom Out",
    "拡大率を指定…": "Set Zoom…",
    "拡大率を % の数字で決めます": "Sets the zoom as a percentage",
    "角度を指定…": "Set Angle…",
    "表示の角度を数字で決めます（R を押しながらドラッグでも回せます）":
        "Sets the view angle as a number (you can also hold R and drag)",
    "表示の角度を 0 度に戻します": "Resets the view angle to 0°",
    "左右反転で表示": "Mirror View",
    "絵を左右反転して見ます（絵は変えません）。崩れを見つけやすくなります":
        "Shows the picture mirrored (the picture itself does not change). Makes mistakes easier to see",
    "表示をリセット": "Reset View",
    "回転・左右反転・拡大・位置を初めに戻し、絵の全体を出します（絵は変えません）":
        "Resets rotation, mirroring, zoom and position and shows the whole picture (the picture does not change)",
    "グリッド": "Grid",
    "絵の上に方眼を出します（保存する絵には入りません）":
        "Shows a grid over the picture (not included in saved pictures)",
    "操作の履歴…": "Edit History…",
    "元に戻すの履歴を出します。選ぶとその操作のあとまで戻ります":
        "Shows the undo history. Choose a step to go back to it",
    "全画面で描く": "Draw Full Screen",
    "キャンバスだけを選んだ画面いっぱいに出します（Ctrl+Shift+F。Esc で戻ります）":
        "Fills the chosen screen with the canvas (Ctrl+Shift+F; Esc to return)",
    "全画面にする画面": "Screen for Full Screen",
    "対称定規": "Symmetry Ruler",
    "定規": "Ruler",
    "図形": "Shapes",
    "表示する絵を固定する": "Lock the Displayed Picture",
    "固定すると、AI が新しく描いた絵はキャンバスに出さず履歴に入れます。外すと最新の絵を出します":
        "Locked: new AI pictures go to the history, not onto the canvas. Unlocked: the newest picture is shown",
    "モード": "Mode",
    "なし": "None",
    "対称を切ります": "Turns symmetry off",
    "左右（縦の軸）": "Left and Right (vertical axis)",
    "描いた線と図形を、軸の反対側にも同時に描きます":
        "Draws your lines and shapes on the other side of the axis at the same time",
    "上下（横の軸）": "Top and Bottom (horizontal axis)",
    "上下左右": "All Four Sides",
    "点対称（中心の周り）": "Point Symmetry (around the center)",
    "軸を真ん中に戻す": "Center the Axis",
    "対称の軸を絵の真ん中に戻します": "Moves the symmetry axis back to the middle of the picture",
    "定規を切ります": "Turns the ruler off",
    "平行線": "Parallel Lines",
    "なぞる線と直線を、この定規に沿わせます": "Makes your strokes and straight lines follow this ruler",
    "同心円": "Concentric Circles",
    "放射": "Radial",
    "パース 1 点": "1-Point Perspective",
    "パース 2 点": "2-Point Perspective",
    "定規の点を初めの所に戻す": "Reset Ruler Points",
    "定規の中心・消失点・平行線の向きを、初めの所に戻します":
        "Moves the ruler's center, vanishing points and line direction back to where they started",
    "描いて止めると形を整える": "Hold to Tidy Shapes",
    "ペンで描き終えて少し止めると、直線・円・楕円・四角・三角に整えます":
        "Pause at the end of a pen stroke to turn it into a clean line, circle, ellipse, rectangle or triangle",
    "直線（N）。押した所から離した所まで引きます。Shift で 15 度ごとの向きにそろえます。定規を出していれば定規に沿います":
        "Line (N). Drag from start to end. Shift snaps to 15° steps. Follows the ruler if one is shown",
    "四角（U）。ドラッグした範囲に描きます。Shift で正方形にします":
        "Rectangle (U). Drags out a rectangle. Shift makes a square",
    "楕円（O）。ドラッグした範囲に描きます。Shift で正円にします":
        "Ellipse (O). Drags out an ellipse. Shift makes a circle",
    "多角形": "Polygon",
    "多角形（Shift+U）。押すたびに角を置き、ダブルクリックか Enter か始めの角を押すと閉じて描きます。Shift で辺を 15 度ごとの向きにそろえます。Esc でやめます":
        "Polygon (Shift+U). Click to place corners; double-click, press Enter or click the first corner to finish. Shift snaps edges to 15° steps. Esc cancels",
    "正多角形": "Regular Polygon",
    "正多角形（Shift+O）。真ん中から角へドラッグします。辺の数は上の帯で変えます。Shift で向きを 15 度ごとにそろえます":
        "Regular Polygon (Shift+O). Drag from the center to a corner. Set the number of sides in the toolbar. Shift snaps the direction to 15° steps",
    "タイムラプスを記録する": "Record Timelapse",
    "線を引くたび、AI が描く工程ごとに写しを撮り、描いた過程を残します":
        "Takes a snapshot at every stroke and every AI stage to keep the drawing process",
    "タイムラプスを見る…": "View Timelapse…",
    "タイムラプスを見る": "View Timelapse",
    "タイムラプスを消す": "Delete Timelapse",
    "GIF・動画を開く…": "Open GIF or Video…",
    "GIF・動画を開く": "Open GIF or Video",
    "モードを選ぶ…": "Choose Mode…",
    "モードを大きなボタンで選ぶ窓を開きます": "Opens a window with large buttons to choose the mode",
    "イラストレーター": "Illustrator",
    "場面の 1 枚や背景を描き、綺麗にする・拡大・画風などの加工をかけます":
        "Draw scenes and backgrounds, then clean up, upscale or change the art style",
    "ロゴ・エンブレム・スタンプ": "Logos, Emblems and Stamps",
    "ロゴ・エンブレムのマークやスタンプを描き、背景を抜いて決まった大きさで書き出します":
        "Draw logo and emblem marks or stamps, remove the background and export at fixed sizes",
    "このモードのツアー": "Tour of This Mode",
    "今のモードの使い方を 3 枚で案内します": "Shows how to use the current mode in three pages",
    "起動したときにモードを聞く": "Ask for the Mode at Startup",
    "外すと、次の起動から窓を出さずに今のモードで開きます":
        "When off, the app opens in the current mode without asking",
    "好きな作家・作品の言葉を名前で残し、描くときに足します":
        "Keep the names of artists and works you like and add them when drawing",
    "単語辞書…": "Word Dictionary…",
    "頼みの語がどのタグになったか、描いて使えた語と訳、学びの様子を見ます":
        "See which tags your words became, words that worked and their translations, and what has been learned",
    "確かめの窓をまた出す": "Show Confirmations Again",
    "「次から聞かない」を選んだ確かめの窓を、また出すようにします":
        "Brings back the confirmations you turned off with \"Don't ask again\"",
    "自動選択（押した所の物を AI が選ぶ。合わないときは四角で囲むと合いやすい）":
        "Auto Select (AI selects the object you click; drag a rectangle around it for a better match)",
    "自動選択（押した所の物を AI が選ぶ。合わないときは四角で囲むと合いやすい）（A）":
        "Auto Select (AI selects the object you click; drag a rectangle around it for a better match)",
    "選んだレイヤーの、選択範囲の中を消します（絵の上で Delete でも消せます。元に戻すで戻せます）":
        "Clears the selection on the selected layer (Delete on the canvas does the same). Undo brings it back",
    "レイヤーを複製": "Duplicate Layer",
    "選んでいるレイヤーを、すぐ上に同じ絵で複製します": "Duplicates the selected layer just above it",
    "選んでいるレイヤーを消します（元に戻すで戻せます）": "Deletes the selected layer (Undo brings it back)",
    "レイヤーの中を消す": "Clear Layer",
    "選んでいるレイヤーの絵を全部消します（レイヤーは残ります）":
        "Erases everything on the selected layer (the layer itself stays)",
    "選択範囲をコピーして新しいレイヤーへ": "Copy Selection to New Layer",
    "選択範囲の中を同じ位置の新しいレイヤーに写します。選択が無いときはレイヤーを複製します":
        "Copies the selection to a new layer at the same position. Without a selection, duplicates the layer",
    "選択範囲を切り取って新しいレイヤーへ": "Cut Selection to New Layer",
    "選択範囲の中を元のレイヤーから切り取り、同じ位置の新しいレイヤーに移します":
        "Cuts the selection from its layer and moves it to a new layer at the same position",
    "レイヤーを左右反転": "Flip Layer Horizontally",
    "選んでいるレイヤーの絵そのものを左右に反転します":
        "Flips the picture on the selected layer left to right",
    "レイヤーを上下反転": "Flip Layer Vertically",
    "選んでいるレイヤーの絵そのものを上下に反転します":
        "Flips the picture on the selected layer top to bottom",
    "グループにする": "Group Layers",
    "選んでいるレイヤーをグループにまとめます。レイヤーの欄で Ctrl を押して行を押すと、まとめるレイヤーを足せます":
        "Groups the selected layers. Ctrl+click rows in the Layer panel to add more layers",
    "グループを解く": "Ungroup",
    "選んでいるグループを解きます。中のレイヤーはそのまま残ります":
        "Breaks up the selected group. Its layers stay as they are",
    "レイヤーマスク": "Layer Mask",
    "下のレイヤーと結合": "Merge Down",
    "選んでいるレイヤーを、すぐ下のレイヤーに結合します": "Merges the selected layer into the one just below",
    "見えているレイヤーを結合": "Merge Visible Layers",
    "結合して元の画像に上書き保存…": "Merge and Overwrite the Original Image…",
    "結合して元の画像に上書き保存": "Merge and Overwrite the Original Image",
    "マスクを足す（全部見せる）": "Add Mask (show all)",
    "選んでいるレイヤーに、何も隠さないマスクを足します。足したあとはマスクに描きます（ブラシで隠し、消しゴムで見せます）":
        "Adds a mask that hides nothing. After that you draw on the mask (brush hides, eraser shows)",
    "選択範囲の外を隠すマスクを足す": "Add Mask Hiding Outside the Selection",
    "選んでいるレイヤーに、選択範囲の外を隠すマスクを足します（選択範囲が要ります）":
        "Adds a mask to the selected layer that hides everything outside the selection (needs a selection)",
    "マスクに描く": "Draw on Mask",
    "入れるとマスクに描きます（ブラシで描くと隠し、消しゴムで消すと見せ、濃さで半分だけ隠せます）。外すと絵に描きます":
        "On: you draw on the mask (the brush hides, the eraser shows, lighter strokes hide partly). Off: you draw on the picture",
    "マスクを有効にする": "Enable Mask",
    "外すとマスクを一時的に無効にし、隠した所も見せます。マスクは残ります":
        "Off: the mask is ignored for now and hidden parts are shown. The mask is kept",
    "マスクを適用する": "Apply Mask",
    "マスクを絵の画素に焼き込み、マスクを外します。隠していた所は透明になります（元に戻すで戻せます）":
        "Burns the mask into the picture and removes it. Hidden parts become transparent (Undo brings it back)",
    "マスクを消す": "Delete Mask",
    "マスクだけを捨てます。絵はそのままで、隠していた所がまた見えます（元に戻すで戻せます）":
        "Throws away only the mask. The picture stays and hidden parts are visible again (Undo brings it back)",
    "欄の帯": "Panel Bar",
    "道具の設定": "Tool Settings",
    "すべての欄を畳む": "Collapse All Panels",
    "すべての欄を広げる": "Expand All Panels",
    "メインウィンドウを最小化": "Minimize Main Window",
    "すべての欄を表示": "Show All Panels",
    "欄を隠す・出す（絵だけを見る）": "Hide or Show Panels (picture only)",
    "並びを初めの形に戻す": "Reset Order",
    "リボンの並びを変える…": "Change Ribbon Order…",
    "リボンの並びを変える": "Change Ribbon Order",
    "すべて別ウィンドウにする": "Detach All",
    "まとめた窓（欄と帯を組む）": "Combined Window (panels and toolbars together)",
    "自由配置（欄をドラッグして好きな所に置く）": "Free Layout (drag panels anywhere)",
    "よく使う帯": "Favorites Bar",
    "メニューを編集…": "Edit Menus…",
    "メニューの項目を隠す・出す・並べ替える": "Hide, show or reorder menu items",
    "帯を編集…": "Edit Toolbars…",
    "帯に操作を足す・外す、区切りを入れる、並べ替える":
        "Add or remove actions, insert separators, or reorder toolbars",
    "帯とリボンのタブをドラッグで動かせなくします": "Stops toolbars and ribbon tabs from being dragged",
    "リボン": "Ribbon",
    "下の帯": "Bottom Bar",
    "左": "Left",
    "右": "Right",
    "下": "Bottom",
    "上": "Top",
    "道具の帯": "Tool Bar",
    "道具の設定の帯": "Tool Settings Bar",
    "欄を入れる": "Add a Panel",
    "帯を入れる": "Add a Toolbar",
    "まとめた窓を全部、元の窓に戻す": "Return All Combined Windows to the Main Window",
    "新しいまとめた窓へ": "To a New Combined Window",
    "別ウィンドウにして、ほかの欄や帯と組める窓に入れます":
        "Detaches it into a window that can hold other panels and toolbars",
    "おすすめ": "Recommended",
    "クリエイター向け": "For Creators",
    "AI 特化": "AI Focus",
    "作画中心": "Drawing Focus",
    "シンプル": "Simple",
    "絵だけ": "Picture Only",
    "左に寄せる": "Move to the Left",
    "右に寄せる": "Move to the Right",
    "真ん中に寄せる（絵を中央に）": "Move to the Center (picture in the middle)",
    "3 等分にする": "Split in Three",
    "5 等分にする": "Split in Five",
    "今の配置を保存…": "Save Current Layout…",
    "今の配置を保存": "Save Current Layout",
    "配置を書き出す…": "Export Layout…",
    "配置を書き出す": "Export Layout",
    "配置を読み込む…": "Import Layout…",
    "配置を読み込む": "Import Layout",
    "拡張（各 Designer）": "Extensions (Designers)",
    "落ちた記録を開く": "Open Crash Logs",
    "前の版が CharacterDesigner から写した物の片付け…":
        "Clean Up Files Copied from CharacterDesigner…",
    "AtelIer が使わない写しを大きさ付きで見て、選んだ物をごみ箱へ移します（戻せます）":
        "Shows copies AtelIer does not use, with their sizes, and moves the ones you choose to the trash (they can be restored)",
    "あなたの統計…": "Your Statistics…",
    "良い・悪いと判定した絵、よく使う言葉・模型・画風・大きさ、頼み直しの回数を見ます。記録はここで消せます":
        "See pictures you rated good or bad, your most used words, models, art styles and sizes, and how often you tried again. You can clear the records here",
    "新しいツアー": "New Tours",
    "人物・キャラクターを、目・口・手・髪・体の形を測って描き、検品します。三面図・表情差分・キャラクターシートも作れます":
        "Measures eyes, mouths, hands, hair and body shape to draw and check characters. Also makes turnarounds, expression sheets and character sheets",
    "入っています": "installed",
    "服の色と形を測って直します": "Measures and fixes the color and shape of clothes",
    "ロゴ・マーク・スタンプを作ります": "Makes logos, marks and stamps",
    "乗り物の車輪を測って検品します": "Measures and checks the wheels of vehicles",
    "部屋の傾きを測って検品します": "Measures and checks the tilt of rooms",
    "絵を 3D の形にします": "Turns pictures into 3D shapes",
    "エンブレムを作ります": "Makes emblems",
    "はんこ・スタンプの形を作ります": "Makes the shapes of seals and stamps",
    "アバター・空間・道具を作ります": "Makes avatars, spaces and props",
    "まだ見ていない案内": "Guides you haven't seen yet",
    "● 描き方": "● Drawing Mode",
    "指先": "Smudge",
    "自動選択": "Auto Select",
    "赤ペンの指示": "Red Pen Notes",
    "AI の設定": "AI Settings",
    "AI で描く": "Draw with AI",
    "ラフから描く": "Draw from Sketch",
    "AI に操作を頼む": "Ask AI to Do It",
    "配置の保存": "Saving Layouts",
    "配置の書き出し": "Exporting Layouts",
    "欄の置き場所": "Where Panels Go",
    "まとめた窓": "Combined Windows",
    "帯の置き場所": "Where Toolbars Go",
    "ちびキャラ": "Chibi",
    "線画": "Line Art",
    "ドット絵": "Pixel Art",
    "欄の案内": "Panel Guide",
    "帯と配置の案内": "Toolbar and Layout Guide",
    "確かめの窓": "Confirmations",
    "作業ファイル": "Project Files",
    "機能を初めて使うときに案内を出す": "Show a guide the first time you use a feature",
    "機能の案内をもう一度出す": "Show Feature Guides Again",
    "ぼかし（R）。絵の上で R を押したままドラッグすると表示を回します":
        "Blur (R). Hold R and drag on the picture to rotate the view",
    "四角・楕円・多角形・正多角形を、線だけでなく中まで塗る":
        "Fills rectangles, ellipses and polygons instead of drawing only the outline",
    "正多角形の角（辺）の数": "Number of corners (sides) of the regular polygon",
    "角": "sides",
    "囲み方": "Marking",
    "なぞって囲んだ所を印にします": "Marks the area you draw around",
    "手で描く": "Freehand",
    "引いた丸の中を印にします": "Marks the inside of the circle you drag",
    "丸": "Circle",
    "引いた四角の中を印にします": "Marks the inside of the rectangle you drag",
    "押した所の物（髪・顔・服・持ち物・背景）を AI が選んで印にします。四角で囲んでもよい":
        "AI picks the thing you click (hair, face, clothes, items, background) and marks it. You can also drag a rectangle around it",
    "絵の全体を赤ペンの印 1 つにします（全体を直す指示を書けます）":
        "Marks the whole picture as one Red Pen area (so you can write a note for all of it)",
    "ペンとスプレーの色の出方。虹色は線を引くほど色相が回り、行き来は描く色と背景色の間を行き来する":
        "How the pen and spray use color. Rainbow shifts the hue as you draw; Two-Color moves between the foreground and background colors",
    "単色": "Single Color",
    "虹色": "Rainbow",
    "描く色と背景色を行き来": "Between Foreground and Background",
    "今のブラシで描いたときの線の見本（太さ・色・濃さ・硬さを変えるとすぐ変わる）":
        "Sample stroke of the current brush (updates as you change size, color, opacity and hardness)",
    "硬さ": "Hardness",
    "縁のくっきりさ": "How crisp the edge is",
    "流量": "Flow",
    "1 回に置く絵の具の量": "How much paint is laid down at a time",
    "間隔": "Spacing",
    "筆の跡の間隔": "Distance between brush marks",
    "ペンタブレットの筆圧で線の太さを変える": "Changes the line width with pen pressure",
    "ペンタブレットの筆圧で線の濃さを変える": "Changes the line opacity with pen pressure",
    "手ぶれ補正": "Stabilizer",
    "手ぶれ補正の強さ（0〜100）。大きいほど線がカーソルに遅れてついてきて、なめらかになる（0 で切る）":
        "Stabilizer strength (0–100). Higher values make the line trail the cursor and come out smoother (0 turns it off)",
    "筆圧の曲線": "Pressure Curve",
    "ペンタブレットの筆圧の効き方。柔らかいほど軽い力で太く濃くなり、硬いほど強く押すまで細く薄い線になります（マウスには効きません）":
        "How pen pressure responds. Softer: thick and dark with a light touch. Harder: thin and light until you press firmly (no effect on a mouse)",
    "とても柔らかい": "Very Soft",
    "柔らかい": "Soft",
    "普通": "Normal",
    "硬い": "Hard",
    "とても硬い": "Very Hard",
    "Gペン・筆ペンのような入りのある筆で、マウスで引いた線の終わりも細く抜きます。ペンタブレットは筆圧を抜いて自分で抜きを作ります":
        "With brushes that taper in, such as the G Pen and Brush Pen, mouse strokes also taper out at the end. With a tablet, you make the taper by easing off the pressure",
    "マウスでも抜きを付ける": "Taper Mouse Strokes Too",
    "対称": "Symmetry",
    "描いた線と図形を、軸の反対側にも同時に描きます。軸の丸をドラッグすると軸を動かせます":
        "Draws your lines and shapes on the other side of the axis at the same time. Drag the circle on the axis to move it",
    "なぞる線と直線を定規に沿わせます。緑の丸をドラッグすると、中心・消失点・平行線の向きを動かせます":
        "Makes strokes and straight lines follow the ruler. Drag the green circles to move the center, vanishing points and line direction",
    "ペンで描き終えて少し止めると、直線・円・楕円・四角・三角に整えます。元に戻すで整える前の線に戻ります":
        "Pause at the end of a pen stroke to turn it into a clean line, circle, ellipse, rectangle or triangle. Undo brings your own line back",
    "Gペン": "G Pen",
    "鉛筆": "Pencil",
    "筆": "Paintbrush",
    "ペンキ": "House Paint",
    "エアブラシ": "Airbrush",
    "マーカー": "Marker",
    "ドライブラシ": "Dry Brush",
    "色鉛筆": "Colored Pencil",
    "細いペン": "Fine Pen",
    "水彩の筆": "Watercolor Brush",
    "馴染ませ": "Blender",
    "鉛筆（H）": "Pencil (H)",
    "木炭": "Charcoal",
    "パステル": "Pastel",
    "筆ペン": "Brush Pen",
    "練り消し": "Kneaded Eraser",
    "今の道具": "Current Tool",
    "カーソルの位置（画素）": "Cursor position (pixels)",
    "キャンバスの大きさ": "Canvas Size",
    "描いているレイヤー": "Layer Being Drawn On",
    "AI の状態": "AI Status",
    "拡大率。押すと全体を表示します": "Zoom. Click to fit the picture to the window",
    "押すか画像をここへ落とすと": "Click or drop an image here",
    "参考画像を置けます": "to add a reference",
    "赤い四角が今見えている所です。押すか四角を引くと、表示する場所が動きます":
        "The red rectangle is what you see now. Click or drag a rectangle to move the view",
    "線を描くレイヤー": "The layer your lines go on",
    "押すと選び、そのレイヤーに描きます。印で表示を切り替え、ダブルクリックで名前を変えます":
        "Click to select a layer and draw on it. The check box shows or hides it; double-click to rename",
    "背景": "Background",
    "レイヤーの不透明度": "Layer Opacity",
    "トーンの模様を選びます。置く場所と量はそのままで、模様だけが替わります（元に戻すで戻せます）":
        "Chooses the tone pattern. Only the pattern changes; where and how much stays the same (Undo brings it back)",
    "模様": "Pattern",
    "網点": "Halftone",
    "水玉": "Dots",
    "横の縞": "Horizontal Stripes",
    "斜めの縞": "Diagonal Stripes",
    "チェック": "Checks",
    "トーンを置く量です。減らすと、影の暗い所から順にトーンが残ります。模様はそのままで、量だけが変わります（元に戻すで戻せます）":
        "How much tone is laid down. Lower values keep tone only in the darkest shadows. The pattern stays the same (Undo brings it back)",
    "配置量": "Coverage",
    "新しいレイヤーを選んでいるレイヤーの上に足します": "Adds a new layer above the selected one",
    "選んでいるレイヤーを消します（Delete。元に戻すで戻せます）":
        "Deletes the selected layer (Delete; Undo brings it back)",
    "選んでいるレイヤーを 1 つ上へ（ドラッグでも並べ替えられます）":
        "Moves the selected layer up by one (you can also drag it)",
    "選んでいるレイヤーを 1 つ下へ": "Moves the selected layer down by one",
    "並べ替え・ロック・名前を変える": "Reorder, lock, rename",
    "1 つ上へ": "Move Up",
    "1 つ下へ": "Move Down",
    "ロックする（描けなくする）": "Lock (prevents drawing)",
    "選んでいるレイヤーをグループにまとめます（Ctrl+G）。Ctrl を押して行を押すと、まとめるレイヤーを足せます":
        "Groups the selected layers (Ctrl+G). Ctrl+click rows to add more layers",
    "レイヤーマスク: 足す・マスクに描く・無効にする・適用する・消す":
        "Layer mask: add, draw on, disable, apply, delete",
    "描くときに、手元の模型から頼みに合い点の高い物を選びます":
        "Picks the highest-rated installed model that suits the prompt",
    "★ お気に入り": "★ Favorites",
    "Civitai から探す…": "Search Civitai…",
    "Civitai の模型と LoRA を見本の絵で探して取ります":
        "Browse Civitai models and LoRAs by sample picture and download them",
    "模型の編成": "Model Sets",
    "直しに使う模型": "Model for Fixes",
    "言葉の模型を選ぶ…": "Choose Language Model…",
    "日本語の頼みとチャットに使う模型を選びます。選ぶまでは点のいちばん高い物を使います":
        "Chooses the model for Japanese prompts and chat. Until you choose, the highest-rated one is used",
    "模型の管理…": "Model Manager…",
    "検品の部品を取り直す": "Download Missing Check Parts",
    "手・足・顔・部位分け・人の枠の検品に使う部品のうち、無い物を取ります":
        "Downloads any missing parts used to check hands, feet, faces, body parts and people",
    "★ を付けた模型は一覧の先頭に出て、おまかせでも選ばれやすくなります":
        "Models marked ★ come first in the list and are more likely to be picked by Auto",
    "編成を作る…": "Create Model Set…",
    "構図・仕上げ・背景・顔・身体・髪と加工に使う模型の組を、名前を付けて作ります":
        "Names a set of models for composition, finish, background, face, body, hair and effects",
    "今の編成を直す…": "Edit Current Model Set…",
    "今の編成の役目ごとの模型を選び直します": "Chooses the model for each role in the current set again",
    "今の編成の名前を変える…": "Rename Current Model Set…",
    "今の編成の名前を変えます": "Renames the current model set",
    "今の編成を消す…": "Delete Current Model Set…",
    "今の編成を消します（模型そのものは消しません）":
        "Deletes the current model set (the models themselves stay)",
    "囲んだ所を、今の絵の模型で直します": "Fixes the marked area with the current image model",
    "ロゴ・マークを作る…": "Create a Logo or Mark…",
    "名前・雰囲気・色を書くと、AI がロゴのマークを描きます。文字はフォントで重ね、正方形・横長・色を減らした版・白黒の版を書き出します":
        "Give a name, mood and colors and AI draws the mark. Text is added with a font, and square, landscape, reduced-color and black-and-white versions are exported",
    "今の絵をロゴに整える…": "Turn the Picture into a Logo…",
    "今の絵の背景を抜き、正方形・横長・色を減らした版・白黒の版を PNG と SVG で書き出します":
        "Removes the background and exports square, landscape, reduced-color and black-and-white versions as PNG and SVG",
    "今の絵をスタンプにする…": "Turn the Picture into a Stamp…",
    "今の絵の背景を抜き、白い縁取りと余白を付けて、スタンプの大きさで書き出します":
        "Removes the background, adds a white outline and margin, and exports at stamp size",
    "書き出しの形を選ぶ…": "Choose Export Format…",
    "今の絵を、透過・単色・線の太さ・正方形・LINE スタンプの大きさから選んだ形で書き出します":
        "Exports the picture as transparent, single color, chosen line width, square or LINE stamp size",
    "綺麗にする": "Clean Up",
    "まとめて": "All in One",
    "ディテール": "Detail",
    "描き直して整える": "Redraw to Tidy",
    "画風の変更": "Change Art Style",
    "質感": "Texture",
    "空気感": "Atmosphere",
    "清書": "Inking",
    "広げる": "Extend",
    "線と塗りを整える": "Tidy Lines and Paint",
    "線の縁の紫・緑の色のにじみを消し、平らな塗りの細かいざらつきを均します。形と色は変えません。線の工程は数字が良くなった時だけ掛けます":
        "Removes purple and green fringes along lines and evens out fine roughness in flat areas. Shapes and colors stay the same. The line step is applied only when it measures better",
    "塗りのざらつきを抑える": "Reduce Paint Roughness",
    "塗りの細かなざらつきを、輪郭を保ちながら抑えます。画像ごとに効果と線の変化を検査し、悪化する場合は適用しません":
        "Reduces fine roughness in the paint while keeping outlines. The effect and line changes are checked for each picture, and it is not applied if it gets worse",
    "塗りのむらを均す": "Even Out Paint",
    "線はそのままに、平らな所の細かいざらつきだけを均します（模型は使いません）":
        "Evens out fine roughness in flat areas and leaves the lines alone (no model is used)",
    "ジャギーも取る": "Remove Jaggies Too",
    "線と塗りを整えたうえで、線の階段も直します。顔の細い線に掛かることがあるので、囲んで使うと安心です":
        "Tidies lines and paint, then smooths jagged lines. It can touch fine lines on faces, so marking an area first is safer",
    "整える": "Tidy",
    "線の縁のにじみと塗りのざらつきを整えます。顔・目の色・髪の色は元の絵のまま残します。模型は使わず、囲んだときは囲みの中だけを変えます":
        "Tidies fringes along lines and roughness in the paint. The face, eye color and hair color stay as they are. No model is used, and only the marked area changes if there is one",
    "指定した箇所の周辺を整える": "Tidy Around the Marked Area",
    "選んだ範囲か赤ペンで囲んだ所の中だけを整えます。囲みの外は 1 画素も変えません。顔・目の色・髪の色は元のまま残します":
        "Tidies only inside the selection or the Red Pen area. Not one pixel outside changes. The face, eye color and hair color stay as they are",
    "まとめて綺麗にする": "Clean Up Everything",
    "ノイズ除去 → 色にじみ除去 → 塗りのむらを均す、を検品しながら掛けます。色・顔・目の色・髪の色は変えません":
        "Removes noise, removes color fringes and evens out the paint, checking each step. Colors, the face, eye color and hair color do not change",
    "まとめて整える（塗りを残す）": "Tidy Everything (keep the paint)",
    "塗りのむらを均す → 線と塗りを整えて線の階段も取る、を順に掛けます。色と塗りは残します":
        "Evens out the paint, then tidies lines and paint and removes jaggies. Colors and paint are kept",
    "ディテール追加": "Add Detail",
    "元の形と色を保ったまま、髪の毛先・服のしわ・光沢・目のハイライトを描き足します。絵の模型があれば、模型が描いた細部も足します。主線は変えません。結果は一番上の新しいレイヤーに置きます":
        "Adds hair tips, clothing folds, gloss and eye highlights while keeping the shapes and colors. With an image model installed, detail drawn by the model is added too. The main lines do not change. The result goes on a new top layer",
    "軽く描き直して仕上げる": "Redraw Lightly to Finish",
    "形を変えない強さ（0.25）で描き直し、線と塗りを整えます":
        "Redraws at a strength that keeps the shapes (0.25), then tidies lines and paint",
    "1 枚にして 2 倍に拡大（アニメ向け）": "Flatten and Upscale 2× (for anime)",
    "画像生成の部品（torch）がまだ入っていません。模型の管理から絵の模型を取ると入ります":
        "The image generation parts (torch) are not installed yet. They are installed when you download an image model in the Model Manager",
    "レイヤーのまま 2 倍に拡大": "Upscale 2× with Layers",
    "アニメの塗り": "Anime Paint",
    "絵の模型がまだ取れていません。模型の管理から取ってください":
        "No image model is installed yet. Download one in the Model Manager",
    "セル画": "Cel Picture",
    "鉛筆画": "Pencil Drawing",
    "色鉛筆画": "Colored Pencil Drawing",
    "墨絵": "Ink Wash Painting",
    "ガッシュ画": "Gouache Painting",
    "アルコールマーカー画": "Alcohol Marker Drawing",
    "モノクロ漫画風": "Monochrome Manga",
    "フィギュア風": "Figurine",
    "金属": "Metal",
    "明暗の段差と映り込みの帯、強い照り返しを足します。囲んだ所だけに掛けてください":
        "Adds stepped light and dark, bands of reflection and strong highlights. Use it on a marked area only",
    "宝石": "Gemstone",
    "面の分かれの明暗と内側の透け、きらめきを足します。囲んだ所だけに掛けてください":
        "Adds light and dark facets, inner glow and sparkle. Use it on a marked area only",
    "透明感": "Translucency",
    "内側ほど透かし、縁の光と照り返しを足します。囲んだ所だけに掛けてください":
        "Makes the inside more see-through and adds rim light and reflections. Use it on a marked area only",
    "神々しい光": "Divine Light",
    "光の筋と光の粒、暖かい白金のにじみを重ねます。線と形は変えません":
        "Adds rays, specks of light and a warm platinum glow. Lines and shapes do not change",
    "木漏れ日": "Sunlight Through Leaves",
    "木漏れ日の光の斑点と細い筋を重ねます。線と形は変えません":
        "Adds dappled light and thin rays. Lines and shapes do not change",
    "霞と遠近": "Haze and Distance",
    "上ほど空の色で覆い、奥行きを出します。線と形は変えません":
        "Covers the upper part with sky color to add depth. Lines and shapes do not change",
    "ラフを清書する": "Ink the Sketch",
    "重ねた線・途切れた線を 1 本の線にまとめ、太さをそろえます（白い地に描いた線の絵に掛けます。色を塗った絵には掛けません）":
        "Joins overlapping and broken lines into single lines of even width (for line drawings on white, not for colored pictures)",
    "線画にする": "Make Line Art",
    "線だけを取り出した線画を、新しいレイヤーに重ねます（模型は使いません）":
        "Puts line art with only the lines on a new layer (no model is used)",
    "ドット絵にする": "Make Pixel Art",
    "縮めて色を減らしたドット絵を、新しいレイヤーに重ねます（模型は使いません）":
        "Puts pixel art with fewer pixels and colors on a new layer (no model is used)",
    "背景を消す": "Remove Background",
    "四隅から続く背景の色を透明にします。囲んだときは囲みの中だけ消します（模型は使いません）":
        "Makes the background color connected to the four corners transparent. Only inside the marked area if there is one (no model is used)",
    "透過（人物を切り抜く）": "Transparent (cut out the person)",
    "背景を透明にして人物だけを切り抜き、新しいレイヤーに重ねます。髪の房まで抜けます（切り抜きの模型 約 176MB を初めに取ります）":
        "Makes the background transparent and puts the cut-out person on a new layer, including strands of hair. The first use downloads the cut-out model (about 176 MB)",
    "ちびキャラにする": "Make Chibi",
    "AI が今の絵をちびキャラに描き直し、新しいレイヤーに重ねます":
        "AI redraws the picture as a chibi and puts it on a new layer",
    "左右に広げる": "Extend Left and Right",
    "広げた所だけを AI に描かせます（128 画素ずつ）。元の絵の画素は変えません":
        "AI draws only the added area (128 pixels at a time). The pixels of the original do not change",
    "上下に広げる": "Extend Top and Bottom",
    "四方に広げる": "Extend All Sides",
    "フォルダー": "Folder",
    "見るフォルダー。フォルダーの足し外しは、欄の見出しの歯車（設定の「保存」）で行います":
        "The folder to show. Add or remove folders with the gear in the panel title (\"Save\" in Settings)",
    "描いた絵の保存先": "Folder for Drawn Pictures",
    "フォルダーの中の画像を読み直します": "Reloads the images in the folder",
    "更新": "Refresh",
    "ファイル名・フォルダー名で絞り込む": "Filter by file or folder name",
    "画像のプレビュー": "Image Preview",
    "フォルダー内の画像をコピーせず表示します。": "Shows the images in the folder without copying them.",
    "選んだ画像を別の窓で見ます。キャンバスには触りません。キャンバスに出すときは右クリックの「キャンバスに置く」です":
        "Opens the chosen image in a separate window. The canvas is not touched. To put it on the canvas, right-click and choose \"Place on Canvas\"",
    "見る": "View",
    "置いた資料。右クリックで言葉を付けたり、参考画像にしたりできます":
        "Materials you added. Right-click to add words or use one as a reference image",
    "好きな絵柄の絵やメモの画像を置きます。言葉を付けると、好みに入ります":
        "Add pictures in a style you like, or notes. Words you add go into your preferences",
    "資料を足す": "Add Material",
    "保存先にある絵。未完成の絵も「未完成」の印を付けて並びます。右クリックか下のスタンプで評価（❤️😐👎🤢）と印（💥）を付けると、好みを学びます。右クリックの「キャラクターとして登録…」で、名前を付けてキャラクターにできます":
        "Pictures in the save folder. Unfinished pictures are shown too, marked \"Unfinished\". Rate them (❤️😐👎🤢) or mark them (💥) by right-clicking or with the stamps below, and the app learns your taste. \"Register as Character…\" in the right-click menu names a character",
    "作品の一覧に出す期間です。この期間に作った・変えた作品だけを出します（ほかの作品は隠すだけで消しません）":
        "The period shown in the Works list. Only works made or changed in this period are shown (others are hidden, not deleted)",
    "1 週間": "1 Week",
    "1 か月": "1 Month",
    "全部": "All",
    "フォルダーごとに、作品の一覧へ出す・隠すを選びます（隠すだけで消しません）":
        "Chooses which folders appear in the Works list (hidden only, not deleted)",
    "❤️ 好き": "❤️ Like",
    "😐 いまいち": "😐 Not Great",
    "👎 嫌い": "👎 Dislike",
    "🤢 不快": "🤢 Unpleasant",
    "💥 壊れてる（好みとは別の印。好みには数えません）":
        "💥 Broken (separate from ratings; not counted in your preferences)",
    "一覧の絵が本当にあるか、無い物の道がどこを指しているかを確かめます（絵は読みません）":
        "Checks that the pictures in the list really exist and where missing ones point to (the pictures are not read)",
    "ライブラリーを確かめる": "Check Library",
    "ライブラリーの設定（描いた絵の保存先・見るフォルダー）を開きます。好みは設定の「好み」にあります":
        "Opens the Library settings (folder for drawn pictures, folders to show). Preferences are under \"Preferences\" in Settings",
    "閉じる（描いている間はまた出ます）": "Close (shown again while drawing)",
    "エラーの詳しい中身を開く・閉じる": "Shows or hides the details of the error",
    "詳しく ▸": "Details ▸",
    "ホーム": "Home",
    "表示の大きさ（全体・100%・倍率を入れる）。▼か長押しで切り替えます":
        "View size (fit, 100%, enter a zoom). Press ▼ or hold to switch",
    "キャンバス": "Canvas",
    "表示の回転（左・右・角度を回す）。▼か長押しで切り替えます":
        "View rotation (left, right, set an angle). Press ▼ or hold to switch",
    "回転・反転": "Rotate and Flip",
    "操作の履歴": "Edit History",
    "補助": "Guides",
    "欄": "Panels",
    "決まった配置・寄せ・等分・保存": "Preset layouts, moving aside, equal split and saving",
    "書いた内容で AI に描かせます": "AI draws what you wrote",
    "描きたい絵を書いて AI に描かせる": "Describe the picture and let AI draw it",
    "頼んで描く": "Draw from Prompt",
    "キャンバスの線に沿って AI に描かせる": "AI draws along the lines on the canvas",
    "絵の模型を切り替える": "Switch the image model",
    "模型の一覧・取得・更新・削除": "List, download, update and delete models",
    "管理": "Manage",
    "選択": "Select",
    "選択の道具（四角・投げなわ・多角形・自動選択）。▼か長押しで切り替えます":
        "Selection tools (rectangle, lasso, polygon, auto). Press ▼ or hold to switch",
    "ペン系（ペン・スプレー）。▼か長押しで切り替えます": "Pens (pen, spray). Press ▼ or hold to switch",
    "色を混ぜる道具（ぼかし・指先）。▼か長押しで切り替えます":
        "Color blending tools (blur, smudge). Press ▼ or hold to switch",
    "塗りの道具（塗りつぶし・グラデーション）。▼か長押しで切り替えます":
        "Fill tools (fill, gradient). Press ▼ or hold to switch",
    "図形の道具（直線・四角・楕円・多角形・正多角形）。▼か長押しで切り替えます":
        "Shape tools (line, rectangle, ellipse, polygon, regular polygon). Press ▼ or hold to switch",
    "図形・文字": "Shapes and Text",
    "定規（平行線・同心円・放射・パース）。押して選びます":
        "Rulers (parallel, concentric, radial, perspective). Click to choose",
    "対称定規（左右・上下・点対称）。押して選びます":
        "Symmetry rulers (left-right, top-bottom, point). Click to choose",
    "定規・対称": "Ruler and Symmetry",
    "入れ替え": "Swap",
    "表示を動かす道具（手のひら・拡大）。▼か長押しで切り替えます":
        "View tools (hand, zoom). Press ▼ or hold to switch",
    "表示の道具": "View Tools",
    "拡大率。数字を入れて Enter で変わります": "Zoom. Type a number and press Enter",
    "記録": "Log",
    "使用率 計測中": "Usage: measuring",
    "今日の記録のファイルを開きます（7 日より古い記録は自動で消えます）":
        "Opens today's log file (logs older than 7 days are deleted automatically)",
    "記録のファイルを開く": "Open Log File",
    "知らせ": "Notices",
    "出た通知を新しい順に並べます。消えた通知もここで見返せます":
        "Lists past notices, newest first. Notices that have gone can be read again here",
    "選ぶと、その操作のあとまで戻ります": "Choose a step to go back to it",
    "始め": "Start",
    "描く色と背景の色を入れ替える": "Swaps the foreground and background colors",
    "色を黒と白に戻す": "Resets the colors to black and white",
    "赤ペン: 全体": "Whole Picture",
    "消す（ごみ箱へ）": "Delete (to the trash)",
    "拡大率の数字": "Zoom value",
    "角度": "Angle",
    "操作の名前で探す": "Search by name",
    "キー": "Key",
    "描く内容": "What to Draw",
    "構図ラフから仕上げまで、工程を追って描いて見せる。加工・修正は別機能":
        "Shows the drawing stage by stage, from sketch to finish. Edits and fixes are separate features",
    "予約を全部消しました": "Cleared all scheduled requests",
    "CharacterDesigner から写した物の片付け": "Cleaning up items copied from CharacterDesigner",
    "AI の欄に入れる": "Put in the AI Panel",
    "この案を AI の欄の「描く内容」に入れます（描きはしません）":
        "Puts this idea in \"What to Draw\" in the AI panel (does not draw)",
    "入れて描く": "Put In and Draw",
    "この案を「描く内容」に入れて、すぐ描きます": "Puts this idea in \"What to Draw\" and draws right away",
    "描いている途中です。終わってから頼んでください（止めるときは「止める」）":
        "Still drawing. Ask again when it finishes (press \"Stop\" to stop)",
    "描いている途中です。終わってから頼んでください": "Still drawing. Ask again when it finishes",
    "言葉の模型の答え待ち": "waiting for the language model",
    "描画前の模型確認": "checking models before drawing",
    "描き始め": "starting to draw",
    "あなた": "You",
    "AI が使えるかを確かめました": "Checked that AI can be used",
    "描画を始められません。模型の確認に失敗しました": "Could not start drawing. The model check failed",
    "直しをやめました。元の絵のままです": "Canceled the fix. The picture is unchanged",
    "今の頼みのとおりに直します": "Fixing as you just asked",
    "元の頼みのまま、食い違った所を外して直します":
        "Fixing by the original prompt, leaving out the conflicting part",
    "（元に戻すで戻せます。決め方は「設定」の「描き方」で変えられます）":
        "(Undo brings it back. Change this under \"Drawing\" in Settings)",
    "ライブラリーへ保存": "saving to the Library",
    "赤ペンで囲んで直す": "Circle with the Red Pen and Fix",
    "構図から描き直す": "Redraw from the Composition",
    "このまま進む": "Continue As Is",
    "前の工程からやり直す": "Go Back One Stage",
    "作業を保留": "Put on Hold",
    "足す言葉を書くと、訳して模型に渡し、この工程の崩れの所を直して続けます":
        "Translates the words you add for the model, fixes the broken parts of this stage and continues",
    "構図ラフの工程から、種を変えて描き直します":
        "Redraws from the Composition Sketch stage with a new seed",
    "残った崩れを記録に残して、次の工程へ進みます":
        "Records the remaining broken parts and goes to the next stage",
    "完成品として保存せず、この段階を保持します": "Keeps this stage without saving it as finished",
    "キャンバスは元のままです。止めるまでに描けた工程の絵はありません":
        "The canvas is unchanged. No stage was finished before stopping",
    "キャンバスは元のままです。止めた所までの絵は隠したレイヤーにあります":
        "The canvas is unchanged. The picture up to the stop is on a hidden layer",
    "別の絵を開いたので、仕上げた案はキャンバスに置かず履歴に残しました":
        "Another picture was opened, so the finished idea went to the history, not the canvas",
    "別の絵を開いたので直しを止めました": "Another picture was opened, so the fix was stopped",
    "（崩れあり）": "(has broken parts)",
    "（品質は未確認）": "(quality not checked)",
    "未完成です（崩れが残っています）": "Unfinished (broken parts remain)",
    "未完成です（検品結果を確認できません）": "Unfinished (the check result is unavailable)",
    "履歴に保存しました。編集したキャンバスは変更していません。":
        "Saved to the history. Your edited canvas was not changed.",
    "線画にしています…": "Turning into line art…",
    "ドット絵にしています…": "Turning into pixel art…",
    "2 倍に拡大": "Upscaled 2×",
    "この作業": "This work",
    "描き方は次の依頼から変わります（描いている依頼は受け付けた描き方のまま描きます）":
        "The new way of drawing starts with the next request (the current one keeps its own)",
    "崩れは見つかりませんでした": "No broken parts found",
    "未完成のまま保存": "Save as Unfinished",
    "残った崩れ": "Remaining broken parts",
    "案を選んだので、残りの案は描きません": "You chose an idea, so the rest will not be drawn",
    "残りの案を描くのを止めました": "Stopped drawing the remaining ideas",
    "次の頼みは「新規」で描きます（今の絵を下描きにするときは「ラフから」を選び直します）":
        "The next request starts a new picture (choose \"From Sketch\" again to draw over this one)",
    "直しを重ねました（崩れあり）": "Added the fix on top (has broken parts)",
    "直しを重ねました": "Added the fix on top",
    "未完成": "Unfinished",
    "できました": "Done",
    "未完成PNGを描いた絵のフォルダーに保存できませんでした。途中記録は残しています。":
        "Could not save the unfinished PNG to the pictures folder. The work record is kept.",
    "完成品として保存せず、続きから直せる状態で保留しました":
        "Put on hold without saving as finished. You can continue fixing later",
    "この工程はまだ検品していません": "This stage has not been checked yet",
    "採用した案を読み込めず、次の案を描けませんでした":
        "Could not load the chosen idea, so the next ideas were not drawn",
    "描き終わりの片付け": "cleaning up after drawing",
    "ライブラリーに登録できなかった絵は、履歴から確認できます":
        "Pictures that could not be added to the Library are in the history",
    "採用する 1 枚を選んでください": "Choose one",
    "どの案も採用しませんでした。": "No idea was chosen.",
    "赤ペンの印は残しています": "Your Red Pen marks are kept",
    "描いた案は履歴に残っています": "The ideas are in the history",
    "検品を通っていません": "Did not pass the check",
    "作業を保留しました": "Put the work on hold",
    "結果の受け取り": "receiving the result",
    "描きました": "Drawn",
    "未完成です": "Unfinished",
    "検品を通っていない絵": "Picture that did not pass the check",
    "キャンバスに置いています": "Placing on the canvas",
    "例: 目を大きく / 線画にして / 夕焼けの海辺を描いて":
        "e.g. make the eyes bigger / turn it into line art / draw a beach at sunset",
    "人物を切り抜きました": "Cut out the person",
    "透過しています（初めは切り抜きの模型を取ります）…":
        "Making transparent (downloads the cutout model the first time)…",
    "透過": "Transparent",
    "背景を消しています…": "Removing the background…",
    "赤ペンの囲み方": "How the Red Pen circles",
    "戻す操作がありません": "Nothing to undo",
    "やり直す操作がありません": "Nothing to redo",
    "囲んだ所": "circled area",
    "絵全体": "whole picture",
    "背景を消した絵": "Picture without background",
    "この操作をしません": "Does not do this",
    "赤ペンで直す": "Fix with Red Pen",
    "変える絵がありません": "There is no picture to change",
    "ぼかす絵がありません": "There is no picture to blur",
    "囲んだ所をぼかしました": "Blurred the circled area",
    "背景をぼかしました": "Blurred the background",
    "背景をぼかす": "Blur Background",
    "変わる所がありませんでした（絵はそのままです）": "Nothing changed (the picture is as it was)",
    "できました。絵を押すと元の大きさで開きます": "Done. Click the picture to open it at full size",
    "赤ペンの印がありません。赤ペンにしたので、直す所を囲んでからもう一度頼んでください":
        "There are no Red Pen marks. The Red Pen is now selected; circle the part to fix and ask again",
    "加工する絵がありません": "There is no picture to edit",
    "前の答えを待っています。少し待ってからもう一度送ってください":
        "Waiting for the previous answer. Try again in a moment",
    "背景と人物を見分けられなかったので、ぼかしていません。ぼかす所を赤ペンか選択で囲むと、囲みの中だけをぼかします":
        "Could not tell the person from the background, so nothing was blurred. Circle the area with the Red Pen or a selection to blur only inside it",
    "キャンバスに開く": "Open on Canvas",
    "この絵をキャンバスに開きます（元に戻すで戻せます）":
        "Opens this picture on the canvas (Undo brings it back)",
    "何を描くかが分かりませんでした。描く内容を書いてください": "Could not tell what to draw. Please describe it",
    "赤ペンで囲んだ所だけを直します": "Fixes only the area circled with the Red Pen",
    "（やめました）": "(Canceled)",
    "描いている間は答えられません。描き終わってからもう一度送ってください":
        "Cannot answer while drawing. Send it again when drawing finishes",
    "言葉の模型を取る": "Get a Language Model",
    "どの色にするかが分かりませんでした。例: 色を青にして／色を #ff8800 にして":
        "Could not tell which color. For example: make the color blue / make the color #ff8800",
    "「名前」と言葉を書いてください。例: お気に入りに保存「水彩」: watercolor, soft colors":
        "Write a \"name\" and words. For example: save as favorite \"Watercolor\": watercolor, soft colors",
    "何を描くかが分かりませんでした。描くワードを書くか、「猫を 2 枚描いて」のように頼んでください":
        "Could not tell what to draw. Write prompt words, or ask like \"draw 2 pictures of a cat\"",
    "直す絵がありません。先に描くか、絵を開いてください": "There is no picture to fix. Draw or open one first",
    "Company から頼む口を閉じました": "Requests from Company are now off",
    "Company から頼めるようにしました": "Company can now send requests",
    "描画モデル（Dev）…": "Image Models (Dev)…",
    "AtelIer Dev がオフなので開けません（設定のデバッグでオンにします）":
        "AtelIer Dev is off (turn it on under Debug in Settings)",
    "拡張を入れる": "Install Extensions",
    "拡張を入れました": "Installed the extensions",
    "入らなかった拡張があります": "Some extensions could not be installed",
    "広げた絵": "Extended picture",
    "新しいキャンバスにしました（元に戻すで前の絵に戻せます）":
        "New canvas (Undo brings back the previous picture)",
    "保存しています…": "Saving…",
    "PSD を書き出しています…": "Exporting PSD…",
    "進み具合の欄の「再開」で続けます": "Continue with \"Resume\" in the Progress panel",
    "再開用の工程が読めないため、今の絵をそのまま残しました":
        "The saved stage cannot be read, so the current picture was kept",
    "修正前の画像を確認できないため、今の絵をそのまま残しました":
        "The picture before the fix cannot be verified, so the current picture was kept",
    "キャンバスは全画面に出しています。": "The canvas is in full screen.",
    "判定": "Rating",
    "ライブラリーの絵": "Library picture",
    "工程の絵を筆の運びでつないだ、描く過程の GIF です":
        "A GIF of the drawing process, joined with brush movements",
    "この絵は工程の絵が 1 枚しか残っていないため、工程の絵をそのままつないだ簡易版です":
        "Only one stage picture is left, so this is a simple version",
    "AI の絵": "AI picture",
    "作業の保存": "saving the work",
    "表示する絵を固定しました。新しい絵は履歴に入ります":
        "Locked the displayed picture. New pictures go to the history",
    "固定を外しました。最新の絵を出します": "Unlocked. Showing the newest picture",
    "判定を消す": "Clear Rating",
    "AI に話しかける欄です。描く・直す・加工する・設定を変える、を頼めます":
        "Talk to the AI here. Ask it to draw, fix, edit or change settings",
    "レイヤーの作業ファイルが壊れています": "The layer work file is damaged",
    "途中の絵が届かなかったので、タイムラプスは仕上がりの絵から作った過程です":
        "No unfinished pictures arrived, so the timelapse was made from the finished picture",
    "直しに選んだ模型が使えないので、今の模型で直します":
        "The model chosen for fixes cannot be used, so the current model is used",
    "置き換える色に近い画素が、今のレイヤーにありませんでした。近さを大きくするか、ほかのレイヤーを選んでください":
        "No pixels close to that color on this layer. Raise the tolerance or choose another layer",
    "囲みの中だけを描き替えます": "Only the circled area is redrawn",
    "前の処理の後片付けを待っています": "Waiting for the previous task to clean up",
    "裏の処理": "background task",
    "選択範囲をコピーしました": "Copied the selection",
    "選択範囲を切り取りました（Ctrl+Z で戻せます）": "Cut the selection (Ctrl+Z to undo)",
    "見えている絵を結合してコピーしました": "Copied the merged visible picture",
    "絵をコピーしました": "Copied the picture",
    "消したレイヤーの絵をごみ箱へ移しました（「ファイル」→「ごみ箱…」から戻せます）":
        "Moved the deleted layer's picture to the trash (bring it back from \"Trash…\" in the File menu)",
    "ごみ箱から戻しました": "Restored from the trash",
    "選択範囲の中を消しました（Ctrl+Z で戻せます）": "Cleared the selection (Ctrl+Z to undo)",
    "選択範囲を塗りました（Ctrl+Z で戻せます）": "Filled the selection (Ctrl+Z to undo)",
    "一番上の新しいレイヤーに貼りました（Ctrl+Z で戻せます）": "Pasted on a new top layer (Ctrl+Z to undo)",
    "レイヤーを貼り付けました（Ctrl+Z で戻せます）": "Pasted the layer (Ctrl+Z to undo)",
    "同じ位置の新しいレイヤーに貼りました（Ctrl+Z で戻せます）":
        "Pasted on a new layer at the same position (Ctrl+Z to undo)",
    "どう直すかが書かれていません。印を右クリックして「言葉で指示…」で印に指示を書くか、AI の欄の「指示」に書いてから、もう一度押してください":
        "No instructions yet. Right-click the mark and choose \"Describe the Fix…\", or write them in the AI panel, then press again",
    "欄をドラッグして配置できます": "Drag panels to arrange them",
    "欄を隠しました。Tab でまた出します": "Panels hidden. Press Tab to show them again",
    "選択の道具（四角・投げなわ・多角形・自動選択）":
        "Selection tools (rectangle, lasso, polygon, auto select)",
    "ペン系（ペン・スプレー）": "Pens (pen, spray)",
    "色を混ぜる": "Blend Colors",
    "色を混ぜる道具（ぼかし・指先）": "Blending tools (blur, smudge)",
    "塗りの道具（塗りつぶし・グラデーション）": "Fill tools (fill, gradient)",
    "図形の道具（直線・四角・楕円・多角形・正多角形）":
        "Shape tools (line, rectangle, ellipse, polygon, regular polygon)",
    "定規（平行線・同心円・放射・パース）": "Rulers (parallel, concentric, radial, perspective)",
    "対称定規（左右・上下・点対称）": "Symmetry rulers (left-right, top-bottom, point)",
    "表示を動かす道具（手のひら・拡大）": "View tools (hand, zoom)",
    "表示の大きさ（全体・100%・倍率を入れる）": "View size (fit, 100%, enter a zoom)",
    "回転": "Rotate",
    "表示の回転（左・右・角度を回す）": "Rotate view (left, right, by angle)",
    "判定を付ける": "Rate",
    "模型を調べる": "checking the model",
    "★ の絵がありません。履歴かライブラリーの絵を右クリックして ★ を付けてください":
        "No ★ pictures. Right-click a picture in the history or Library to add ★",
    "★ から学ぶ": "learning from ★",
    "言葉の模型を使いません。使うときは「模型の管理」から選びます":
        "No language model in use. Choose one in \"Manage Models\"",
    "この絵は学びの記録がありません（前の版で描いた絵です）":
        "This picture has no learning record (it was drawn by an earlier version)",
    "絵の模型がまだありません。「AI」の「模型の管理」から取れます":
        "No image model yet. Download one from \"Manage Models\" in the AI menu",
    "綺麗にした絵": "Cleaned-up picture",
    "綺麗にした絵（拡大）": "Cleaned-up picture (upscaled)",
    "ロゴに重ねる文字。文字は AI に描かせず、フォントで書きます":
        "Text over the logo. It is written with a font, not drawn by AI",
    "雰囲気": "Mood",
    "例: かわいい、和風、猫": "e.g. cute, Japanese style, cat",
    "例: 青と白": "e.g. blue and white",
    "ロゴを書き出しました": "Exported the logo",
    "スタンプを書き出しました": "Exported the stamp",
    "背景を抜いて透明にします": "Removes the background and makes it transparent",
    "黒 1 色にします（はんこ・刺しゅう・刷り物向け）": "Uses black only (for seals, embroidery and print)",
    "余白を付けて正方形に収めます": "Adds margins to fit a square",
    "LINE スタンプの大きさ": "LINE stamp size",
    "370×320・メイン 240×240・タブ 96×74 も書き、zip にまとめます":
        "Also writes 370×320, main 240×240 and tab 96×74, and packs them in a zip",
    "あなた（スマホ）": "You (phone)",
    "元に戻しました": "Undone",
    "やり直しました": "Redone",
    "スマホからの保存": "saving from the phone",
    "URL をコピーしました": "Copied the URL",
    "合言葉を取り消しました。新しい QR を読んでください": "The passphrase was revoked. Scan the new QR code",
    "スマホから頼むのを止めました": "Requests from the phone are now off",
    "塗り直し": "repaint",
    "道具で描き終えました": "Finished drawing with the tools",
    "清書の手本": "Inking guide",
    "自動選択: 押した所の物を選んでいます…": "Auto Select: selecting what you clicked…",
    "自動選択: 何も選べませんでした。少しずらして押すか、四角で囲んでください":
        "Auto Select: nothing selected. Click slightly to the side, or draw a rectangle",
    "自動選択の途中です。終わってから押してください": "Auto Select is running. Press again when it finishes",
    "直す物を選んでいます": "selecting what to fix",
    "検品": "check",
    "囲みの中の検品": "checking inside the circles",
    "描いているか検品している途中です。終わってから押してください":
        "Drawing or checking. Press again when it finishes",
    "落ち影": "Cast Shadows",
    "トーン": "Screentone",
    "メモリから降ろしました。次に描くときに読み直します":
        "Unloaded from memory. It is loaded again the next time you draw",
    "ラフ": "Sketch",
    "Plus の直し": "Plus fixes",
    "その模型は読んでいません": "That model is not loaded",
    "止めてから、メモリから降ろします": "Stopping, then unloading from memory",
    "筆の表示を止めました": "Stopped showing the brush",
    "仕上げを止めました。採用した案は履歴にあります（押すとキャンバスに出ます）":
        "Stopped finishing. The chosen idea is in the history (click to show it)",
    "描けませんでした": "Could not draw",
    "名前の無い工程": "unnamed stage",
    "道具で描くのを止めました": "Stopped drawing with the tools",
    "描けなかったときの片付け": "cleaning up after a failed drawing",
    "うまくいきませんでした": "That did not work",
    "保存先を変えました": "Changed where pictures are saved",
    "今ある絵を全部新しい保存先に移しますか": "Move all current pictures to the new place?",
    "ライブラリーを保存先と合わせる": "matching the Library to the save folder",
    "絵を新しい保存先に移す": "moving pictures to the new place",
    "数（256 px あたり）": "Count (per 256 px)",
    "濃度": "Density",
    "向き": "Direction",
    "AtelIer へようこそ": "Welcome to AtelIer",
    "AI に頼んで描かせ、自分でも描き足せます。主な所を 5 枚で案内します。":
        "Ask AI to draw, and draw more yourself. Here are the main parts in 5 steps.",
    "AI の欄": "AI Panel",
    "「描くワード」に描きたい絵を、「禁止ワード」に描かない物を書いて「描く」を押します。":
        "Write what you want in \"Prompt Words\" and what to leave out in \"Negative Words\", then press \"Draw\".",
    "「描く」の上の「描き方」で Pro・Plus・Select・AI のモードを選べます。作風や詳しい設定はタブを押すと開きます。":
        "Choose the Pro, Plus, Select or AI mode with \"Drawing\" above \"Draw\". Styles and details are in the tabs.",
    "描いている途中の絵がここに出ます。": "The unfinished picture appears here.",
    "ホイールで拡大、Space を押しながらドラッグで動かせます。":
        "Zoom with the wheel. Hold Space and drag to move.",
    "ペン・消しゴム・塗りつぶしなどを選びます。": "Choose the pen, eraser, fill and so on.",
    "アイコンにカーソルを重ねると、名前とキーが出ます。": "Point at an icon to see its name and key.",
    "ほかの案内": "More Guides",
    "欄・帯・配置の案内は「ヘルプ」の「機能ごとの案内」にあります。":
        "Guides to panels, toolbars and layouts are in \"Guides by Feature\" in the Help menu.",
    "新しい案内が増えると、「ヘルプ」に印が付きます。": "A mark appears on \"Help\" when there are new guides.",
    "左に置く": "Place on Left",
    "右に置く": "Place on Right",
    "下に置く": "Place at Bottom",
    "上に置く": "Place at Top",
    "壊れてる": "Broken",
    "完成": "Finished",
    "その他": "Other",
    "立ち絵（白地）": "Standing Picture (white background)",
    "表情差分": "Expressions",
    "レトロアニメ": "Retro Anime",
    "水彩の挿絵": "Watercolor Illustration",
    "エンブレム": "Emblem",
    "画風を足さず、頼みと絵の模型に任せます":
        "Adds no style; leaves it to the prompt and the image model",
    "くっきりした線と影のアニメの塗り": "Anime coloring with crisp lines and shadows",
    "絵の具を重ねたような厚い塗り": "Thick coloring like layered paint",
    "にじみのある淡い水彩": "Soft watercolor with bleeding colors",
    "近未来の光と機械": "Near-future lights and machines",
    "90 年代のアニメの色合い": "The colors of 1990s anime",
    "真鍮と歯車の世界": "A world of brass and gears",
    "森と日差しのやわらかい光": "Forest and soft sunlight",
    "最初の設定に戻す": "Back to the original settings",
    "全身の立ち絵を縦長で": "Full-body standing picture, portrait",
    "キャンバスの線を清書": "Inks the lines on the canvas",
    "ラフを元に AI が整える": "AI tidies up your sketch",
    "場面の 1 枚を横長で": "One scene, landscape",
    "顔まわりを正方形で": "Head and shoulders, square",
    "人のいない風景を横長で": "Scenery without people, landscape",
    "白黒の線と影で": "Black and white lines and shadows",
    "マーク・紋章を正方形で": "Mark or emblem, square",
    "スタンプの絵を正方形で": "Stamp picture, square",
    "自分のプリセット": "My preset",
    "（表で拾えた言葉はありません）": "(no words found in the table)",
    "隠しています": "Hidden",
    "ロック中": "Locked",
    "マスクに描いています（ブラシで隠し、消しゴムで見せます）": "Drawing on the mask (brush hides, eraser shows)",
    "マスクがあります": "Has a mask",
    "（無効にしています）": "(turned off)",
    "選んでいます": "Selected",
    "✎ 描いています": "✎ Drawing",
    "ライブラリーのフォルダーを読む": "reading the Library folder",
    "好き": "Like",
    "いまいち": "Not Great",
    "嫌い": "Dislike",
    "不快": "Unpleasant",
    "この絵を完成にします。AI が未完成とした絵でも、あなたの判定を優先します。続きから描く一覧からは外します":
        "Marks this picture as finished. Your judgment comes before the AI's. Removes it from the list to continue",
    "この絵を未完成にします。AI が完成とした絵でも、あなたの判定を優先します。続きから描く一覧（再開）に入ります":
        "Marks this picture as unfinished. Your judgment comes before the AI's. Adds it to the list to continue (Resume)",
    "あなたの判定を外し、AI の検品の判定に戻します": "Removes your judgment and goes back to the AI's",
    "ファイルが無い": "File missing",
    "あなたの好み": "Your Preferences",
    "（好みの評価とは別の印です。壊れた絵は検品の崩れの手本として残し、好みには数えません）":
        "(Separate from your rating. Broken pictures are kept as examples for the check and do not count toward your preferences)",
    "同じ要素が 2 回以上出るまで、言葉は足しません。":
        "No words are added until the same element appears at least twice.",
    "未完成の絵（完成の絵と同じ保存先にあります。好みと学習には入りません）":
        "Unfinished picture (kept with the finished ones; not used for preferences or learning)",
    "選んだ案": "Chosen idea",
    "案の一覧": "Ideas",
    "直した案": "Fixed ideas",
    "描いた案": "Drawn ideas",
    "まだ記録がありません。AI で描くと、描いた絵ごとに記録されます。":
        "Nothing recorded yet. Each picture you draw with AI is recorded.",
    "まだありません": "None yet",
    "この集計は、模型の一覧と画風のボタンの並べ方だけに使います。描く言葉には何も足しません。":
        "Used only to order the model list and style buttons. Nothing is added to your prompts.",
    "描く物": "Draw",
    "描かない物": "Leave out",
    "言い回し": "Phrases",
    "読めなかった語": "Words not understood",
    "語": "Word",
    "訳": "Translation",
    "使えた": "Used",
    "通った": "Passed",
    "最後に使った日": "Last used",
    "手順書（入れ方・模型・困ったとき）": "Manual (installing, models, troubleshooting)",
    "（メニューの並び）": "(menu order)",
    "―― 区切り ――": "―― Separator ――",
    "言葉の指示を足す…": "Add a Word Command…",
    "直しの頼みの言葉を、右クリックから選べる項目として登録します":
        "Registers words for a fix so you can choose them from the right-click menu",
    "初めに戻す": "Reset",
    "すべてのメニューを初めの並びに戻します": "Returns all menus to the original order",
    "区切り": "Separator",
    "選んだ所の下に区切りを入れます": "Adds a separator below the selection",
    "選んだ物を帯から外します": "Removes the selected item from the toolbar",
    "この帯を初めの中身に戻します": "Returns this toolbar to its original contents",
    "選んだ操作を帯に足します": "Adds the selected action to the toolbar",
    "できませんでした": "Could not do it",
    "AI が使えるか": "checking AI",
    "この作業ファイルは開けません。壊れているか、もっと新しい版の AtelIer で作られています":
        "This project file cannot be opened. It is damaged or was made by a newer AtelIer",
    "AtelIer の作業ファイルではありません": "This is not an AtelIer project file",
    "前の版の赤ペンの直し": "Red Pen fixes from an earlier version",
    "消したレイヤーの絵": "Picture of a deleted layer",
    "目的": "Purpose",
    "構図ラフ": "Composition Sketch",
    "アタリ": "Rough Guide",
    "描き込みラフ": "Detailed Sketch",
    "下塗り": "Base Colors",
    "光源": "Light Source",
    "影": "Shadows",
    "明暗": "Light and Dark",
    "ハイライト": "Highlights",
    "補修": "Mend",
    "修正後なぞり・補修": "Trace and Mend",
    "仕上がりの確認": "Checking the Result",
    "確認中": "Checking",
    "言葉に変換中": "Preparing words",
    "模型を準備中": "Preparing the model",
    "描画中": "Drawing",
    "仕上げ中": "Finishing",
    "前の処理の終わりを待っています": "Waiting for the previous task to finish",
    "描いています": "Drawing",
    "直しが要りました": "Needed a fix",
    "残りの目安: 測っています": "time left: measuring",
    "測っています": "measuring",
    "長く進んでいません。止めるときは「緊急停止」":
        "No progress for a while. Press \"Emergency Stop\" to stop",
    "前の版の赤ペンの直しを片付け": "tidying Red Pen fixes from an earlier version",
    "ロゴ・マークを描く": "Draw a logo or mark",
    "ロゴに整える": "Turn into a logo",
    "スタンプにする": "Turn into a stamp",
    "表情差分をスタンプにする": "Turn expressions into stamps",
    "絵の外へ広げる": "Extend the picture",
    "取得": "Download",
    "再開": "Resume",
    "拡張": "Extension",
    "工程に分けて描きます": "Drawing in stages",
    "検品しています（手と指）": "Checking hands and fingers",
    "絵の模型を読んでいます（初めの 1 回だけ時間がかかります）":
        "Loading the image model (slow only the first time)",
    "頼みに合う絵の模型を選んでいます": "Choosing an image model that suits the prompt",
    "お気に入りの絵の模型を選んでいます": "Choosing from your favorite image models",
    "頼みを描く言葉に直しています": "Turning the prompt into words for drawing",
    "案を頼まれた大きさに広げています": "Enlarging the idea to the requested size",
    "細部を描き足しています": "Adding detail",
    "全部の工程が検品を通りました": "All stages passed the check",
    "検品できなかったので、通ったかは分かりません（途中）":
        "Could not be checked, so it is unknown whether it passed (unfinished)",
    "検品を通過していないため、途中の絵として保存します。":
        "It has not passed the check, so it is saved as unfinished.",
    "検品を通過していないため、途中の絵として保存します":
        "It has not passed the check, so it is saved as unfinished",
    "直したい所を赤ペンで囲み、指示の欄の「確定」を押すと、囲んだ中だけを直して続きから進めます":
        "Circle an area with the Red Pen and press \"OK\" in the note to fix only that area and continue",
    "新しい絵は履歴に残しました。工程の後に編集されたキャンバスは置き換えていません":
        "The new picture is in the history. The canvas was edited meanwhile, so it was not replaced",
    "表示する絵を固定しているので、新しい絵は履歴に入れました（押すと出ます）":
        "The displayed picture is locked, so the new one is in the history (click to show it)",
    "動いている処理はありません": "Nothing is running",
    "ピックアップ": "Pin",
    "ピックアップ: 入れると、このレイヤーを画面の一番上に重ねて見せます（隠したレイヤーも見えます）。外すと元の見え方に戻ります。レイヤーの順番・保存・書き出しは変わらず、描く先も選んでいるレイヤーのままです。ピックアップできるのは 1 枚だけです":
        "Pin: shows this layer over everything on the screen (even if it is hidden). Turn it off to go back. Layer order, saving and exporting do not change, and you still draw on the selected layer. Only one layer can be pinned",
    "足": "feet",
    "顔": "the face",
    "目": "eyes",
    "髪": "hair",
    "身体": "the body",
    "この絵を読み込めません": "This picture cannot be read",
    "頼みの一覧を読む": "Load a List of Prompts",
    "毎回聞く": "Ask Every Time",
    "構図と仕上げを分けて描く": "Draw Composition and Finish Separately",
    "優先して動かす": "Performance First",
    "控えめに動かす": "Modest",
    "画面の中だけ": "Only in the App",
    "いつも出す": "Always Show",
    "記録しない": "Don't Record",
    "別ファイル": "Separate File",
    "点と筆の輪": "Dot and Brush Ring",
    "筆の輪だけ": "Brush Ring Only",
    "矢印": "Arrow",
    "手": "Hand",
    "まだ好みを読み取れていません。": "No preferences have been learned yet.",
    "ライブラリーの作品を右クリックして「好き」「いまいち」「嫌い」「不快」を付けるか、資料に言葉を付けてください。":
        "Right-click works in the Library to rate them (Like, Not Great, Dislike, Unpleasant), or add words to your materials.",
    "メモリの予算による止め": "stopping at the memory budget",
    "見積もりがメモリの予算を超えても、描く前に止めない（描いている途中の見張りは残す）":
        "Does not stop before drawing even if the estimate is over the memory budget (memory is still watched while drawing)",
    "非表示にした模型": "Hidden Models",
    "推奨（確かめ済み）": "Recommended (tested)",
    "確かめ済み": "Tested",
    "アニメ・イラスト": "Anime and Illustration",
    "リアル": "Realistic",
    "新しい世代": "Newer Generation",
    "自分で足した": "Added by Me",
    "点の高い順": "Highest Rating",
    "確かめ済みが先": "Tested First",
    "小さい順": "Smallest First",
    "この PC の GPU で動く": "Runs on this PC's GPU",
    "この PC では CPU で動く（遅い）": "Runs on this PC's CPU (slow)",
    "この PC では退避して動く（とても遅い）": "Runs on this PC by swapping parts out (very slow)",
    "人物": "People",
    "写実": "Realistic",
    "ちび": "Chibi",
    "速さと正確さの釣り合いが良い。細かい指定も落とさない":
        "Good balance of speed and accuracy. Keeps fine details of the prompt",
    "長い頼みをさらに正確に直す。少し遅い": "More accurate with long prompts. A little slower",
    "最も軽い。短い頼み向き": "The lightest. For short prompts",
    "多くの言語の頼みを訳す。日本語以外の頼み向き":
        "Translates prompts in many languages. For prompts not in Japanese",
    "多くの言語の頼みを訳す。軽い": "Translates prompts in many languages. Light",
    "多くの言語の頼みを訳す。Gemma 3 4B の後継":
        "Translates prompts in many languages. Successor to Gemma 3 4B",
    "3 値の重みで小さい（約 0.55GB）。新しい llama.cpp が要る":
        "Small, with three-valued weights (about 0.55GB). Needs a recent llama.cpp",
    "3 値の重みで 4B を約 1.2GB に収める。新しい llama.cpp が要る":
        "4B in about 1.2GB with three-valued weights. Needs a recent llama.cpp",
    "手で置いた模型": "Model added by hand",
    "アニメ絵。線と塗りが整っていて、キャラクターに強い":
        "Anime style. Clean lines and colors; good at characters",
    "速い。写実寄りからイラストまで幅広い": "Fast. Covers a wide range from realistic to illustration",
    "絵を描く部品を入れています（数分かかります）": "Installing the drawing parts (takes a few minutes)",
    "絵を描く部品の続きを入れています（数分かかります）":
        "Installing the rest of the drawing parts (takes a few minutes)",
    "絵を描く部品を入れています": "Installing the drawing parts",
    "言葉の模型を動かす部品を入れています（数分かかります）":
        "Installing the parts for the language model (takes a few minutes)",
    "検品の部品": "Parts for checking",
    "頼みに合う物を AI が選ぶ": "AI chooses what suits the prompt",
    "<b>頼んで描く</b><br>右の AI の欄に描きたい絵を書き、「描く」を押します。":
        "<b>Ask and Draw</b><br>Describe the picture in the AI panel on the right and press \"Draw\".",
    "<b>ラフから描く</b><br>左の道具で線を描き、「ラフから」を選んで「描く」を押すと、線の形に沿って描きます。":
        "<b>Draw from a Sketch</b><br>Draw lines with the tools on the left, choose \"From Sketch\" and press \"Draw\". AI follows the shape of your lines.",
    "<b>描いている様子</b><br>描いている途中の絵がキャンバスに出ます。工程と残り時間は右の履歴の欄に出ます。":
        "<b>While Drawing</b><br>The unfinished picture appears on the canvas. The stage and time left are in the history panel on the right.",
    "ファイルから足す…": "Add from a File…",
    "手元の .safetensors を置き場に写して足します":
        "Copies a .safetensors file into the model folder and adds it",
    "選んだ LoRA を置き場から消します": "Deletes the selected LoRA from the model folder",
    "置き換える色。初めは、今のレイヤー（選択範囲があればその中）でいちばん多い色です":
        "Color to replace. Starts as the most common color on this layer (or in the selection)",
    "新しい色。初めは、今の描く色です": "New color. Starts as the current drawing color",
    "まだ記録がありません。「表示」→「タイムラプスを記録する」を入れて、線を引くか AI で描くと記録されます":
        "Nothing recorded yet. Turn on \"Record Timelapse\" in the View menu, then draw lines or draw with AI",
    "役目ごとの模型": "Models by Role",
    "条件付きで商用可": "commercial use with conditions",
    "声を文字にしています": "Turning your voice into text",
    "聞いています。離すか、もう一度押すと文字にして入れます":
        "Listening. Release, or press again, to put the text in the box",
    "よく使う指示を名前を付けて足します。足した指示はこの一覧の「自分の指示」に出ます":
        "Add fixes you use often, each with a name. They appear under \"My Fixes\" in this list",
    "自分の指示を足す": "Add My Fix",
    "指示（赤ペンの印の欄に書く文。例: 袖を短く）":
        "Fix (the text for the Red Pen note, e.g. make the sleeves shorter)",
    "直す所を囲んでください": "Mark the area to fix",
    "赤ペン（T）で直す所を囲んでから、修正依頼を選んでください":
        "Circle the area with the Red Pen (T), then choose a fix",
    "修正依頼の一覧に足しました": "Added to the list of fixes",
    "囲む所を変えるか、ほかの道具を試してください": "Mark a different area or try another tool",
    "赤ペンの印の指示に書いて、囲んだ所を 1 回だけ直します":
        "Writes it in the Red Pen note and fixes the marked area once",
    "自分の指示を一覧に足す…": "Add My Own Fix to the List…",
    "ほかの印にも指示を書いてください": "Write notes for the other marks too",
    "覚えた部位分けを読めませんでした": "Could not read the saved body-part map",
    "細部": "Details",
    "指示と崩れの確認": "Checking the request and broken parts",
    "衣服の固有色だけ修正": "Fixing only the base colors of the clothes",
    "局所修正を採用": "Local fix used",
    "局所修正を見送り": "Local fix not used",
    "改善を確認できない、または別の崩れが増えた": "No clear improvement, or something else got worse",
    "周囲を保った改善を確認できない": "No improvement that keeps the surroundings",
    "光と色の仕上げ": "Finishing light and color",
    "登録した作風": "Favorite Styles",
    "呼び名（例: 好きな水彩）": "Name (e.g. watercolor I like)",
    "描く言葉（英語で。例: watercolor, soft pastel colors, thick lineart）":
        "Style words (in English, e.g. watercolor, soft pastel colors, thick lineart)",
    "絵の模型は日本語を読めないので、英語の言葉で書きます。日本語は描くときに外します":
        "The image model cannot read Japanese, so write in English. Japanese is removed when drawing",
    "学習セット": "Training Sets",
    "組の名前（例: 主人公の参考）": "Set name (e.g. main character references)",
    "模型ごとの組か、キャラクターごとの組か": "A set for a model or for a character",
    "模型の名前か、キャラクターの id": "Model name or character id",
    "言葉（英語で。書き出すときに .txt に書きます）":
        "Words (in English; written to .txt when exporting)",
    "kohya の形で書き出すとき、絵ごとの .txt に書く言葉。LoRA のきっかけの言葉にもなります":
        "Words written to the .txt of each picture when exporting in kohya format. Also used as the LoRA trigger words",
    "種類": "Kind",
    "対象": "Target",
    "（対象なし）": "(no target)",
    "組に読める絵がありません。「絵を足す…」で足してください":
        "This set has no readable pictures. Add some with \"Add Pictures…\"",
    "組を選んでください": "Choose a set",
    "右クリックに出す加工と隠す加工を選びます。選んだ形は次に開いたときも残ります":
        "Chooses which edits appear in the right-click menu. Your choice is kept next time",
    "言葉を書いて、今の絵（囲みがあれば囲みの中）を直す・加工する・描くことができます。登録もここからできます":
        "Write what to do to fix, edit or draw on the current picture (inside the marked area if there is one). You can also register it here",
    "書く欄の言葉（空なら尋ねます）を、右クリックから選べる指示として登録します":
        "Registers the words in the input box (asks if empty) as an instruction in the right-click menu",
    "★ を付ける・外す、登録した指示の言葉と名前の変更・並べ替え・削除をします":
        "Add or remove ★, and edit, rename, reorder or delete registered instructions",
    "加工を選んだ順に並べて、まとめて掛ける組み合わせとして登録します":
        "Registers several edits, in the order you choose them, as one combination",
    "組み合わせの名前の変更と削除、★ を付ける・外すをします":
        "Rename or delete combinations, and add or remove ★",
    "加工を選ぶ…": "Choose Edits…",
    "加工を選ぶ": "Choose Edits",
    "印を付けた加工を右クリックに出します。外した加工は隠します（★ を付けた物はいつも出ます）":
        "Checked edits appear in the right-click menu and unchecked ones are hidden (★ items always appear)",
    "決める": "OK",
    "選んだ形を残し、右クリックに使います": "Keeps your choice and uses it for the right-click menu",
    "選んだ物に ★ を付ける・外す。★ を付けた物は右クリックの一番上に出ます":
        "Adds or removes ★. ★ items come first in the right-click menu",
    "直しの頼みの言葉を登録します。右クリックから選ぶと、その言葉で今の絵（囲みがあれば囲みの中）を直します":
        "Registers words for a fix. Choosing it in the right-click menu fixes the current picture (inside the marked area if there is one)",
    "登録した指示・組み合わせの名前を変えます": "Renames a registered instruction or combination",
    "組み合わせを作る": "Create Combination",
    "加工を選んだ順に並べ、まとめて掛ける組み合わせとして登録します":
        "Registers several edits, in the order you choose them, as one combination",
    "言葉を直す": "Edit Words",
    "登録した指示の言葉を書き直します": "Rewrites the words of a registered instruction",
    "登録した指示・組み合わせを並びの上へ動かします（右クリックの並びになります）":
        "Moves the instruction or combination up in the right-click menu",
    "登録した指示・組み合わせを並びの下へ動かします": "Moves the instruction or combination down",
    "登録した指示・組み合わせを消します（アプリにある加工は消せません。使わない物は ★ を外したままにしてください）":
        "Deletes the instruction or combination (built-in edits cannot be deleted; just leave ★ off)",
    "掛けたい加工に印を付けます。印を付けた順に掛けます":
        "Check the edits to apply. They are applied in the order you check them",
    "加工に印を付けてください": "Check at least one edit",
    "右クリックに出す名前": "Name in the right-click menu",
    "掛ける順:": "Order:",
    "直しの頼みの言葉（例: 目を大きく、背景を夕焼けに）":
        "Words for the fix (e.g. bigger eyes, sunset background)",
    "新しい名前": "New name",
    "直しの頼みの言葉": "Words for the fix",
    "言葉で指示…": "Instruct in Words…",
    "今の指示を登録…": "Register This Instruction…",
    "ショートカットの管理…": "Manage Shortcuts…",
    "組み合わせを作る…": "Create Combination…",
    "描いてほしい絵を日本語か英語で書き、Enter か「描く」で描きます（Shift+Enter で改行）":
        "Describe the picture in Japanese or English, then press Enter or \"Draw\" (Shift+Enter for a new line)",
    "絵の模型。押すと切り替えられます": "Image model. Click to switch",
    "前の版で AtelIer の中にあった部品です。今までと同じに使えます":
        "This part was built into AtelIer before. It works the same as always",
    "この版の AtelIer で確かめた拡張です":
        "This extension was tested with this version of AtelIer",
    "前に落ちたときの記録があります": "There is a log of an earlier crash",
    "次に使うときに、また案内します": "The guide will appear the next time you use it",
    "CharacterDesigner から引き継ぐ": "Bring Over from CharacterDesigner",
    "この機械に CharacterDesigner の置き場が見つかりました。":
        "CharacterDesigner was found on this PC.",
    "引き継ぐ物を選んでください。AtelIer に既にある物は上書きしません。CharacterDesigner の側は消しません（言葉の模型だけは共通の置き場へ移します）。":
        "Choose what to bring over. Nothing already in AtelIer is overwritten, and nothing is deleted from CharacterDesigner (only language models move to the shared folder).",
    "あとからでも「ファイル」→「ほかのアプリから引き継ぐ…」で同じ窓を開けます。":
        "You can open this window later from \"File\" → \"Bring Over from Another App…\".",
    "引き継がない": "Don't Bring Over",
    "この窓を次から出しません。メニューからはいつでも開けます":
        "This window will not appear again. You can always open it from the menu",
    "今は何もしません。次の起動でもう一度聞きます": "Does nothing now and asks again at the next start",
    "引き継ぐ": "Bring Over",
    "引き継ぎました。": "Finished bringing things over.",
    "画面の並びは次の起動から使われます。": "The screen layout is used from the next start.",
    "前の版が CharacterDesigner から写した物の片付け":
        "Clean Up Files Copied from CharacterDesigner",
    "AtelIer 0.1.1〜0.1.4 は、CharacterDesigner の置き場を丸ごと AtelIer の置き場へ写していました。下の物は AtelIer が使わない物です。消す物に印を付けて「ごみ箱へ移す」を押してください。":
        "AtelIer 0.1.1–0.1.4 copied the whole CharacterDesigner folder into its own. AtelIer does not use the items below. Check what to delete and press \"Move to Trash\".",
    "消した物はすぐには消えず、AtelIer のごみ箱（「ファイル」→「ごみ箱…」）に入ります。要る物だったときは、ごみ箱で選んで「戻す」を押せば元の場所へ戻ります。設定・★・描く部品など AtelIer が使っている物は、一覧に出さず消しません。":
        "Nothing is deleted right away: items go to AtelIer's trash (\"File\" → \"Trash…\"). If you need one, select it there and press \"Restore\". Things AtelIer uses, such as settings, ★ and drawing parts, are not listed or deleted.",
    "消す物": "Items to Delete",
    "大きさ": "Size",
    "理由": "Reason",
    "片付ける物は見つかりませんでした。": "Nothing to clean up was found.",
    "今は何もしません。次の起動でもう一度出します":
        "Does nothing now and shows this again at the next start",
    "消さずに残す": "Keep Everything",
    "何も消さず、この窓を次から出しません。「ヘルプ」のメニューからはいつでも開けます":
        "Deletes nothing and does not show this window again. You can always open it from the Help menu",
    "ごみ箱へ移す": "Move to Trash",
    "戻すときは「ファイル」→「ごみ箱…」で選んで「戻す」を押してください。":
        "To bring them back, select them in \"File\" → \"Trash…\" and press \"Restore\".",
    "移せる物がありませんでした。": "Nothing could be moved.",
    "ほかのアプリから引き継ぐ": "Bring Over from Another App",
    "この機械には CharacterDesigner の置き場が見つかりませんでした。":
        "CharacterDesigner was not found on this PC.",
    "引き継ぐ物を 1 つ以上選んでください。": "Choose at least one thing to bring over.",
    "消す物に印を付けてください。": "Check the items to delete.",
    "モードを選ぶ": "Choose Mode",
    "次から聞かない": "Don't ask again",
    "次の起動から、この窓を出さずに選んだモードで開きます":
        "From the next start, opens in the chosen mode without this window",
    "何を作りますか。あとから「表示」の「モード」で替えられます。":
        "What will you make? You can change this later with \"Mode\" in the View menu.",
    "ライブラリーの「フォルダー」のタブで見るフォルダー。画像は写さず、そのまま見ます":
        "Folders shown in the \"Folder\" tab of the Library. Images are shown where they are, not copied",
    "フォルダーを追加…": "Add Folder…",
    "画像が入っているフォルダーを、ライブラリーの「フォルダー」のタブに足します":
        "Adds a folder of images to the \"Folder\" tab of the Library",
    "一覧から外す": "Remove from List",
    "選んだフォルダーの登録だけを外します。画像やフォルダーは消しません":
        "Only removes the folder from the list. The folder and its images are not deleted",
    "ライブラリーのフォルダー": "Library Folders",
    "好みで描く（読み取った言葉を描く言葉に足す）": "Draw to My Taste (add words learned from my ratings)",
    "好きな絵に多い言葉を足し、いまいち・嫌い・不快な絵に多い言葉を避けて描きます。既定は切っています":
        "Adds words common in pictures you like and avoids words common in pictures you don't. Off by default",
    "好みを AI プリセットにする": "Make an AI Preset from My Preferences",
    "読み取った好み（画風と言葉）を、自分の AI プリセットとして残します":
        "Saves the learned preferences (art style and words) as your own AI preset",
    "画像が入っているフォルダーを選ぶ": "Choose a folder of images",
    "秒": "sec",
    "消えるまでの秒": "Seconds until it disappears",
    "このフォルダーをエクスプローラーで開きます。無ければ作ってから開きます":
        "Opens this folder in the file manager, creating it if needed",
    "保存先": "Save Folder",
    "参考画像を探す": "Find Reference Images",
    "探す言葉（例: 海 少女 麦わら帽子）": "Search words (e.g. sea, girl, straw hat)",
    "描くときに、手元の模型から頼みに合う物を選びます":
        "When drawing, picks the installed model that suits the prompt",
    "AI: 使えます": "AI: ready",
    "（言葉の模型なし。日本語は語の表で英語に直します）":
        "(no language model; Japanese is turned into English with a word table)",
    "AI: 使えません": "AI: not available",
    "描けません": "Cannot draw",
    "AI が使えません": "AI is not available",
    "元の頼みと食い違います": "This conflicts with the original prompt",
    "今の頼みは、元の頼み（描くワード・赤ペンの指示）と食い違います。":
        "This request conflicts with the original prompt (prompt words or Red Pen notes).",
    "新しい頼みにする": "Use as a New Prompt",
    "元のまま": "Keep the Original",
    "「元のまま」は食い違った所を外して直します。「新しい頼みにする」は今の頼みのとおりに直します。":
        "\"Keep the Original\" leaves out the conflicting part. \"Use as a New Prompt\" follows the new request.",
    "まとめて描く": "Draw Several",
    "取る": "Download",
    "取らない": "Don't Download",
    "レイヤーを PNG で保存": "Save Layer as PNG",
    "レイヤーを保存できませんでした": "Could not save the layer",
    "保存先に書き込めるか、ディスクに空きがあるかを確かめて、別の場所を選び直してください":
        "Check that the folder is writable and the disk has space, or choose another place",
    "レイヤーを書き出すフォルダー": "Folder for exported layers",
    "編成の役目ごとの模型で、工程を分けて描きます":
        "Draws in stages with the model for each role in the set",
    "元の頼みのままにしました": "Kept the original prompt",
    "食い違った所を外すと、直す所が残りませんでした":
        "Nothing was left to fix after leaving out the conflicting part",
    "工程ごとに確かめる": "Check Each Stage",
    "進める": "Continue",
    "この工程の絵を土台にして、次の工程へ進む": "Goes on to the next stage from this picture",
    "この工程を描き直す": "Redraw This Stage",
    "同じ言葉で、種を変えてこの工程だけを描き直す":
        "Redraws only this stage with the same words and a different seed",
    "言葉を足して描き直す": "Add Words and Redraw",
    "足したい言葉を書いて、この工程から描き直す（言葉は訳してから模型に渡す）":
        "Write words to add and redraw from this stage (they are translated for the model)",
    "直し方を選ぶ": "Choose a Fix",
    "案を並べ、採用後の指示はその絵から続けます。別の絵は新規キャンバスから始めます（Enter）":
        "Shows several ideas. After you choose one, later requests continue from it. Start other pictures from a new canvas (Enter)",
    "キャンバスに出しました（元に戻すで前の絵に戻せます）":
        "Shown on the canvas (Undo brings the previous picture back)",
    "描けました": "Finished drawing",
    "新しいレイヤーに重ねました。見て決めてください": "Placed on a new layer. Look and decide",
    "検品結果を確認できません。": "The check result is not available.",
    "拡大しました": "Upscaled",
    "描いている間は、ほかの AI の作業を始めません。止めるなら「止める」を押します":
        "Other AI work does not start while drawing. Press \"Stop\" to stop",
    "足す言葉:": "Words to add:",
    "言葉を足して直す": "Add Words and Fix",
    "案を選ぶ窓で、採用する 1 枚を選べます": "Choose the picture to use in the ideas window",
    "線画にしました": "Made line art",
    "新しいレイヤーに重ねました。元の絵は下に残っています":
        "Placed on a new layer. The original is still below",
    "ドット絵にしました": "Made pixel art",
    "レイヤーはそのままで 2 倍にします。拡大すると「元に戻す」の履歴は消えるので、先に保存しておくと戻れます。":
        "Doubles the size and keeps the layers. This clears the undo history, so save first if you may want to go back.",
    "保存してから拡大": "Save, Then Upscale",
    "線画にできませんでした": "Could not make line art",
    "ドット絵にできませんでした": "Could not make pixel art",
    "大きな絵の拡大": "Upscale a Large Picture",
    "拡大する": "Upscale",
    "言葉を書いて、今の絵（囲みがあれば囲みの中）を直す・加工する・描くことができます。書いた言葉は登録できます":
        "Write what to do to fix, edit or draw on the current picture (inside the marked area if there is one). You can register what you write",
    "素材の質感…": "Material Texture…",
    "選択または赤ペンの範囲内に、数・濃度・向きを調整した質感レイヤーを重ねます":
        "Adds a texture layer inside the selection or Red Pen area. Amount, strength and direction can be adjusted",
    "この絵を AI で描き直す（もう一度描く）": "Redraw This Picture with AI (draw again)",
    "ほかの処理の途中です。終わってから押してください":
        "Something else is running. Try again when it finishes",
    "前の頼みで AI がもう一度描きます": "AI draws again with the previous prompt",
    "まだ AI で描いていません": "Nothing has been drawn with AI yet",
    "項目を出す・隠す・並べ替える、言葉の指示を項目として足す":
        "Show, hide and reorder items, or add your own instructions",
    "書く欄に移ります。描いてほしい絵を書いて Enter で描きます":
        "Goes to the prompt box. Describe the picture and press Enter to draw",
    "手元の絵を開き、赤ペンで囲んで直せる形にします":
        "Opens one of your pictures so you can circle areas to fix",
    "指示を登録しました": "Registered the instruction",
    "絵の上の右クリックの「指示で直す」から選べます":
        "Choose it from \"Fix with Instructions\" in the canvas right-click menu",
    "言葉で指示": "Instruct in Words",
    "赤ペンか四角の選択で囲んでから開くと、囲んだ所だけを直します":
        "Mark an area with the Red Pen or a rectangle selection first to fix only that area",
    "Enter で行います（Shift+Enter で改行）。日本語でも英語でも書けます":
        "Press Enter to run (Shift+Enter for a new line). Japanese or English",
    "行う": "Run",
    "書いた言葉で、今の絵を直す・加工する・描きます。結果は一番上の新しいレイヤーに置きます（Enter）":
        "Fixes, edits or draws on the current picture as written. The result goes on a new top layer (Enter)",
    "登録…": "Register…",
    "書いた言葉に名前を付けて、右クリックから 1 回で呼べるようにします":
        "Names what you wrote so you can run it from the right-click menu",
    "同じ設定にしました": "Applied the same settings",
    "囲んで指示を書き、「描く」を押すと囲んだ所だけを AI が直します":
        "Circle an area, write a note and press \"Draw\": AI fixes only that area",
    "赤ペンの印を消す": "Clear Red Pen Marks",
    "元に戻すで戻せます": "Undo brings it back",
    "色を拾う": "Pick Color",
    "右クリックした所の色を描く色にします（スポイト、I）":
        "Uses the color you right-clicked as the foreground color (eyedropper, I)",
    "絵がありません": "No picture",
    "絵の上で囲んで指示を書き、「描く」で囲んだ所だけを直します":
        "Circle an area on the picture, write a note, and press \"Draw\" to fix only that area",
    "消した絵を戻す・本当に消す": "Restore deleted pictures or delete them for good",
    "表示メニューからまた出せます": "You can show it again from the View menu",
    "そのショートカットはありません": "That shortcut does not exist",
    "消したか、名前が変わりました": "It was deleted or renamed",
    "指示を登録": "Register Instruction",
    "下のレイヤーは隠して残しています（目の印で戻せます）。PNG で書き出すと透明のまま保存されます":
        "The layer below is hidden, not deleted (use the eye mark to show it). PNG export keeps the transparency",
    "背景を消しました（新しいレイヤー）": "Removed the background (new layer)",
    "下のレイヤーは隠して残しています（目の印で戻せます）。元に戻すでも戻せます":
        "The layer below is hidden, not deleted (use the eye mark or Undo)",
    "設定が残っていません": "No settings are left",
    "この絵には描いたときの設定が残っていません": "The settings used to draw this picture were not kept",
    "ここを自動選択で印にする": "Mark This with Auto Select",
    "右クリックした所の物を AI が選び、赤ペンの印にします":
        "AI selects the thing you right-clicked and marks it with the Red Pen",
    "この右クリックを編集…": "Edit This Menu…",
    "新しく描く（書く欄へ）": "Draw Something New (go to the prompt box)",
    "透過できませんでした": "Could not make it transparent",
    "背景を消せませんでした": "Could not remove the background",
    "赤ペンで直す所を囲む（T）": "Circle an Area with the Red Pen (T)",
    "書く欄へ": "Go to the Prompt Box",
    "背景を消した絵を別ファイルで開きました":
        "Opened the picture without its background as a separate file",
    "今の絵は変えていません": "The current picture is unchanged",
    "ライブラリーの絵と資料の置き場を開きます": "Opens the folder of Library pictures and materials",
    "Company に知らせられません": "Could not notify Company",
    "Company から頼めません": "Company cannot send requests",
    "開発中の描画モデルを試します。選択範囲とレイヤーを決めて、次の一筆の提案を受け、採用したときだけ描きます":
        "Tries a drawing model in development. Choose a selection and layer, get a suggestion for the next stroke, and it is drawn only if you accept",
    "使えない拡張があります": "Some extensions cannot be used",
    "AtelIer を開き直しても出るときは、その拡張を入れ直してください":
        "If this appears again after restarting AtelIer, reinstall the extension",
    "AtelIer を閉じて、もう一度開いてください": "Close AtelIer and open it again",
    "描く部品は、このまま使えます": "The drawing parts can be used as they are",
    "足したメニューは、AtelIer を開き直すと出ます": "New menus appear after you restart AtelIer",
    "ヘルプの「拡張（各 Designer）」から、もう一度入れてください":
        "Try installing it again from \"Extensions (Designers)\" in Help",
    "絵の外へ広げました": "Extended the picture",
    "元の絵の画素はそのままです。広げた所を見て、使うか元に戻すかを決めてください":
        "The original pixels are unchanged. Look at the added area and decide whether to keep it or undo",
    "PSD で書き出す": "Export as PSD",
    "押すと取って、入れるかを聞きます":
        "Click to download it. You will be asked before it is installed",
    "更新を入れる": "Install Update",
    "新しい版を取りました。アプリを閉じて入れますか。描いている絵は先に保存します。":
        "The new version is downloaded. Close the app and install it? Your picture is saved first.",
    "閉じて入れる": "Close and Install",
    "前の絵を戻す": "Restore the Previous Picture",
    "前回は正しく閉じられませんでした。自動保存した絵を開きますか。":
        "The app did not close properly last time. Open the autosaved picture?",
    "開かない": "Don't Open",
    "名前を付けて保存": "Save As",
    "保存しました": "Saved",
    "保存できませんでした": "Could not save",
    "上書きする元の画像がありません": "There is no original image to overwrite",
    "画像を開いてから使います。作業ファイルは「保存」で保存します":
        "Use this after opening an image. Project files are saved with \"Save\"",
    "元の画像に上書き": "Overwrite the Original Image",
    "見えているレイヤーを結合して、": "Merges the visible layers and overwrites",
    "元の画像の控えをアプリのデータの backup に残します。":
        "A copy of the original image is kept in \"backup\" in the app data.",
    "上書きする": "Overwrite",
    "上書きできませんでした": "Could not overwrite",
    "開けませんでした": "Could not open",
    "作業ファイルを保存": "Save Project File",
    "取れる Setup.exe がありません": "No Setup.exe is available to download",
    "あとで入れられます": "You can install it later",
    "続きから始められます": "You can pick up where you left off",
    "広げられませんでした": "Could not extend",
    "絵の模型がまだ読めていません。AI の欄で模型を選んでください":
        "The image model is not loaded yet. Choose a model in the AI panel",
    "保存先に書き込めるか、ディスクに空きがあるかを確かめてください":
        "Check that the folder is writable and the disk has space",
    "更新を確かめられませんでした": "Could not check for updates",
    "ネットに届きませんでした:": "Could not reach the internet:",
    "今の版が最新です": "You have the latest version",
    "Plus では再開できません": "Cannot resume in Plus",
    "再開できません": "Cannot resume",
    "書き出せませんでした": "Could not export",
    "書き出す先に書き込めるかを確かめてください": "Check that the destination is writable",
    "書き出しました": "Exported",
    "取り終えました": "Download finished",
    "AtelIer 全画面": "AtelIer Full Screen",
    "全部を元の窓に戻して閉じる": "Return Everything to the Main Window and Close",
    "元の窓に戻す": "Return to the Main Window",
    "この絵を出す": "Show This Picture",
    "この絵を出して固定する": "Show and Lock This Picture",
    "今の絵に重ねる": "Place over the Current Picture",
    "編集する（囲んで直す）": "Edit (mark and fix)",
    "この設定で描き直す": "Redraw with These Settings",
    "頼みの言葉を書く欄に入れる": "Put the Prompt in the Input Box",
    "頼みの言葉を描くワードに登録する": "Register the Prompt as Prompt Words",
    "★ お気に入りを外す": "Remove ★ Favorite",
    "★ お気に入りにする": "★ Add to Favorites",
    "学習用に集める": "Collect for Training",
    "保存した場所を開く": "Open Folder",
    "この絵から骨付きの 3D キャラ（VRM・glTF）や板の模型を作る":
        "Makes a rigged 3D character (VRM, glTF) or flat model from this picture",
    "工程の絵をキーフレーム一式に書き出し、MovieMaker で描く過程の動画にする":
        "Exports the stage pictures as keyframes for MovieMaker to make a video of the drawing process",
    "描く過程をアニメーション GIF に書き出す（工程の絵を筆の運びでつないだ再構成）":
        "Exports the drawing process as an animated GIF (rebuilt by joining the stages with brush strokes)",
    "SNS に送る": "Share to Social Media",
    "消す（ごみ箱へ）…": "Delete (to the trash)…",
    "キーフレーム一式の書き出し先": "Folder for Keyframes",
    "動画用に書き出しました": "Exported for video",
    "キーフレーム一式を書き出しました:": "Exported the keyframes:",
    "MovieMaker でこのフォルダーを指定すると、描く過程の動画が作れます":
        "Choose this folder in MovieMaker to make a video of the drawing process",
    "描く過程を GIF に書き出す": "Export Drawing Process as GIF",
    "GIFで書き出しました": "Exported as GIF",
    "GIF を書き出しました:": "Exported the GIF:",
    "3D にする絵（三面図か 1 枚絵）": "Picture for 3D (turnaround or single picture)",
    "画像 (*.png *.jpg *.jpeg *.webp)": "Images (*.png *.jpg *.jpeg *.webp)",
    "固定を外す（最新の絵を出す）": "Unlock (show the newest picture)",
    "この絵の判定を学びの記録に付けます。次から描くときの通りやすさに弱く数えます":
        "Adds your rating of this picture to what the app learns. It counts lightly toward later pictures",
    "設定の「SNS 連携」で選ぶと使えます": "Choose it under \"Social Media\" in Settings to use it",
    "そのほか": "More",
    "絵を出せません": "Cannot show the picture",
    "タイムラプスの記録がまだありません": "There is no timelapse yet",
    "線を引くか AI で描くと記録されます（「表示」→「タイムラプス」→「タイムラプスを記録する」）":
        "It is recorded when you draw or AI draws (\"View\" → \"Timelapse\" → \"Record Timelapse\")",
    "タイムラプスを動画に書き出す": "Export Timelapse as Video",
    "タイムラプスを GIF に書き出す": "Export Timelapse as GIF",
    "3D に進む…": "Go to 3D…",
    "動画用に書き出す…": "Export for Video…",
    "GIFで書き出す…": "Export as GIF…",
    "ごみ箱へ移した絵に描いた線は、まだ残していません":
        "Lines drawn on a picture in the trash are not saved yet",
    "「ファイル」→「ごみ箱…」からこの絵を戻すと残します。戻す前にアプリを閉じたり、ほかの絵を続けて出したりすると消えます":
        "Restore the picture from \"File\" → \"Trash…\" to keep them. Closing the app or showing another picture first loses them",
    "絵を重ねられません": "Could not place the picture on top",
    "動画用に書き出せません": "Cannot export for video",
    "GIFで書き出せません": "Cannot export as GIF",
    "前の作業のファイルを消せませんでした": "Could not delete the previous project file",
    "作業を残せませんでした": "Could not keep the work",
    "画像をレイヤーとして読み込む": "Import Image as Layer",
    "作業ファイルと画像 (": "Project files and images (",
    "直す絵を開く": "Open an Image to Fix",
    "直す形で開きました": "Opened for fixing",
    "赤ペンで直す所を囲み、指示を書いて「描く」を押してください。囲みの外は変えません":
        "Circle the area with the Red Pen, write a note and press \"Draw\". Nothing outside it changes",
    "（前の頼みと種を戻しました）": "(restored the previous prompt and seed)",
    "組み合わせを登録しました": "Registered the combination",
    "絵の上の右クリックの「自分の組み合わせ」から選べます":
        "Choose it from \"My Combinations\" in the canvas right-click menu",
    "一括生成": "Batch Generate",
    "1 行に 1 つ、描く物を書きます。": "Write one prompt per line.",
    "CSV なら 1 行目を「頼み,枚数,種」にします":
        "For CSV, make the first line \"頼み,枚数,種\" (prompt, count, seed)",
    "頼みの一覧": "List of prompts",
    "ファイルを読む…": "Load File…",
    "1 行 1 つの .txt か、CSV（頼み,枚数,種,禁止ワード）を読みます":
        "Reads a .txt with one prompt per line, or a CSV (頼み,枚数,種,禁止ワード = prompt, count, seed, negative words)",
    "1 行ごとに描く枚数（CSV に枚数があれば、そちらを使います）":
        "Pictures per line (a count in the CSV comes first)",
    "1 行の枚数": "Pictures per Line",
    "種の始まり。行ごと・枚ごとに 1 ずつ足します（同じ種なら同じ絵になります）":
        "First seed. Goes up by one for each line and picture (the same seed gives the same picture)",
    "一括生成を終えました": "Batch finished",
    "拡張から届いた絵を読めません": "Could not read the picture from the extension",
    "囲んだ所を、この模型で直します（取得済みで、範囲の直しができる模型だけを出しています）":
        "Fixes the marked area with this model (only installed models that can fix an area are listed)",
    "加工で絵が崩れたので、掛けませんでした": "The edit broke the picture, so it was not applied",
    "加工の検品の結果": "Check Result of the Edit",
    "見比べて、使うか消すかを決めてください": "Compare them and decide whether to keep it",
    "組み合わせの中の加工が見つかりません。組み合わせを作り直してください":
        "An edit in this combination was not found. Create the combination again",
    "元の絵のままです": "The original picture is unchanged",
    "（絵は見本の絵での例）": "(example on a sample picture)",
    "その印はありません": "That mark does not exist",
    "消したか、番号が変わりました": "It was deleted or its number changed",
    "一括生成できませんでした": "Batch generation failed",
    "頼みが 1 行もありません。1 行に 1 つ書くか、CSV を読んでください":
        "There are no prompts. Write one per line or load a CSV",
    "頼みの一覧 (*.txt *.csv)": "Prompt list (*.txt *.csv)",
    "綺麗にできませんでした": "Could not clean up",
    "読めませんでした": "Could not read",
    "文字のファイル（UTF-8 か Shift_JIS の .txt・.csv）を選んでください":
        "Choose a text file (.txt or .csv in UTF-8 or Shift_JIS)",
    "ごみ箱へ移しました": "Moved to the trash",
    "押すと戻します": "Click to restore",
    "ごみ箱の中に絵の実物がありません:": "The picture files are missing from the trash:",
    "頼みの言葉が残っていません": "The prompt was not kept",
    "この絵の .json がありません": "This picture has no .json file",
    "貼り付けるレイヤーがありません": "There is no layer to paste",
    "「レイヤーをコピー」か「レイヤーを切り取り」をしてから貼り付けてください": "Use \"Copy Layer\" or \"Cut Layer\" first",
    "落ちた記録はありません": "There are no crash logs",
    "絵を消す": "Delete Picture",
    "この絵": "This picture",
    "「ファイル」→「ごみ箱…」から戻せます。": "You can restore them from \"File\" → \"Trash…\".",
    "消せませんでした": "Could not delete",
    "ほかのアプリでその絵を開いていれば閉じてから、もう一度消してください":
        "Close the picture in other apps and try again",
    "描いている途中の絵": "Unfinished Pictures",
    "そのままにする": "Keep",
    "Pro モードで崩れが残って止まったときの絵です。「ファイル」→「ごみ箱…」から戻せます":
        "These are pictures that stopped in Pro Mode with broken parts left. You can restore them from \"File\" → \"Trash…\"",
    "レイヤーの絵をごみ箱へ移せませんでした": "Could not move the layer's picture to the trash",
    "ごみ箱へ移せませんでした": "Could not move to the trash",
    "テーマを作る…": "Create Theme…",
    "表示の角度": "View Angle",
    "角度（度。右回りが +）": "Angle (degrees, clockwise is +)",
    "自分のテーマを消す": "Delete My Theme",
    "閉じる前に": "Before You Close",
    "作業ファイルに保存していない変更があります。保存しますか。":
        "There are changes not saved to a project file. Save them?",
    "保存しない": "Don't Save",
    "自分の配置": "My Layouts",
    "自分の配置を消す": "Delete My Layout",
    "配置の名前": "Layout name",
    "配置 (*.json)": "Layout (*.json)",
    "配置を書き出しました": "Exported the layout",
    "読み込めませんでした": "Could not import",
    "配置を書き出せませんでした": "Could not export the layout",
    "空き容量を確かめるか、別の場所を選んで書き出し直してください。":
        "Check the free space or choose another place and export again.",
    "LoRA を絵の模型に重ねます。足すのは「模型の管理」の「LoRA…」から。置き場は":
        "LoRA is layered on the image model. Add one from \"LoRA…\" in the Model Manager. Folder:",
    "日本語の頼みとチャットに使う模型を選んでください。": "Choose the model for Japanese prompts and chat.",
    "選んだ物を覚え、次からは聞きません。あとで「模型の管理」から変えられます。":
        "Your choice is kept and you won't be asked again. You can change it later in the Model Manager.",
    "編成を作る": "Create Model Set",
    "編成の名前（例: アニメの立ち絵、背景つき）": "Set name (e.g. anime figures, with backgrounds)",
    "その名前は使えません": "That name cannot be used",
    "空か、ほかの編成と同じ名前です": "It is empty or already used by another set",
    "編成の名前": "Set Name",
    "名前を変えられません": "Cannot rename",
    "編成を消す": "Delete Model Set",
    "形": "Shape",
    "綺麗にしました（新しいレイヤー）": "Cleaned up (new layer)",
    "絵の模型がまだありません": "No image model is installed yet",
    "AI のメニューで模型を取ってください": "Download a model from the AI menu",
    "ロゴ・マーク・スタンプは LogoDesigner の拡張で作ります":
        "Logos, marks and stamps are made with the LogoDesigner extension",
    "ロゴ・マークを作る": "Create a Logo or Mark",
    "今の絵をロゴに整える": "Turn the Picture into a Logo",
    "横長の版に重ねる文字（空なら文字なし）": "Text for the landscape version (leave empty for none)",
    "書き出しの形": "Export Format",
    "画素": "px",
    "形の外に付ける縁取りの太さ。0 で付けません":
        "Width of the outline added outside the shape. 0 adds none",
    "線の太さ": "Line Width",
    "正方形の一辺の画素": "Side of the square in pixels",
    "正方形の大きさ": "Square Size",
    "スタンプにできませんでした": "Could not make a stamp",
    "表情差分がまだありません。キャラクターデザインのメニューで「表情差分を描く」を先に押してください":
        "There are no expressions yet. Use \"Draw Expressions\" in the Character Design menu first",
    "エフェクトを新しいレイヤーに置きました": "Added the effect on a new layer",
    "レイヤーの欄で表示・不透明度を変えたり、消したりできます":
        "You can hide it, change its opacity or delete it in the Layer panel",
    "エフェクトを掛けた絵を別ファイルで開きました": "Opened the picture with the effect as a separate file",
    "スマホから頼む受け口が開いています。押すと、つなぐための QR を出します":
        "Requests from phones are on. Click to show the QR code for connecting",
    "スマホをつなぐ": "Connect Phone",
    "自分のスマホなら「つなぐ」を押してください。心当たりが無ければ「断る」を押します。":
        "If it is your phone, press \"Connect\". If you don't recognize it, press \"Refuse\".",
    "つなぐ": "Connect",
    "断る": "Refuse",
    "スマホとつなぐ": "Connect a Phone",
    "スマホのカメラで QR コードを読むと、AtelIer-Remote が開きます。":
        "Scan the QR code with your phone's camera to open AtelIer-Remote.",
    "スマホと PC は同じ Wi-Fi につないでください。一度つないだスマホは、次から開くだけでつながります。":
        "Connect the phone and the PC to the same Wi-Fi. After the first time, the phone connects just by opening the app.",
    "次にアプリを起動したとき、スマホの受け口を自動で開くかを選びます":
        "Chooses whether requests from phones are turned on when the app starts",
    "URL をコピー": "Copy URL",
    "QR が読めないときは、この URL をスマホへ送って開きます":
        "If the QR code can't be read, send this URL to the phone and open it",
    "合言葉を取り消す": "Cancel All Pairings",
    "今までにつないだスマホを、つながらないようにします。新しい QR を読んだスマホだけがつながります":
        "Disconnects all phones paired so far. Only phones that scan the new QR code can connect",
    "受け口を止める": "Stop Accepting",
    "スマホからの頼みを受けるのを止めます。メニューの「スマホから頼む」でまた開けます":
        "Stops accepting requests from phones. Turn it on again with \"Request from Phone\" in the menu",
    "今までにつないだスマホは、つながらなくなります。新しい QR を読み直したスマホだけがつながります。取り消しますか？":
        "Phones paired so far will no longer connect. Only phones that scan the new QR code can connect. Cancel the pairings?",
    "スマホ": "Phone",
    "アプリを起動したとき": "When the App Starts",
    "QR コードを作る部品（segno）が入っていません。下の URL をスマホのブラウザーで開いてください":
        "The part that makes QR codes (segno) is not installed. Open the URL below in the phone's browser",
    "まだスマホはつながっていません": "No phone has connected yet",
    "スマホから頼めません": "Cannot accept requests from phones",
    "登録から外す": "Remove from Registered",
    "描くワードに登録する": "Register as Prompt Words",
    "この言葉ですぐ描く": "Draw with These Words Now",
    "今の描き方・大きさ・画風とこの描くワードを、自分の AI プリセットに固定します":
        "Saves the current drawing mode, size and art style with these prompt words as your own AI preset",
    "一覧から消す": "Remove from List",
    "禁止ワードの欄に足す": "Add to Negative Words",
    "この言葉だけにする": "Use Only These Words",
    "押すと書く欄に入り、ダブルクリックでもう一度描きます。右クリックで登録・外す・消す":
        "Click to put it in the input box; double-click to draw again. Right-click to register, unregister or delete",
    "登録する言葉がありません": "There are no words to register",
    "書く欄に言葉を書いてから ☆ を押します": "Write words in the input box, then press ☆",
    "押すと禁止ワードの欄に足します。右クリックで外す・この言葉だけにする":
        "Click to add to the negative words. Right-click to remove it or use only these words",
    "登録する禁止ワードがありません": "There are no negative words to register",
    "禁止ワードの欄に言葉を書いてから ☆ を押します": "Write words in the negative words box, then press ☆",
    "まだ描いていません": "Nothing has been drawn yet",
    "チャットに描きたい絵を書いて「描く」を押します": "Describe the picture in the chat and press \"Draw\"",
    "この言葉でプリセットを作る…": "Create a Preset with These Words…",
    "自動選択できませんでした": "Could not auto select",
    "検品する絵がありません": "There is no picture to check",
    "絵を描くか開いてから押します": "Draw or open a picture first",
    "この所をどう直すか（例: 笑顔に）Enter で残す":
        "How to fix this (e.g. make her smile). Enter to keep",
    "確定": "OK",
    "書いた指示をこの印に残して欄を閉じます（Enter と同じ）。直すのは「描く」か右クリックの「囲んだ所を直す」で":
        "Keeps the note on this mark and closes the box (same as Enter). To fix it, use \"Draw\" or \"Fix Marked Area\" in the right-click menu",
    "検品で止まりました": "Stopped at the check",
    "印の指示を見て「囲んだ所を直す」で直せます": "Look at the notes, then use \"Fix Marked Area\"",
    "検品の間に赤ペンの印が変わったので、直しませんでした":
        "Nothing was fixed because the Red Pen marks changed during the check",
    "囲みの中に崩れは見つからなかったので、直しませんでした":
        "Nothing was fixed because no broken parts were found inside the marks",
    "検品: 崩れは見つかりませんでした": "Check: no broken parts found",
    "（検品できなかった所があります）": "(some parts could not be checked)",
    "元に戻した工程のレイヤーを足して続けます": "Adds back the layers of undone stages and continues",
    "直す強さ。小さいほど元の絵のまま少しだけ直す":
        "Fix strength. Lower values change the original only a little",
    "止めました": "Stopped",
    "一時停止": "Paused",
    "置く文字（描く色・太さの 4 倍の大きさで置きます）":
        "Text to place (in the foreground color, at 4 times the brush size)",
    "元に戻した工程のレイヤーを戻して続けます": "Brings back the layers of undone stages and continues",
    "別ファイルで開けませんでした": "Could not open as a separate file",
    "赤ペンで囲んだ所だけを、書いた指示どおりに直します（Enter）。囲みの外は変えません":
        "Fixes only the area circled with the Red Pen as you wrote (Enter). Nothing outside changes",
    "止めている間に消したか、結合したレイヤーです。戻すときは、描き終えたあとに「元に戻す」で、消す・結合する前まで戻れます":
        "The layer was deleted or merged while paused. After drawing finishes, use Undo to go back to before that",
    "キャンバスは元のままです": "The canvas is unchanged",
    "取れませんでした": "Could not download",
    "取りました": "Downloaded",
    "確かめの窓をまた出します": "Confirmations will be shown again",
    "聞かないにした窓はありません": "No confirmations are turned off",
    "ライブラリーの一覧を今は読めません": "The Library list cannot be read right now",
    "前の評価と言葉は消えていません。読めるようになったら、今の変更と合わせて出します":
        "Your earlier ratings and words are not lost. They will be combined with your changes once the list can be read",
    "移さなかった絵は、あとで「ファイル」→「前の保存先の絵を移す…」で移せます。":
        "You can move the remaining pictures later with \"File\" → \"Move Pictures from Previous Folder…\".",
    "移す": "Move",
    "移さない": "Don't Move",
    "前の保存先に移す絵はありません": "There are no pictures to move from the previous folder",
    "前の保存先の絵を移す": "Move Pictures from Previous Folder",
    "ライブラリーの一覧が壊れていました": "The Library list was damaged",
    "ライブラリーの一覧を読めました": "The Library list can be read again",
    "前の評価と言葉を、今の変更と合わせました":
        "Combined your earlier ratings and words with your changes",
    "ライブラリーの一覧を保存できませんでした": "Could not save the Library list",
    "絵を移せませんでした": "Could not move the pictures",
    "移せなかった絵は元の場所に残っています。「ファイル」→「前の保存先の絵を移す…」でもう一度移せます。":
        "Pictures that could not be moved are still where they were. Try again with \"File\" → \"Move Pictures from Previous Folder…\".",
    "素材の質感": "Material Texture",
    "素材": "Material",
    "濃い線を保護する": "Protect Dark Lines",
    "質感を入れる場所を選んでください": "Choose where to add the texture",
    "選択ツールか赤ペンで先に囲みます": "Mark an area with a selection tool or the Red Pen first",
    "質感の見本（適用すると別レイヤーになります）":
        "Texture preview (it becomes a separate layer when applied)",
    "「ヘルプ」の「新しいツアー」から見られます": "See them under \"New Tours\" in Help",
    "見た案内（もう一度見られます）": "Guides you have seen (view again)",
    "別ウィンドウにする": "Detach to a Window",
    "新しいまとめた窓に入れる": "Put in a New Combined Window",
    "選んだ絵を、消す前の場所と一覧に戻します": "Returns the chosen pictures to where they were",
    "選んだ絵をごみ箱からも消します（戻せません）":
        "Deletes the chosen pictures from the trash as well (cannot be undone)",
    "ごみ箱の絵を全部消します（戻せません）": "Deletes everything in the trash (cannot be undone)",
    "消した絵はここに残ります。選んで「戻す」で元の場所に戻します。":
        "Deleted pictures are kept here. Select one and press \"Restore\" to put it back.",
    "ごみ箱は空です。": "The trash is empty.",
    "本当に消す": "Delete Permanently",
    "戻す絵を一覧から選ぶと押せます": "Choose pictures in the list to restore them",
    "消す絵を一覧から選ぶと押せます": "Choose pictures in the list to delete them",
    "使う AI を選んでください": "Choose the AI to use",
    "模型の入れ替えと更新": "Change and Update Models",
    "あとから「AI」メニューで切り替えられます。": "You can switch later in the AI menu.",
    "外すと、手元にある点の届かない模型も出します":
        "Turn off to also show installed models with low ratings",
    "手元に模型（.safetensors か diffusers のフォルダー）があるときは、取らずにそれを使えます。":
        "If you already have a model (.safetensors or a diffusers folder), you can use it without downloading.",
    "手元の模型を使う…": "Use a Model I Have…",
    "置き方を見る": "How to Add One",
    "選んだ模型に新しい版があれば取り直す": "Download again if the chosen model has a new version",
    "取って使う": "Download and Use",
    "更新を確かめています": "Checking for updates",
    "初めての取得は回線によって数十分かかります。閉じずにお待ちください。":
        "The first download can take tens of minutes depending on your connection. Please keep the app open.",
    "絵の模型を選ぶ": "Choose Image Model",
    "絵の模型 (*.safetensors);;model_index.json (model_index.json)":
        "Image models (*.safetensors);;model_index.json (model_index.json)",
    "使えない形です": "This format cannot be used",
    ".safetensors のファイルか、model_index.json のあるフォルダーを選んでください。":
        "Choose a .safetensors file or a folder with model_index.json.",
    "見分けられない形です": "The format was not recognized",
    "SDXL・SD1.5・FLUX.1 の .safetensors か、model_index.json のある diffusers のフォルダーを選んでください。":
        "Choose an SDXL, SD1.5 or FLUX.1 .safetensors file, or a diffusers folder with model_index.json.",
    "検品の部品がそろいました": "All the check parts are ready",
    "出す模型を絞ります。未確認の模型も取って使えます":
        "Filters the models shown. Untested models can be downloaded and used too",
    "並べ方": "Sort by",
    "好みのタグで絞ります（いくつでも選べます）。自分のタグは各模型の「…」から足せます":
        "Filters by tag (choose as many as you like). Add your own tags from \"…\" on each model",
    "持ち主/名前": "owner/name",
    "Hugging Face の模型の名前（例: cagliostrolab/animagine-xl-4.0）。取れるか、読める形かを確かめてから一覧に足します":
        "Hugging Face model name (e.g. cagliostrolab/animagine-xl-4.0). It is added to the list after checking that it can be downloaded and read",
    "Hugging Face の名前で足す": "Add by Hugging Face Name",
    "diffusers の形か、.safetensors が 1 つの模型を足せます。足した物は「未確認」として一覧に出ます":
        "Adds models in diffusers format or with a single .safetensors file. They appear in the list as \"Untested\"",
    "模型の置き場をエクスプローラーで開きます。無ければ作ってから開きます":
        "Opens the model folder in the file manager, creating it if needed",
    "ここに .safetensors か、model_index.json のあるフォルダーを置くと、一覧に出ます":
        "Put a .safetensors file or a folder with model_index.json here and it appears in the list",
    "模型の置き場を変える…": "Change Model Folder…",
    "絵と言葉の模型を置く所を変えます。次の起動から効きます。前の置き場の模型は動かしません":
        "Changes where image and language models are kept, from the next start. Models in the previous folder are not moved",
    "ファイルを選んで使う…": "Choose a File to Use…",
    "手元の絵の模型（.safetensors）を選んで、そのまま使います。ファイルは動かしません":
        "Uses an image model you have (.safetensors) where it is. The file is not moved",
    "LoRA を手元のファイルか、Civitai・Hugging Face の URL から足します。描くときは AI の欄の「模型」で選びます":
        "Adds a LoRA from a file or a Civitai or Hugging Face URL. Choose it under \"Model\" in the AI panel when drawing",
    "手元にある確かめ済みの模型に新しい版があれば取ります": "Downloads new versions of tested models you have",
    "言葉の模型を使いません。使うときはここで選びます":
        "Does not use a language model. Choose one here when you want it",
    "非表示にしました。「非表示にした模型」の絞り込みから戻せます":
        "Hidden. You can bring it back with the \"Hidden Models\" filter",
    "表示に戻しました": "Shown again",
    "ブロックしました。「非表示にした模型」の絞り込みから解除できます":
        "Blocked. You can unblock it with the \"Hidden Models\" filter",
    "ブロックを解除しました": "Unblocked",
    "役目ごとの編成": "Model Sets by Role",
    "構図・仕上げ・顔・手・背景・直しに使う模型の組。切り替えて描けます":
        "Sets of models for composition, finish, faces, hands, backgrounds and fixes. You can switch between them",
    "使う編成を切り替えます": "Switches the set to use",
    "使用中": "In Use",
    "この編成で描きます（模型の選択にこの編成を選びます）": "Draws with this set (selects it as the model)",
    "まだ模型を選んでいません（「直す」で選びます）": "No models chosen yet (choose them with \"Fix\")",
    "おまかせにしました。描くたびに、手元の模型から頼みに合う物を選びます":
        "Set to Auto. An installed model that suits the prompt is chosen each time",
    "自分の点": "My Rating",
    "自分のタグ": "My Tags",
    "絞らない": "No Filter",
    "選んでいるタグ:": "Chosen tags:",
    "好みのタグで絞ります（いくつでも選べます）": "Filters by tag (choose as many as you like)",
    "（未確認の模型です）": "(this model is untested)",
    "模型の置き場を変えました。次の起動から使います。前の置き場の模型は動かしていません":
        "Changed the model folder. It is used from the next start. Models in the previous folder were not moved",
    "模型を消す": "Delete Model",
    "ほかの自作アプリも使っていることがあります。要るときは、もう一度取れます。":
        "Other apps may be using it too. You can download it again when needed.",
    "止めています。途中の絵は捨て、キャンバスは元のままです":
        "Stopping. The unfinished picture is dropped and the canvas stays as it was",
    "その名前は使えません（空か、ほかの編成と同じ）":
        "That name cannot be used (empty or used by another set)",
    "Hugging Face の模型の名前を「持ち主/名前」の形で書いてください":
        "Write the Hugging Face model name as \"owner/name\"",
    "絵の模型 (*.safetensors)": "Image models (*.safetensors)",
    "使えない形です。.safetensors のファイルか、model_index.json のあるフォルダーを選んでください":
        "This format cannot be used. Choose a .safetensors file or a folder with model_index.json",
    "形を見分けられませんでした。SDXL・SD1.5・FLUX.1 の .safetensors か、diffusers のフォルダーを選んでください":
        "The format was not recognized. Choose an SDXL, SD1.5 or FLUX.1 .safetensors file, or a diffusers folder",
    "お気に入りを外します": "Removes it from favorites",
    "お気に入りにします。★ の模型は手元の模型の中で先頭に出ます":
        "Adds it to favorites. ★ models come first among installed models",
    "自分の点・自分のタグ・非表示・ブロック・停止・削除。行の右クリックでも出ます":
        "My rating, my tags, hide, block, stop and delete. Also in the right-click menu of the row",
    "ドラッグで対称の軸を動かします": "Drag to move the symmetry axis",
    "ドラッグで定規の中心・消失点を動かします": "Drag to move the ruler's center or vanishing point",
    "細かい所を拡大して見せています": "A close-up of the fine detail being drawn",
    "GIF・動画 (*.gif *.mp4)": "GIF and video (*.gif *.mp4)",
    "最初から再生する（もう一度押すと止める）": "Plays from the start (click again to stop)",
    "描いた過程を GIF に書き出す（約 15 秒）":
        "Exports the drawing process as a GIF (about 15 seconds)",
    "書き出した GIF・動画をアプリの中で見る": "Plays an exported GIF or video inside the app",
    "タイムラプスを書き出す": "Export Timelapse",
    "描いた過程を動画（MP4、約 15 秒）に書き出す":
        "Exports the drawing process as a video (MP4, about 15 seconds)",
    "この環境には MP4 を書く部品（ffmpeg）が無いので、動く WebP（.webp）で書き出します":
        "The part that writes MP4 (ffmpeg) is not available here, so an animated WebP (.webp) is exported",
    "まだ記録がありません。線を引くか AI で描くと記録されます":
        "Nothing is recorded yet. It is recorded when you draw or AI draws",
    "押すと、保存した所から続きを始めます": "Continues from the saved point",
    "再開する絵を選びます。選んだだけでは始まりません":
        "Choose a picture to resume. Choosing it does not start it",
    "処理中": "Working",
    "一度に描く枚数（直すときは 1 枚）": "Pictures to draw at once (one when fixing)",
    "右クリックで消せます": "Right-click to delete",
    "AI プリセットを保存しました": "Saved the AI preset",
    "このプリセットにする": "Use This Preset",
    "編集…": "Edit…",
    "今の設定で上書き": "Overwrite with Current Settings",
    "消す…": "Delete…",
    "AI プリセットを保存": "Save AI Preset",
    "文をコピー": "Copy Text",
    "押すと元の大きさで開きます": "Click to open at full size",
    "Enter で送ります。Shift+Enter で改行します": "Enter to send, Shift+Enter for a new line",
    "Civitai から探す": "Search Civitai",
    "探す物。模型は絵の模型、LoRA は模型に重ねる作風":
        "What to look for. Models are image models; LoRAs are styles layered on a model",
    "探す言葉（例: anime、lineart）": "Search words (e.g. anime, lineart)",
    "探す": "Search",
    "Civitai で探します（全年齢向けの物だけ、取られた数の多い順）":
        "Searches Civitai (all-ages only, most downloaded first)",
    "言葉を入れて「探す」を押してください": "Enter words and press \"Search\"",
    "Civitai の API キー（要る模型だけ）": "Civitai API key (only for models that need it)",
    "Civitai の設定（Account → API Keys）で作ったキー。キーの要る模型を取るときだけ使います":
        "A key made in your Civitai settings (Account → API Keys). Used only for models that need a key",
    "選んだ物を取り、模型は絵の模型の一覧に、LoRA は LoRA の一覧に入れます":
        "Downloads the chosen item. Models go to the image model list and LoRAs to the LoRA list",
    "探しています": "Searching",
    "見つかりませんでした。言葉を替えてください": "Nothing found. Try other words",
    "「詳しい設定」の LoRA から選べます": "Choose it under LoRA in \"Advanced\"",
    "AI のメニューの絵の模型から選べます": "Choose it under the image models in the AI menu",
    "API キー": "API Key",
    "役目ごとに使う模型を選びます。選んだ役目は、描くたびにその模型を使います":
        "Chooses the model for each role. The chosen model is always used for that role",
    "手元に絵の模型がありません。AI のメニューの「模型の管理…」から取ってください":
        "No image models are installed. Download one from \"Model Manager…\" in the AI menu",
    "今の倍率。ホイールかピンチでカーソルの所を拡大・縮小、ドラッグで動かす、ダブルクリックで全体と 100% を切り替え":
        "Current zoom. Wheel or pinch to zoom at the cursor, drag to move, double-click to switch between fit and 100%",
    "左の三角で開く・閉じる、印でまとめて隠す、ダブルクリックで名前を変えます。":
        "The triangle opens and closes it, the check box hides it all, and double-clicking renames it.",
    "ドラッグで丸ごと動かし、レイヤーをドラッグで出し入れできます。右クリックで解く・複製・消す":
        "Drag to move the whole group, or drag layers in and out. Right-click to ungroup, duplicate or delete",
    "（ロック中）": "(locked)",
    "（隠しています）": "(hidden)",
    "グループの名前を変える": "Rename Group",
    "グループを閉じる": "Close Group",
    "グループを開く": "Open Group",
    "グループを隠す": "Hide Group",
    "グループをロックする": "Lock Group",
    "グループを 1 つ上へ": "Move Group Up",
    "グループを 1 つ下へ": "Move Group Down",
    "グループを複製": "Duplicate Group",
    "グループを中のレイヤーごと消す": "Delete Group and Its Layers",
    "◐ マスクに描いています": "◐ Drawing on the mask",
    "ブラシで描くと隠し、消しゴムで消すと見せます。絵に描くには「◐」の「マスクに描く」を外します":
        "The brush hides and the eraser shows. To draw on the picture, turn off \"Draw on Mask\" under \"◐\"",
    "指示はまだありません。": "No note yet.",
    "ダブルクリックで指示を書き直す。チェックで隠す・出す（隠した印は直しません）。「－」か Delete でこの印を消す。":
        "Double-click to edit the note. The check box hides or shows it (hidden marks are not fixed). \"−\" or Delete removes the mark.",
    "保存する絵には入りません": "Not included in saved pictures",
    "ピックアップしています（画面の一番上に重ねて見せています）":
        "Pinned to the front (shown over everything on the screen)",
    "項目を出す・隠す・並べ替える": "Show, hide and reorder items",
    "ロックを切り替える": "Toggle Lock",
    "このレイヤーを消す（Delete）": "Delete This Layer (Delete)",
    "画像を探しています…": "Looking for images…",
    "別の窓で見ます。キャンバスには触りません": "Opens in a separate window. The canvas is not touched",
    "この画像をキャンバスに開きます。今の絵は元に戻すで戻せます":
        "Opens this image on the canvas. Undo brings the current picture back",
    "欄の見出しの歯車（設定の「保存」）で、画像が入っているフォルダーを追加できます。":
        "Add folders of images with the gear in the panel title (\"Save\" in Settings).",
    "フォルダーを読み込めません。": "Could not read the folder.",
    "この画像を読み込めません": "Could not read this image",
    "キャンバスに置く": "Place on Canvas",
    "報告を保存…": "Save Report…",
    "報告を保存": "Save Report",
    "テキスト (*.txt)": "Text (*.txt)",
    "（付いています。押すと外れます）": "(on; click to remove)",
    "全部のフォルダーを出す": "Show All Folders",
    "言葉を付ける…": "Add Words…",
    "この絵の置いてあるフォルダーを開きます": "Opens the folder that holds this picture",
    "ファイルが見つかりません": "File not found",
    "消されたか、動かされた絵です。": "The picture was deleted or moved.",
    "場所を探す…": "Find the File…",
    "絵の場所を探す": "Find the Picture",
    "右クリックで名前を直す・登録を外すができます。「学習セット」の窓でも直せます":
        "Right-click to rename or unregister it. You can also do this in the \"Training Sets\" window",
    "この絵の AI の判定とあなたの判定を並べて見て、完成・未完成を付け替えます":
        "Compares the AI's judgment of this picture with yours and lets you change finished or unfinished",
    "チェックを外すと、このフォルダーの作品を一覧から隠します":
        "Uncheck to hide this folder's works from the list",
    "隠しています。チェックを付けると一覧に戻します": "Hidden. Check to show it in the list again",
    "（ファイルは消しません）": "(files are not deleted)",
    "（好みとは別の印。好みには数えません）": "(separate from ratings; not counted in your preferences)",
    "別の窓で見ます。キャンバス・レイヤー・履歴には触らないので、描いている途中でも開けます":
        "Opens in a separate window. The canvas, layers and history are not touched, so you can use it while drawing",
    "この絵をキャンバスに開きます。今の絵は元に戻すで戻せます":
        "Opens this picture on the canvas. Undo brings the current picture back",
    "このフォルダーの作品を一覧から隠します（消しません）。「フォルダー」から戻せます":
        "Hides this folder's works from the list (not deleted). Bring them back from \"Folder\"",
    "キャラクターとして登録…": "Register as Character…",
    "この絵に名前を付けて、キャラクターとして登録します（絵は写さず、置き場の道だけを残します）":
        "Names this picture and registers it as a character (only its location is kept; it is not copied)",
    "参考画像にする": "Use as Reference Image",
    "場所を付け替えました": "Updated the location",
    "付け替えられませんでした": "Could not update the location",
    "キャラクターとして登録": "Register as Character",
    "キャラクターの名前": "Character Name",
    "名前が空なので登録しませんでした": "Not registered because the name is empty",
    "同じ名前の模型の組があります": "A model set has the same name",
    "キャラクターの名前を直す": "Rename Character",
    "直前に付け替えた判定を、前の判定に戻します": "Returns the last changed judgment to the one before",
    "言葉を付ける": "Add Words",
    "この絵の好きな所（読点かカンマで区切る。例: 赤い髪、水彩）":
        "What you like about this picture (separated by commas, e.g. red hair, watercolor)",
    "資料のメモ": "Material Note",
    "この資料のどこが好きか（空でもよい）": "What you like about this material (may be empty)",
    "まだ好みが足りません": "Not enough ratings yet",
    "「好き」を付けた絵が増えると作れます": "You can make one after marking more pictures \"Like\"",
    "名前を直せませんでした": "Could not rename",
    "詳細…": "Details…",
    "作品がありません": "There are no works",
    "このフォルダーを隠す": "Hide This Folder",
    "AI の判定に戻す": "Return to the AI's Judgment",
    "判定の付け替えを元に戻す": "Undo the Judgment Change",
    "Civitai か Hugging Face の URL・モデル ID": "Civitai or Hugging Face URL or model ID",
    "例: https://civitai.com/models/12345 、 12345@67890（モデル ID@版）、 持ち主/名前 、Hugging Face のファイルの URL。取ってくるだけで、こちらから何も上げません":
        "e.g. https://civitai.com/models/12345, 12345@67890 (model ID@version), owner/name, or a Hugging Face file URL. It only downloads; nothing is uploaded",
    "URL かモデル ID の LoRA を置き場に取ります。系統ときっかけの言葉も一緒に残します":
        "Downloads the LoRA at the URL or model ID to the LoRA folder. Its model family and trigger words are kept too",
    "取っています…": "Downloading…",
    "まだ LoRA がありません。ファイルか URL から足してください":
        "There are no LoRAs yet. Add one from a file or URL",
    "LoRA を選ぶ": "Choose LoRA",
    "余白を足す": "Add Margin",
    "上下左右を同じ幅にする": "Same Width on All Sides",
    "上の幅を変えると、下・左・右も同じ幅になります":
        "Changing the top width also changes the bottom, left and right",
    "できる大きさ": "Resulting Size",
    "足す": "Add",
    "全部のレイヤーの周りに余白を足します。元の絵の画素は変えません。元に戻すで戻ります":
        "Adds a margin around all layers. The pixels of the picture do not change. Undo brings it back",
    "AI プリセットを編集": "Edit AI Preset",
    "AI プリセットを作る": "Create AI Preset",
    "例: 白地の立ち絵": "e.g. figure on white",
    "AI の欄の「作風」に出る名前": "The name shown under \"Style\" in the AI panel",
    "ラフに沿う強さ。大きいほど線どおりに描きます":
        "How closely to follow the sketch. Higher values keep closer to your lines",
    "一度に描く枚数。「変えない」なら今の枚数のまま":
        "Pictures to draw at once. \"Don't Change\" keeps the current count",
    "種を決めると、同じ頼みで同じ絵になります。0 は毎回変える":
        "A fixed seed gives the same picture for the same prompt. 0 changes every time",
    "当てたときに替える絵の模型。「変えない」なら今の模型のまま":
        "The image model to switch to. \"Don't Change\" keeps the current model",
    "登録した描くワードから入れる…": "Insert from Registered Prompt Words…",
    "描くワードに登録した言葉を、下の欄に入れます": "Puts registered prompt words in the box below",
    "当てたときに描くワードの欄に入れる言葉（空なら変えない）":
        "Words to put in the prompt box when applied (empty: no change)",
    "当てたときに禁止ワードの欄に入れる言葉（空なら変えない）":
        "Words to put in the negative words box when applied (empty: no change)",
    "名前を書いてください": "Enter a name",
    "案を選ぶ": "Choose an Idea",
    "押すと右に大きく出ます（キャンバスにも出ます）。2 回押すと採用します":
        "Click to see it larger on the right (and on the canvas). Double-click to use it",
    "採用する": "Use This",
    "選んだ案を採用します。描いている途中でも採用でき、残りの案は描きません。直したい所があれば、続けて赤ペンで囲んで指示を書けます":
        "Uses the chosen idea. You can choose while drawing, and the rest will not be drawn. To fix something, circle it with the Red Pen and write a note next",
    "採用して次の案へ": "Use and Make More",
    "選んだ案を土台にして、同じ頼みの次の案を作ります":
        "Makes more ideas for the same prompt based on the chosen one",
    "どの案も採用せず、同じ頼みで新しい案を描きます（描いている途中なら、残りを止めて描き直します）":
        "Uses none of them and draws new ideas for the same prompt (stops the rest if still drawing)",
    "どれも採用しない": "Use None",
    "どの案も採用せずに閉じます。絵は元のままです（描いている途中なら、残りの案は描きません）":
        "Closes without using any. The picture is unchanged (the rest will not be drawn)",
    "色を置き換える": "Replace Color",
    "元の色からどれだけ離れた色まで置き換えるか（0〜128）。大きいほど近い色も置き換えます":
        "How far from the original color to replace (0–128). Higher values also replace similar colors",
    "置き換える色": "Color to Replace",
    "新しい色": "New Color",
    "近さ": "Tolerance",
    "置き換える": "Replace",
    "今のレイヤーの、置き換える色に近い画素だけを新しい色にします。ほかのレイヤーは変えません。元に戻すで戻ります":
        "Changes only pixels of the current layer close to the color to replace. Other layers stay the same. Undo brings it back",
    "あなたの統計": "Your Statistics",
    "記録を消す": "Clear Records",
    "これまでの描いた絵の記録を消します。並べ方は初めの順に戻ります（絵そのものは消しません）":
        "Clears the records of pictures drawn so far. The order returns to the default (the pictures are not deleted)",
    "描いた絵の記録を消しますか？（絵は消えません）":
        "Clear the records of drawn pictures? (The pictures stay)",
    "単語のお気に入りに登録（語を選んでから）": "Add to Favorite Words (select a word first)",
    "固有名詞を登録…": "Register a Proper Name…",
    "名前（英語の正式な名前、キャラクターなら作品名つき）と見た目の説明を登録します":
        "Registers a name (the official English name, with the title of the work for characters) and a description of its look",
    "描く前に固有名詞をウェブで調べる": "Look Up Proper Names on the Web Before Drawing",
    "頼みに表に無い名前があると、描く前にウィキペディアで英語の名前・説明・参考の絵を集めます。外すとネットを使いません":
        "When the prompt has a name not in the table, gathers its English name, description and reference pictures from Wikipedia before drawing. When off, the internet is not used",
    "単語を登録": "Register Word",
    "お気に入りにする語（日本語でも英語のタグでも）":
        "Word to add to favorites (Japanese or an English tag)",
    "固有名詞を登録": "Register Proper Name",
    "頼みに書く名前（例: 東京タワー）": "The name as you write it in prompts (e.g. Tokyo Tower)",
    "見た目の説明（英語、, で区切る。空でもよい）":
        "Description of its look (English, separated by commas; may be empty)",
    "描くワードに足す": "Add to Prompt Words",
    "訳を直す…": "Edit Translation…",
    "お気に入りから外す": "Remove from Favorites",
    "単語辞書": "Word Dictionary",
    "今の描くワードの語が、どのタグで絵の模型に渡るかです。行をダブルクリックするとタグを直せます":
        "Shows which tags the current prompt words become for the image model. Double-click a row to edit the tags",
    "対応表": "Word Table",
    "検品を通った絵の頼みに入っていた語です。訳の欄はダブルクリックで直せます。☆ を押すとお気に入りに入ります":
        "Words from prompts whose pictures passed the check. Double-click the translation to edit it. Click ☆ to add a favorite",
    "描いた絵ごとの記録から学んだ、描かれにくいタグです（描く言葉は変えません）":
        "Tags that are often not drawn, learned from the record of each picture (your prompt words are not changed)",
    "学び": "Learned",
    "単語辞書を閉じます": "Closes the word dictionary",
    "単語のお気に入りを外す": "Remove from Favorite Words",
    "単語のお気に入りに登録": "Add to Favorite Words",
    "辞書から消す": "Delete from Dictionary",
    "押すと描くワードの欄に足します。右クリックで訳を直す・外す":
        "Click to add to the prompt words. Right-click to edit the translation or remove it",
    "訳を直す": "Edit Translation",
    "読めなかった語を直す": "Fix Words Not Understood",
    "単語のお気に入りに入れる・外す": "Adds to or removes from favorite words",
    "タグを直す": "Edit Tags",
    "絵の詳細": "Picture Details",
    "描いたときに AI の検品が付けた判定です。あなたが付け替えても、この行は変わりません":
        "The judgment made by the AI check when the picture was drawn. This line stays the same even if you change yours",
    "あなたが付けた判定です。AI の判定より優先します": "Your own judgment. It comes before the AI's",
    "理由（書かなくても付けられます）": "Reason (optional)",
    "判定の理由。検品の学びの材料として残します。空のままでも付けられます":
        "The reason for your judgment. It is kept to help the check learn. You can leave it empty",
    "完成にする": "Mark as Finished",
    "未完成にする": "Mark as Unfinished",
    "あなたの判定: まだ付けていません（AI の判定を使っています）": "Your judgment: none yet (using the AI's)",
    "次から聞かない（「設定」の「確かめの窓をまた出す」で戻せます）":
        "Don't ask again (bring it back with \"Show Confirmations Again\" in Settings)",
    "ドラッグか ▲▼ で並べ替えます": "Drag or use ▲▼ to reorder",
    "並べ替えるメニューを選びます": "Choose the menu to reorder",
    "中身を変える帯を選びます": "Choose the toolbar to edit",
    "帯に足せる操作": "Actions You Can Add",
    "固定すると帯とリボンのタブをドラッグで動かせなくなります":
        "When locked, toolbars and ribbon tabs cannot be dragged",
    "閉じる（進み具合の欄の「知らせ」で見返せます）":
        "Close (read it again under \"Notices\" in the Progress panel)",
    "詳しく ▾": "Details ▾",
    "リボンの並び": "Ribbon Order",
    "行をドラッグして並べ替えます": "Drag rows to reorder",
    "選んだタブを 1 つ前（左）へ": "Moves the chosen tab forward (left)",
    "選んだタブを 1 つ後ろ（右）へ": "Moves the chosen tab back (right)",
    "上へ": "Up",
    "下へ": "Down",
    "左から右の並びを、上から下に並べています": "Left to right is listed from top to bottom",
    "絵はコピーしてあります。投稿の欄に貼り付けて（Ctrl+V）投稿してください":
        "The picture is copied. Paste it into your post (Ctrl+V)",
    "SNS 連携はオフです": "Social media sharing is off",
    "設定の「SNS 連携」で送る先を選ぶと使えます":
        "Choose where to share under \"Social Media\" in Settings",
    "ドラッグで別の場所や欄の上へ動かせます。閉じると AI の欄のタブに戻ります":
        "Drag to move it elsewhere or onto a panel. Closing it returns it to the AI panel's tab",
    "元にするテーマ": "Base Theme",
    "絵の周りの模様": "Pattern Around the Picture",
    "模様を動かし、描くボタンを光らせる": "Move the Pattern and Light Up the Draw Button",
    "演出": "Effects",
    "テーマの名前": "Theme Name",
}

FORMS = {
    "LoRA を絵の模型に重ねます。足すのは「模型の管理」の「LoRA…」から。置き場は {}":
        "LoRA is layered on the image model. Add one from \"LoRA…\" in the Model Manager. Folder: {}",
    "画面 {}（{}）": "Screen {} ({})",
    "画面 {n}": "Screen {}",
    "「{name}」の配置にします": "Switches to the \"{}\" layout",
    "{} を入れる": "Install {}",
    "● {}": "● {}",
    "レイヤー {n}": "Layer {}",
    "選んでいるレイヤー: {name}": "Selected layer: {}",
    "編成: {name}": "Model set: {}",
    "構図: {name}": "Composition: {}",
    "仕上げ: {name}": "Finish: {}",
    "背景: {name}": "Background: {}",
    "顔: {name}": "Face: {}",
    "身体: {name}": "Body: {}",
    "髪・加工: {name}": "Hair and effects: {}",
    "{name}　{n} 点（未取得）": "{}  {} points (not installed)",
    "作品 {n} 枚を全部出しています": "Showing all {} works",
    "{n} 枚": "{} pictures",
    "表示の角度（{n} 度）。R を押しながら絵の上をドラッグしても回せます":
        "View angle ({}°). You can also hold R and drag on the picture",
    "赤ペン: {}": "Red Pen: {}",
    "{name} の取り方が、この版の AtelIer にありません":
        "This version of AtelIer does not know how to get {}",
    "{name} の拡張を新しくしています": "Updating the {} extension",
    "{name} の拡張を入れています": "Installing the {} extension",
    "{name}　画面の並びとファイル {n} 件": "{}  screen layout and {} files",
    "画面の設定: {n} 項目": "Screen settings: {} items",
    "既にあったので写さなかった物: {n} 件": "Already there, not copied: {}",
    "写せなかった物: {n} 件（記録は migrate.log）": "Could not copy: {} (see migrate.log)",
    "途中で切れました（{n} バイトのうち {n} バイト）。もう一度取ってください":
        "The download was cut off (of {} bytes, got {}). Please download again",
    "{name} の模型では使えません。SDXL の模型に替えると使えます":
        "Not available with {} models. Switch to an SDXL model to use it",
    "書き出しました: {name}": "Exported: {}",
    "書き出せませんでした: {name}": "Could not export: {}",
    "描きます: {name}": "Drawing: {}",
    "{} を保存しました: {name}": "Saved {}: {}",
    "{n} 枚のレイヤーを書き出しました: {name}": "Exported {} layers: {}",
    "「{name}」で {n} 枚見つけました。いちばん合う絵を参考画像に置きました: {name}":
        "\"{}\": found {} pictures. The best match is now a reference: {}",
    "ほかの作業の途中なので描きませんでした。終わってからもう一度頼んでください: {name}":
        "Busy with something else, so this was not drawn. Ask again later: {}",
    "「{name}」に合う参考画像は見つかりませんでした（ライブラリーと保存先のフォルダーを探しました）":
        "No reference pictures found for \"{}\" (searched the Library and the save folder)",
    "描く内容の案: {name}": "Idea for what to draw: {}",
    "描き始められませんでした: {name}": "Could not start drawing: {}",
    "{}でうまくいきませんでした（{name}）。描けた絵は履歴から押すと出せます":
        "Something went wrong while {} ({}). Finished pictures are in the history",
    "工程 {n}「{}」": "Stage {} \"{}\"",
    "工程 {n}/{n}「{}」": "Stage {}/{} \"{}\"",
    "止めました（工程 {n}/{n}「{}」で止めました）": "Stopped (at stage {}/{} \"{}\")",
    "止めました（工程 {n} で止めました）": "Stopped (at stage {})",
    "止めました（{name} 秒）": "Stopped ({} s)",
    "描けた工程までの絵はレイヤー「{}」にあります（元に戻すで消せます）":
        "The picture so far is on the layer \"{}\" (Undo removes it)",
    "描けた工程までの絵は一番上のレイヤー「{}」にあります（元に戻すで消せます）":
        "The picture so far is on the top layer \"{}\" (Undo removes it)",
    "{}を採用しました。{name}×{name} に仕上げます": "Chose {}. Finishing at {}×{}",
    "{}を仕上げています": "Finishing {}",
    "{}を採用しました。この案を元に次の案を描きます": "Chose {}. Drawing the next ideas from it",
    "{}を採用しました。直したい所は赤ペンで囲んで指示を書くと、また案を並べます。満足ならこれで完成です":
        "Chose {}. Circle parts with the Red Pen and write a note to see more ideas. If you are happy, it is finished",
    "{n} 枚保存しました": "Saved {} pictures",
    "{n} 案を描きました": "Drew {} ideas",
    "{n} 枚描きました": "Drew {} pictures",
    "{n} 枚のうち {n} 枚描きました": "Of {} pictures, drew {}",
    "{n} 枚のうち {n} 枚は検品を通っていません": "Of {} pictures, {} did not pass the check",
    "1 枚目をキャンバスに出しました。ほかの {n} 枚は履歴を押すと出ます":
        "The first is on the canvas. The other {} are in the history",
    "{n} 枚描きました。履歴から選べます": "Drew {} pictures. Choose from the history",
    "{n} 枚描きました。履歴の欄で見比べて、残す絵を選んでください（気に入った絵は「この絵が好き」で覚えます）":
        "Drew {} pictures. Compare them in the history and choose which to keep (\"I Like This Picture\" teaches your taste)",
    "残った崩れ {n} 件。": "{} broken parts remain.",
    "ドット絵 {n}×{n}・{n} 色": "Pixel art {}×{}, {} colors",
    "絵をキャンバスに置けませんでした（{name}）。履歴から押すと出せます":
        "Could not place the picture on the canvas ({}). Click it in the history",
    "ライブラリーに登録できませんでした（{name}）。絵は {name} に残っています":
        "Could not add it to the Library ({}). The picture is at {}",
    "止めた所までの絵をレイヤーに置けませんでした（{name}）":
        "Could not place the unfinished picture on a layer ({})",
    "直しをレイヤーに置けませんでした（{name}）": "Could not place the fix on a layer ({})",
    "{n} 枚を未完成の印を付けてライブラリーの作品に並べました":
        "Added {} pictures to the Library, marked unfinished",
    "検品の結果を読めませんでした（{name}）。目で確かめてください":
        "Could not read the check result ({}). Please look for yourself",
    "資料をライブラリーに入れられませんでした（{name}）": "Could not add the material to the Library ({})",
    "未完成PNGを保存しました: {name}": "Saved the unfinished PNG: {}",
    "赤ペンの直し {n}": "Red Pen Fix {}",
    "止めた所までの絵（工程 {n}「{}」）": "Picture up to the stop (stage {} \"{}\")",
    "赤ペン {n} の中だけ加工": "Edit Only Inside Red Pen {}",
    "赤ペン {n} の囲みの中": "inside Red Pen mark {}",
    "印 {n} の中の画風の変更": "style change inside mark {}",
    "絵の模型を「{name}」にしました": "Image model set to \"{}\"",
    "描くワードを「{name}」にしました（元に戻すときは Ctrl+Z）":
        "Prompt words set to \"{}\" (Ctrl+Z to undo)",
    "予約の時刻になりました: {name}": "Scheduled time reached: {}",
    "「{name}」という加工が見つかりませんでした。右クリックの「加工」から選べます":
        "No edit named \"{}\". Choose one from \"Edit\" in the right-click menu",
    "「{name}」という絵の模型が見つかりませんでした。「AI」のメニューの「模型の管理」で探せます":
        "No image model named \"{}\". Look in \"Manage Models\" in the AI menu",
    "登録した作風「{name}」に「{name}」を残しました。「{name}で描いて」で使えます":
        "Saved to the style \"{}\": \"{}\". Use it by asking to draw with \"{}\"",
    "登録した指示「{name}」（{name}）で直します": "Fixing with the saved command \"{}\" ({})",
    "予約しました: {name}。アプリを開いている間に行います（設定 → 予約の一覧で見る・消す）":
        "Scheduled: {}. Runs while the app is open (see or delete it in Settings)",
    "「{name}」と頼みます": "Asks \"{}\"",
    "この回だけ「{name}」で描きます（描くワードの欄は変えません）":
        "Draws \"{}\" just this once (your prompt words stay as they are)",
    "今の絵に「{}」を掛けます（新しいレイヤーに置きます）":
        "Applies \"{}\" to the current picture (on a new layer)",
    "絵の模型を「{name}」に替えます": "Changes the image model to \"{}\"",
    "描くワードを「{name}」に書き換えます": "Changes the prompt words to \"{}\"",
    "今の描くワード「{name}」で描きます": "Draws with the current prompt words \"{}\"",
    "答えられませんでした: {name}": "Could not answer: {}",
    "「{name}」という色が分かりませんでした": "Could not tell which color \"{}\" is",
    "太さを {n} にしました": "Width set to {}",
    "{name} を入れています（{n}/{n}）": "Installing {} ({}/{})",
    "上書きしました。元の画像の控え: {name}": "Overwritten. Backup of the original: {}",
    "続きから始めます: {name}": "Continuing: {}",
    "続きから描けます: {name}。描き終えたら、ライブラリーの右クリックで「完成にする」を選びます":
        "You can continue: {}. When finished, right-click it in the Library and choose \"Mark as Finished\"",
    "（ほかに {n} 件。左の一覧から選べます）": "({} more. Choose from the list on the left)",
    "Esc か {name} で戻ります": "Press Esc or {} to go back",
    "全画面で描いています。Esc か {name} で戻ります":
        "Drawing in full screen. Press Esc or {} to go back",
    "{}を掛けました": "Applied {}",
    "{}は掛けませんでした": "Did not apply {}",
    "{n} 画素の色を置き換えました（元に戻すで戻ります）":
        "Replaced the color of {} pixels (Undo brings it back)",
    "ライブラリーの絵をキャンバスの絵にそろえられませんでした（{name}）":
        "Could not match the Library picture to the canvas ({})",
    "{n}/{n} 枚目を描きます": "Drawing picture {} of {}",
    "{n}/{n} 枚目を描きます（種 {n}）": "Drawing picture {} of {} (seed {})",
    "{n}/{n} 枚目を直します": "Fixing picture {} of {}",
    "{n} 枚目": "Picture {}",
    "{n} 枚目: {name}": "Picture {}: {}",
    "{n} 枚目は描けませんでした（{name}）。残りを描きます":
        "Could not draw picture {} ({}). Drawing the rest",
    "「{name}」のまだ描いていない {n} 枚（種 {n} から）":
        "\"{}\": {} pictures not drawn yet (from seed {})",
    "一時停止しました: {name}": "Paused: {}",
    "できませんでした: {name}": "Could not do it: {}",
    "前の版の赤ペンの直しの絵 {n} 枚を、履歴とライブラリーから外してごみ箱へ移しました":
        "Moved {} Red Pen fix pictures from an earlier version out of the history and Library to the trash",
    "レイヤー「{name}」をコピーしました": "Copied the layer \"{}\"",
    "レイヤー「{name}」を切り取りました（Ctrl+Z で戻せます）": "Cut the layer \"{}\" (Ctrl+Z to undo)",
    "{}に整えました（元に戻すで整える前の線に戻ります）": "Straightened to {} (Undo brings back your line)",
    "右クリック: {}": "Right-click: {}",
    "学習用に {n} 枚を集めました: {name}": "Collected {} pictures for learning: {}",
    "判定を付けました: {}": "Rated: {}",
    "{name} に乗り換えられませんでした": "Could not switch to {}",
    "エフェクト: {}": "Effect: {}",
    "画風: {}": "Style: {}",
    "質感：{}": "Texture: {}",
    "描き方を「{}」にしました": "Drawing mode set to \"{}\"",
    "PC に保存しました（{name}）": "Saved on the PC ({})",
    "PC で失敗しました（{name}）": "Failed on the PC ({})",
    "スマホから: {name}": "From the phone: {}",
    "「{}」を{}で描いています": "Drawing \"{}\" with the {}",
    "「{}」を筆で塗っています: {}": "Painting \"{}\" with the brush: {}",
    "全体の {n}% を塗りました": "{}% painted",
    "全体を塗り終え、手本と違う所を合わせています（{n} 回目の {n}%）":
        "Painted; matching the differences (pass {}, {}%)",
    "「{}」を描き終えました。次の工程を描いています": "Finished \"{}\". Drawing the next stage",
    "（あと {n} 工程）": "({} stages left)",
    "道具で描けなかった所があります（{name}）": "Some parts could not be drawn with the tools ({})",
    "{}（直し）": "{} (fix)",
    "{}（直し {n}）": "{} (fix {})",
    "{}（直し{n}）": "{} (fix {})",
    "{}（前）": "{} (before)",
    "{}（前{n}）": "{} (before {})",
    "{}（前 {n}）": "{} (before {})",
    "{}（筆の途中）": "{} (brush in progress)",
    "AI の絵 {n}": "AI Picture {}",
    "描くワードに登録しました: {name}": "Saved prompt words: {}",
    "禁止ワードを登録しました: {name}": "Saved negative words: {}",
    "赤ペンの囲み方: {}": "Red Pen circles with: {}",
    "赤ペン {n}: {name}": "Red Pen {}: {}",
    "赤ペン {n}": "Red Pen {}",
    "赤ペン {n}: 囲みの中から直す物を選べませんでした。直す物に合わせて囲み直してください":
        "Red Pen {}: could not find what to fix. Circle it more closely",
    "囲みの中を検品しています（{n} か所）": "Checking inside {} circles",
    "検品できなかった所: {name}": "Could not check: {}",
    "印 {n} の{}": "{1} of mark {0}",
    "場所の分からない崩れ: {name}": "Broken parts with unknown location: {}",
    "筆で描き込む様子を見せられませんでした（{name}）。絵はレイヤーに置いてあります":
        "Could not show the brush drawing ({}). The picture is on the layer",
    "描けた工程の絵をレイヤーに置けませんでした（{name}）":
        "Could not place the stage picture on a layer ({})",
    "ほかに散らばった絵 {n} 枚": "{} other scattered pictures",
    "途中で切れました（{name} / {name}GB）": "The download was cut off ({} / {} GB)",
    "繋がりませんでした（{name}）": "Could not connect ({})",
    "配り元が一時的に応じません（{name}）": "The download site is not responding for now ({})",
    "途中で切れました（{name}GB まで取れています）": "The download was cut off ({} GB so far)",
    "取れたものが GGUF ではありません: {name}": "The downloaded file is not GGUF: {}",
    "{name} の取得を一時停止（{name}GB まで取れています）": "Paused downloading {} ({} GB so far)",
    "一覧: {name}": "List: {}",
    "作品: {n} 件、資料: {n} 件": "Works: {}, materials: {}",
    "絵のファイルがある: {n} 件": "With a picture file: {}",
    "絵のファイルが無い: {n} 件": "Without a picture file: {}",
    "レイヤー「{name}」の絵を読めません（絵が大きすぎるか、壊れています）":
        "The picture of layer \"{}\" cannot be read (too large or damaged)",
    "レイヤー「{name}」のマスクを読めません（壊れています）":
        "The mask of layer \"{}\" cannot be read (damaged)",
    "AI プリセット「{}」にしました": "Changed to the AI preset \"{}\"",
    "自分の AI プリセット「{name}」を消します。": "Deletes your AI preset \"{}\".",
    "模型に渡る言葉: {name}": "Words passed to the model: {}",
    "描かない物: {name}": "Leave out: {}",
    "英語にならない言葉: {name}": "Words with no English: {}",
    "選んでいるレイヤーをグループにまとめます（{name}）。Ctrl を押して行を押すと、まとめるレイヤーを足せます":
        "Groups the selected layers ({}). Ctrl+click rows to add more layers",
    "不透明度 {n}%": "Opacity {}%",
    "✎ 描いている: {name}": "✎ Drawing: {}",
    "開けないフォルダー: {n} 件": "Folders that cannot be opened: {}",
    "あなたの判定: {}（AI の判定は{}）": "Your judgment: {} (AI: {})",
    "AI の判定: {}": "AI judgment: {}",
    "「壊れてる」の絵 {n} 枚は、好みに数えず、崩れの手本として残しています。":
        "{} \"Broken\" pictures are kept as examples and not counted in your preferences.",
    "{}（手動）": "{} (by hand)",
    "「好き」の絵 {n} 枚から読み取りました。": "Learned from {} pictures you liked.",
    "「{name}」を{}にしました（元に戻せます）": "Marked \"{}\" as {} (can be undone)",
    "「{name}」を AI の判定に戻しました": "\"{}\" is back to the AI's judgment",
    "「{name}」の判定を元に戻しました": "Restored the judgment of \"{}\"",
    "よく選ぶ画風: {}": "Styles you choose often: {}",
    "言葉: {name}": "Words: {}",
    "好きな要素: {name}": "Elements you like: {}",
    "避ける要素: {name}": "Elements you avoid: {}",
    "{name} 案": "Idea {}",
    "{n} 番の案": "Idea {}",
    "描いた絵: {n} 枚（良い {n}・悪い {n}・直した {n}）":
        "Pictures drawn: {} (good {}, bad {}, fixed {})",
    "頼み直し: {n} 回": "Asked again: {} times",
    "よく使う言葉: {name}": "Words you use often: {}",
    "よく使う模型: {name}": "Models you use often: {}",
    "よく使う画風: {name}": "Styles you use often: {}",
    "よく使う大きさ: {name}": "Sizes you use often: {}",
    "理由: {name}": "Reason: {}",
    "{}。▼か長押しで切り替えます": "{}. Switch with ▼ or a long press",
    "{}。押して選びます": "{}. Click to choose",
    "工程 {n}/{n} {}": "Stage {}/{} {}",
    "累計 {n} 工程": "{} stages so far",
    "{n}/{n} 枚目を描いています": "Drawing picture {} of {}",
    "{n}分{n}秒": "{} min {} s",
    "{n}秒": "{} s",
    "経過 {}": "Elapsed {}",
    "残り約 {}": "about {} left",
    "最後に進んだ時刻 {}（{}前）": "Last progress at {} ({} ago)",
    "動いている処理: {}": "Running: {}",
    "続きから: {name}": "Continue from: {}",
    "前の 1 枚: {}（{}）": "Previous picture: {} ({})",
    "{}を描いています": "Drawing {}",
    "{}を描いています（{}）": "Drawing {} ({})",
    "描いています（{}）": "Drawing ({})",
    "直しが要りました（{}）": "Needed a fix ({})",
    "検品しています（{}）": "Checking ({})",
    "絵の模型: {name}（{}）": "Image model: {} ({})",
    "細かい頼み・プリセットなので、{name} で描きます": "Detailed prompt or preset, so drawing with {}",
    "2 段で描きます（構図: {name}、仕上げ: {name}）":
        "Drawing in two steps (composition: {}, finish: {})",
    "{}: 準備中": "{}: Preparing",
    "{} を一番上の新しいレイヤーに置きました（元に戻すで戻ります）":
        "Placed {} on a new top layer (Undo brings it back)",
    "一括生成（{n} 枚）": "Batch Generate ({} pictures)",
    "版 {} を取る": "Download version {}",
    "余白を足して {} にしました（元に戻すで戻ります）": "Added a margin: {} (Undo brings it back)",
    "模型: {name}": "Model: {}",
    "種: {n}": "Seed: {}",
    "大きさ: {name}": "Size: {}",
    "作風: {name}": "Style: {}",
    "外す: {}": "Turn off: {}",
    "{}（デバッグモードがオンのときだけ効く）": "{} (works only when Debug Mode is on)",
    "{n} 点": "{} points",
    "{n} 点・{}": "{} points · {}",
    "{name}・{}": "{} · {}",
    "{name} は Hugging Face で利用の同意が要る模型です。{name} で同意し、Hugging Face のトークンを設定（環境変数 HF_TOKEN）してから取り直してください":
        "{} needs you to accept its terms on Hugging Face. Accept them at {}, set your Hugging Face token (environment variable HF_TOKEN), then download again",
    "{name} が Hugging Face に見つかりません（名前の誤りか、消された模型）":
        "{} was not found on Hugging Face (wrong name, or the model was removed)",
    "置き場の空きが足りなくなりました: {name}": "Ran out of space in the model folder: {}",
    "{} を取るには、置き場（{name}）に約 {name}GB の空きが要ります（今の空き {name}GB）。要らない模型を「模型の管理」で消すか、置き場を空いているドライブに移してください":
        "To download {}, the folder ({}) needs about {} GB free (now {} GB). Delete models you don't need in \"Manage Models\", or move the folder to another drive",
    "部品を入れられませんでした（pip の終了コード {name}）。記録: {name}":
        "Could not install the parts (pip exit code {}). Log: {}",
    "{name} はブロックしています。模型の管理の「…」から解除できます":
        "{} is blocked. Unblock it from \"…\" in Manage Models",
    "{} を取っています（{name} / 約 {name}GB）": "Downloading {} ({} / about {} GB)",
    "{} を取っています（{name} / {name}GB）": "Downloading {} ({} / {} GB)",
    "検品の部品を入れ直せませんでした（{name}）": "Could not reinstall the parts for checking ({})",
    "足りなかった検品の部品（{name}）を入れました": "Installed the missing parts for checking ({})",
    "ラフから描く部品（{name}）": "parts for drawing from a sketch ({})",
    "編成「{name}」": "Model set \"{}\"",
    "{name}・{name}MB・{name} 回取られた・作者 {name}・{name}":
        "{} · {} MB · {} downloads · by {} · {}",
    "この世代（{name}）はこのアプリではまだ読めません": "This app cannot read this generation yet ({})",
    "効かせる言葉: {name}": "Trigger words: {}",
    "{n} 画素を変えました。レイヤーを隠すか消すと元の絵に戻ります":
        "Changed {} pixels. Hide or delete the layer to go back to the original",
    "赤ペン {n} の囲みの中だけに掛けます。{}": "Applies only inside Red Pen area {}. {}",
    "「{name}」は修正依頼の「{}」から選べます": "\"{}\" is now in the list of fixes under \"{}\"",
    "{}: 変わる所がありませんでした": "{}: nothing needed changing",
    "{}（別ファイル）": "{} (separate file)",
    "{n} 画素を変えた絵を別ファイルで開きました。今の絵は変えていません":
        "Opened the picture with {} changed pixels as a separate file. The current picture is unchanged",
    "印 {n} に指示がありません。指示を書くか、修正依頼を選ぶと直します":
        "Mark {} has no note. Write a note or choose a fix",
    "{}を掛けられませんでした": "Could not apply {}",
    "候補を作れません: {}": "Could not make candidates: {}",
    "{name}: {n} 枚": "{}: {} pictures",
    "{name} を参考画像に置きました": "Set {} as the reference image",
    "{n} 枚を書き出しました: {name}": "Exported {} pictures: {}",
    "（見つからない絵 {n} 枚）": "({} pictures not found)",
    "名前を「{name}」に直しました": "Renamed to \"{}\"",
    "{}: {name}・{n} 枚": "{}: {} · {} pictures",
    "{} が {} で重なっています。": "{} and {} use the same key.",
    "手ぶれ補正の強さ（0〜{n}）。大きいほど線がカーソルに遅れてついてきて、なめらかになる（0 で切る）":
        "Stabilizer strength (0–{}). Higher values make the line trail the cursor and come out smoother (0 turns it off)",
    "記録: {name}（ヘルプの「落ちた記録を開く」で開けます）":
        "Log: {} (open it with \"Open Crash Logs\" in Help)",
    "{n} 件、あわせて {}": "{} items, {} in total",
    "{n} 件をごみ箱へ移しました。": "Moved {} items to the trash.",
    "{n}/{n} 件　{name}": "{}/{}  {}",
    "おまかせで選んだ理由: {name}": "Why Auto chose this: {}",
    "{n} 枚をまとめて描きます。1 枚より時間がかかります（描いている間も止められます）。":
        "Draws {} pictures in a row. This takes longer than one (you can stop at any time).",
    "{n} 枚描く": "Draw {}",
    "手足や姿勢が崩れにくい描き方（構図と仕上げを分ける）に使う部品（約 {n}GB）を取りますか。取らないときは、1 つの模型で描きます。":
        "Download the parts (about {} GB) for drawing composition and finish separately? This keeps limbs and poses from breaking. Without them, one model draws everything.",
    "参考画像を読む部品（約 {n}GB）を初めに取ります。取りますか。":
        "This first downloads the parts that read reference images (about {} GB). Continue?",
    "{}を置きました": "Placed {}",
    "崩れ {n} 件。一番上のレイヤーに置きました。見て決めてください":
        "{} broken parts found. Placed on the top layer. Look and decide",
    "崩れ {n} 件。検品を通っていません。": "{} broken parts found. It has not passed the check.",
    "{n}×{n}・レイヤー {n} 枚のまま": "{}×{}, still {} layers",
    "{}は、今の絵を描き終えてから押してください": "Use {} after the current picture is finished",
    "「{}」で崩れが残りました:": "Broken parts remained in \"{}\":",
    "{n}×{n} ドット・{n} 色。元の大きさの絵は履歴にあります":
        "{}×{} dots, {} colors. The full-size picture is in the history",
    "拡大すると {n}×{n} になります。時間がかかり、メモリも多く使います。":
        "The result will be {}×{}. This takes time and a lot of memory.",
    "言葉を書いて、赤ペン {n} の囲みの中だけを直す・加工します。書いた言葉は登録できます":
        "Write what to do to fix or edit only inside Red Pen area {}. You can register what you write",
    "直す所: {}": "Area to fix: {}",
    "種 {n} を固定しました。「描く」で同じ絵を描きます":
        "Locked seed {}. Press \"Draw\" to draw the same picture",
    "印 {n} の指示を書き直す": "Edit the note of mark {}",
    "{}は使えません": "{} is not available",
    "赤ペン {n} の囲みの中だけに掛けます。囲みの外は変えません。":
        "Applies only inside Red Pen area {}. Nothing outside changes.",
    "「{name}」で赤ペン {n} の囲みの中だけを直します。囲みの外は変えません":
        "Applies \"{}\" only inside Red Pen area {}. Nothing outside changes",
    "印 {n} を消す": "Delete Mark {}",
    "「{}」の欄を隠す": "Hide the \"{}\" panel",
    "口を開けませんでした: {name}": "Could not open the connection: {}",
    "{} は次の起動から使えます": "{} will be available from the next start",
    "{} の拡張が要ります": "The {} extension is needed",
    "{}。ここを押すと入れます": "{}. Click here to install it",
    "新しい版 {} があります": "Version {} is available",
    "控えは {name} にあります": "A copy is at {}",
    "ファイルが見つかりません（{name}）": "File not found ({})",
    "絵を読めません。ファイルが壊れているか、大きすぎる絵です（{name}）":
        "Could not read the picture. The file is damaged or the picture is too large ({})",
    "作業ファイル (*{})": "Project files (*{})",
    "版 {}": "Version {}",
    "未完成にした絵が見つかりません（{name}）": "The unfinished picture was not found ({})",
    "{name}。記録は残しています。描き方を Pro か AI にすると、続きから描けます":
        "{}. The record is kept. Change the drawing mode to Pro or AI to continue",
    "{name}。元にするラフか参考画像の控えが読めません。記録は残しています":
        "{}. The saved sketch or reference image cannot be read. The record is kept",
    "{name}（レイヤー {n} 枚）": "{} ({} layers)",
    "キャンバスだけを選んだ画面いっぱいに出します（{}。Esc で戻ります）":
        "Fills the chosen screen with the canvas ({}; Esc to return)",
    "まとめた窓 {n}": "Combined Window {}",
    "「{}」を元の窓に戻す": "Return \"{}\" to the Main Window",
    "{}を前に出す": "Bring {} to the Front",
    "{}へ": "To {}",
    "{} に送る": "Send to {}",
    "{name}（消したか、動かした絵です）": "{} (deleted or moved)",
    "{name}。この絵の作業（レイヤー・赤ペンの印）のファイルは書き換えずに残しています":
        "{}. The project file of this picture (layers, Red Pen marks) was left as it was",
    "タイムラプスを {name} に書き出しました（{n} 枚）": "Exported the timelapse to {} ({} frames)",
    "タイムラプスを GIF に書き出しました（{n} 枚）": "Exported the timelapse as GIF ({} frames)",
    "{name} を置けませんでした": "Could not place {}",
    "絵が見つかりません: {name}": "Picture not found: {}",
    "途中の絵 {n} 枚をごみ箱へ移しました": "Moved {} unfinished pictures to the trash",
    "{n} 枚は戻せませんでした": "{} could not be restored",
    "{n} 枚の絵": "{} pictures",
    "描いている途中の絵が {n} 枚、ライブラリーに入っています。ごみ箱へ移しますか":
        "The Library has {} unfinished pictures. Move them to the trash?",
    "「{name}」を消します。よろしいですか": "Delete \"{}\"?",
    "{n} 等分にする": "Split in {}",
    "「{name}」として保存しました": "Saved as \"{}\"",
    "「{name}」の配置にしました": "Switched to the \"{}\" layout",
    "{name} に書き出せませんでした（前のファイルはそのまま残っています）。":
        "Could not export to {} (the previous file is unchanged).",
    "「{name}」を消しました": "Deleted \"{}\"",
    "{}を替えました": "Changed {}",
    "言葉の模型を {name} に乗り換えました": "Switched the language model to {}",
    "編成「{name}」を消しますか？（模型そのものは消しません）":
        "Delete the set \"{}\"? (The models themselves stay)",
    "{name}（未取得）": "{} (not installed)",
    "{n} 個のファイルを {name} に置きました": "Placed {} files in {}",
    "この絵に合わせた強さ {n}。": "Strength {}, chosen for this picture.",
    "{}に描き替えました（新しいレイヤー）": "Redrawn as {} (new layer)",
    "（つないだスマホ: {n} 台）": "({} phones connected)",
    "スマホ（{name}）の AtelIer-Remote が、この PC につなぎたいと言っています。":
        "AtelIer-Remote on a phone ({}) wants to connect to this PC.",
    "つないだスマホ: {name}（最後は {name}）": "Connected phone: {} (last seen {})",
    "受け口を開けませんでした: {name}": "Could not open the connection: {}",
    "囲みの中の崩れを指示にして直します（{n} か所）":
        "Fixes the broken parts inside the marks ({} places)",
    "崩れの無い印 {name} は隠しました": "Hid marks {}, which have no broken parts",
    "検品: 崩れ {n} か所を赤ペンで囲みました": "Check: circled {} broken parts with the Red Pen",
    "検品: 崩れ {n} 件（場所は分かりません）": "Check: {} broken parts (locations unknown)",
    "「{name}」を元の位置に足しました。あとから描いた物はそのままです":
        "Put \"{}\" back where it was. Anything drawn later is unchanged",
    "「{name}」のレイヤーは無いまま続けます": "Continues without the layer \"{}\"",
    "描いた所までのレイヤー（{name}）はキャンバスに残しています":
        "The layers drawn so far ({}) are kept on the canvas",
    "{name}を取っています": "Downloading {}",
    "{name}を取り終わりました": "Finished downloading {}",
    "今日の記録のファイルを開きます（{n} 日より古い記録は自動で消えます）":
        "Opens today's log file (logs older than {} days are deleted automatically)",
    "前の保存先: {name}": "Previous folder: {}",
    "新しい保存先: {name}": "New folder: {}",
    "保存先: {name}": "Save folder: {}",
    "次の場所の絵を全部、今の保存先（{name}）へ移します。":
        "Moves all pictures from these places to the current folder ({}).",
    "{name}。絵は移し終えています。評価と言葉は、保存できるようになったときに付いて行きます":
        "{}. The pictures have been moved. Ratings and words will follow once the list can be saved",
    "一覧の置き場: {name}": "List location: {}",
    "{n} 枚を移した所で止まりました": "Stopped after moving {} pictures",
    "{name}。残りの絵は元の場所にそのままあります":
        "{}. The remaining pictures are still where they were",
    "{name}。元の場所の絵はそのままです": "{}. The pictures are unchanged where they were",
    "{n} 枚を移しました。{n} 件は移せませんでした": "Moved {} pictures. {} could not be moved",
    "{n} 枚を新しい保存先に移しました": "Moved {} pictures to the new folder",
    "新しいツアーが {n} つあります": "There are {} new tours",
    "{}に入れる": "Put in {}",
    "{name}。{n} 秒おいて、続きから取り直します（{n}/{n}）":
        "{}. Waits {} seconds, then continues the download ({}/{})",
    "{n} 件を本当に消します。戻せません。": "Permanently deletes {} items. This cannot be undone.",
    "ほか {n} 枚": "and {} more",
    "言葉の模型に {name} を使います。次からは聞きません":
        "Uses {} as the language model. You won't be asked again",
    "編成「{name}」を作りました": "Created the set \"{}\"",
    "編成の名前を「{name}」にしました": "Renamed the set to \"{}\"",
    "編成「{name}」を直しました": "Edited the set \"{}\"",
    "編成「{name}」を消しました": "Deleted the set \"{}\"",
    "編成を「{name}」に切り替えました": "Switched to the set \"{}\"",
    "編成「{name}」で描きます": "Draws with the set \"{}\"",
    "{name} の点（0〜100。0 にすると確かめた点に戻ります）":
        "Rating for {} (0–100; 0 returns to the tested rating)",
    "{name} に付けるタグ（、で区切る）": "Tags for {} (separated by 、)",
    "{name} を使います": "Using {}",
    "{name} を確かめています": "Checking {}",
    "{name} を一覧に足しました（{name}、約 {n}GB、未確認）。「取る」で取れます":
        "Added {} to the list ({}, about {} GB, untested). Press \"Download\" to get it",
    "{name} に置いたら、この窓を開き直すと一覧に出ます":
        "After putting it in {}, reopen this window to see it in the list",
    "{name} を使います（{name} として読みます）": "Using {} (read as {})",
    "{name} を消しますか？": "Delete {}?",
    "{name} を消しました": "Deleted {}",
    "{name} はブロックしています。「…」から解除すると取れます":
        "{} is blocked. Unblock it from \"…\" to download it",
    "模型の置き場を変えられませんでした: {name}": "Could not change the model folder: {}",
    "消せませんでした: {name}": "Could not delete: {}",
    "{n} 枚を書き出しました": "Exported {} frames",
    "{n} 枚を {name} に書き出しました": "Exported {} frames to {}",
    "「{name}」は AI の欄にいつでも出ます": "\"{}\" is always available in the AI panel",
    "{n} 件見つかりました。選ぶと詳しく出ます": "Found {}. Choose one for details",
    "{name} を取っています（{n}MB）": "Downloading {} ({} MB)",
    "取りました: {name}。": "Downloaded: {}.",
    "探せませんでした（{name}）。繋がりを確かめて、もう一度押してください":
        "Could not search ({}). Check your connection and try again",
    "取れませんでした: {name}": "Could not download: {}",
    "{name}（右クリックでパレットから消す）": "{} (right-click to remove from the palette)",
    "{name}（手元に無い）": "{} (not installed)",
    "{name} - 見る": "{} - View",
    "グループ「{name}」（レイヤー {n} 枚）": "Group \"{}\" ({} layers)",
    "グループ: {name}": "Group: {}",
    "指示: {name}": "Note: {}",
    "赤ペン {n} の指示を書き直す": "Edit the note of Red Pen {}",
    "赤ペン {n} を消す": "Delete Red Pen {}",
    "{n} / {n} 枚": "{} / {} works",
    "作品 {n} 枚のうち、{n} 枚を出しています。期間とフォルダーで隠した作品は消えていません":
        "Showing {} works, {} of them in this view. Works hidden by period or folder are not deleted",
    "キャラクター「{name}」を登録しました": "Registered the character \"{}\"",
    "キャラクターの名前を「{name}」に直しました": "Renamed the character to \"{}\"",
    "キャラクター「{name}」の登録を外しました": "Unregistered the character \"{}\"",
    "キャラクター「{name}」からこの絵を外しました（残り {n} 枚）":
        "Removed this picture from the character \"{}\" ({} left)",
    "「{name}」は別の名前にしてください": "Use a different name from \"{}\"",
    "キャラクター「{name}」の名前を直す…": "Rename the Character \"{}\"…",
    "キャラクター「{name}」の登録を外す": "Unregister the Character \"{}\"",
    "足しました: {name}（{name}）": "Added: {} ({})",
    "取りました: {name}（{name}）": "Downloaded: {} ({})",
    "きっかけの言葉: {name}": "Trigger words: {}",
    "取れませんでした（{name}）": "Could not download ({})",
    "足せませんでした（{name}）": "Could not add ({})",
    "{}に足す余白の幅（画素）": "{} margin width (pixels)",
    "{}を採用する": "Use {}",
    "描いています（{n}/{n}）": "Drawing ({}/{})",
    "このあと描きます（{n}/{n}）": "Waiting ({}/{})",
    "{}から採用する 1 枚を選びます（{n} 案）": "{}: choose one to use ({} ideas)",
    "案を描いています（{n}/{n}）。もう出ている案は、待たずに採用できます":
        "Drawing ideas ({}/{}). You can use one that is already shown without waiting",
    "案を描いています（1/{n}）。描けた案から順にここへ出ます":
        "Drawing ideas (1/{}). They appear here as they are finished",
    "描いています（1/{n}）": "Drawing (1/{})",
    "「{name}」を単語のお気に入りに登録": "Add \"{}\" to Favorite Words",
    "「{name}」を固有名詞として登録…": "Register \"{}\" as a Proper Name…",
    "「{name}」の英語の正式な名前（キャラクターなら作品名を括弧で）":
        "Official English name of \"{}\" (for characters, the title in parentheses)",
    "訳: {name}": "Translation: {}",
    "「{name}」の訳（空にすると元の訳に戻します）":
        "Translation of \"{}\" (leave empty to restore the original)",
    "「{name}」にタグを付けます（例: carrot）。空で付けると、描く物を変えない語として覚えます":
        "Add tags for \"{}\" (e.g. carrot). Leave empty to remember it as a word that does not change the picture",
    "「{name}」を絵の模型に渡すタグ（英語、, で区切る）":
        "Tags passed to the image model for \"{}\" (English, separated by commas)",
    "あなたの判定: {}（{name}に付けました{name}）": "Your judgment: {} (set on {}{})",
    "{} の投稿の画面を開きました": "Opened the posting page of {}",
    "{name}（自分）": "{} (mine)",
    "評価: {name}": "Rating: {}",
    "商用: {name}": "Commercial use: {}",
    "得意: {name}": "Good at: {}",
    "確かめられませんでした: {name}": "Could not check: {}",
    "読めなかった語: {name}": "Words not understood: {}",
    "掛ける順: {name}": "Order: {}",
    "足す言葉: {name}": "Words to add: {}",
    "ネットに届きませんでした: {name}": "Could not reach the internet: {}",
    "キーフレーム一式を書き出しました: {name}": "Exported the keyframes: {}",
    "GIF を書き出しました: {name}": "Exported the GIF: {}",
    "ごみ箱の中に絵の実物がありません: {name}": "The picture files are missing from the trash: {}",
    "選んでいるタグ: {name}": "Chosen tags: {}",
    "{} を入れました": "Installed {}",
    "{} を新しくしました": "Updated {}",
    "{} を入れられませんでした": "Could not install {}",
}
