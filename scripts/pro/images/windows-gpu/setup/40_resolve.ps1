# 40_resolve.ps1 -Installer <path|https URL|gs://...> [-Sha256 <hex>]
# DaVinci Resolve (free) from YOUR copy of Blackmagic Design's installer (get it with get_resolve.py, or download it from
# blackmagicdesign.com yourself). It is never bundled or redistributed. The SHA256 must match the pinned 21.0.3 build unless
# you pass -Sha256 for another build (then re-validate the tasks: docs/PRO_WINDOWS.md).
param([Parameter(Mandatory = $true)][string]$Installer, [string]$Sha256 = '')
. "$PSScriptRoot\lib.ps1"
$want = if ($Sha256) { $Sha256.ToLower() } else { $PINS.resolve.sha }
$exe = 'C:\Program Files\Blackmagic Design\DaVinci Resolve\Resolve.exe'
$have = if (Test-Path $exe) { (Get-Item $exe).VersionInfo.ProductVersion } else { '' }
if ($have) { "installed: $have" }
if ($Sha256 -or $have -ne $PINS.resolve.version) {   # missing, another build (e.g. a base image that ships one), or an explicit other installer
  $local = "$DL\DaVinci_Resolve_Windows.exe"
  if (Test-Path -LiteralPath $Installer) { $local = $Installer }
  elseif (-not ((Test-Path $local) -and (Get-Sha256 $local) -eq $want)) { Write-Output "fetching installer" ; Get-Url $Installer $local }
  $got = Get-Sha256 $local
  if ($got -ne $want) { throw "Resolve installer sha256 $got does not match the pinned $want" }
  # an older Resolve from the base image: the 21.0.3 installer exits 0 over it without upgrading, so remove it first
  $old = Get-ItemProperty HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\* -ea 0 | ? { $_.DisplayName -eq 'DaVinci Resolve' -and $_.PSChildName -match '^\{' }
  foreach ($o in $old) {
    "removing DaVinci Resolve $($o.DisplayVersion) ($($o.PSChildName))"
    $u = Start-Process msiexec.exe -ArgumentList '/x', $o.PSChildName, '/qn', '/norestart' -Wait -PassThru
    "msiexec /x rc=$($u.ExitCode)"
  }
  $p = Start-Process $local -ArgumentList '/i', '/q', '/noreboot' -Wait -PassThru
  "resolve installer rc=$($p.ExitCode)"
  if (-not (Test-Path $exe)) { throw "Resolve.exe missing after install" }
  $now = (Get-Item $exe).VersionInfo.ProductVersion
  if (-not $Sha256 -and $now -ne $PINS.resolve.version) { throw "Resolve is $now after install, want $($PINS.resolve.version)" }
}
$v = (Get-Item $exe).VersionInfo.ProductVersion
Set-Content "$AV\resolve_version.txt" "DaVinci Resolve $v (free)" -Encoding ascii
# no update check / online features from inside a run: outbound block for the Resolve binaries (local machine rule)
foreach ($b in @($exe) + @(Get-ChildItem 'C:\Program Files\Blackmagic Design\DaVinci Resolve' -Filter *.exe | % FullName)) {
  $n = 'avbp-resolve-out-' + [IO.Path]::GetFileNameWithoutExtension($b)
  if (-not (Get-NetFirewallRule -Name $n -ea 0)) { New-NetFirewallRule -Name $n -DisplayName $n -Direction Outbound -Program $b -Action Block | Out-Null }
}
"RESOLVE-OK $v"
