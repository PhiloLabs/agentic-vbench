# install_resolve.ps1 -Installer <path|https URL|gs://...> [-Sha256 <hex>]
# DaVinci Resolve (free) from the installer YOU downloaded from Blackmagic Design (get_resolve.py, or the website); it is never
# redistributed. Pinned to 21.0.3 build 7 (the build the tasks were calibrated on); another build needs -Sha256 and a re-check of
# the tasks. Same as setup\40_resolve.ps1.
param([Parameter(Mandatory = $true)][string]$Installer, [string]$Sha256 = '')
if ($Sha256) { & "$PSScriptRoot\setup\40_resolve.ps1" -Installer $Installer -Sha256 $Sha256 } else { & "$PSScriptRoot\setup\40_resolve.ps1" -Installer $Installer }
