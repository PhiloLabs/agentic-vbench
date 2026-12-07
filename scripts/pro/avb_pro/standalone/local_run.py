"""local_run.py -- run a Windows/macOS app task on THIS machine, where the app is already installed (and, for Premiere Pro,
signed in). Same runtime as the cloud VM, without the VM and without the sandbox.

  python local_run.py --task resolve-kitchen-scene-fine-cut --materials SRC --mode reference|noop|agent [--model ID] [--grade]

Starts the token-guarded screen server (avb_pro/apphost/cu_server.py) on 127.0.0.1:5000 (--cu-port) for this desktop session if none is running,
fetches the materials into $AVBP_ROOT/materials/<slug>, runs avb_pro/apphost/runtime.py, and with --grade grades the run in the
grader container (Docker). Agent mode: the API key comes from $ANTHROPIC_API_KEY.
WARNING: the run takes over this desktop (the agent clicks and types), deletes the app's local projects (Resolve: the local
project library; Premiere: auto-save folders), and resets the app's output folder. Use a machine or user account dedicated to it.
macOS: grant Accessibility and Screen Recording to the Python that runs the screen server."""
import argparse, os, secrets, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
APPHOST = os.path.join(os.path.dirname(HERE), "apphost")
WIN = os.name == "nt"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task", required=True); ap.add_argument("--materials", required=True)
    ap.add_argument("--mode", choices=["reference", "noop", "agent"], required=True)
    ap.add_argument("--agent", default="claude-code"); ap.add_argument("--model", default="claude-opus-5-5")
    ap.add_argument("--deadline-min", type=float); ap.add_argument("--root"); ap.add_argument("--grade", action="store_true")
    ap.add_argument("--grader-image", default="avbp-grader-gui"); ap.add_argument("--cu-port", type=int, default=5000)
    a = ap.parse_args()
    root = a.root or os.environ.get("AVBP_ROOT") or os.path.join(os.path.expanduser("~"), "avbp")
    os.environ["AVBP_ROOT"] = root
    port = str(a.cu_port); os.environ["AVBP_CU_HOST"] = "127.0.0.1:" + port
    tokf = os.environ.setdefault("AVBP_CU_TOKEN_FILE", os.path.join(os.path.expanduser("~"), ".avbp", "cu_token"))
    os.makedirs(os.path.dirname(tokf), exist_ok=True)
    if not os.path.exists(tokf):
        with open(tokf, "w") as f:
            f.write(secrets.token_hex(32))
        if not WIN:
            os.chmod(tokf, 0o600)
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=3)
        print(f"screen server already running on :{port} (it must read the same token file)")
    except Exception:
        log = open(os.path.join(os.path.dirname(tokf), "cu_server.log"), "a")
        subprocess.Popen([sys.executable, os.path.join(APPHOST, "cu_server.py"), "--port", port], stdout=log, stderr=log)
        for _ in range(30):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=3); break
            except Exception:
                time.sleep(1)
        print("screen server started")
    slug = a.task.replace("/", "-")
    mat = os.path.join(root, "materials", slug)
    rt = [sys.executable, os.path.join(APPHOST, "runtime.py")]
    subprocess.run(rt + ["fetch", a.materials, mat], check=True)
    jid = time.strftime("%m%d-%H%M%S-") + a.mode
    rd = os.path.join(root, "runs", jid)
    cmd = rt + ["run", "--materials", mat, "--mode", a.mode, "--run-dir", rd, "--jid", jid, "--agent", a.agent, "--model", a.model]
    if a.deadline_min:
        cmd += ["--deadline-min", str(a.deadline_min)]
    r = subprocess.run(cmd)
    print(f"run folder: {rd} (runtime exit {r.returncode})")
    if a.grade:
        g = subprocess.run([sys.executable, os.path.join(HERE, "grade.py"), "--materials", mat, "--run", rd, "--image", a.grader_image])
        sys.exit(g.returncode)
    print(f"grade it with: python {os.path.join(HERE, 'grade.py')} --materials {mat} --run {rd}")
    sys.exit(r.returncode)


if __name__ == "__main__":
    main()
