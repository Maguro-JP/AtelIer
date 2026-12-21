# Setup.exe を画面ありで開き、利用者と同じに「次へ」を押して入れる（Actions の Windows で使う。配る物には入れない）。
# /S（黙って入れる）だけでは、ようこそ・コンポーネント・入れる場所・終わり・起動する、の道を一度も通さず、
# 画面で進めたときだけ起きる崩れ（動いているアプリで上書きできない、終わりの起動が動かない）を見逃した。
# NSIS の窓のボタンは Win32 の番号で決まっている（1 が 次へ・インストール・完了・OK、2 がキャンセル）ので、UI Automation で
# 番号 1 のボタンが押せるようになるたびに押す。コンポーネントは既定のまま、入れる場所も既定のまま。
# 窓ごとに見出しと写しを残し、終わったら入った物・ショートカット・起動（pythonw.exe）を見る。
param([Parameter(Mandatory)] [string] $Setup, [Parameter(Mandatory)] [string] $Out, [int] $TimeoutSec = 900)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms, System.Drawing
New-Item -ItemType Directory -Force $Out | Out-Null
Add-Type -Namespace W -Name U -MemberDefinition '[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);'
# 窓の中の文を Win32 の WM_GETTEXT で読む。UI Automation の Text では、知らせの窓（MessageBox）と NSIS の窓の文が空で返り、
# 止まった窓が何を言っているかがログに残らなかった（0.1.488 の fresh は「最後の窓: … |  | OK」だけで、中止の理由が写しにしか無かった）
Add-Type -TypeDefinition @'
using System; using System.Text; using System.Runtime.InteropServices;
public static class WinText {
  delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr p, EnumProc f, IntPtr l);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr SendMessageTimeout(IntPtr h, uint m, IntPtr w, StringBuilder l, uint f, uint t, out IntPtr r);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  public static string Of(IntPtr top) {
    var all = new StringBuilder();
    EnumChildWindows(top, (h, l) => {
      if (!IsWindowVisible(h)) return true;
      var c = new StringBuilder(64); GetClassName(h, c, 64);
      if (c.ToString() == "Button") return true;
      var b = new StringBuilder(1024); IntPtr r;
      SendMessageTimeout(h, 0x000D, (IntPtr)1024, b, 0x0002, 2000, out r);
      var t = b.ToString().Replace("\r", " ").Replace("\n", " ").Trim();
      if (t.Length > 0) { if (all.Length > 0) all.Append(" / "); all.Append(t); }
      return true;
    }, IntPtr.Zero);
    return all.ToString();
  }
}
'@
$A = [System.Windows.Automation.AutomationElement]
$T = [System.Windows.Automation.TreeScope]
$log = Join-Path $Out 'pages.txt'
$setupFile = Get-Item -LiteralPath $Setup
if ($setupFile.Name -notmatch '^AtelIer-Setup-(\d+\.\d+\.\d+)\.exe$') {
  throw "インストーラー名に版番号がありません: $($setupFile.Name)"
}
$expectedVersion = $Matches[1]
if ($setupFile.VersionInfo.ProductVersion -ne $expectedVersion) {
  throw "インストーラー名の版 $expectedVersion とファイルの詳細 $($setupFile.VersionInfo.ProductVersion) が違う"
}
$showedVersion = $false

# get-characterdesigner.ps1 が残す、CharacterDesigner を取れなかった理由の控え。写しと一緒に $Out へ写して artifact に入れる
$cdNote = Join-Path $env:TEMP 'AtelIer-get-characterdesigner.log'
function KeepNote { if (Test-Path $cdNote) { Copy-Item -Force $cdNote (Join-Path $Out 'get-characterdesigner.log') } }

function Shot([string] $name) {
  $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
  $bmp.Save((Join-Path $Out "$name.png"), [System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
}

$proc = Start-Process -FilePath $Setup -PassThru
$deadline = (Get-Date).AddSeconds($TimeoutSec)
$step = 0; $last = ''; $lastKey = ''; $lastAt = Get-Date; $stuckSince = $null
while (-not $proc.HasExited) {
  if ((Get-Date) -gt $deadline) {
    $now = @($A::RootElement.FindAll($T::Children, (New-Object System.Windows.Automation.PropertyCondition($A::ProcessIdProperty, $proc.Id))) |
      ForEach-Object { "$($_.Current.Name) | $([WinText]::Of([IntPtr]$_.Current.NativeWindowHandle))" }) -join ' || '
    "今の窓: $now" | Tee-Object -Append -FilePath $log
    Shot 'timeout'; KeepNote; $proc.Kill(); throw "Setup.exe が $TimeoutSec 秒で終わらない（最後の窓: $last。今の窓: $now）"
  }
  $cond = New-Object System.Windows.Automation.PropertyCondition($A::ProcessIdProperty, $proc.Id)
  $wins = $A::RootElement.FindAll($T::Children, $cond)
  foreach ($w in $wins) {
    $texts = [WinText]::Of([IntPtr]$w.Current.NativeWindowHandle)
    if ($texts.Length -gt 300) { $texts = $texts.Substring(0, 300) }
    $btnCond = New-Object System.Windows.Automation.PropertyCondition($A::AutomationIdProperty, '1')
    $btn = $w.FindFirst($T::Descendants, $btnCond)
    # 「インストールの中止」の画面: 次へ（番号 1）は押せず、キャンセル（番号 2）だけが押せるまま残る。押す物が無いので
    # 900 秒待って落ちていた。10 秒続いたら、窓の文（中止の理由）を出してすぐ落とす
    $cancel = $w.FindFirst($T::Descendants, (New-Object System.Windows.Automation.PropertyCondition($A::AutomationIdProperty, '2')))
    if ($btn -and -not $btn.Current.IsEnabled -and $cancel -and $cancel.Current.IsEnabled -and $step -ge 2) {
      if (-not $stuckSince) { $stuckSince = Get-Date }
      elseif (((Get-Date) - $stuckSince).TotalSeconds -gt 10) {
        "止まった窓: $($w.Current.Name) | $texts" | Tee-Object -Append -FilePath $log
        Shot 'aborted'; KeepNote; $proc.Kill()
        throw "Setup.exe が中止の画面で止まった（$texts）"
      }
      continue
    }
    $stuckSince = $null
    if (-not $btn) {
      # MB_OK だけの知らせの窓（「CharacterDesigner を取れませんでした」など）は、OK のボタンの番号が 1 ではなく 2（IDCANCEL）になる。
      # 番号 1 だけを探していたので押せず、インストールの途中のまま 900 秒待って落ちた（0.1.262 の fresh）。
      # ボタンが 1 つだけの窓は、利用者と同じにそのボタン（OK）を押す。NSIS の本体の窓は必ず番号 1 を持つので、ここには来ない
      $btnType = New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button)
      $all = @($w.FindAll($T::Descendants, $btnType))
      if ($all.Count -eq 1) { $btn = $all[0] }
    }
    if (-not $btn -or -not $btn.Current.IsEnabled) { continue }
    $sig = "$($w.Current.Name) | $texts | $($btn.Current.Name)"
    if ($sig.Contains("AtelIer v$expectedVersion")) { $showedVersion = $true }
    # 押したばかりの窓は、次の窓が出るのを待つ。見出しとボタンが同じ別の窓（続けて出る 2 つの知らせの窓）を同じ窓と取り違えて
    # 押さずに待ち続けたので、窓の番号も合わせて見分ける。押した合図が届かなかったときに備えて、同じ窓が 30 秒残っていたら押し直す
    # 窓の文は進み具合で変わるので、見分けには使わない（同じ窓を別の窓と見て二度押し、ページを飛ばさないため）
    $key = "$($w.Current.NativeWindowHandle) | $($w.Current.Name) | $($btn.Current.Name)"
    if ($key -eq $lastKey -and ((Get-Date) - $lastAt).TotalSeconds -lt 30) { continue }
    $step++
    "$step. $sig" | Tee-Object -Append -FilePath $log
    if ($sig.Contains('CharacterDesigner を取れませんでした') -or $sig.Contains('拡張だけの Setup がまだありません')) {
      # AtelIer だけを入れて先へ進む道は正しいが、CharacterDesigner が入らなかったことを Actions の画面に出す
      Write-Output "::warning::Setup.exe が CharacterDesigner を入れられなかった: $sig"
    }
    Shot ("{0:D2}" -f $step)
    # NSIS のボタンは UI Automation の Invoke を持たないことがあるので、Win32 の BM_CLICK を送る
    [W.U]::PostMessage([IntPtr]$btn.Current.NativeWindowHandle, 0x00F5, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null
    $last = $sig; $lastKey = $key; $lastAt = Get-Date
  }
  Start-Sleep -Milliseconds 700
}
"exit=$($proc.ExitCode) steps=$step" | Tee-Object -Append -FilePath $log
KeepNote
if ($proc.ExitCode -ne 0) { throw "Setup.exe の終わりの番号が $($proc.ExitCode)" }
if (-not $showedVersion) { throw "インストーラーの画面に版 $expectedVersion が表示されなかった" }
if ($step -lt 3) { throw "押した窓が $step 個しかない（コンポーネント・入れる場所・終わりを通っていない）" }

$dir = 'C:\Program Files\AtelIer'
$need = @("$dir\python\pythonw.exe", "$dir\atelier\app\main_window.py", "$dir\Uninstall.exe", "$dir\VERSION",
          'C:\ProgramData\Microsoft\Windows\Start Menu\Programs\AtelIer\AtelIer.lnk', 'C:\Users\Public\Desktop\AtelIer.lnk')
$miss = $need | Where-Object { -not (Test-Path $_) }
if ($miss) { throw "入っていない: $($miss -join ', ')" }
$ver = (Get-Content "$dir\VERSION" -Raw).Trim()
$reg = (Get-ItemProperty 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AtelIer').DisplayVersion
"版: $ver 登録: $reg" | Tee-Object -Append -FilePath $log
if ($ver -ne $expectedVersion) { throw "インストーラーの版 $expectedVersion と入った版 $ver が違う" }
if ($ver -ne $reg) { throw "入った版 $ver と登録の版 $reg が違う" }
$lnk = (New-Object -ComObject WScript.Shell).CreateShortcut('C:\Users\Public\Desktop\AtelIer.lnk')
"ショートカット: $($lnk.TargetPath) $($lnk.Arguments)" | Tee-Object -Append -FilePath $log
if ($lnk.TargetPath -ne "$dir\python\pythonw.exe") { throw "ショートカットの先が違う: $($lnk.TargetPath)" }

# 終わりの「起動する」（既定で付いている）で、アプリが動き出して落ちずにいるか
$app = $null
for ($i = 0; $i -lt 60 -and -not $app; $i++) {
  Start-Sleep 2
  $app = Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$dir\python\*" } | Select-Object -First 1
}
if (-not $app) { Shot 'no-app'; throw "終わりの「起動する」でアプリが動き出さない" }
Start-Sleep 20
if ($app.HasExited) { Shot 'app-exited'; throw "アプリが起動して 20 秒のうちに落ちた（番号 $($app.ExitCode)）" }
Shot 'app'
"起動: pid=$($app.Id) は 20 秒たっても動いている" | Tee-Object -Append -FilePath $log
