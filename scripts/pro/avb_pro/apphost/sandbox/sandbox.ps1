# sandbox.ps1 -Mode setup|prerun|harvest|revert -- the agent sandbox for the Windows runner ("hybrid" mode: the agent gets a
# shell for INSPECTION; every edit, save, export and render happens in the app through the recorded computer tool).
# Runs as SYSTEM (runtime: sbx.py writes a one-shot SYSTEM task and waits for -Resp with the same -Nonce).
#   setup    idempotent. Agent user avbpagent (standard user, batch logon only; interactive, RDP and network logon denied).
#            Agent area C:\avbpa\w (agent Modify, desktop user DENIED, OWNER RIGHTS so the agent cannot re-ACL its own files).
#            C:\avbp: desktop user Modify; the agent RX only on tasks, out, tools, py312, agentbin. App install + ProgramData
#            (Resolve's scripting: fuscript, Fusion scripts) denied to the agent. WFP: internet allowed; loopback (screen
#            server), metadata server, private ranges blocked. Writable-path scan (accesschk as the agent + BATCH + LOCAL) and
#            deny-write ACEs until no agent-writable path is left outside its area (-Scan; slow, run once at image build).
#            UAC must be on and prompt on the secure desktop, or setup fails closed.
#   prerun   per run: fresh C:\avbpa\w\<Jid>; leftover agent processes killed; the app's token must be non-elevated;
#            harness staging folders hidden; quick asserts (fail closed).
#   harvest  per run: copy the agent's work folder (files < 20 MB) to <Out>\agent_work + a listing; stop agent processes.
#   revert   filters and firewall rules off (users and ACLs stay).
param([string]$Mode = 'setup', [string]$Jid = '', [string]$Out = '', [string]$Desktop = 'avbp', [string]$Resp = 'C:\ProgramData\avbp\sbx_resp.json',
      [string]$Nonce = '', [switch]$Scan, [switch]$NoScan, [string]$AppPattern = 'Resolve|Adobe Premiere Pro')
$ErrorActionPreference = 'Continue'
$A = 'avbpagent'; $AV = 'C:\avbp'; $AH = 'C:\avbpa'; $PD = 'C:\ProgramData\avbp'; $HERE = $PSScriptRoot
$facts = [ordered]@{ mode = $Mode; t = (Get-Date -f s) }; $fails = New-Object System.Collections.ArrayList
# C:\avbp may be a junction to a data disk (base images whose C: cannot grow): ACLs go on the real folder
$AVT = $AV; $li = Get-Item $AV -ea 0; if ($li -and $li.LinkType) { $AVT = @($li.Target)[0] }
function Fail($m) { [void]$fails.Add($m) }
function Done {
  $o = [ordered]@{ nonce = $Nonce; ok = ($fails.Count -eq 0); fails = @($fails); facts = $facts }
  $o | ConvertTo-Json -Depth 6 | Set-Content -Path $Resp -Encoding UTF8
  if ($fails.Count -eq 0) { "SBX-OK $Mode" } else { "SBX-FAIL $Mode :: " + ($fails -join ' | ') }
  exit 0
}
New-Item -ItemType Directory -Force $PD | Out-Null
$DSID = (New-Object Security.Principal.NTAccount($Desktop)).Translate([Security.Principal.SecurityIdentifier]).Value
$facts.desktop = $Desktop

Add-Type -ErrorAction SilentlyContinue @"
using System; using System.Runtime.InteropServices;
public class AvbpTok {
  [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint a, bool i, int p);
  [DllImport("advapi32.dll", SetLastError=true)] static extern bool OpenProcessToken(IntPtr h, uint a, out IntPtr t);
  [DllImport("advapi32.dll", SetLastError=true)] static extern bool GetTokenInformation(IntPtr t, int c, out int v, int l, out int r);
  [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
  public static int Elevated(int pid) { IntPtr p = OpenProcess(0x1000, false, pid); if (p == IntPtr.Zero) return -1;
    IntPtr t; if (!OpenProcessToken(p, 8, out t)) { CloseHandle(p); return -2; } int e, r; bool ok = GetTokenInformation(t, 20, out e, 4, out r);
    CloseHandle(t); CloseHandle(p); return ok ? e : -3; }
}
"@

function Add-Right([string]$right, [string]$sid) {
  $f = "$PD\sp_$right.inf"; secedit /export /cfg $f /areas USER_RIGHTS | Out-Null
  $c = Get-Content $f; $hit = $false
  $c = foreach ($l in $c) { if ($l -match "^$right\s*=") { $hit = $true; if ($l -notmatch [regex]::Escape($sid)) { "$l,*$sid" } else { $l } } else { $l } }
  if (-not $hit) { $c = foreach ($l in $c) { $l; if ($l -match '^\[Privilege Rights\]') { "$right = *$sid" } } }
  Set-Content "$f.new" $c -Encoding Unicode
  secedit /configure /db "$PD\sp.sdb" /cfg "$f.new" /areas USER_RIGHTS | Out-Null
  secedit /export /cfg $f /areas USER_RIGHTS | Out-Null
  return [bool](Select-String -Path $f -Pattern "^$right\s*=.*($([regex]::Escape($sid))|\b$A\b)" -Quiet)
}
function Has-Deny([string]$p, [string]$sid) {
  return [bool]((Get-Acl -LiteralPath $p -ea 0).Access | ? { -not $_.IsInherited -and $_.AccessControlType -eq 'Deny' -and
    $(try { $_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -eq $sid } catch { $false }) })
}
function Agent-Sid { (Get-LocalUser $A -ea 0).SID.Value }
function Agent-Can-Write([string]$p) {
  # the agent account (accesschk applies its deny ACEs) + the logon-type groups BATCH / LOCAL that its batch-logon token carries;
  # a group hit counts only when no deny ACE for the agent is on the object
  $who = @($A)
  $dn = (Get-Acl -LiteralPath $p -ea 0).Access | ? { $_.AccessControlType -eq 'Deny' -and "$($_.FileSystemRights)" -match 'Write|Modify|FullControl|CreateFiles|AppendData' -and
          $(try { $_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -eq $S } catch { $false }) }
  if (-not $dn) { $who += 'NT AUTHORITY\BATCH', 'LOCAL' }
  $v = ($who | % { & "$AV\tools\accesschk\accesschk64.exe" -accepteula -nobanner -v -w -d -u $_ $p 2>$null }) -join ' '
  $dir = Test-Path -LiteralPath $p -PathType Container
  $rx = 'FILE_ADD_FILE|FILE_ADD_SUBDIRECTORY|FILE_WRITE_DATA|FILE_APPEND_DATA|WRITE_DAC|WRITE_OWNER|FILE_ALL_ACCESS' +
        $(if ($p -match '^[A-Z]:\\?$') { '' } else { '|\bDELETE\b' }) + $(if ($dir) { '|FILE_DELETE_CHILD' } else { '' })
  return [bool]($v -match $rx)
}
function Kill-Agent {
  $n = 0
  foreach ($p in (Get-CimInstance Win32_Process)) {
    $o = $null; try { $o = Invoke-CimMethod -InputObject $p -MethodName GetOwner -ea 0 } catch {}
    if ($o -and $o.User -eq $A) { Stop-Process -Id $p.ProcessId -Force -ea 0; $n++ }
  }
  return $n
}

if ($Mode -eq 'setup') {
  $pol = Get-ItemProperty HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System
  $facts.uac = "lua=$($pol.EnableLUA) secure=$($pol.PromptOnSecureDesktop) consent=$($pol.ConsentPromptBehaviorAdmin)"
  if ($pol.EnableLUA -ne 1) { Fail 'UAC off: the app would run with a full admin token' }
  if ($pol.PromptOnSecureDesktop -eq 0) { Fail 'UAC prompt not on the secure desktop' }
  if ($pol.ConsentPromptBehaviorAdmin -eq 0) { Fail 'UAC elevates admins without a prompt' }
  if (-not (Get-LocalUser $A -ea 0)) {
    Add-Type -AssemblyName System.Web
    $pw = ConvertTo-SecureString ([System.Web.Security.Membership]::GeneratePassword(40, 8)) -AsPlainText -Force
    New-LocalUser $A -Password $pw -PasswordNeverExpires -UserMayNotChangePassword -Description 'agentic-vbench-pro sandboxed agent' | Out-Null
  }
  $S = Agent-Sid; $facts.agent_sid = $S
  foreach ($g in (Get-LocalGroup)) {
    if ($g.Name -ne 'Users' -and (Get-LocalGroupMember $g.Name -ea 0 | ? { $_.SID.Value -eq $S })) { Remove-LocalGroupMember $g.Name $A -ea 0 }
  }
  if (@(Get-LocalGroupMember Administrators -ea 0 | ? { $_.SID.Value -eq $S }).Count) { Fail 'agent user is an administrator' }
  $r = [ordered]@{}
  foreach ($rt in 'SeBatchLogonRight', 'SeDenyInteractiveLogonRight', 'SeDenyRemoteInteractiveLogonRight', 'SeDenyNetworkLogonRight') { $r[$rt] = Add-Right $rt $S }
  $facts.rights = $r
  if ($r.Values -contains $false) { Fail "user rights not applied" }
  # secondary logon off: nothing may start a process as another user from the agent's session
  Set-Service seclogon -StartupType Disabled -ea 0; Stop-Service seclogon -Force -ea 0
  # agent-side binaries (relay, wrapper, helper verbs) in agentbin; ffmpeg/ffprobe for inspection
  New-Item -ItemType Directory -Force "$AV\agentbin" | Out-Null
  foreach ($f in 'wrap.py', 'relay.py', 'helper.py', 'avbp-shot.cmd', 'avbp-relaunch.cmd', 'avbp-shot', 'avbp-relaunch') {
    if (Test-Path "$HERE\$f") { Copy-Item "$HERE\$f" "$AV\agentbin\$f" -Force } }
  foreach ($f in 'ffmpeg.exe', 'ffprobe.exe') { if (Test-Path "$AV\tools\ffmpeg\bin\$f") { Copy-Item "$AV\tools\ffmpeg\bin\$f" "$AV\agentbin\$f" -Force } }
  # C:\avbp: SYSTEM/admins full, desktop Modify, agent: list root only; RX on the folders it may read
  $facts.avbp_root = $AVT
  icacls $AVT /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' "*${DSID}:(OI)(CI)M" "*${S}:RX" | Out-Null
  foreach ($d in 'tasks', 'out', 'tools', 'py312', 'agentbin') { New-Item -ItemType Directory -Force "$AVT\$d" | Out-Null; icacls "$AVT\$d" /grant "*${S}:(OI)(CI)RX" | Out-Null }
  foreach ($d in "$AVT\tools\accesschk") { if (Test-Path $d) { icacls $d /deny "*${S}:(OI)(CI)(RX)" | Out-Null } }
  # agent area
  New-Item -ItemType Directory -Force $AH, "$AH\run", "$AH\w" | Out-Null
  icacls $AH /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' "*${S}:RX" "*${DSID}:RX" | Out-Null
  icacls "$AH\run" /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' "*${S}:(OI)(CI)RX" | Out-Null
  icacls "$AH\w" /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' "*${S}:(OI)(CI)M" '*S-1-3-4:(OI)(CI)M' | Out-Null
  if (-not (Has-Deny "$AH\w" $DSID)) { icacls "$AH\w" /deny "*${DSID}:(OI)(CI)F" | Out-Null }
  $prof = (Get-CimInstance Win32_UserProfile | ? { $_.SID -eq $S }).LocalPath
  $facts.agent_profile = $prof
  if ($prof -and (Test-Path $prof)) {
    icacls $prof /remove:d "*$S" /T /C /Q 2>&1 | Out-Null          # an earlier scan must never have locked the agent out of its profile
    icacls $prof /grant "*${S}:(OI)(CI)F" | Out-Null
    if (-not (Has-Deny $prof $DSID)) { icacls $prof /deny "*${DSID}:(OI)(CI)F" | Out-Null }
  }
  # app installs and their machine-wide script folders out of the agent's reach
  foreach ($d in 'C:\Program Files\Blackmagic Design', 'C:\ProgramData\Blackmagic Design', 'C:\Program Files\Adobe', 'C:\Program Files\Common Files\Adobe') {
    if ((Test-Path $d) -and -not (Has-Deny $d $S)) { icacls $d /deny "*${S}:(OI)(CI)(RX)" | Out-Null } }
  # network: WFP filters for the agent SID (loopback included), plus Windows Firewall rules for metadata and IPv6
  $ext = ''; try { $ext = (Invoke-RestMethod -Headers @{ 'Metadata-Flavor' = 'Google' } -TimeoutSec 5 -Uri 'http://169.254.169.254/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip').ToString().Trim() } catch {}
  $xb = @(); if ($ext -match '^\d+\.\d+\.\d+\.\d+$') { $xb += "$ext/32" }
  $facts.external_ip_blocked = $ext
  $dns = @(Get-DnsClientServerAddress -AddressFamily IPv4 -ea 0 | % ServerAddresses | ? { $_ -match '^\d+\.\d+\.\d+\.\d+$' } | Sort-Object -Unique | % { "${_}:53" })
  $facts.dns_permitted = $dns -join ','
  $w = & "$HERE\wfp.ps1" -Action add -User $A -Net internet -ExtraBlock $xb -Permit $dns -LoopEphemeral $false 2>&1 | Out-String
  $wl = & "$HERE\wfp.ps1" -Action list 2>&1 | Out-String
  $facts.wfp_filters = ([regex]::Matches($wl, 'present ')).Count
  if ($facts.wfp_filters -lt 9) { Fail "WFP filters missing ($($facts.wfp_filters)): $($w.Trim())" }
  $sddl = "D:(A;;CC;;;$S)"
  Remove-NetFirewallRule -Name avbp-agent-md, avbp-agent-v6 -ea 0
  New-NetFirewallRule -Name avbp-agent-md -DisplayName 'avbp sandbox: agent no metadata/link-local' -Direction Outbound -Action Block -LocalUser $sddl -RemoteAddress '169.254.0.0/16' -Profile Any | Out-Null
  New-NetFirewallRule -Name avbp-agent-v6 -DisplayName 'avbp sandbox: agent no IPv6' -Direction Outbound -Action Block -LocalUser $sddl -RemoteAddress '::-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff' -Profile Any | Out-Null
  if (-not (Test-Path "$AV\py312\Lib\site-packages\pip")) { & "$AV\py312\python.exe" -m ensurepip --default-pip 2>&1 | Out-Null }
  $facts.agent_pip = Test-Path "$AV\py312\Lib\site-packages\pip"
  # screen server must refuse requests without the token
  $st = 0; try { Invoke-WebRequest -Uri http://127.0.0.1:5000/cmd -Method POST -Body '{"command":"get_screen_size","params":{}}' -ContentType 'application/json' -UseBasicParsing -TimeoutSec 20 | Out-Null; $st = 200 } catch { $st = [int]$_.Exception.Response.StatusCode }
  $facts.cu_unauth_status = $st
  if ($st -ne 401) { Fail "screen server answers without the token (HTTP $st)" }
  # drive roots: no new top-level folders/files for the agent ("this folder only")
  $roots = @(Get-PSDrive -PSProvider FileSystem | ? { $_.Free -ne $null -and $_.Root -match '^[A-Z]:\\$' } | % Root)
  foreach ($d in $roots) { if (-not (Has-Deny $d $S)) { icacls $d /deny "*${S}:(AD,WD,WA,WEA)" | Out-Null } }
  $scanf = "$PD\writable_full.txt"
  if (-not $NoScan -and ($Scan -or -not (Test-Path $scanf))) {
    if (-not (Test-Path "$AV\tools\accesschk\accesschk64.exe")) { Fail 'accesschk64.exe missing (setup\70_sandbox.ps1 installs it)' ; Done }
    for ($pass = 1; $pass -le 7; $pass++) {
      $raw = "$PD\scan_raw.txt"
      ($roots | % { $d = $_; foreach ($who in @($A, 'NT AUTHORITY\BATCH', 'LOCAL')) { & "$AV\tools\accesschk\accesschk64.exe" -accepteula -nobanner -w -s -u $who $d 2>$null } }) | Set-Content $raw -Encoding UTF8
      # the agent's own profile is its to write, whether or not Windows has registered it yet
      $o = & "$AV\py312\python.exe" "$HERE\holes.py" $raw "$AH\w" "C:\Users\$A" @($prof | ? { $_ })
      $hdr = $o | Select-Object -First 1; $top = @($o | Select-Object -Skip 1 | ? { Agent-Can-Write $_ })
      $facts["scan_pass$pass"] = "$hdr real=$($top.Count)"
      if ($top.Count -eq 0 -or $pass -eq 7) { break }
      foreach ($h in $top) {
        if (Has-Deny $h $S) { Add-Content "$PD\closed_holes.txt" "$(Get-Date -f s) STILL-WRITABLE-WITH-DENY $h"; continue }
        $perm = if (Test-Path -LiteralPath $h -PathType Container) { '(OI)(CI)(W,D,DC,WDAC,WO)' } else { '(W,D,WDAC,WO)' }
        icacls $h /deny "*${S}:$perm" 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) {
          $own = (Get-Acl -LiteralPath $h).Owner
          takeown /F $h /A 2>&1 | Out-Null; icacls $h /deny "*${S}:$perm" 2>&1 | Out-Null
          if ($own) { icacls $h /setowner $own 2>&1 | Out-Null }
        }
        Add-Content "$PD\closed_holes.txt" "$(Get-Date -f s) $h"
      }
    }
    Copy-Item $raw $scanf -Force
    if ($top.Count -gt 0) { Fail "agent-writable paths outside the agent area remain: $(($top | Select-Object -First 5) -join '; ')" }
  }
  $facts.closed_holes = if (Test-Path "$PD\closed_holes.txt") { (Get-Content "$PD\closed_holes.txt").Count } else { 0 }
  $q = @{}
  foreach ($p in "$AVT\out", "$AVT\tasks", "$AVT\runtime", 'C:\Users\Public', 'C:\ProgramData', 'C:\Windows\Temp', 'C:\') {
    if (-not (Test-Path $p)) { continue }
    $q[$p] = if (Agent-Can-Write $p) { 'WRITABLE' } else { 'no-write' }
    if ($q[$p] -eq 'WRITABLE') { Fail "agent can write $p" }
  }
  $facts.agent_write_quick = $q
  Done
}

if ($Mode -eq 'prerun') {
  $S = Agent-Sid
  if (-not $S) { Fail 'agent user missing (run setup)'; Done }
  $facts.killed_leftover_agent_procs = Kill-Agent
  # agent-side helpers from this runtime (a runtime update must not leave stale copies in agentbin)
  foreach ($f in 'wrap.py', 'relay.py', 'helper.py', 'avbp-shot.cmd', 'avbp-relaunch.cmd', 'avbp-shot', 'avbp-relaunch') {
    if (Test-Path "$HERE\$f") { Copy-Item "$HERE\$f" "$AV\agentbin\$f" -Force } }
  Get-ChildItem "$AH\w" -Directory -ea 0 | ? { $_.Name -ne $Jid } | % { Remove-Item -LiteralPath $_.FullName -Recurse -Force -ea 0 }
  Get-ChildItem "$AH\run" -ea 0 | % { Remove-Item -LiteralPath $_.FullName -Recurse -Force -ea 0 }
  New-Item -ItemType Directory -Force "$AH\w\$Jid", "$AH\w\$Jid\work", "$AH\w\$Jid\tmp", "$AH\w\$Jid\home" | Out-Null
  $ap = (Get-CimInstance Win32_UserProfile | ? { $_.SID -eq $S }).LocalPath
  if ($ap -and (Test-Path "$ap\AppData\Local\avbpa")) { Remove-Item "$ap\AppData\Local\avbpa\*" -Recurse -Force -ea 0 }
  $facts.work = "$AH\w\$Jid\work"
  # harness staging inside the task folder (starter projects, task metadata) is not task material
  $hid = @()
  foreach ($f in (Get-ChildItem "$AV\tasks" -Recurse -Filter '.avbp_hidden' -ea 0)) {
    foreach ($rel in (Get-Content $f.FullName)) { $p = Join-Path $f.DirectoryName $rel; if (Test-Path $p) { $hid += $p; if (-not (Has-Deny $p $S)) { icacls $p /deny "*${S}:(OI)(CI)(RX)" | Out-Null } } }
  }
  $facts.hidden = $hid -join ','
  $lua = (Get-ItemProperty HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System).EnableLUA
  if ($lua -ne 1) { Fail "UAC off" }
  $app = Get-Process | ? { $_.ProcessName -match "^($AppPattern)$" } | Select-Object -First 1
  if ($app) { $e = [AvbpTok]::Elevated($app.Id); $facts.app_elevated = $e; if ($e -ne 0) { Fail "$($app.ProcessName) runs elevated=$e (must be the filtered token)" } }
  else { $facts.app_elevated = 'not running' }
  if (Agent-Can-Write "$AVT\out") { Fail "agent can write $AVT\out" }
  $wl = & "$HERE\wfp.ps1" -Action list 2>&1 | Out-String; $facts.wfp_filters = ([regex]::Matches($wl, 'present ')).Count
  if ($facts.wfp_filters -lt 9 -or $wl -notmatch '127\.0\.0\.0/8' -or $wl -notmatch '169\.254\.0\.0/16') { Fail "WFP agent filters missing ($($facts.wfp_filters))" }
  Done
}

if ($Mode -eq 'harvest') {
  $facts.killed_agent_procs = Kill-Agent
  $src = "$AH\w\$Jid"
  if ((Test-Path $src) -and $Out) {
    New-Item -ItemType Directory -Force "$Out\agent_work" | Out-Null
    robocopy $src "$Out\agent_work" /E /MAX:20000000 /XD node_modules /R:0 /W:0 /NFL /NDL /NJH /NJS /NP | Out-Null
    Get-ChildItem $src -Recurse -Force -File -ea 0 | % { "{0}`t{1}`t{2:s}" -f $_.FullName.Substring($src.Length), $_.Length, $_.LastWriteTime } | Set-Content "$Out\agent_work_listing.txt" -Encoding UTF8
    $facts.files = (Get-Content "$Out\agent_work_listing.txt" -ea 0).Count
  }
  Done
}

if ($Mode -eq 'revert') {
  Remove-NetFirewallRule -Name avbp-agent-md, avbp-agent-v6 -ea 0
  $facts.wfp_remove = (& "$HERE\wfp.ps1" -Action remove 2>&1 | Out-String).Trim()
  Done
}
Fail "unknown mode $Mode"; Done
