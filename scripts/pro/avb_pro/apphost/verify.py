"""verify.py OUTDIR [--firstrun] -- image self-check on the app machine (setup\\60_firstrun.ps1 and 90_verify.ps1): GPU + driver,
desktop 1920x1200, the screen server (refuses without the token, answers with it), DaVinci Resolve starts non-elevated in the desktop
session at its Project Manager. --firstrun also walks Resolve 21's first-start screens once ("What's new" > Continue, "Quick Setup" >
Skip), so no agent ever sees them. Screenshots and verify.json go to OUTDIR; exit 1 when a check fails."""
import json, os, subprocess, sys, time, urllib.error, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import apps, runtime as R

W, H = 1920, 1200


def title():
    try:
        w = R.cu("get_current_window_id")
        return R.cu("get_window_name", {"window_id": w.get("window_id")}).get("name") or ""
    except Exception as e:
        return f"error {e}"


def wait_title(pred, secs):
    t0 = time.time()
    while time.time() - t0 < secs:
        t = title()
        if pred(t):
            return t
        time.sleep(3)
    return title()


def first_start(out, v, log):
    """Resolve 21.0.3 first start at 1920x1200: the welcome window is a fixed-size dialog centred on the screen"""
    t = wait_title(lambda t: "Welcome" in t or "Project Manager" in t, 240)
    v["firstrun_title0"] = t
    if "Welcome" not in t:
        return
    R.shot(os.path.join(out, "firstrun_0_whatsnew.png"), log)
    R.cu("left_click", {"x": 721, "y": 637}); time.sleep(8)          # What's new in DaVinci Resolve 21 > Continue
    R.shot(os.path.join(out, "firstrun_1_setup.png"), log)
    R.cu("left_click", {"x": 639, "y": 644}); time.sleep(5)          # Great, you're almost there > SKIP AND START RIGHT NOW
    t = wait_title(lambda t: t.startswith("DaVinci Resolve"), 240)
    v["firstrun_title1"] = t
    R.shot(os.path.join(out, "firstrun_2_main.png"), log)
    w = R.cu("get_current_window_id").get("window_id")
    R.cu("close_window", {"window_id": w}); time.sleep(10)
    apps.kill(["Resolve"]); time.sleep(3)


def main():
    out = sys.argv[1]; os.makedirs(out, exist_ok=True)
    first = "--firstrun" in sys.argv
    v, fails = {}, []
    for _ in range(60):   # after a reboot: the autologon session and its screen server come up
        try:
            urllib.request.urlopen("http://127.0.0.1:5000/status", timeout=5); break
        except Exception:
            time.sleep(5)
    v["gpu"] = apps.ps("Get-CimInstance Win32_VideoController | % { $_.Name + ' ' + $_.DriverVersion }")
    try:
        v["nvidia_smi"] = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"],
                                         capture_output=True, text=True, timeout=60).stdout.strip()
    except Exception as e:
        v["nvidia_smi"] = f"error {e}"
    if "NVIDIA" not in v["gpu"]:
        fails.append("no NVIDIA adapter")
    try:
        urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:5000/cmd", data=b'{"command":"get_screen_size","params":{}}',
                                                      headers={"Content-Type": "application/json"}), timeout=20)
        v["cu_without_token"] = 200; fails.append("screen server answers without the token")
    except urllib.error.HTTPError as e:
        v["cu_without_token"] = e.code
    except Exception as e:
        v["cu_without_token"] = str(e); fails.append("screen server not reachable")
    try:
        R.ensure_resolution(print, W, H)
    except Exception as e:
        print(f"resolution: {e}")
    try:
        sz = R.cu("get_screen_size"); v["screen"] = sz.get("size") or sz
        if (v["screen"] or {}).get("width") != W or (v["screen"] or {}).get("height") != H:
            fails.append(f"desktop is {v['screen']}, want {W}x{H}")
    except Exception as e:
        fails.append(f"screen server with token: {e}")
    R.shot(os.path.join(out, "desktop.png"), print)
    app = apps.Resolve()
    apps.kill([app.proc]); time.sleep(3)
    if first:
        apps.launch_desktop(app.exe)
        first_start(out, v, print)
    apps.launch_desktop(app.exe)
    v["resolve_up"] = apps.wait_alive(app.proc, secs=30, timeout=300)
    v["start_title"] = wait_title(lambda t: "Project Manager" in t, 180)
    R.shot(os.path.join(out, "resolve_start.png"), print)
    pid = (apps.pids(app.proc) or [0])[0]
    v["resolve_elevated"] = apps.elevated(pid) if pid else None
    if not v["resolve_up"]:
        fails.append("Resolve did not stay up")
    if "Project Manager" not in v["start_title"]:
        fails.append(f"Resolve starts at {v['start_title']!r}, not its Project Manager")
    if v["resolve_elevated"] != 0:
        fails.append(f"Resolve token elevated={v['resolve_elevated']}")
    apps.kill([app.proc])
    v["version"] = app.version()
    v["fails"] = fails
    json.dump(v, open(os.path.join(out, "verify.json"), "w"), indent=1, default=str)
    print(json.dumps(v, indent=1, default=str))
    print("VERIFY-OK" if not fails else "VERIFY-FAIL " + "; ".join(fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
