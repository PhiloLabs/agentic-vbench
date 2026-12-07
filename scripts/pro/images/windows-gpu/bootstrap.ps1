# bootstrap.ps1 [<ssh public key, or a .pub file>] -- first step on a Windows machine for the app tasks (run elevated; safe to
# run again, e.g. at every boot from a cloud VM's startup script).
# - OpenSSH server (key only) for the local admin account "avbp", with your public key.
# - On first run creates "avbp" (Administrators) with a random password that is never printed. setup\10_base.ps1 later
#   stores it as the LSA autologon secret so the desktop session starts unattended. Use a dedicated machine or VM.
# - Extends C: into free space at the end of the disk when possible.
# A cloud provider can set $PubKey before this script instead of passing the key (see scripts/pro/providers/).
$ErrorActionPreference = 'Continue'
$U = 'avbp'
if (-not (Get-Variable PubKey -ea 0) -or -not $PubKey) { $PubKey = if ($args.Count) { "$($args[0])" } else { '' } }
if ($PubKey -and (Test-Path -LiteralPath $PubKey -ea 0)) { $PubKey = Get-Content -Raw -LiteralPath $PubKey }
New-Item -ItemType Directory -Force C:\ProgramData\avbp | Out-Null
icacls C:\ProgramData\avbp /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
if (-not (Get-LocalUser $U -ea 0)) {
  Add-Type -AssemblyName System.Web
  $pw = [System.Web.Security.Membership]::GeneratePassword(32, 6)
  New-LocalUser $U -Password (ConvertTo-SecureString $pw -AsPlainText -Force) -PasswordNeverExpires -AccountNeverExpires -Description 'agentic-vbench-pro desktop user' | Out-Null
  Add-LocalGroupMember Administrators $U
  # handed to 10_base.ps1 once (SYSTEM/admins only), which moves it into the LSA secret and deletes this file
  Set-Content C:\ProgramData\avbp\first_pw.txt $pw -Encoding ascii -NoNewline
  icacls C:\ProgramData\avbp\first_pw.txt /inheritance:r /grant:r '*S-1-5-18:F' '*S-1-5-32-544:F' | Out-Null
  $pw = $null
  Write-Output 'AVBP user created'
}
if (-not (Get-Service sshd -ea 0)) {
  try { Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0 -ea Stop | Out-Null } catch { Write-Output "AVBP capability failed: $_" }
}
if (-not (Get-Service sshd -ea 0)) {
  [Net.ServicePointManager]::SecurityProtocol = 'Tls12'
  $z = "$env:TEMP\ossh.zip"
  Invoke-WebRequest https://github.com/PowerShell/Win32-OpenSSH/releases/latest/download/OpenSSH-Win64.zip -OutFile $z -UseBasicParsing
  Expand-Archive $z 'C:\Program Files' -Force
  & 'C:\Program Files\OpenSSH-Win64\install-sshd.ps1'
}
if ($PubKey) {
  Set-Content -Path C:\ProgramData\ssh\administrators_authorized_keys -Value $PubKey.Trim() -Encoding ascii
  icacls C:\ProgramData\ssh\administrators_authorized_keys /inheritance:r /grant '*S-1-5-32-544:F' /grant '*S-1-5-18:F' | Out-Null
}
$cfg = 'C:\ProgramData\ssh\sshd_config'
if (Test-Path $cfg) { (Get-Content $cfg) -replace '^#?PasswordAuthentication .*', 'PasswordAuthentication no' | Set-Content $cfg -Encoding ascii }
New-Item -Path HKLM:\SOFTWARE\OpenSSH -Force | Out-Null
New-ItemProperty -Path HKLM:\SOFTWARE\OpenSSH -Name DefaultShell -Value 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -PropertyType String -Force | Out-Null
Set-Service sshd -StartupType Automatic; Restart-Service sshd
if (-not (Get-NetFirewallRule -Name avbp-sshd -ea 0)) {
  New-NetFirewallRule -Name avbp-sshd -DisplayName 'avbp sshd' -Direction Inbound -Protocol TCP -LocalPort 22 -Action Allow | Out-Null
}
try {
  $mx = (Get-PartitionSupportedSize -DriveLetter C).SizeMax
  if ($mx -gt (Get-Partition -DriveLetter C).Size + 1GB) { Resize-Partition -DriveLetter C -Size $mx; Write-Output 'AVBP C: extended' }
} catch { Write-Output "AVBP resize: $_" }
Write-Output "AVBP sshd=$((Get-Service sshd).Status) C_free_GB=$([math]::Round((Get-PSDrive C).Free/1GB,1)) gpu=$((Get-CimInstance Win32_VideoController | % { $_.Name + ' ' + $_.DriverVersion }) -join '; ')"
