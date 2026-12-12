# AtelIer の Setup.exe が、選ばれたときだけ呼ぶ。CharacterDesigner の最新の Release の拡張だけの Setup（名前に Extension と Setup を含む .exe）を取って静かに入れる。
# Python ごと入った単体の Setup.exe は取らない（AtelIer を使う人は拡張だけを入れる）。
# 終わりの番号: 0 は入れた、2 は Release か拡張だけの Setup が無い、1 は取れなかった（どれでも AtelIer の入れ方は止めない。2 と 1 は呼んだ節が理由を窓で出して飛ばす）
# 文字列に日本語があるので BOM を付けて保存する（Windows PowerShell 5.1 は BOM の無いファイルを ANSI で読み、“ ” に化けた字で構文が崩れる）
$ErrorActionPreference = 'Stop'
# Windows PowerShell 5.1 は進みの表示があると Invoke-WebRequest が何十倍も遅くなり、数百 MB の Setup.exe が終わらないように見える
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
# 取れなかった理由を %TEMP% の控えに残す（nsExec の出力は詳細の欄にしか出ず、Actions の写しからは読めなかった）
$note = Join-Path $env:TEMP 'AtelIer-get-characterdesigner.log'
function Note([string] $m) { "$(Get-Date -Format o) $m" | Out-File -Append -Encoding utf8 -FilePath $note }
# 一度の失敗（つながりの切れ、API の回数の上限）で CharacterDesigner を飛ばさないよう、間を空けて 3 回まで試す
function Retry([scriptblock] $do, [string] $what) {
  for ($i = 1; $i -le 3; $i++) {
    try { return & $do } catch { Note "$what の $i 回目が失敗: $($_.Exception.Message)"; if ($i -lt 3) { Start-Sleep -Seconds (5 * $i) } }
  }
  throw "$what が 3 回とも失敗"
}
$headers = @{ 'User-Agent' = 'AtelIer-Setup' }
$url = $null; $name = $null
try {
  $rel = Retry { Invoke-RestMethod -UseBasicParsing -Headers $headers -Uri 'https://api.github.com/repos/Maguro-JP/CharacterDesigner/releases/latest' } 'Release の一覧'
  $asset = $rel.assets | Where-Object { $_.name -like '*Extension*Setup*.exe' } | Select-Object -First 1
  if (-not $asset) { Note 'Release に拡張だけの Setup が無い'; exit 2 }
  $url = $asset.browser_download_url; $name = $asset.name
} catch {
  # api.github.com は名前を出さない呼び出しを 1 時間に 60 回までにしていて、Actions のように IP を分け合う所では上限に当たることがある。
  # API の回数に数えられない releases/latest/download の道（今の拡張だけの Setup の名前）で取り直す
  Note "API で Release を読めないので releases/latest/download から取る: $($_.Exception.Message)"
  $name = 'CharacterDesigner-Extension-Setup.exe'
  $url = "https://github.com/Maguro-JP/CharacterDesigner/releases/latest/download/$name"
}
$out = Join-Path $env:TEMP $name
try {
  Retry { Invoke-WebRequest -UseBasicParsing -Headers $headers -Uri $url -OutFile $out } "取る（$url）" | Out-Null
  $p = Start-Process -FilePath $out -ArgumentList '/S' -Wait -PassThru
  Remove-Item $out -ErrorAction SilentlyContinue
  Note "拡張だけの Setup の終わりの番号: $($p.ExitCode)"
  exit $(if ($p.ExitCode -eq 0) { 0 } else { 1 })
} catch { Note "取れなかった: $($_.Exception.Message)"; exit 1 }
