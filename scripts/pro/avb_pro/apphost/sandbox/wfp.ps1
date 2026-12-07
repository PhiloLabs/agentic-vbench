# wfp.ps1 -Action add|remove|list [-User avbpagent] [-Net internet|closed] [-ExtraBlock 34.1.2.3/32,...] [-Permit ip:port,...]
# Persistent WFP filters (the engine under Windows Firewall) for the sandboxed agent user only. Windows Firewall rules do not
# apply to loopback, so the screen server (:5000, whose API includes a shell) would stay reachable; these filters (own sublayer,
# ALE_AUTH_CONNECT v4/v6, condition ALE_USER_ID = the agent SID) decide every outbound connect of the agent user:
#   -Net internet (default): block loopback 127/8, link-local 169.254/16 (cloud metadata server), the private ranges 10/8,
#     172.16/12, 192.168/16, CGNAT 100.64/10, 0/8, 224/3 and -ExtraBlock (e.g. the VM's own external IP); everything else (public
#     internet: model APIs, PyPI, Hugging Face) is allowed. IPv6: all blocked.
#     -Permit ip:port (weight 15) re-opens single endpoints inside those ranges (e.g. the VM's DNS server :53).
#     -LoopEphemeral $true permits 127/8 ports >= 49152 (the agent's own socket pairs); default in sandbox.ps1: off.
#   -Net closed: block every other v4 connect too.
# The highest-weight matching filter in the sublayer decides. Fixed GUIDs, so -Action remove undoes everything.
param([ValidateSet('add','remove','list')][string]$Action = 'list', [string]$User = 'avbpagent', [int[]]$LoopPorts = @(),
      [string]$Proxy = '', [ValidateSet('internet','closed')][string]$Net = 'internet', [string[]]$ExtraBlock = @(),
      [bool]$LoopEphemeral = $true, [int[]]$LoopBlockPorts = @(), [string[]]$Permit = @())
$ErrorActionPreference = 'Stop'
if (-not ('AvbpWfp' -as [type])) {
Add-Type @'
using System; using System.Runtime.InteropServices; using System.Collections.Generic;
public static class AvbpWfp {
  [DllImport("fwpuclnt.dll")] static extern uint FwpmEngineOpen0(IntPtr server, uint authn, IntPtr ident, IntPtr session, out IntPtr h);
  [DllImport("fwpuclnt.dll")] static extern uint FwpmEngineClose0(IntPtr h);
  [DllImport("fwpuclnt.dll")] static extern uint FwpmSubLayerAdd0(IntPtr h, IntPtr sl, IntPtr sd);
  [DllImport("fwpuclnt.dll")] static extern uint FwpmSubLayerDeleteByKey0(IntPtr h, ref Guid k);
  [DllImport("fwpuclnt.dll")] static extern uint FwpmFilterAdd0(IntPtr h, IntPtr f, IntPtr sd, out ulong id);
  [DllImport("fwpuclnt.dll")] static extern uint FwpmFilterDeleteByKey0(IntPtr h, ref Guid k);
  [DllImport("fwpuclnt.dll")] static extern uint FwpmFilterGetByKey0(IntPtr h, ref Guid k, out IntPtr f);
  [DllImport("fwpuclnt.dll")] static extern void FwpmFreeMemory0(ref IntPtr p);
  [DllImport("fwpuclnt.dll")] static extern uint FwpmTransactionBegin0(IntPtr h, uint flags);
  [DllImport("fwpuclnt.dll")] static extern uint FwpmTransactionCommit0(IntPtr h);
  [DllImport("fwpuclnt.dll")] static extern uint FwpmTransactionAbort0(IntPtr h);
  [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)] static extern bool ConvertStringSecurityDescriptorToSecurityDescriptorW(string s, uint rev, out IntPtr sd, out uint len);
  public static readonly Guid SUB = new Guid("4a5b6c00-3e2f-4c1d-8b7a-0000000000a0");
  public static readonly Guid CONN4 = new Guid("c38d57d1-05a7-4c33-904f-7fbceee60e82");
  public static readonly Guid CONN6 = new Guid("4a72393b-319f-44bc-84c3-ba54dcb3b6b4");
  static readonly Guid C_USER = new Guid("af043a0a-b34d-4f86-979c-c90371af6e66");
  static readonly Guid C_RADDR = new Guid("b235ae9a-1d64-49b8-a44c-5ff3d9095045");
  static readonly Guid C_RPORT = new Guid("c35a604d-d22b-4e1a-91b4-68f674ee674b");
  public static Guid Fk(int i) { return new Guid("4a5b6c00-3e2f-4c1d-8b7a-0000000000" + (0xb0 + i).ToString("x2")); }
  static List<IntPtr> mem = new List<IntPtr>();
  static IntPtr A(int n) { IntPtr p = Marshal.AllocHGlobal(n); for (int i = 0; i < n; i++) Marshal.WriteByte(p, i, 0); mem.Add(p); return p; }
  static IntPtr Str(string s) { IntPtr p = Marshal.StringToHGlobalUni(s); mem.Add(p); return p; }
  static void G(IntPtr p, int off, Guid g) { byte[] b = g.ToByteArray(); Marshal.Copy(b, 0, new IntPtr(p.ToInt64() + off), 16); }
  static void Chk(uint r, string what) { if (r != 0) throw new Exception(what + " failed 0x" + r.ToString("x8")); }
  static IntPtr Open() { IntPtr h; Chk(FwpmEngineOpen0(IntPtr.Zero, 10, IntPtr.Zero, IntPtr.Zero, out h), "FwpmEngineOpen0"); return h; }
  // FWPM_FILTER_CONDITION0 (x64) = 40 bytes: GUID fieldKey @0, UINT32 matchType @16, FWP_CONDITION_VALUE0 {UINT32 type @24, union @32}
  static void Cond(IntPtr arr, int i, Guid field, uint type, long val) { CondM(arr, i, field, 0 /*FWP_MATCH_EQUAL*/, type, val); }
  static void CondM(IntPtr arr, int i, Guid field, int match, uint type, long val) { IntPtr c = new IntPtr(arr.ToInt64() + i * 40); G(c, 0, field); Marshal.WriteInt32(c, 16, match); Marshal.WriteInt32(c, 24, (int)type); Marshal.WriteInt64(c, 32, val); }
  static IntPtr UserSdBlob(string sid) {
    IntPtr sd; uint len; if (!ConvertStringSecurityDescriptorToSecurityDescriptorW("D:(A;;CC;;;" + sid + ")", 1, out sd, out len)) throw new Exception("SDDL " + Marshal.GetLastWin32Error());
    mem.Add(sd); IntPtr blob = A(16); Marshal.WriteInt32(blob, 0, (int)len); Marshal.WriteIntPtr(blob, 8, sd); return blob; }
  // FWPM_FILTER0 (x64) = 200 bytes: key@0 name@16 desc@24 flags@32 layer@64 sublayer@80 weight{type@96,val@104} ncond@112 conds@120 action.type@128
  static void Filter(IntPtr h, Guid key, Guid layer, string name, bool permit, int weight, IntPtr conds, int n) {
    IntPtr f = A(200); G(f, 0, key); Marshal.WriteIntPtr(f, 16, Str(name)); Marshal.WriteIntPtr(f, 24, Str("avbp agent sandbox (remove with wfp.ps1 -Action remove)"));
    Marshal.WriteInt32(f, 32, 1 /*PERSISTENT*/); G(f, 64, layer); G(f, 80, SUB); Marshal.WriteInt32(f, 96, 1 /*FWP_UINT8*/); Marshal.WriteByte(f, 104, (byte)weight);
    Marshal.WriteInt32(f, 112, n); Marshal.WriteIntPtr(f, 120, conds); Marshal.WriteInt32(f, 128, permit ? 0x1002 : 0x1001);
    ulong id; Chk(FwpmFilterAdd0(h, f, IntPtr.Zero, out id), "FwpmFilterAdd0 " + name); }
  static uint Ip(string s) { var b = System.Net.IPAddress.Parse(s).GetAddressBytes(); return ((uint)b[0] << 24) | ((uint)b[1] << 16) | ((uint)b[2] << 8) | b[3]; }
  public static string Add(string sid, int[] loopPorts, string proxyIp, int proxyPort, bool internet, string[] blocks, bool loopEph, int[] loopBlock, string[] permits) {
    IntPtr h = Open(); var log = new List<string>();
    try {
      Chk(FwpmTransactionBegin0(h, 0), "TransactionBegin");
      // FWPM_SUBLAYER0 (x64) = 72 bytes: key@0 name@16 desc@24 flags@32 weight(UINT16)@64
      IntPtr sl = A(72); G(sl, 0, SUB); Marshal.WriteIntPtr(sl, 16, Str("avbp agent sandbox")); Marshal.WriteIntPtr(sl, 24, Str("avbp")); Marshal.WriteInt32(sl, 32, 1); Marshal.WriteInt16(sl, 64, 0x7fff);
      Chk(FwpmSubLayerAdd0(h, sl, IntPtr.Zero), "FwpmSubLayerAdd0"); log.Add("sublayer " + SUB);
      IntPtr blob = UserSdBlob(sid); int k = 0;
      IntPtr lo = A(8); Marshal.WriteInt32(lo, 0, unchecked((int)Ip("127.0.0.1"))); Marshal.WriteInt32(lo, 4, unchecked((int)0xFFFFFFFF));
      foreach (int p in loopPorts) {
        IntPtr c = A(120); Cond(c, 0, C_USER, 14 /*FWP_SECURITY_DESCRIPTOR_TYPE*/, blob.ToInt64()); Cond(c, 1, C_RADDR, 0x100 /*FWP_V4_ADDR_MASK*/, lo.ToInt64()); Cond(c, 2, C_RPORT, 2 /*FWP_UINT16*/, p);
        Filter(h, Fk(k), CONN4, "avbp permit agent -> 127.0.0.1:" + p, true, 15, c, 3); log.Add("permit 127.0.0.1:" + p + " key " + Fk(k)); k++; }
      if (proxyIp != null && proxyIp.Length > 0) {
        IntPtr pa = A(8); Marshal.WriteInt32(pa, 0, unchecked((int)Ip(proxyIp))); Marshal.WriteInt32(pa, 4, unchecked((int)0xFFFFFFFF));
        IntPtr c = A(120); Cond(c, 0, C_USER, 14, blob.ToInt64()); Cond(c, 1, C_RADDR, 0x100, pa.ToInt64()); Cond(c, 2, C_RPORT, 2, proxyPort);
        Filter(h, Fk(k), CONN4, "avbp permit agent -> proxy " + proxyIp + ":" + proxyPort, true, 15, c, 3); log.Add("permit " + proxyIp + ":" + proxyPort + " key " + Fk(k)); k++; }
      foreach (string ipp in permits) {
        if (k >= 20) throw new Exception("too many permits");
        string[] pp2 = ipp.Split(':'); IntPtr pa = A(8); Marshal.WriteInt32(pa, 0, unchecked((int)Ip(pp2[0]))); Marshal.WriteInt32(pa, 4, unchecked((int)0xFFFFFFFF));
        IntPtr c = A(120); Cond(c, 0, C_USER, 14, blob.ToInt64()); Cond(c, 1, C_RADDR, 0x100, pa.ToInt64()); Cond(c, 2, C_RPORT, 2, int.Parse(pp2[1]));
        Filter(h, Fk(k), CONN4, "avbp permit agent -> " + ipp, true, 15, c, 3); log.Add("permit " + ipp + " key " + Fk(k)); k++; }
      if (internet && loopEph) {
        // the agent's OWN loopback socket pairs: Python socket.socketpair() (asyncio), curl's threaded resolver etc. connect to a
        // listener they bound on 127.0.0.1:0, i.e. an ephemeral port. Permit 127/8 ports >= 49152 (weight 12, above the 127/8 block);
        // -LoopBlockPorts (weight 14) re-blocks known ephemeral-range services.
        IntPtr la = A(8); Marshal.WriteInt32(la, 0, unchecked((int)Ip("127.0.0.0"))); Marshal.WriteInt32(la, 4, unchecked((int)0xFF000000));
        IntPtr c = A(120); Cond(c, 0, C_USER, 14, blob.ToInt64()); Cond(c, 1, C_RADDR, 0x100, la.ToInt64()); CondM(c, 2, C_RPORT, 3 /*FWP_MATCH_GREATER_OR_EQUAL*/, 2, 49152);
        Filter(h, Fk(22), CONN4, "avbp permit agent -> 127/8 ephemeral ports >= 49152 (own socket pairs)", true, 12, c, 3); log.Add("permit 127/8:49152-65535 key " + Fk(22));
        int q = 23;
        foreach (int p in loopBlock) {
          if (q >= 30) throw new Exception("too many loop block ports");
          IntPtr cq = A(120); Cond(cq, 0, C_USER, 14, blob.ToInt64()); Cond(cq, 1, C_RADDR, 0x100, la.ToInt64()); Cond(cq, 2, C_RPORT, 2, p);
          Filter(h, Fk(q), CONN4, "avbp BLOCK agent -> 127/8:" + p + " (service in the ephemeral range)", false, 14, cq, 3); log.Add("block 127/8:" + p + " key " + Fk(q)); q++; }
      }
      if (internet) {
        int b = 30;
        foreach (string cidr in blocks) {
          if (b >= 64) throw new Exception("too many block ranges");
          string[] pr = cidr.Split('/'); int bits = pr.Length > 1 ? int.Parse(pr[1]) : 32;
          uint mask = bits == 0 ? 0u : 0xFFFFFFFFu << (32 - bits);
          IntPtr am = A(8); Marshal.WriteInt32(am, 0, unchecked((int)(Ip(pr[0]) & mask))); Marshal.WriteInt32(am, 4, unchecked((int)mask));
          IntPtr c = A(80); Cond(c, 0, C_USER, 14, blob.ToInt64()); Cond(c, 1, C_RADDR, 0x100, am.ToInt64());
          Filter(h, Fk(b), CONN4, "avbp BLOCK agent -> " + cidr, false, 10, c, 2); log.Add("block " + cidr + " key " + Fk(b)); b++;
        }
      } else {
        IntPtr cb = A(40); Cond(cb, 0, C_USER, 14, blob.ToInt64());
        Filter(h, Fk(20), CONN4, "avbp BLOCK all other v4 connects of the agent user (loopback included)", false, 1, cb, 1); log.Add("block v4 key " + Fk(20)); }
      IntPtr cb6 = A(40); Cond(cb6, 0, C_USER, 14, blob.ToInt64());
      Filter(h, Fk(21), CONN6, "avbp BLOCK all v6 connects of the agent user", false, 1, cb6, 1); log.Add("block v6 key " + Fk(21));
      Chk(FwpmTransactionCommit0(h), "TransactionCommit");
    } catch { FwpmTransactionAbort0(h); throw; } finally { FwpmEngineClose0(h); foreach (var p in mem) Marshal.FreeHGlobal(p); mem.Clear(); }
    return string.Join("\n", log.ToArray()); }
  public static string Remove() {
    IntPtr h = Open(); var log = new List<string>();
    try { for (int i = 0; i < 64; i++) { Guid g = Fk(i); uint r = FwpmFilterDeleteByKey0(h, ref g); if (r == 0) log.Add("deleted filter " + g); }
      Guid s = SUB; uint rs = FwpmSubLayerDeleteByKey0(h, ref s); log.Add(rs == 0 ? "deleted sublayer " + s : "sublayer delete 0x" + rs.ToString("x8"));
    } finally { FwpmEngineClose0(h); }
    return string.Join("\n", log.ToArray()); }
  public static string List() {
    IntPtr h = Open(); var log = new List<string>();
    try { for (int i = 0; i < 64; i++) { Guid g = Fk(i); IntPtr f; if (FwpmFilterGetByKey0(h, ref g, out f) == 0) { log.Add("present " + g + " " + Marshal.PtrToStringUni(Marshal.ReadIntPtr(f, 16))); FwpmFreeMemory0(ref f); } } }
    finally { FwpmEngineClose0(h); }
    return string.Join("\n", log.ToArray()); }
}
'@
}
if ($Action -eq 'add') {
  $sid = if ($User -match '^S-1-') { $User } else { (New-Object System.Security.Principal.NTAccount($User)).Translate([System.Security.Principal.SecurityIdentifier]).Value }
  [void][AvbpWfp]::Remove()
  $pi = ''; $pp = 0; if ($Proxy) { $pi, $pp = $Proxy -split ':'; $pp = [int]$pp }
  $blocks = @()
  if ($Net -eq 'internet') { $blocks = @('127.0.0.0/8','169.254.0.0/16','10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','100.64.0.0/10','0.0.0.0/8','224.0.0.0/3') + @($ExtraBlock | ? { $_ }) }
  [AvbpWfp]::Add($sid, $LoopPorts, $pi, $pp, ($Net -eq 'internet'), [string[]]$blocks, $LoopEphemeral, [int[]]$LoopBlockPorts, [string[]]@($Permit | ? { $_ }))
} elseif ($Action -eq 'remove') { [AvbpWfp]::Remove() } else { $l = [AvbpWfp]::List(); if ($l) { $l } else { "no avbp WFP filters" } }
