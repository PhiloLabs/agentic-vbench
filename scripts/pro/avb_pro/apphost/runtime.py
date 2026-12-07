"""runtime.py -- run one Windows/macOS app task on THIS machine (the cloud VM built by scripts/pro/images/windows-gpu, or your own PC).

  python runtime.py fetch SRC MATERIALS_DIR
  python runtime.py prepare --materials MATERIALS_DIR --run-dir DIR [--harbor] [--sandbox]   (stage + reset only; then gate.py)
  python runtime.py collect --run-dir DIR                                 (stop the gate, quit the app, copy the deliverables)
  python runtime.py run --materials MATERIALS_DIR --mode reference|noop|agent [--run-dir DIR] [--sandbox]
                        [--agent claude-code --model ID --key-file FILE] [--deadline-min N]

run = stage the task (fresh copy of materials/agent/ as the task folder, the task's setup steps, starter project), reset the app
to a clean state holding only the starter and start it non-elevated in the desktop session, screenshot, then:
  reference  copy materials/reference/* to the deliverable paths (the oracle; must grade >= .95)
  noop       deliver nothing (the starter; must grade ~0)
  agent      the agent CLI with the computer tool (and, with --sandbox, an inspection shell as a separate user) until the deadline
and harvest: files at the deliverable paths written during the run (after the deadline only from the deadline snapshot) are
copied to RUN_DIR/outputs; RUN_DIR/meta.json describes the run. Grading happens elsewhere (scripts/pro/avb_pro/standalone/grade.py, Linux/Docker).
Materials layout: docs/PRO_WINDOWS.md."""
import argparse, base64, glob, json, os, shutil, subprocess, sys, threading, time, urllib.request, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import apps, agents, fetch as F

WIN = os.name == "nt"
ROOT = os.environ.get("AVBP_ROOT") or (r"C:\avbp" if WIN else os.path.expanduser("~/avbp"))
TOKF = os.environ.get("AVBP_CU_TOKEN_FILE") or (r"C:\ProgramData\avbp\cu_token" if WIN else os.path.expanduser("~/.avbp/cu_token"))
CU = os.environ.get("AVBP_CU_HOST", "127.0.0.1:5000")
HARD_KILL_S = 120


def cu(command, params=None, timeout=120):
    tok = open(TOKF, encoding="ascii").read().strip()
    req = urllib.request.Request(f"http://{CU}/cmd", data=json.dumps({"command": command, "params": params or {}}).encode(),
                                 headers={"Content-Type": "application/json", "X-AVBP-CU-Token": tok})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            if raw.startswith(b"data:"):
                p = raw[5:].strip()
                return json.loads(p[3:] if p.startswith(b"\xef\xbb\xbf") else p)
    return {}


def shot(path, log):
    try:
        r = cu("screenshot")
        open(path, "wb").write(base64.b64decode(r["image_data"]))
        return True
    except Exception as e:
        log(f"screenshot failed: {e}")
        return False


def ensure_resolution(log, w=1920, h=1200, tries=20):
    if not WIN:
        return
    for i in range(tries):
        try:
            sz = cu("get_screen_size"); sz = sz.get("size") or sz
            if (sz.get("width"), sz.get("height")) == (w, h):
                if i:
                    log(f"desktop {w}x{h} after {i} tries")
                return
        except Exception:
            pass
        apps.set_resolution(w, h); time.sleep(7)
    raise RuntimeError(f"desktop is not {w}x{h}")


def native(p):
    return os.path.normpath(p.replace("/", os.sep))


def fill(s, ctx):
    for k, v in ctx.items():
        s = s.replace("{" + k + "}", v)
    return s


def stage(task, mat, log):
    slug = task["slug"].replace("/", "-")
    tasks_root = os.path.join(ROOT, "tasks")
    os.makedirs(tasks_root, exist_ok=True)
    for d in os.listdir(tasks_root):   # no other task's material (or an earlier run's output) stays on the machine
        if d != slug:
            shutil.rmtree(os.path.join(tasks_root, d), ignore_errors=True)
    td = os.path.join(tasks_root, slug)
    src = os.path.join(mat, task.get("agent_dir", "agent"))
    if WIN:   # mirror: unchanged media are kept, everything else is replaced
        subprocess.run(["robocopy", src, td, "/MIR", "/NFL", "/NDL", "/NJH", "/NJS", "/NP", "/R:1", "/W:1"], capture_output=True)
    else:
        shutil.rmtree(td, ignore_errors=True); shutil.copytree(src, td)
    out = os.path.join(ROOT, "out")
    shutil.rmtree(out, ignore_errors=True); os.makedirs(out, exist_ok=True)
    ctx = {"TASK_DIR": td, "MEDIA_DIR": os.path.join(td, *task.get("media_dir", "media").split("/")), "OUT_DIR": out, "PY": sys.executable,
           "OS": "Windows" if WIN else "macOS", "PROJECT": (task.get("starter") or {}).get("project", "")}
    ctx["DELIVERABLES"] = "\n".join(f"- `{native(fill(d, ctx))}`" for d in task["deliverables"])
    for k, v in (task.get("note_vars") or {}).items():
        ctx[k + "_PATH"] = native(os.path.join(td, v))
    for c in task.get("setup") or []:
        r = subprocess.run([native(fill(x, ctx)) if "/" in x or "{" in x else x for x in c], cwd=td, capture_output=True, text=True, timeout=1800)
        log(f"setup {os.path.basename(c[-1])}: rc={r.returncode} {(r.stdout + r.stderr).strip()[-200:]}")
        if r.returncode:
            raise RuntimeError(f"task setup step failed: {c}")
    with open(os.path.join(td, ".avbp_hidden"), "w") as f:
        f.write("\n".join(task.get("hidden") or []))
    dl = [native(fill(d, ctx)) for d in task["deliverables"]]
    for d in dl:
        os.makedirs(os.path.dirname(d), exist_ok=True)
        if os.path.exists(d):
            os.remove(d)
    return ctx, dl


def prompt_for(task, mat, ctx, sandbox, harbor=False):
    """the brief (one file or several, joined) + the harness note for the app (+ the shell note). harbor: the agent is in Harbor's
    operator container and reaches this machine through the gate (computer tool, and the shell tool when sandboxed)."""
    briefs = task["brief"] if isinstance(task["brief"], list) else [task["brief"]]
    brief = "\n\n".join(fill(open(os.path.join(mat, b), encoding="utf-8").read(), ctx).rstrip() for b in briefs)
    note = fill(open(os.path.join(HERE, "notes", task["note"] + ".md"), encoding="utf-8").read(), ctx)
    extra = (["harbor"] + (["harbor_shell"] if sandbox else [])) if harbor else (["sandbox"] if sandbox else [])
    for n in extra:
        note = note.rstrip() + "\n" + fill(open(os.path.join(HERE, "notes", n + ".md"), encoding="utf-8").read(), ctx)
    return brief.rstrip() + "\n\n" + note


def find_videos(roots, since):
    out = []
    for r in roots:
        for root, _, fs in os.walk(r):
            for fn in fs:
                if fn.lower().endswith((".mp4", ".mov", ".mkv", ".avi", ".mxf")):
                    p = os.path.join(root, fn)
                    try:
                        st = os.stat(p)
                    except OSError:
                        continue
                    if st.st_mtime > since:
                        out.append((p, st.st_size))
    return sorted(out)


def run(a):
    mat = os.path.abspath(a.materials)
    task = json.load(open(os.path.join(mat, "task.json"), encoding="utf-8"))
    jid = a.jid or time.strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    rd = os.path.abspath(a.run_dir or os.path.join(ROOT, "runs", jid))
    os.makedirs(rd, exist_ok=True)
    logf = open(os.path.join(rd, "runtime.log"), "a", encoding="utf-8")

    def log(m):
        line = time.strftime("%m-%d %H:%M:%S ") + m
        logf.write(line + "\n"); logf.flush(); print(line, flush=True)

    app = apps.APPS[task["app"]]()
    meta = dict(task=task["slug"], app=task["app"], app_build=app.version(), mode=a.mode, jid=jid, host_os="Windows" if WIN else "macOS",
                sandbox=bool(a.sandbox), start=time.strftime("%Y-%m-%dT%H:%M:%S"))
    log(f"run {jid}: {task['slug']} mode={a.mode} app={meta['app_build']}")
    ctx, dl = stage(task, mat, log)
    meta["deliverables"] = dl
    ensure_resolution(log)
    if a.sandbox and WIN:
        import lockdown
        lockdown.apply(log)
    app.reset(task, ctx, log)
    if a.sandbox:   # setup is idempotent and quick once the image's scan exists (it runs once per job)
        import sbx
        sbx.sys_run("setup", log)
        sbx.sys_run("prerun", log, Jid=jid, AppPattern=app.proc)
    if not shot(os.path.join(rd, "start.png"), log):
        raise RuntimeError("screen server not answering")
    t_start = time.time()
    deadline_min = float(a.deadline_min or task.get("deadline_min", 130))
    deadline = t_start + deadline_min * 60
    res = {}
    if a.mode == "reference":
        refd = os.path.join(mat, task.get("reference_dir", "reference"))
        for d in dl:
            shutil.copyfile(os.path.join(refd, os.path.basename(d)), d)
        log(f"reference: copied {len(dl)} deliverables")
    elif a.mode == "noop":
        time.sleep(5)
        log("noop: nothing delivered")
    elif a.mode == "agent":
        key = open(a.key_file, encoding="utf-8").read().strip() if a.key_file else os.environ.get("ANTHROPIC_API_KEY", "")
        if a.key_file and a.delete_key_file:
            os.remove(a.key_file)
        if not key:
            raise RuntimeError("no API key (--key-file or ANTHROPIC_API_KEY)")
        prompt = prompt_for(task, mat, ctx, a.sandbox)
        open(os.path.join(rd, "prompt.md"), "w", encoding="utf-8").write(prompt)
        menv = {"CU_HOST": CU, "CU_TOKEN_FILE": TOKF, "CU_SHOT_W": "1600", "CU_SHOT_H": "1000", "CU_ARCHIVE_DIR": os.path.join(rd, "frames"),
                "CU_LOG": os.path.join(rd, "cu_mcp.log"), "CU_DEADLINE_TS": str(int(deadline)), "AVBP_CU_GUARD": "1" if a.sandbox else "0"}
        py = sys.executable
        cfg = {"mcpServers": {"computer": {"command": py, "args": [os.path.join(HERE, "cu_mcp.py")], "env": menv}}}
        snap = os.path.join(rd, "deadline_snapshot")

        def snapshot():   # the deliverables as they were at the deadline (harvest window)
            os.makedirs(snap, exist_ok=True)
            for d in dl:
                if os.path.isfile(d):
                    shutil.copyfile(d, os.path.join(snap, os.path.basename(d)))
            log("deadline snapshot taken")
        timer = threading.Timer(max(0, deadline - time.time()), snapshot); timer.daemon = True; timer.start()
        s = None
        if a.sandbox:
            import sbx
            s = sbx.Run(rd, jid, log, cu, [py, os.path.join(HERE, "cu_mcp.py")], menv, lambda: app.relaunch(log))
            s.start()
            if WIN:
                import lockdown
                lockdown.Watch(rd, log).start()
        log(f"agent {a.agent} model {a.model} start, deadline {deadline_min} min" + (" [sandbox]" if a.sandbox else ""))
        res = agents.run(a.agent, a.model, prompt, cfg, rd, deadline, HARD_KILL_S, key, log=log,
                         deliver=lambda: [d for d in dl if os.path.exists(d)], sbx=s)
        key = None
        if s:
            s.kill_agent(); meta["sandbox_facts"] = s.facts(); s.close()
        log(f"agent done {res['exit']} after {res['minutes']} min")
        prev = None
        while time.time() < deadline + HARD_KILL_S:   # a render still being written: wait while it grows (never past the window)
            cur = [(d, os.path.getsize(d)) for d in dl if os.path.exists(d)]
            if cur == prev:
                break
            prev = cur; time.sleep(30)
        timer.cancel()
        meta.update(agents.parse_result(rd))
        meta.update(minutes=res["minutes"], exit=res["exit"], nudges=res["nudges"], n_nudges=res["n_nudges"], model=a.model, agent=a.agent)
    shot(os.path.join(rd, "end.png"), log)
    app.quit(log)
    apps.restore(ctx.get("APP_BACKUP"), log)
    od = os.path.join(rd, "outputs"); os.makedirs(od, exist_ok=True)
    got, late = [], []
    for d in dl:
        if not (os.path.isfile(d) and os.path.getsize(d) > 0 and os.path.getmtime(d) > t_start):
            continue
        if a.mode == "agent" and os.path.getmtime(d) > deadline:
            s_ = os.path.join(rd, "deadline_snapshot", os.path.basename(d))
            late.append(d)
            if os.path.isfile(s_):
                shutil.copyfile(s_, os.path.join(od, os.path.basename(d))); got.append(d + " (deadline snapshot)")
            continue
        shutil.copyfile(d, os.path.join(od, os.path.basename(d))); got.append(d)
    meta.update(outputs=got, written_after_deadline=late, missing=[d for d in dl if not any(g.startswith(d) for g in got)],
                other_videos=find_videos([ctx["OUT_DIR"]], t_start), end=time.strftime("%Y-%m-%dT%H:%M:%S"), deadline_min=deadline_min)
    if a.sandbox:
        import sbx
        try:
            meta["sandbox_harvest"] = sbx.sys_run("harvest", log, Jid=jid, Out=rd).get("facts")
        except Exception as e:
            meta["sandbox_harvest_error"] = str(e)[:300]
    try:
        meta["computer_actions"] = sum(1 for _ in open(os.path.join(rd, "cu_mcp.log"), encoding="utf-8", errors="replace"))
    except OSError:
        meta["computer_actions"] = 0
    json.dump(meta, open(os.path.join(rd, "meta.json"), "w", encoding="utf-8"), indent=1, default=str)
    log(f"harvest: outputs={got} missing={meta['missing']}")
    log("RUN-DONE " + rd)
    return rd


def prepare(a):
    """stage + reset only (the desktop environments' reset/stage: the agent then works through gate.py from elsewhere). Writes
    RUN_DIR/prompt.md (the brief with this machine's paths + the harness notes) and RUN_DIR/prepare.json."""
    mat = os.path.abspath(a.materials); rd = os.path.abspath(a.run_dir); os.makedirs(rd, exist_ok=True)
    task = json.load(open(os.path.join(mat, "task.json"), encoding="utf-8"))
    log = lambda m: print(time.strftime("%m-%d %H:%M:%S ") + m, flush=True)
    jid = os.path.basename(rd)
    ctx, dl = stage(task, mat, log)
    ensure_resolution(log)
    app = apps.APPS[task["app"]]()
    if a.sandbox and WIN:
        import lockdown
        lockdown.apply(log)
    app.reset(task, ctx, log)
    if a.sandbox:
        import sbx
        sbx.sys_run("setup", log)
        sbx.sys_run("prerun", log, Jid=jid, AppPattern=app.proc)
    if not shot(os.path.join(rd, "start.png"), log):
        raise RuntimeError("screen server not answering")
    open(os.path.join(rd, "prompt.md"), "w", encoding="utf-8").write(prompt_for(task, mat, ctx, a.sandbox, harbor=a.harbor))
    json.dump({"deliverables": dl, "t_start": time.time(), "materials": mat, "jid": jid, "sandbox": bool(a.sandbox), "task": task["slug"],
               "app": task["app"], "app_build": app.version(), "deadline_min": float(task.get("deadline_min", 130)),
               "app_backup": ctx.get("APP_BACKUP", "")},
              open(os.path.join(rd, "prepare.json"), "w"), indent=1)
    log("PREPARE-DONE " + rd)


def collect(a):
    """quit the app and copy the deliverables written since prepare into RUN_DIR/outputs"""
    rd = os.path.abspath(a.run_dir); p = json.load(open(os.path.join(rd, "prepare.json")))
    task = json.load(open(os.path.join(p["materials"], "task.json"), encoding="utf-8"))
    log = lambda m: print(time.strftime("%m-%d %H:%M:%S ") + m, flush=True)
    try:   # the gate first: nothing reaches the desktop from the agent side any more
        gp = int(open(os.path.join(rd, "gate.pid")).read().strip())
        subprocess.run(["taskkill", "/PID", str(gp), "/T", "/F"], capture_output=True) if WIN else os.kill(gp, 9)
        log(f"gate {gp} stopped")
    except (OSError, ValueError) as e:
        log(f"gate stop: {e}")
    if p.get("sandbox"):
        import sbx
        sbx.kill_agent(log)
    apps.APPS[task["app"]]().quit(log)
    od = os.path.join(rd, "outputs"); os.makedirs(od, exist_ok=True); got = []
    for d in p["deliverables"]:
        if os.path.isfile(d) and os.path.getsize(d) > 0 and os.path.getmtime(d) > p["t_start"]:
            shutil.copyfile(d, os.path.join(od, os.path.basename(d))); got.append(d)
    apps.restore(p.get("app_backup"), log)
    meta = dict(p, outputs=got, missing=[d for d in p["deliverables"] if d not in got], end=time.strftime("%Y-%m-%dT%H:%M:%S"))
    try:
        meta["computer_actions"] = sum(1 for _ in open(os.path.join(rd, "cu_mcp.log"), encoding="utf-8", errors="replace"))
    except OSError:
        meta["computer_actions"] = 0
    if p.get("sandbox"):
        import sbx
        try:
            meta["sandbox_harvest"] = sbx.sys_run("harvest", log, Jid=p["jid"], Out=rd).get("facts")
        except Exception as e:
            meta["sandbox_harvest_error"] = str(e)[:300]
    json.dump(meta, open(os.path.join(rd, "meta.json"), "w", encoding="utf-8"), indent=1, default=str)
    log(f"COLLECT-DONE outputs={got}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    f = sp.add_parser("fetch"); f.add_argument("src"); f.add_argument("dst")
    r = sp.add_parser("run")
    r.add_argument("--materials", required=True); r.add_argument("--mode", choices=["reference", "noop", "agent"], required=True)
    r.add_argument("--run-dir"); r.add_argument("--jid"); r.add_argument("--sandbox", action="store_true")
    r.add_argument("--agent", default="claude-code"); r.add_argument("--model", default="claude-opus-5-5")
    r.add_argument("--key-file"); r.add_argument("--delete-key-file", action="store_true"); r.add_argument("--deadline-min", type=float)
    for n in ("prepare", "collect"):
        x = sp.add_parser(n); x.add_argument("--materials"); x.add_argument("--run-dir", required=True)
        x.add_argument("--harbor", action="store_true"); x.add_argument("--sandbox", action="store_true")
    a = ap.parse_args()
    if a.cmd in ("prepare", "collect"):
        (prepare if a.cmd == "prepare" else collect)(a)
        return
    if a.cmd == "fetch":
        F.fetch(a.src, a.dst)
        return
    if WIN:   # started by a desktop-session task: hide this console so it never sits on the agent's desktop
        try:
            import ctypes
            hw = ctypes.windll.kernel32.GetConsoleWindow()
            if hw:
                ctypes.windll.user32.ShowWindow(hw, 0)
        except Exception:
            pass
    st = {"ok": False}
    try:
        st["run_dir"] = run(a); st["ok"] = True
    except Exception as e:
        import traceback
        st["error"] = f"{type(e).__name__}: {e}"[:1000]; st["trace"] = traceback.format_exc()[-3000:]
        print("RUN-ERROR " + st["error"], flush=True)
    if a.run_dir:
        os.makedirs(a.run_dir, exist_ok=True)
        json.dump(st, open(os.path.join(a.run_dir, "status.json"), "w"), indent=1)
    sys.exit(0 if st["ok"] else 1)


if __name__ == "__main__":
    main()
