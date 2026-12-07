# setup.ps1 [-Installer <DaVinci Resolve installer: path|https URL>] [-Sha256 <hex>]
#           [-GpuDriver <NVIDIA driver installer: path|https URL> [-GpuDriverSha256 <hex>]] [-From <step>] [-Chain]
# Runs the image setup steps (setup\*.ps1) on this Windows machine (any Windows 10/11 or Server 2022 with an NVIDIA GPU),
# elevated, after bootstrap.ps1. 20_gpu.ps1 keeps an NVIDIA driver that is already installed; -GpuDriver installs that one
# instead (e.g. your cloud's driver for its virtual-workstation GPUs).
#  -Chain (what the cloud image builders use): runs unattended as SYSTEM, reboots where a step needs it and continues by itself after the
#         reboot (startup task avbp-build-chain), logs to C:\avbp\runs\build.log, ends with C:\avbp\runs\BUILD-OK (or BUILD-FAIL)
#         and powers the machine off, so nothing depends on the machine that started it.
#  without -Chain: for a machine you prepared yourself; at a REBOOT it stops and tells you the -From to rerun with.
param([string]$Installer = '', [string]$Sha256 = '', [string]$GpuDriver = '', [string]$GpuDriverSha256 = '',
      [string]$From = '10_base.ps1', [switch]$Chain)
$ErrorActionPreference = 'Stop'
$steps = '10_base.ps1', '20_gpu.ps1', 'REBOOT', '30_tools.ps1', '40_resolve.ps1', '50_runtime.ps1', 'REBOOT', '60_firstrun.ps1', '70_sandbox.ps1', '90_verify.ps1'
$st = 'C:\avbp\build_state.json'; $log = 'C:\avbp\runs\build.log'
New-Item -ItemType Directory -Force C:\avbp\runs | Out-Null
if ($Chain) {
  if (Test-Path $st) { $s = Get-Content $st -Raw | ConvertFrom-Json; $From = $s.next; $Installer = $s.installer; $Sha256 = $s.sha256
                        $GpuDriver = "$($s.gpu_driver)"; $GpuDriverSha256 = "$($s.gpu_driver_sha256)" }
  Remove-Item C:\avbp\runs\BUILD-OK, C:\avbp\runs\BUILD-FAIL -ea 0
  Start-Transcript -Append -Path $log | Out-Null
}
function Serial($m) {   # progress on COM1: a cloud VM's serial console shows it, even after the VM powered off (no-op without COM1)
  for ($i = 0; $i -lt 5; $i++) { try { $p = New-Object System.IO.Ports.SerialPort COM1, 115200; $p.Open(); $p.WriteLine($m); $p.Close(); break } catch { Start-Sleep 2 } }
}
function Save-Next($next) {
  @{ next = $next; installer = $Installer; sha256 = $Sha256; gpu_driver = $GpuDriver; gpu_driver_sha256 = $GpuDriverSha256 } |
    ConvertTo-Json | Set-Content $st -Encoding ascii
}
$go = $false
try {
  for ($i = 0; $i -lt $steps.Count; $i++) {
    $s = $steps[$i]
    if ($s -eq $From) { $go = $true }
    if (-not $go) { continue }
    if ($s -eq 'REBOOT') {
      $next = $steps[$i + 1]
      if (-not $Chain) { "reboot now (Restart-Computer), then rerun with -From $next"; exit 0 }
      Save-Next $next
      $a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Chain"
      $t = New-ScheduledTaskTrigger -AtStartup; $t.Delay = 'PT90S'   # after the autologon session and its screen server are up
      Register-ScheduledTask -TaskName avbp-build-chain -Action $a -Trigger $t -User SYSTEM -RunLevel Highest -Force | Out-Null
      "$(Get-Date -f s) == REBOOT (continuing with $next)"; Serial "AVBP-BUILD-STEP reboot before $next"
      if ($Chain) { Stop-Transcript | Out-Null }
      Restart-Computer -Force; exit 0
    }
    "$(Get-Date -f s) == $s"; if ($Chain) { Serial "AVBP-BUILD-STEP $s" }
    if ($s -eq '40_resolve.ps1') {
      if (-not $Installer) { throw '-Installer is required for 40_resolve.ps1' }
      if ($Sha256) { & "$PSScriptRoot\setup\$s" -Installer $Installer -Sha256 $Sha256 } else { & "$PSScriptRoot\setup\$s" -Installer $Installer }
    } elseif ($s -eq '20_gpu.ps1') { & "$PSScriptRoot\setup\$s" -Driver $GpuDriver -Sha256 $GpuDriverSha256
    } else { & "$PSScriptRoot\setup\$s" }
  }
  "$(Get-Date -f s) SETUP-DONE"
  if ($Chain) {
    Unregister-ScheduledTask avbp-build-chain -Confirm:$false -ea 0; Remove-Item $st -ea 0
    Remove-Item C:\avbp\dl\* -Recurse -Force -ea 0   # installers (incl. your Resolve installer) never go into the image
    Set-Content C:\avbp\runs\BUILD-OK (Get-Date -f s); Serial 'AVBP-BUILD-OK'; Stop-Transcript | Out-Null; shutdown /s /t 150 /c 'avbp image build done'   # > 2 host polls, so the OK line is read before power-off
  }
} catch {
  "$(Get-Date -f s) FAILED: $_"
  if ($Chain) {
    Unregister-ScheduledTask avbp-build-chain -Confirm:$false -ea 0
    Set-Content C:\avbp\runs\BUILD-FAIL "$_"; Serial "AVBP-BUILD-FAIL $(("$_" -split "`n")[0])"; Stop-Transcript | Out-Null
    shutdown /s /t 1800 /c 'avbp image build FAILED (powers off in 30 min; read C:\avbp\runs\build.log)'
  }
  throw
}
