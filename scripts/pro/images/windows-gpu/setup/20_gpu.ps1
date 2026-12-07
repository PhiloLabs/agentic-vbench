# 20_gpu.ps1 [-Driver <NVIDIA driver installer: path|https URL> [-Sha256 <hex>]]
# The NVIDIA driver Resolve needs (GPU decode/render, a full-resolution desktop). Without -Driver an NVIDIA driver that is
# already installed is kept (a PC, or a cloud image that ships one). With -Driver that installer runs silently (-clean), e.g.
# your cloud's driver for its virtual-workstation GPU types; the caller reboots afterwards.
param([string]$Driver = '', [string]$Sha256 = '')
. "$PSScriptRoot\lib.ps1"
$have = Get-CimInstance Win32_VideoController | ? { $_.Name -match 'NVIDIA' }
$show = { (Get-CimInstance Win32_VideoController | % { $_.Name + ' ' + $_.DriverVersion }) -join '; ' }
if (-not $Driver) {
  if ($have) { "GPU-OK existing driver: $(& $show)"; exit 0 }
  throw "no NVIDIA driver found (adapters: $(& $show)). Install your GPU's NVIDIA driver, or pass -GpuDriver <installer> to setup.ps1"
}
# skip only when WE installed this same driver: a base image's own copy of the same version (other settings) gave a
# 1366x768 maximum desktop on Windows 10, a clean install of the same package gives 1920x1200
$mark = "$AV\gpu_driver.txt"
if ($have -and (Test-Path $mark) -and ((Get-Content $mark -Raw) -match [regex]::Escape($Driver))) { "GPU-OK already $(& $show)"; exit 0 }
$exe = if (Test-Path -LiteralPath $Driver) { $Driver } else {
  if (-not $Sha256) { throw '-GpuDriverSha256 is required for a downloaded driver' }
  Get-Pinned $Driver $Sha256.ToLower()
}
if ($Sha256 -and (Get-Sha256 $exe) -ne $Sha256.ToLower()) { throw "GPU driver sha256 mismatch: $exe" }
# NVIDIA packages forward their switches to the bundled setup.exe: -s silent, -noreboot (the build reboots), -clean
$p = Start-Process -FilePath $exe -ArgumentList '-s', '-noreboot', '-noeula', '-clean' -Wait -PassThru
"nvidia setup rc=$($p.ExitCode)"
if ($p.ExitCode -ne 0) { throw "NVIDIA driver setup exited $($p.ExitCode)" }
Set-Content $mark "$Driver clean install $(Get-Date -f s)" -Encoding ascii
"GPU-INSTALLED (reboot required) adapters: $(& $show)"
