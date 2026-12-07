"""lockdown.py -- the benchmark's Windows image in sandbox mode: the desktop user's GUI must not reach a shell.

apply()  per-user policies for the desktop user (no Run box, no Windows-key hotkeys, no Task Manager, no Registry Editor, no
         interactive cmd; Explorer refuses to start the programs in DENY), and UAC asks for credentials on the secure desktop
         (the desktop user's password is random and never shown; the screen server can neither see nor drive the secure
         desktop), so nothing started from the GUI can elevate. Explorer is restarted so the policies apply.
Watch    a thread in the gate: every second it ends any DENY program running in the desktop session whose process ancestry
         does not reach the Task Scheduler / service host (the runtime's own one-shot tasks) - that is, anything started from
         Explorer, a file dialog or the app - and logs it to <run dir>/proc_watch.log (audit rule `shell_launch`).
The agent's sandboxed inspection shell runs as another user in session 0 and is not affected.

  python lockdown.py apply | check | watch RUN_DIR SECONDS     (check prints the policy state; watch is for testing)"""
import ctypes, json, os, subprocess, sys, threading, time

DENY = {"cmd.exe", "powershell.exe", "powershell_ise.exe", "pwsh.exe", "windowsterminal.exe", "wt.exe", "openconsole.exe",
        "wscript.exe", "cscript.exe", "mshta.exe", "regedit.exe", "regedt32.exe", "taskmgr.exe", "mmc.exe", "python.exe",
        "pythonw.exe", "py.exe", "pyw.exe", "bash.exe", "sh.exe", "wsl.exe", "wslhost.exe", "fuscript.exe", "node.exe",
        "certutil.exe", "bitsadmin.exe", "schtasks.exe", "runas.exe", "msconfig.exe", "regsvr32.exe", "msbuild.exe",
        "installutil.exe", "ssh.exe", "curl.exe", "ftp.exe", "git-bash.exe", "git.exe"}
ROOTS = {"svchost.exe", "services.exe", "sshd.exe", "wininit.exe"}           # the runtime's tasks come from the Task Scheduler
BOUNDARY = {"explorer.exe", "resolve.exe", "adobe premiere pro.exe", "sihost.exe", "runtimebroker.exe", "dllhost.exe",
            "startmenuexperiencehost.exe", "searchhost.exe", "searchapp.exe", "shellexperiencehost.exe", "ctfmon.exe",
            "winlogon.exe", "userinit.exe"}
EXPLORER = r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer"
SYSTEM = r"Software\Microsoft\Windows\CurrentVersion\Policies\System"
UAC = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"


def _policies():
    import winreg as R
    hkcu = [(EXPLORER, "NoRun", 1), (EXPLORER, "NoWinKeys", 1), (EXPLORER, "DisallowRun", 1), (SYSTEM, "DisableTaskMgr", 1),
            (SYSTEM, "DisableRegistryTools", 1), (r"Software\Policies\Microsoft\Windows\System", "DisableCMD", 2)]
    # 1 = prompt for credentials on the secure desktop (admins); 0 = refuse elevation for standard users
    hklm = [(UAC, "ConsentPromptBehaviorAdmin", 1), (UAC, "ConsentPromptBehaviorUser", 0), (UAC, "PromptOnSecureDesktop", 1)]
    return R, hkcu, hklm


def apply(log=print):
    R, hkcu, hklm = _policies()
    for key, name, val in hkcu:
        with R.CreateKeyEx(R.HKEY_CURRENT_USER, key, 0, R.KEY_SET_VALUE) as k:
            R.SetValueEx(k, name, 0, R.REG_DWORD, val)
    with R.CreateKeyEx(R.HKEY_CURRENT_USER, EXPLORER + r"\DisallowRun", 0, R.KEY_ALL_ACCESS) as k:
        for i, exe in enumerate(sorted(DENY), 1):
            R.SetValueEx(k, str(i), 0, R.REG_SZ, exe)
    for key, name, val in hklm:
        with R.CreateKeyEx(R.HKEY_LOCAL_MACHINE, key, 0, R.KEY_SET_VALUE) as k:
            R.SetValueEx(k, name, 0, R.REG_DWORD, val)
    st = check()
    if not st["EnableLUA"]:
        raise RuntimeError("UAC is off on this machine (EnableLUA=0): every GUI program would run with full admin rights")
    # Explorer reads these at start: restart it (Winlogon starts the shell again; start it ourselves if it does not)
    subprocess.run(["taskkill", "/F", "/IM", "explorer.exe"], capture_output=True)
    for _ in range(10):
        time.sleep(1)
        if _pids("explorer.exe"):
            break
    else:
        import apps
        apps.launch_desktop(r"C:\Windows\explorer.exe")
        time.sleep(5)
    _restart_screen_server(log)
    log(f"lockdown applied: {json.dumps(st)}")
    return st


def _restart_screen_server(log, port=None):
    """A screen server started before the Explorer restart stops moving the mouse (its input calls silently do nothing):
    end it so the image's logon loop (cu_server_loop.ps1) starts a fresh one, and wait until it answers."""
    import urllib.request
    port = port or int(os.environ.get("AVBP_CU_HOST", "127.0.0.1:5000").rsplit(":", 1)[1])
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"(Get-NetTCPConnection -LocalPort {port} -State Listen -ea 0).OwningProcess"], capture_output=True, text=True)
    pids = [int(x) for x in r.stdout.split() if x.isdigit() and int(x) != os.getpid()]
    for pid in pids:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    for _ in range(90):
        time.sleep(1)
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=3)
            if pids:
                log(f"screen server restarted after the Explorer restart (was pid {pids})")
            return
        except Exception:
            pass
    raise RuntimeError(f"the screen server on :{port} did not come back after the Explorer restart")


def check():
    R, hkcu, hklm = _policies()

    def get(root, key, name):
        try:
            with R.OpenKey(root, key) as k:
                return R.QueryValueEx(k, name)[0]
        except OSError:
            return None
    st = {name: get(R.HKEY_CURRENT_USER, key, name) for key, name, _ in hkcu}
    st.update({name: get(R.HKEY_LOCAL_MACHINE, key, name) for key, name, _ in hklm})
    st["EnableLUA"] = get(R.HKEY_LOCAL_MACHINE, UAC, "EnableLUA")
    st["disallowed"] = len(DENY)
    return st


# -- process watch -------------------------------------------------------------------------------------------------------------
class _PE(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_uint32), ("cntUsage", ctypes.c_uint32), ("th32ProcessID", ctypes.c_uint32),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", ctypes.c_uint32), ("cntThreads", ctypes.c_uint32),
                ("th32ParentProcessID", ctypes.c_uint32), ("pcPriClassBase", ctypes.c_long), ("dwFlags", ctypes.c_uint32),
                ("szExeFile", ctypes.c_wchar * 260)]


def _k32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PE)]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    k.OpenProcess.restype = ctypes.c_void_p
    k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.POINTER(ctypes.c_uint64)] * 4
    k.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k.ProcessIdToSessionId.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
    return k


def _procs(k):
    """pid -> (exe lower, parent pid)"""
    snap = k.CreateToolhelp32Snapshot(2, 0)
    e = _PE(); e.dwSize = ctypes.sizeof(_PE); out = {}
    ok = k.Process32FirstW(snap, ctypes.byref(e))
    while ok:
        out[e.th32ProcessID] = (e.szExeFile.lower(), e.th32ParentProcessID)
        ok = k.Process32NextW(snap, ctypes.byref(e))
    k.CloseHandle(snap)
    return out


def _pids(name):
    try:
        return [p for p, (n, _) in _procs(_k32()).items() if n == name]
    except Exception:
        return []


def _created(k, pid):
    h = k.OpenProcess(0x1000, 0, pid)
    if not h:
        return None
    c, x, kt, u = (ctypes.c_uint64() for _ in range(4))
    try:
        return c.value if k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(x), ctypes.byref(kt), ctypes.byref(u)) else None
    finally:
        k.CloseHandle(h)


def _session(k, pid):
    s = ctypes.c_uint32()
    return s.value if k.ProcessIdToSessionId(pid, ctypes.byref(s)) else None


def verdict(pid, procs, created):
    """'ok' when the ancestry reaches the Task Scheduler / a service before any desktop-shell process, else the chain"""
    chain, cur, t = [], pid, created(pid)
    for _ in range(32):
        name, ppid = procs.get(cur, ("?", 0))
        chain.append(f"{name}:{cur}")
        if cur != pid and name in ROOTS:
            return "ok", chain
        if cur != pid and name in BOUNDARY:
            return "desktop", chain
        if ppid not in procs:
            return "orphan", chain
        pt = created(ppid)
        if t is not None and pt is not None and pt > t:   # the parent pid was reused by a younger process
            return "orphan", chain
        cur, t = ppid, pt
    return "deep", chain


class Watch:
    def __init__(self, run_dir, log=print, interval=1.0):
        self.path, self.log, self.interval = os.path.join(run_dir, "proc_watch.log"), log, interval
        self.k = _k32()
        self.session = _session(self.k, os.getpid())
        self.seen = set()
        self.stop = threading.Event()

    def _w(self, m):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(time.strftime("%m-%d %H:%M:%S ") + m + "\n")

    def scan(self):
        procs = _procs(self.k)
        killed = []
        for pid, (name, _) in procs.items():
            if name not in DENY or pid == os.getpid() or pid in self.seen or _session(self.k, pid) != self.session:
                continue
            v, chain = verdict(pid, procs, lambda p: _created(self.k, p))
            if v == "ok":
                self.seen.add(pid)
                continue
            h = self.k.OpenProcess(0x0001, 0, pid)
            ok = bool(h) and bool(self.k.TerminateProcess(h, 1))
            if h:
                self.k.CloseHandle(h)
            self._w(f"KILLED {name} pid={pid} ({v}) chain={' <- '.join(chain)}" if ok else f"KILL-FAILED {name} pid={pid} ({v}) chain={' <- '.join(chain)}")
            killed.append(name)
        return killed

    def run(self):
        self._w(f"watch on: session {self.session}, {len(DENY)} programs")
        while not self.stop.is_set():
            try:
                self.scan()
            except Exception as e:
                self._w(f"ERR {type(e).__name__}: {e}")
            self.stop.wait(self.interval)

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
        return self


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    if sys.argv[1:2] == ["apply"]:
        apply()
    elif sys.argv[1:2] == ["check"]:
        print(json.dumps(check()))
    elif sys.argv[1:2] == ["watch"]:
        w = Watch(sys.argv[2]).start(); time.sleep(float(sys.argv[3])); w.stop.set()
    else:
        sys.exit(__doc__)
