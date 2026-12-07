# 50_runtime.ps1 -- task runtime (scripts/pro/avb_pro/apphost from this repo) into C:\avbp\runtime, the token-guarded screen server in the desktop
# session, display mode, and "RDP disconnect goes back to the console" (a disconnected RDP session would lock the desktop the
# screen server captures).
param([string]$Src = "$PSScriptRoot\..\..\..\avb_pro\apphost")
. "$PSScriptRoot\lib.ps1"
$U = Desktop-User
$R = "$AV\runtime"
New-Item -ItemType Directory -Force $R | Out-Null
robocopy (Resolve-Path $Src).Path "$R\apphost" /MIR /XD __pycache__ /XF *.pyc /NFL /NDL /NJH /NJS /NP | Out-Null
Set-Content "$R\VERSION" ((Get-Date -Format s) + ' ' + (Get-FileHash "$R\apphost\runtime.py").Hash.Substring(0, 12)) -Encoding ascii
# screen-server bearer token: SYSTEM, admins and the desktop user can read it; the sandboxed agent user cannot
$tok = 'C:\ProgramData\avbp\cu_token'
if (-not (Test-Path $tok)) { Set-Content $tok ([guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')) -Encoding ascii -NoNewline }
icacls $tok /inheritance:r /grant:r '*S-1-5-18:F' '*S-1-5-32-544:F' "*$(Sid-Of $U):R" | Out-Null
# screen server + display mode at every logon of the desktop user, non-elevated, in that session
$py = "$AV\venv\Scripts\python.exe"
$sv = @"
`$ErrorActionPreference = 'Continue'
& powershell -NoProfile -ExecutionPolicy Bypass -File '$R\apphost\set_res.ps1' 1920 1200 *> '$AV\runs\set_res.log'
while (`$true) {
  `$p = Start-Process -FilePath '$py' -ArgumentList '$R\apphost\cu_server.py','--port','5000' -WindowStyle Hidden -PassThru -RedirectStandardError '$AV\runs\cu_server.err'
  `$p.WaitForExit()
  Add-Content '$AV\runs\cu_server.restarts' "`$(Get-Date -f s) exit `$(`$p.ExitCode)"
  Start-Sleep 3
}
"@
Set-Content "$AV\cu_server_loop.ps1" $sv -Encoding UTF8
$a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File $AV\cu_server_loop.ps1"
$t = New-ScheduledTaskTrigger -AtLogOn -User "$env:COMPUTERNAME\$U"
$pr = New-ScheduledTaskPrincipal -UserId "$env:COMPUTERNAME\$U" -LogonType Interactive -RunLevel Limited
$s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName 'avbp-cu-server' -Action $a -Trigger $t -Principal $pr -Settings $s -Force | Out-Null
# RDP disconnect -> hand the session back to the console (as SYSTEM)
$rc = @'
foreach ($l in (query session 2>$null)) { if ($l -match '^\s*(\S+)?\s+avbp\s+(\d+)\s+Disc') { tscon $Matches[2] /dest:console } }
'@
Set-Content "$AV\rdp_to_console.ps1" $rc -Encoding ascii
$cls = Get-CimClass -Namespace Root/Microsoft/Windows/TaskScheduler -ClassName MSFT_TaskEventTrigger
$et = New-CimInstance -CimClass $cls -ClientOnly
$et.Subscription = '<QueryList><Query Id="0" Path="Microsoft-Windows-TerminalServices-LocalSessionManager/Operational"><Select Path="Microsoft-Windows-TerminalServices-LocalSessionManager/Operational">*[System[(EventID=24)]]</Select></Query></QueryList>'
$et.Enabled = $true
$a2 = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File $AV\rdp_to_console.ps1"
Register-ScheduledTask -TaskName 'avbp-rdp-to-console' -Action $a2 -Trigger $et -User 'SYSTEM' -RunLevel Highest -Force | Out-Null
"RUNTIME-OK $(Get-Content $R\VERSION)"
