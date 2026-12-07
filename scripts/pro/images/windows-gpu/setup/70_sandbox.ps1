# 70_sandbox.ps1 -- bake the agent sandbox into the image (apphost\sandbox\sandbox.ps1 -Mode setup -Scan, as SYSTEM).
# The writable-path scan takes 30-90 min on a fresh disk; it runs once here so each run only does the quick asserts.
. "$PSScriptRoot\lib.ps1"
$ak = "$AV\tools\accesschk"
if (-not (Test-Path "$ak\accesschk64.exe")) {
  New-Item -ItemType Directory -Force $ak | Out-Null
  Get-Url 'https://download.sysinternals.com/files/AccessChk.zip' "$DL\AccessChk.zip"
  Expand-Archive "$DL\AccessChk.zip" $ak -Force
}
$sig = Get-AuthenticodeSignature "$ak\accesschk64.exe"
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation') { throw "accesschk64.exe signature: $($sig.Status) $($sig.SignerCertificate.Subject)" }
$sbx = "$AV\runtime\apphost\sandbox\sandbox.ps1"
function Invoke-Sandbox([string]$sw, [int]$timeoutSec, [switch]$AllowFails) {
  # every pass answers with its own nonce: an answer left by an earlier pass (or a pass that timed out) never counts
  $n = [guid]::NewGuid().ToString('N')
  Remove-Item C:\ProgramData\avbp\sbx_resp.json -Force -ea 0
  Invoke-AsSystem "powershell -NoProfile -ExecutionPolicy Bypass -File `"$sbx`" -Mode setup $sw -Nonce $n" $timeoutSec | Select-Object -Last 3 | Out-Host
  $r = Get-Content C:\ProgramData\avbp\sbx_resp.json -Raw -ea 0 | ConvertFrom-Json
  if (-not $r -or $r.nonce -ne $n) { throw "sandbox setup $sw gave no answer of its own (timed out or crashed)" }
  if (-not $r.ok -and -not $AllowFails) { throw "sandbox setup $sw failed: $($r.fails -join ' | ')" }
  $r
}
# first pass: creates the agent user only. Its write checks fail on a fresh disk until the -Scan pass below closes the holes.
Invoke-Sandbox '-NoScan' 1800 -AllowFails | Out-Null
# first batch logon of the agent creates its profile (setup then hides it from the desktop user)
Add-Type -AssemblyName System.Web
$pw = [System.Web.Security.Membership]::GeneratePassword(40, 8)
Set-LocalUser avbpagent -Password (ConvertTo-SecureString $pw -AsPlainText -Force)
$a = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument '/c exit 0'
Register-ScheduledTask -TaskName avbp-agent-init -Action $a -User avbpagent -Password $pw -RunLevel Limited -Force | Out-Null
$pw = $null
Start-ScheduledTask avbp-agent-init
$sid = (Get-LocalUser avbpagent).SID.Value
for ($i = 0; $i -lt 36 -and -not (Get-CimInstance Win32_UserProfile | ? { $_.SID -eq $sid }); $i++) { Start-Sleep 5 }   # Windows 10 takes a while
Start-Sleep 10; Unregister-ScheduledTask avbp-agent-init -Confirm:$false
$r = Invoke-Sandbox '-Scan' 14400
"SANDBOX-OK $(($r.facts | ConvertTo-Json -Compress -Depth 4).Substring(0, [Math]::Min(600, ($r.facts | ConvertTo-Json -Compress -Depth 4).Length)))"
