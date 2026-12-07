"""sshhost.py -- a Windows desktop machine reached over ssh (any cloud VM or PC made with scripts/pro/images/windows-gpu/).

Used by the desktop environments (envs/ssh_desktop.py, envs/windows_vm.py, envs/local_desktop.py ssh=...) and by
cloud providers under scripts/pro/providers/. Stdlib + ssh/scp."""
import os, subprocess, tarfile, tempfile, time

PRO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # scripts/pro
PY = r"C:\avbp\venv\Scripts\python.exe"
RT = r"C:\avbp\runtime\apphost\runtime.py"


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


class SshHost:
    """a Windows machine reached over ssh (key auth, PowerShell as the remote shell)"""

    def __init__(self, ip, key, user="avbp", port=22, known_hosts=False, name=None):
        self.ip, self.key, self.user, self.port = ip, key, user, port
        self.name = name or ip
        self.known_hosts = known_hosts   # True: check the host key against ~/.ssh/known_hosts (a machine you own)

    def opts(self):
        hk = (["-o", "StrictHostKeyChecking=accept-new"] if self.known_hosts
              else ["-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null"])   # a throwaway VM
        return ["-i", self.key, *hk, "-o", "LogLevel=ERROR"]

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


def push_runtime(vm, log=print):
    """the runtime from this checkout replaces the image's copy (so a fix needs no image rebuild)"""
    with tempfile.TemporaryDirectory() as d:
        t = os.path.join(d, "rt.tgz")
        with tarfile.open(t, "w:gz") as z:
            z.add(os.path.join(PRO, "avb_pro", "apphost"), arcname="apphost", filter=lambda i: None if "__pycache__" in i.name else i)
        vm.put(t, "C:/avbp/runs/rt.tgz")
    vm.ps(r"cd C:\avbp\runs; tar -xzf rt.tgz; robocopy apphost C:\avbp\runtime\apphost /MIR /NFL /NDL /NJH /NJS /NP | Out-Null; "
          r"Remove-Item -Recurse -Force apphost, rt.tgz; 'ok'")
    log("runtime pushed")
