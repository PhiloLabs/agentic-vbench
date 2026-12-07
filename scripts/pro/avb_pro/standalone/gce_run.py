"""gce_run.py -- run one Windows app task on a fresh GCE VM from the image built by scripts/pro/images/windows-gpu/build_gce.sh.

  python gce_run.py --task resolve-dinner-scene-cut --materials SRC --mode reference|noop|agent --out LOCAL_DIR
                    [--image-family avb-pro-windows-gpu | --image NAME] [--zone Z] [--name VM] [--labels k=v,...]
                    [--sandbox] [--agent claude-code --model ID] [--keep-running] [--reuse-vm NAME]

SRC (the task's materials, docs/PRO_WINDOWS.md) is fetched ON the VM: gs://... (the VM gets a read-only storage scope) or
https://... (manifest.json). Agent mode reads the API key from $ANTHROPIC_API_KEY here and hands it to the VM over ssh stdin
(admin-only file, deleted by the runtime once read). The run folder comes back to LOCAL_DIR/<jid>/; grade it with grade.py.
The VM is STOPPED at the end (never deleted) unless --keep-running. Stdlib + gcloud + ssh/scp."""
import argparse, json, os, shlex, subprocess, sys, tarfile, tempfile, time, uuid

PRO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # scripts/pro
PY = r"C:\avbp\venv\Scripts\python.exe"
RT = r"C:\avbp\runtime\apphost\runtime.py"


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


class VM:
    def __init__(self, name, zone, key, user="avbp", port=22, known_hosts=False):
        self.name, self.zone, self.key, self.user, self.port = name, zone, key, user, port
        self.ip = None
        self.known_hosts = known_hosts   # True: a machine you own (ssh= desktops): its host key is checked against ~/.ssh/known_hosts

    def opts(self):
        hk = (["-o", "StrictHostKeyChecking=accept-new"] if self.known_hosts
              else ["-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null"])   # a throwaway VM made by this run
        return ["-i", self.key, *hk, "-o", "LogLevel=ERROR"]

    def gc(self, *a, check=True):
        r = sh(["gcloud", "compute", "instances", *a, "--zone", self.zone])
        if check and r.returncode:
            raise RuntimeError(f"gcloud {' '.join(a[:2])}: {r.stderr.strip()[-400:]}")
        return r.stdout

    def create(self, image_args, labels, scopes, mt, gpu, disk_gb=None):
        self.gc("create", self.name, "--machine-type", mt, "--accelerator", f"type={gpu},count=1", "--maintenance-policy", "TERMINATE",
                *image_args, *(["--boot-disk-size", f"{disk_gb}GB"] if disk_gb else []), "--boot-disk-type", "pd-balanced", *scopes,
                "--metadata", f"avbp-ssh-pubkey={open(self.key + '.pub').read().strip()}",
                "--metadata-from-file", f"windows-startup-script-ps1={os.path.join(PRO, 'images', 'windows-gpu', 'bootstrap.ps1')}",
                *(["--labels", labels] if labels else []))

    def start(self):
        if "RUNNING" not in self.gc("describe", self.name, "--format=value(status)"):
            self.gc("start", self.name)

    def addr(self):
        self.ip = self.gc("describe", self.name, "--format=value(networkInterfaces[0].accessConfigs[0].natIP)").strip()
        return self.ip

    def ssh_base(self):
        return ["ssh", *self.opts(),
                "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=30", "-p", str(self.port), f"{self.user}@{self.ip}"]

    def ps(self, script, stdin=None, timeout=900, check=True):
        r = subprocess.run(self.ssh_base() + [script], input=stdin, capture_output=True, text=True, timeout=timeout)
        if check and r.returncode:
            raise RuntimeError(f"remote failed ({r.returncode}): {script[:120]} :: {(r.stdout + r.stderr).strip()[-600:]}")
        return r.stdout

    def wait_ssh(self, mins=25):
        t0 = time.time()
        while time.time() - t0 < mins * 60:
            try:
                if "ready" in self.ps("'ready'", timeout=40, check=False):
                    return
            except subprocess.TimeoutExpired:
                pass
            time.sleep(15)
        raise RuntimeError("ssh did not come up")

    def wait_desktop(self, mins=10):
        """the autologon session and its screen server are up"""
        t0 = time.time()
        while time.time() - t0 < mins * 60:
            o = self.ps("try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 http://127.0.0.1:5000/status | Out-Null; 'cu-up' } catch { 'cu-down' }", check=False)
            if "cu-up" in o:
                return
            time.sleep(10)
        raise RuntimeError("desktop session / screen server not up")

    def put(self, local, remote):
        r = subprocess.run(["scp", "-P", str(self.port), *self.opts(),
                            local, f"{self.user}@{self.ip}:{remote}"], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"scp put: {r.stderr[-300:]}")

    def get_dir(self, remote, local):
        os.makedirs(local, exist_ok=True)
        r = subprocess.run(["scp", "-r", "-P", str(self.port), *self.opts(),
                            f"{self.user}@{self.ip}:{remote}/*", local], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"scp get: {r.stderr[-300:]}")


def push_runtime(vm, log):
    """the runtime from this checkout replaces the image's copy (so a fix needs no image rebuild)"""
    with tempfile.TemporaryDirectory() as d:
        t = os.path.join(d, "rt.tgz")
        with tarfile.open(t, "w:gz") as z:
            z.add(os.path.join(PRO, "avb_pro", "apphost"), arcname="apphost", filter=lambda i: None if "__pycache__" in i.name else i)
        vm.put(t, "C:/avbp/runs/rt.tgz")
    vm.ps(r"cd C:\avbp\runs; tar -xzf rt.tgz; robocopy apphost C:\avbp\runtime\apphost /MIR /NFL /NDL /NJH /NJS /NP | Out-Null; "
          r"Remove-Item -Recurse -Force apphost, rt.tgz; 'ok'")
    log("runtime pushed")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task", required=True); ap.add_argument("--materials", required=True)
    ap.add_argument("--mode", choices=["reference", "noop", "agent"], required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--image"); ap.add_argument("--image-family", default="avb-pro-windows-gpu"); ap.add_argument("--image-project")
    ap.add_argument("--zone", default="us-central1-a"); ap.add_argument("--name"); ap.add_argument("--labels", default="")
    ap.add_argument("--machine-type", default="n1-standard-8"); ap.add_argument("--gpu", default="nvidia-tesla-t4-vws")
    ap.add_argument("--sandbox", action="store_true"); ap.add_argument("--agent", default="claude-code"); ap.add_argument("--model", default="claude-opus-5-5")
    ap.add_argument("--deadline-min", type=float); ap.add_argument("--keep-running", action="store_true"); ap.add_argument("--reuse-vm")
    ap.add_argument("--no-push-runtime", action="store_true")
    ap.add_argument("--disk-gb", type=int, help="boot disk size (default: the image's size)")
    ap.add_argument("--collect", metavar="JID", help="only pull an earlier run JID from --reuse-vm (after this host was offline)")
    ap.add_argument("--service-account", help="for gs:// materials: a service account that can read them (default: the project's compute default)")
    ap.add_argument("--ssh-key", default=os.environ.get("AVBP_SSH_KEY", os.path.expanduser("~/.ssh/avbp_win")))
    a = ap.parse_args()
    jid = a.collect or (time.strftime("%m%d-%H%M%S-") + a.mode + "-" + uuid.uuid4().hex[:4])
    out = os.path.join(os.path.abspath(a.out), jid); os.makedirs(out, exist_ok=True)
    logf = open(os.path.join(out, "host.log"), "a")

    def log(m):
        line = time.strftime("%H:%M:%S ") + m; print(line, flush=True); logf.write(line + "\n"); logf.flush()

    if not os.path.exists(a.ssh_key):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "avbp-win", "-f", a.ssh_key], check=True)
    vm = VM(a.reuse_vm or a.name or "avbp-win-run-" + uuid.uuid4().hex[:6], a.zone, a.ssh_key)
    if a.reuse_vm:
        vm.start()
    else:
        img = ["--image", a.image] if a.image else ["--image-family", a.image_family]
        if a.image_project:
            img += ["--image-project", a.image_project]
        scopes = ((["--service-account", a.service_account] if a.service_account else []) + ["--scopes", "storage-ro"]
                  if a.materials.startswith("gs://") else ["--no-scopes", "--no-service-account"])
        log(f"creating {vm.name} ({a.machine_type} + {a.gpu}) from {img[1]}")
        vm.create(img, a.labels, scopes, a.machine_type, a.gpu, a.disk_gb)
    vm.addr(); log(f"vm {vm.name} {vm.ip}")
    st = {"ok": False}
    try:
        vm.wait_ssh(); log("ssh up")
        rd = rf"C:\avbp\runs\{jid}"
        if a.collect:
            vm.get_dir(rd.replace("\\", "/"), out)
            st = json.load(open(os.path.join(out, "status.json")))
            raise SystemExit(0)
        vm.wait_desktop(); log("desktop up")
        if not a.no_push_runtime:
            push_runtime(vm, log)
        slug = a.task.replace("/", "-")
        mat = rf"C:\avbp\materials\{slug}"
        log(f"fetching materials {a.materials}")
        log(vm.ps(f"& '{PY}' '{RT}' fetch '{a.materials}' '{mat}'", timeout=3600).strip()[-300:])
        args = ["run", "--materials", mat, "--mode", a.mode, "--run-dir", rd, "--jid", jid]
        if a.sandbox:
            args.append("--sandbox")
        if a.deadline_min:
            args += ["--deadline-min", str(a.deadline_min)]
        if a.mode == "agent":
            key = os.environ.get("ANTHROPIC_API_KEY", "")
            if not key:
                raise RuntimeError("agent mode needs ANTHROPIC_API_KEY in this environment")
            vm.ps(r"$k = [Console]::In.ReadToEnd(); New-Item -ItemType Directory -Force C:\ProgramData\avbp\keys | Out-Null; "
                  r"[IO.File]::WriteAllText('C:\ProgramData\avbp\keys\run_key', $k.Trim()); 'ok'", stdin=key)
            key = None
            args += ["--agent", a.agent, "--model", a.model, "--key-file", r"C:\ProgramData\avbp\keys\run_key", "--delete-key-file"]
        # the runtime runs in the desktop session, elevated (a one-shot interactive task), detached from this ssh session
        # then the VM powers itself off 15 min later unless this host has pulled the run (so a host that went offline leaves
        # no idle GPU VM behind; pick the run up later with --collect JID --reuse-vm NAME)
        go = ('@set "AVBP_APP_STATE=wipe"\r\n' + f'@"{PY}" "{RT}" ' + " ".join(f'"{x}"' for x in args) + f' > "{rd}.stdout.txt" 2>&1\r\n'
              + ('' if a.keep_running else f'@shutdown /s /t 900 /c "avbp run {jid} done"\r\n'))
        vm.ps(f"New-Item -ItemType Directory -Force '{rd}' | Out-Null; [IO.File]::WriteAllText('{rd}.go.cmd', [Console]::In.ReadToEnd()); "
              f"schtasks /Create /F /TN avbp-run /TR '{rd}.go.cmd' /SC ONCE /ST 23:59 /IT /RU avbp /RL HIGHEST | Out-Null; schtasks /Run /TN avbp-run | Out-Null; 'started'", stdin=go)
        log(f"runtime started: {a.mode} {jid}")
        t0 = time.time(); last = ""
        while True:
            time.sleep(30)
            o = vm.ps(f"if (Test-Path '{rd}\\status.json') {{ 'STATUS ' + (Get-Content '{rd}\\status.json' -Raw) }} else {{ Get-Content '{rd}\\runtime.log' -Tail 1 -ea 0 }}", check=False, timeout=120)
            if o.startswith("STATUS "):
                st = json.loads(o[7:]); break
            if o.strip() and o.strip() != last:
                last = o.strip(); log("vm: " + last[-200:])
            if time.time() - t0 > 6 * 3600:
                raise RuntimeError("runtime did not finish in 6 h")
        log(f"runtime status ok={st.get('ok')} {st.get('error', '')}")
        vm.ps(f"shutdown /a; Copy-Item '{rd}.stdout.txt' '{rd}\\stdout.txt' -ea 0", check=False)
        vm.get_dir(rd.replace("\\", "/"), out)
        log(f"run folder -> {out}")
    except SystemExit:
        log(f"collected {jid} -> {out}")
    except Exception as e:
        st = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        log("ERROR " + st["error"])
    finally:
        if not a.keep_running:
            vm.gc("stop", vm.name, check=False); log(f"vm {vm.name} stopped")
    json.dump(dict(st, vm=vm.name, jid=jid, task=a.task, mode=a.mode), open(os.path.join(out, "host_status.json"), "w"), indent=1)
    print(out)
    sys.exit(0 if st.get("ok") else 1)


if __name__ == "__main__":
    main()
