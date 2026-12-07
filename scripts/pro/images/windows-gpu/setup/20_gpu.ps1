# 20_gpu.ps1 -- NVIDIA GRID driver (needed for the vWS GPU types: full-resolution desktop + GPU decode/render in Resolve).
# Silent install; the caller reboots afterwards.
. "$PSScriptRoot\lib.ps1"
$have = Get-CimInstance Win32_VideoController | ? { $_.Name -match 'NVIDIA' }
# skip only when WE installed this driver: a base image's own copy of the same version (another project's settings) gave a
# 1366x768 maximum desktop on Windows 10, a clean install of the same package gives 1920x1200
if ((Test-Path "$AV\gpu_driver.txt") -and $have -and ($have.DriverVersion -replace '\.', '') -match '158216$') { "GPU-OK already $($have.Name) $($have.DriverVersion)"; exit 0 }
$exe = Get-Pinned $PINS.grid.url $PINS.grid.sha
# the NVIDIA package forwards its switches to the bundled setup.exe: -s silent, -noreboot (the build reboots), -clean
$p = Start-Process -FilePath $exe -ArgumentList '-s', '-noreboot', '-noeula', '-clean' -Wait -PassThru
"nvidia setup rc=$($p.ExitCode)"
if ($p.ExitCode -eq 0) { Set-Content "$AV\gpu_driver.txt" "582.16 clean install $(Get-Date -f s)" -Encoding ascii }
"GPU-INSTALLED (reboot required) adapters: $((Get-CimInstance Win32_VideoController | % { $_.Name + ' ' + $_.DriverVersion }) -join '; ')"
