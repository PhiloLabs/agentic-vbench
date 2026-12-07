# lib.ps1 -- pins and helpers shared by the setup steps (dot-sourced). Every download is checked against a pinned SHA256.
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = 'Tls12'
$ProgressPreference = 'SilentlyContinue'
$AV = 'C:\avbp'
$DL = "$AV\dl"
$PINS = @{
  # NVIDIA GRID (vWS) driver for T4/L4 virtual workstations, served by Google from a public bucket. 582.16 = vGPU 19.4,
  # the build the calibration runs used.
  grid      = @{ url = 'https://storage.googleapis.com/nvidia-drivers-us-public/GRID/vGPU19.4/582.16_grid_win10_win11_server2022_server2025_dch_64bit_international.exe'
                 sha = '23758d7365f3e421d481b5c40290f0cc6a1ff44dcf0f50add1d06761cf2a7ae8' }
  # python.org's NuGet build of 3.12.10: a self-contained folder (no installer, no registry), so it never collides with a
  # Python a base image already has
  python    = @{ url = 'https://www.nuget.org/api/v2/package/python/3.12.10'
                 sha = '0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8' }
  node      = @{ url = 'https://nodejs.org/dist/v24.22.3/node-v24.22.3-win-x64.zip'
                 sha = 'e612af99f626ab415ea225af6bce5c971feb448cb5cae250bb1c3fa50c5f7d9f' }
  git       = @{ url = 'https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/Git-2.56.1.2-64-bit.exe'
                 sha = '4666c08263a3d9e2b2631cc27a4b4b4fac67ce9815470b8fe10219dc09bd8b1f' }
  ffmpeg    = @{ url = 'https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip'
                 sha = 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd' }
  # DaVinci Resolve (free) 21.0.3 build 7 for Windows, as downloaded from Blackmagic Design by the user (never redistributed)
  resolve   = @{ sha = '9d766e30a6e170980f679053ac36321d933d423a7b967e905b40b2bb7ac5b548'; version = '21.0.3.7' }
  claude    = '2.1.325'
}

function Get-Sha256([string]$p) { (Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToLower() }

function Get-Pinned([string]$url, [string]$sha, [string]$name = '') {
  New-Item -ItemType Directory -Force $DL | Out-Null
  if (-not $name) { $name = [IO.Path]::GetFileName(([uri]$url).AbsolutePath) }
  $dst = Join-Path $DL $name
  if ((Test-Path $dst) -and (Get-Sha256 $dst) -eq $sha) { return $dst }
  Write-Output "download $url" | Out-Host
  $tmp = "$dst.part"
  for ($i = 1; $i -le 3; $i++) {
    try { (New-Object Net.WebClient).DownloadFile($url, $tmp); break } catch { if ($i -eq 3) { throw }; Start-Sleep 10 }
  }
  $got = Get-Sha256 $tmp
  if ($got -ne $sha) { Remove-Item $tmp -Force; throw "sha256 mismatch for ${name}: got $got want $sha" }
  Move-Item $tmp $dst -Force
  return $dst
}

function Desktop-User { 'avbp' }
function Sid-Of([string]$u) { (New-Object Security.Principal.NTAccount($u)).Translate([Security.Principal.SecurityIdentifier]).Value }

function Get-Url([string]$src, [string]$dst) {
  # http(s)://... or gs://bucket/object (gs uses the VM's service-account token from the metadata server)
  if ($src -match '^gs://([^/]+)/(.+)$') {
    $tok = (Invoke-RestMethod -Headers @{ 'Metadata-Flavor' = 'Google' } -Uri 'http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token').access_token
    $u = "https://storage.googleapis.com/download/storage/v1/b/$($Matches[1])/o/$([uri]::EscapeDataString($Matches[2]))?alt=media"
    $wc = New-Object Net.WebClient; $wc.Headers.Add('Authorization', "Bearer $tok"); $wc.DownloadFile($u, $dst); $tok = $null
  } else { (New-Object Net.WebClient).DownloadFile($src, $dst) }
}

function Invoke-AsSystem([string]$cmdline, [int]$timeoutSec = 7200) {
  # run a command line as SYSTEM (one-shot scheduled task) and wait for it; output goes to C:\ProgramData\avbp\last_system.txt
  $log = 'C:\ProgramData\avbp\last_system.txt'
  Set-Content 'C:\ProgramData\avbp\sys_req.cmd' "@$cmdline > `"$log`" 2>&1`r`n" -Encoding ascii
  schtasks /Create /F /TN avbp-system /TR 'C:\ProgramData\avbp\sys_req.cmd' /SC ONCE /SD 01/01/2030 /ST 00:00 /RU SYSTEM /RL HIGHEST | Out-Null
  schtasks /Run /TN avbp-system | Out-Null
  $t0 = Get-Date
  do { Start-Sleep 5; $st = (Get-ScheduledTask avbp-system).State } while ($st -eq 'Running' -and ((Get-Date) - $t0).TotalSeconds -lt $timeoutSec)
  Get-Content $log -ea 0
  if ($st -eq 'Running') {
    schtasks /End /TN avbp-system | Out-Null
    throw "SYSTEM task did not finish in $timeoutSec s: $cmdline"
  }
}

function Native {
  # Native <exe> <args...>: run a native program; its stderr is output, not an error record (Windows PowerShell 5.1 with
  # 'Stop' would abort on any warning a tool prints); throws on a non-zero exit code. Plain $args: no PowerShell parameter
  # binding, so switches like -m pass through untouched.
  $exe = $args[0]; $rest = @($args | Select-Object -Skip 1)
  $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
  try { $o = & $exe @rest 2>&1 | ForEach-Object { "$_" }; $rc = $LASTEXITCODE } finally { $ErrorActionPreference = $old }
  $o
  if ($rc -ne 0) { throw "$([IO.Path]::GetFileName($exe)) exited $rc" }
}
