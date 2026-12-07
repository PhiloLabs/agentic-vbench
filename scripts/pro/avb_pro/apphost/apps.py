"""apps.py -- per-app reset / launch / quit for the runtime, on Windows (cloud VM or your PC) and macOS.

reset() leaves the app with a clean state holding only the task's starter, launched NON-elevated in the desktop session and
up; quit() closes it so its files are flushed. Paths are the apps' defaults for the desktop user.

The user's own app state (Resolve: the local project library, Gallery, recent-projects list; Premiere: auto-save folders) is
never deleted unless AVBP_APP_STATE=wipe (the benchmark's own cloud image sets it). By default (backup) it is moved to
$AVBP_ROOT/app_backup/<stamp>/ before the reset and moved back by restore() after the run; the run's own projects are then
kept under that backup folder's `benchmark/`."""
import glob, json, os, shutil, subprocess, sys, time, zipfile

WIN = os.name == "nt"
STATE = os.environ.get("AVBP_APP_STATE", "backup")


def aside(paths, log):
    """move the given files / folders out of the app's way: into a backup folder (returned), or delete them (wipe mode)"""
    paths = [p for p in paths if os.path.exists(p)]
    if not paths:
        return None
    if STATE == "wipe":
        for p in paths:
            shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
        return None
    root = os.environ.get("AVBP_ROOT") or (r"C:\avbp" if WIN else os.path.expanduser("~/avbp"))
    bk = os.path.join(root, "app_backup", time.strftime("%Y%m%d-%H%M%S-") + str(os.getpid()))
    moved = []
    for i, p in enumerate(paths):
        dst = os.path.join(bk, "saved", f"{i:03d}_{os.path.basename(p)}")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(p, dst); moved.append([p, dst])
    json.dump(moved, open(os.path.join(bk, "moved.json"), "w"), indent=1)
    log(f"app state backed up (not deleted): {len(moved)} items -> {bk}")
    return bk


def restore(bk, log):
    """undo aside(): the run's own versions go to <bk>/benchmark/, the user's state back where it was"""
    if not bk or not os.path.isfile(os.path.join(bk, "moved.json")):
        return
    for i, (orig, saved) in enumerate(json.load(open(os.path.join(bk, "moved.json")))):
        if os.path.exists(orig):
            dst = os.path.join(bk, "benchmark", f"{i:03d}_{os.path.basename(orig)}")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.move(orig, dst)
        os.makedirs(os.path.dirname(orig), exist_ok=True)
        shutil.move(saved, orig)
    os.rename(os.path.join(bk, "moved.json"), os.path.join(bk, "restored.json"))
    log(f"app state restored from {bk} (the run's own projects kept in {os.path.join(bk, 'benchmark')})")


def ps(cmd, timeout=600):
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd], capture_output=True, text=True, timeout=timeout)
    return ((r.stdout or "") + (r.stderr or "")).strip()


def pids(name):
    if WIN:
        out = ps(f"Get-Process -Name '{name}' -ea 0 | % Id")
        return [int(x) for x in out.split() if x.isdigit()]
    r = subprocess.run(["pgrep", "-x", name], capture_output=True, text=True)
    return [int(x) for x in r.stdout.split()]


def kill(names):
    for n in names:
        for p in pids(n):
            if WIN:
                subprocess.run(["taskkill", "/PID", str(p), "/T", "/F"], capture_output=True)
            else:
                try:
                    os.kill(p, 9)
                except OSError:
                    pass


def launch_desktop(exe, args=""):
    """start a GUI program in the interactive desktop session, non-elevated, from any session (a one-shot /IT task)"""
    if not WIN:
        subprocess.Popen(["open", "-a", exe] + ([args] if args else []))
        return
    rd = os.path.join(os.environ.get("AVBP_ROOT", r"C:\avbp"), "runs")
    os.makedirs(rd, exist_ok=True)
    cmdf = os.path.join(rd, "start_app.cmd")
    open(cmdf, "w", encoding="ascii").write(f'@start "" "{exe}" {args}\r\n')
    user = ps("(Get-CimInstance Win32_ComputerSystem).UserName") or os.environ.get("USERNAME", "avbp")
    subprocess.run(["schtasks", "/Create", "/F", "/TN", "avbp-app-launch", "/TR", cmdf, "/SC", "ONCE", "/ST", "23:59", "/IT", "/RU", user,
                    "/RL", "LIMITED"], capture_output=True)
    subprocess.run(["schtasks", "/Run", "/TN", "avbp-app-launch"], capture_output=True)


def elevated(pid):
    """1 = the process runs with an elevated (full admin) token, 0 = filtered token; None when it cannot be read"""
    if not WIN:
        return None
    import ctypes
    from ctypes import wintypes as W
    k32, adv = ctypes.windll.kernel32, ctypes.windll.advapi32
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    t = W.HANDLE(); v = W.DWORD(); n = W.DWORD()
    try:
        if not adv.OpenProcessToken(h, 8, ctypes.byref(t)):
            return None
        ok = adv.GetTokenInformation(t, 20, ctypes.byref(v), 4, ctypes.byref(n))
        k32.CloseHandle(t)
        return int(v.value) if ok else None
    finally:
        k32.CloseHandle(h)


def set_resolution(w=1920, h=1200):
    """set the desktop mode in the interactive session (one-shot /IT task running set_res.ps1). A vWS GPU only offers the large
    modes once its licence is checked out, which can be after logon, so callers retry."""
    if not WIN:
        return
    rd = os.path.join(os.environ.get("AVBP_ROOT", r"C:\avbp"), "runs")
    os.makedirs(rd, exist_ok=True)
    cmdf = os.path.join(rd, "set_res.cmd")
    sr = os.path.join(os.path.dirname(os.path.abspath(__file__)), "set_res.ps1")
    open(cmdf, "w", encoding="ascii").write(f'@powershell -NoProfile -ExecutionPolicy Bypass -File "{sr}" {w} {h} > "{rd}\\set_res_last.log" 2>&1\r\n')
    user = ps("(Get-CimInstance Win32_ComputerSystem).UserName") or os.environ.get("USERNAME", "avbp")
    subprocess.run(["schtasks", "/Create", "/F", "/TN", "avbp-set-res", "/TR", cmdf, "/SC", "ONCE", "/ST", "23:59", "/IT", "/RU", user], capture_output=True)
    subprocess.run(["schtasks", "/Run", "/TN", "avbp-set-res"], capture_output=True)
    time.sleep(8)


def focus(name, log=print):
    """bring the app's main window to the foreground. The runtime's own consoles run elevated; while one of them holds the
    foreground, the (non-elevated) screen server's mouse and keyboard input is dropped by Windows (UIPI)."""
    if not WIN:
        return False
    import ctypes
    from ctypes import wintypes as W
    u = ctypes.windll.user32
    want = set(pids(name)); hits = []

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, _):
        pid = W.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in want and u.IsWindowVisible(h) and u.GetWindowTextLengthW(h) > 0:
            hits.append(h)
        return True
    u.EnumWindows(cb, 0)
    for h in hits:
        u.ShowWindow(h, 9)   # SW_RESTORE
        u.keybd_event(0x12, 0, 0, 0); u.keybd_event(0x12, 0, 2, 0)   # an Alt tap lifts the foreground lock for this call
        if u.SetForegroundWindow(h):
            log(f"{name} window in the foreground")
            return True
    log(f"{name}: no window brought to the foreground ({len(hits)} candidates)")
    return False


def wait_alive(name, secs=40, timeout=240):
    t0 = time.time(); first = None
    while time.time() - t0 < timeout:
        if pids(name):
            first = first or time.time()
            if time.time() - first >= secs:
                return True
        else:
            first = None
        time.sleep(3)
    return False


class Resolve:
    name = "resolve"
    proc = "Resolve"
    exe = r"C:\Program Files\Blackmagic Design\DaVinci Resolve\Resolve.exe" if WIN else "DaVinci Resolve"

    def __init__(self):
        if WIN:
            self.sup = os.path.expandvars(r"%APPDATA%\Blackmagic Design\DaVinci Resolve\Support")
            self.projects = os.path.join(self.sup, r"Resolve Project Library\Resolve Projects\Users\guest\Projects")
            self.prefs = os.path.expandvars(r"%APPDATA%\Blackmagic Design\DaVinci Resolve\Preferences")
        else:
            base = os.path.expanduser("~/Library/Application Support/Blackmagic Design/DaVinci Resolve")
            self.sup = base
            cands = [os.path.join(base, d, "Resolve Projects/Users/guest/Projects") for d in ("Resolve Disk Database", "Resolve Project Library")]
            self.projects = next((c for c in cands if os.path.isdir(c)), cands[0])
            self.prefs = os.path.expanduser("~/Library/Preferences/Blackmagic Design/DaVinci Resolve")

    def version(self):
        f = r"C:\avbp\resolve_version.txt"
        if WIN and os.path.exists(f):
            return open(f).read().strip()
        if not WIN:
            try:
                return "DaVinci Resolve " + subprocess.run(["defaults", "read", "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Info.plist",
                                                            "CFBundleShortVersionString"], capture_output=True, text=True).stdout.strip()
            except Exception:
                pass
        return "DaVinci Resolve (unknown version)"

    def reset(self, task, ctx, log):
        """fresh project library holding only the task's starter project (or nothing: the agent imports the .drp itself)"""
        kill([self.proc, "fuscript", "VstScanner"] if WIN else [self.proc])
        time.sleep(3)
        state = [os.path.join(self.projects, d) for d in os.listdir(self.projects)] if os.path.isdir(self.projects) else []
        state += [os.path.join(self.sup, "Gallery"), os.path.join(self.sup, ".gallery"), os.path.join(self.prefs, "recentprojects.conf")]
        ctx["APP_BACKUP"] = aside(state, log) or ""
        os.makedirs(self.projects, exist_ok=True)
        st = task.get("starter") or {}
        if st.get("kind") == "resolve_db_zip":
            with zipfile.ZipFile(os.path.join(ctx["TASK_DIR"], *st["zip"].split("/"))) as z:
                z.extractall(self.projects)
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import dbreloc
            for db in glob.glob(os.path.join(self.projects, "*", "Project.db")):
                n, olds = dbreloc.relocate(db, ctx["MEDIA_DIR"])
                log(f"starter {os.path.basename(os.path.dirname(db))}: {n} media folder refs -> {ctx['MEDIA_DIR']}")
        log("projects: " + ",".join(sorted(os.listdir(self.projects))))
        if WIN and os.path.isdir(r"C:\avbp\cache"):   # the benchmark image's own cache folder
            shutil.rmtree(r"C:\avbp\cache", ignore_errors=True)
        for d in (os.path.join(self.sup, "Fusion", "Scripts"),) + ((r"C:\ProgramData\Blackmagic Design\DaVinci Resolve\Fusion\Scripts",) if WIN else ()):
            for f in glob.glob(os.path.join(d, "**", "avbp_*"), recursive=True):
                os.remove(f)
        launch_desktop(self.exe)
        ok = wait_alive(self.proc)
        time.sleep(10)
        log(f"{self.proc} up: {ok}")
        if not ok:
            raise RuntimeError("DaVinci Resolve did not come up")

    def relaunch(self, log):
        kill([self.proc]); time.sleep(5)
        launch_desktop(self.exe)
        return wait_alive(self.proc)

    def quit(self, log, cu=None):
        """graceful close (the harness never saves for the agent at quit; files on disk are what counts), then force"""
        if WIN:
            subprocess.run(["taskkill", "/IM", "Resolve.exe"], capture_output=True)
        else:
            subprocess.run(["osascript", "-e", 'tell application "DaVinci Resolve" to quit'], capture_output=True)
        for _ in range(30):
            if not pids(self.proc):
                break
            time.sleep(3)
        forced = bool(pids(self.proc))
        kill([self.proc, "fuscript", "VstScanner"] if WIN else [self.proc])
        log(f"resolve quit (forced={forced})")


class Premiere:
    """Adobe Premiere Pro (installed and signed in by you; local machines only). The starter .prproj (gzip XML) is pointed at the
    staged media before it is opened: every media path with a `media` folder component is rewritten to MEDIA_DIR + the rest."""
    name = "premiere"

    def __init__(self):
        if WIN:
            c = sorted(glob.glob(r"C:\Program Files\Adobe\Adobe Premiere Pro *\Adobe Premiere Pro.exe"))
            self.exe = c[-1] if c else r"C:\Program Files\Adobe\Adobe Premiere Pro 2026\Adobe Premiere Pro.exe"
            self.proc = "Adobe Premiere Pro"
            self.docs = os.path.expandvars(r"%USERPROFILE%\Documents\Adobe\Premiere Pro")
        else:
            c = sorted(glob.glob("/Applications/Adobe Premiere Pro */Adobe Premiere Pro *.app"))
            self.exe = c[-1] if c else "/Applications/Adobe Premiere Pro 2026/Adobe Premiere Pro 2026.app"
            self.proc = os.path.splitext(os.path.basename(self.exe))[0]
            self.docs = os.path.expanduser("~/Documents/Adobe/Premiere Pro")

    def version(self):
        if WIN:
            return "Adobe Premiere Pro " + ps(f"(Get-Item '{self.exe}' -ea 0).VersionInfo.ProductVersion")
        return "Adobe Premiere Pro " + subprocess.run(["defaults", "read", os.path.join(self.exe, "Contents", "Info.plist"), "CFBundleShortVersionString"],
                                                      capture_output=True, text=True).stdout.strip()

    @staticmethod
    def relocate(prproj, media_dir, strip=None):
        """every media path (a path with a `media` folder component) -> media_dir + the part after `media` (minus a leading
        `strip` folder: the starter says media\\padel\\x.mp4, the package keeps the files in its media folder directly)"""
        import gzip, re
        raw = open(prproj, "rb").read()
        gz = raw[:2] == b"\x1f\x8b"
        x = (gzip.decompress(raw) if gz else raw).decode("utf-8")
        sep = "\\" if WIN else "/"
        n = [0]

        def fix(m):
            tag, p = m.group(1), m.group(2)
            q = re.match(r"^(.*?[\\/])media([\\/].*)?$", p, re.I | re.S)
            if not q:
                return m.group(0)
            rest = (q.group(2) or "").replace("\\", sep).replace("/", sep)
            if strip and rest.lower().startswith((sep + strip + sep).lower()):
                rest = rest[len(strip) + 1:]
            new = media_dir.rstrip("\\/") + rest
            if tag == "RelativePath":
                new = os.path.relpath(new, os.path.dirname(prproj))
            n[0] += 1
            return f"<{tag}>{new}</{tag}>"
        x = re.sub(r"<(ActualMediaFilePath|FilePath|RelativePath)>([^<]*)</\1>", fix, x)
        data = x.encode("utf-8")
        open(prproj, "wb").write(gzip.compress(data) if gz else data)
        return n[0]

    def reset(self, task, ctx, log):
        kill([self.proc]); time.sleep(3)
        ctx["APP_BACKUP"] = aside(glob.glob(os.path.join(self.docs, "**", "*Auto-Save*"), recursive=True), log) or ""
        st = task.get("starter") or {}
        starter = os.path.join(ctx["TASK_DIR"], *st["prproj"].split("/"))
        log(f"starter {os.path.basename(starter)}: {self.relocate(starter, ctx['MEDIA_DIR'], st.get('strip'))} media paths -> {ctx['MEDIA_DIR']}")
        ctx["STARTER"] = starter
        launch_desktop(self.exe, f'"{starter}"' if WIN else starter)
        ok = wait_alive(self.proc, secs=60, timeout=420)
        time.sleep(20)
        log(f"{self.proc} up: {ok}")
        if not ok:
            raise RuntimeError("Premiere Pro did not come up")

    def relaunch(self, log):
        kill([self.proc]); time.sleep(5)
        launch_desktop(self.exe)
        return wait_alive(self.proc, secs=60, timeout=420)

    def quit(self, log, cu=None):
        if WIN:
            subprocess.run(["taskkill", "/IM", "Adobe Premiere Pro.exe"], capture_output=True)
        else:
            subprocess.run(["osascript", "-e", f'tell application "{self.proc}" to quit saving no'], capture_output=True)
        for _ in range(20):
            if not pids(self.proc):
                break
            time.sleep(3)
        forced = bool(pids(self.proc))
        kill([self.proc])
        log(f"premiere quit (forced={forced})")


APPS = {"resolve": Resolve, "premiere": Premiere}
