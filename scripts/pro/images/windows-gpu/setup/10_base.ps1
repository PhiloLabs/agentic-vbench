# 10_base.ps1 -- desktop session that comes up by itself and stays unlocked (runs elevated over ssh as avbp).
#  * autologon of avbp; the password lives only in the LSA secret DefaultPassword (not in the registry in clear)
#  * UAC stays ON (the sandbox fails closed without it); apps are started non-elevated by the runtime
#  * no lock screen / screen saver / display sleep; Server Manager and first-logon noise off; Windows Update never reboots
$ErrorActionPreference = 'Stop'
$U = 'avbp'
Add-Type @'
using System; using System.Runtime.InteropServices;
public static class AvbpLsa {
  [StructLayout(LayoutKind.Sequential)] struct LSA_UNICODE_STRING { public ushort Length; public ushort MaximumLength; public IntPtr Buffer; }
  [StructLayout(LayoutKind.Sequential)] struct LSA_OBJECT_ATTRIBUTES { public int Length; public IntPtr RootDirectory; public IntPtr ObjectName; public int Attributes; public IntPtr SecurityDescriptor; public IntPtr SecurityQualityOfService; }
  [DllImport("advapi32.dll")] static extern uint LsaOpenPolicy(IntPtr sys, ref LSA_OBJECT_ATTRIBUTES oa, uint access, out IntPtr h);
  [DllImport("advapi32.dll")] static extern uint LsaStorePrivateData(IntPtr h, ref LSA_UNICODE_STRING key, ref LSA_UNICODE_STRING data);
  [DllImport("advapi32.dll")] static extern uint LsaClose(IntPtr h);
  [DllImport("advapi32.dll")] static extern int LsaNtStatusToWinError(uint s);
  static LSA_UNICODE_STRING S(string s) { var u = new LSA_UNICODE_STRING(); u.Buffer = Marshal.StringToHGlobalUni(s); u.Length = (ushort)(s.Length * 2); u.MaximumLength = (ushort)(s.Length * 2 + 2); return u; }
  public static int Store(string key, string val) {
    var oa = new LSA_OBJECT_ATTRIBUTES(); IntPtr h; uint r = LsaOpenPolicy(IntPtr.Zero, ref oa, 0x00000020 /*POLICY_CREATE_SECRET*/, out h);
    if (r != 0) return LsaNtStatusToWinError(r);
    var k = S(key); var d = S(val); r = LsaStorePrivateData(h, ref k, ref d); LsaClose(h);
    Marshal.FreeHGlobal(k.Buffer); Marshal.FreeHGlobal(d.Buffer); return LsaNtStatusToWinError(r); }
}
'@
$pf = 'C:\ProgramData\avbp\first_pw.txt'
$wl = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon'
if (Test-Path $pf) {
  $rc = [AvbpLsa]::Store('DefaultPassword', (Get-Content $pf -Raw).Trim())
  if ($rc -ne 0) { throw "LsaStorePrivateData failed $rc" }
  Remove-Item $pf -Force
}
# always ours, also over a base image that logged another user on automatically
Set-ItemProperty $wl AutoAdminLogon '1'; Set-ItemProperty $wl DefaultUserName $U; Set-ItemProperty $wl DefaultDomainName $env:COMPUTERNAME
Remove-ItemProperty $wl DefaultPassword -ea 0
Remove-ItemProperty $wl AutoLogonCount -ea 0
# UAC on, consent on the secure desktop (the screen server cannot see or click it there)
$pol = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System'
Set-ItemProperty $pol EnableLUA 1 -Type DWord; Set-ItemProperty $pol ConsentPromptBehaviorAdmin 5 -Type DWord; Set-ItemProperty $pol PromptOnSecureDesktop 1 -Type DWord
Set-ItemProperty $pol DisableCAD 1 -Type DWord
# no lock screen, no screen saver, no display/sleep timeouts
New-Item 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Personalization' -Force | Out-Null
Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Personalization' NoLockScreen 1 -Type DWord
New-Item 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Control Panel\Desktop' -Force | Out-Null
Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Control Panel\Desktop' ScreenSaveActive '0'
Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Control Panel\Desktop' ScreenSaverIsSecure '0'
powercfg /change monitor-timeout-ac 0; powercfg /change standby-timeout-ac 0; powercfg /change hibernate-timeout-ac 0
# Server SKUs: no Server Manager at logon, no IE ESC; client SKUs: no first-logon animation / OOBE privacy prompt
New-Item 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Server\ServerManager' -Force | Out-Null
Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Server\ServerManager' DoNotOpenAtLogon 1 -Type DWord
foreach ($k in 'HKLM:\SOFTWARE\Microsoft\Active Setup\Installed Components\{A509B1A7-37EF-4b3f-8CFC-4F3A74704073}',
               'HKLM:\SOFTWARE\Microsoft\Active Setup\Installed Components\{A509B1A8-37EF-4b3f-8CFC-4F3A74704073}') { if (Test-Path $k) { Set-ItemProperty $k IsInstalled 0 } }
Set-ItemProperty $pol EnableFirstLogonAnimation 0 -Type DWord
New-Item 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\OOBE' -Force | Out-Null
Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\OOBE' DisablePrivacyExperience 1 -Type DWord
# Windows Update: download/notify only, never reboot a logged-on session (a run must not be interrupted)
New-Item 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU' -Force | Out-Null
Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU' AUOptions 2 -Type DWord
Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU' NoAutoRebootWithLoggedOnUsers 1 -Type DWord
# notifications / toasts off for the desktop user (Default profile hive is loaded on first logon)
New-Item 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Explorer' -Force | Out-Null
Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Explorer' DisableNotificationCenter 1 -Type DWord
New-Item -ItemType Directory -Force C:\avbp, C:\avbp\dl, C:\avbp\tools, C:\avbp\runs, C:\avbp\tasks, C:\avbp\out | Out-Null
"BASE-OK autologon=$((Get-ItemProperty $wl).AutoAdminLogon) user=$((Get-ItemProperty $wl).DefaultUserName) uac=$((Get-ItemProperty $pol).EnableLUA)"
