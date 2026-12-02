# インクをぶちまけたアートと AtelIer の帯のアイコン

土台: Stable Diffusion XL base 1.0（CPU、bfloat16、832x832、28 段、guidance 6、Euler a）。tools/icon/draw_tools.py
字: tools/icon/atelier_icon.py の italiana（黒い帯に、細いローマン体を太らせた白い字。A と I は橙）

| 絵 | 判定 | 言葉・種 | 崩れ |
|---|---|---|---|
| splash-5-s11-base.jpg | 土台（スマホ） | 題材 5（多色のインクが中心から弾ける）、種 11 | 無し |
| splash-6-s11-base.jpg | 土台（PC） | 題材 6（流れる多色のインク）、種 11 | 無し |
| splash-5-mobile-s11.jpg | 採用（スマホ・タブレット用、atelier/ai/icon/mobile.png、atelier/assets/phone/、APK） | 同上 | 64 画素以下では帯の字がつぶれる |
| splash-6-pc-s11.jpg | 採用（PC 用、atelier/ai/icon/app.png） | 同上 | 48 画素以下では帯の字がつぶれる |

戻した物: 図形の印、ペン先の A、拡張（LogoDesigner など）の図形と字、道具（筆・パレット・イーゼル）の絵、橙と赤だけのぶちまけ、丸を並べた模様になった絵（題材 5・6 の種 12）。
