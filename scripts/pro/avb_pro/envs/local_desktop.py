"""Your own computer as the desktop: any app that is installed (and, for Premiere Pro, signed in).

    ./avb run <task> -a claude-code -e local-desktop --ek workdir=~/avb-desktop                   (Harbor and the app on this machine)
    ./avb run <task> -a claude-code -e local-desktop --ek ssh=user@pc --ek ssh_key=~/.ssh/k \\
        --ek remote_python='C:\\avbp\\venv\\Scripts\\python.exe' --ek remote_root='C:\\avbp'        (the app on a Windows PC you reach over ssh)

This machine: the operator container runs on local Docker; avb_pro/apphost runs here (runtime.py prepare / collect and the agent
gate gate.py, which also starts the token-guarded screen server) with `python`: by default a uv environment at <workdir>/venv
with the versions pinned in scripts/pro/images/windows-gpu/setup/requirements-win.txt (built on first use; needs uv), or your
own Python with those packages (--ek python=...). The gate listens on this host only: 127.0.0.1 on macOS / Windows (Docker
Desktop forwards host.docker.internal there), the docker0 address on Linux; its token file is private to you.
ssh: a Windows PC with OpenSSH, Python 3.12 + requirements-win.txt at remote_python and the desktop user logged on; the runtime is
pushed there, everything else is as for the cloud VM (ssh_desktop.SshDesktop), without the sandbox; its host key is checked
against ~/.ssh/known_hosts (recorded on first contact).
Either way the agent gets the computer tool only, and the run takes over that desktop: use a dedicated machine or account. The
app's own state (Resolve's local project library, Gallery and recent list; Premiere's auto-saves) is moved aside to
<workdir>/app_backup/ before the reset and moved back after the run; --ek wipe_app_state=true deletes it instead.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

import asyncio
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

from avb_pro.envs.desktop import Desktop, DesktopEnvironment, DesktopHandle, DesktopOptions
from avb_pro.envs.package import package_dir
from avb_pro.envs.ssh_desktop import SshDesktop, docker_host_addr
from avb_pro.standalone.gce_run import VM

APPHOST = Path(__file__).resolve().parent.parent / "apphost"
REQS = APPHOST.parents[1] / "images" / "windows-gpu" / "setup" / "requirements-win.txt"
# os._exit: on macOS the screen server's input libraries can crash at interpreter exit after a clean import
PROBE = "import os, computer_server, mcp, PIL, uvicorn; from mcp.server.fastmcp import FastMCP; print('AVB-PROBE-OK', flush=True); os._exit(0)"


def desktop_python(o: "LocalDesktopOptions", workdir: Path) -> str:
    """The Python that runs the gate and the screen server here: --ek python, else a pinned uv environment in workdir."""
    if o.python:
        py = os.path.expanduser(o.python)
        how = "--ek python"
    else:
        uv = shutil.which("uv")
        venv = workdir / "venv"
        py = str(venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
        how = f"the uv environment {venv}"
        want = hashlib.sha256(REQS.read_bytes()).hexdigest()
        stamp = venv / ".avb-requirements-sha256"
        if not (stamp.exists() and stamp.read_text().strip() == want and Path(py).exists()):
            if not uv:
                raise RuntimeError("local-desktop needs a Python with the desktop server's packages: install uv "
                                   "(https://docs.astral.sh/uv/) so it can build one, or pass --ek python=<a Python with "
                                   f"{REQS.relative_to(APPHOST.parents[3])} installed>")
            print(f"local-desktop: building {venv} from {REQS.name} (pinned versions; first run only)")
            shutil.rmtree(venv, ignore_errors=True)
            for cmd in ([uv, "venv", "--python", "3.12", str(venv)], [uv, "pip", "install", "--python", py, "-r", str(REQS)]):
                r = subprocess.run(cmd, capture_output=True, text=True)
                if r.returncode:
                    raise RuntimeError(f"local-desktop: {' '.join(cmd[:3])} failed: {(r.stdout + r.stderr).strip()[-800:]}")
            stamp.write_text(want)
    r = subprocess.run([py, "-c", PROBE], capture_output=True, text=True)
    if "AVB-PROBE-OK" not in r.stdout:
        raise RuntimeError(f"local-desktop: {py} ({how}) cannot run the desktop gate: {[x for x in (r.stderr or r.stdout or "no output").strip().splitlines() if "Warning" not in x][-1:]}. "
                           f"It needs the packages pinned in {REQS.relative_to(APPHOST.parents[3])}: install them into it, or "
                           f"drop --ek python to let ./avb build a pinned uv environment.")
    return py


def gate_bind() -> str:
    """the gate's listen address: this host only, where the operator container can still reach it"""
    a = docker_host_addr()
    return "127.0.0.1" if a == "host.docker.internal" else a


class LocalDesktopOptions(DesktopOptions):
    container: Literal["docker", "modal"] = "docker"
    workdir: str = "~/avb-desktop"
    desktop_port: int = 8000              # the gate (this machine) or this host's end of the ssh tunnel to it (ssh)
    desktop_url: str | None = None        # how the operator container reaches desktop_port (default: the Docker host address)
    cu_port: int = 5010                   # the screen server the gate starts on the desktop (127.0.0.1)
    materials: str | None = None          # a prepared materials folder / URL (default: the task's environment/data/task)
    python: str | None = None             # this machine: a Python with requirements-win.txt (default: a pinned uv env in workdir)
    wipe_app_state: bool = False          # delete the app's own projects / auto-saves instead of moving them aside and back
    ssh: str | None = None                # user@host of a Windows desktop
    ssh_key: str = "~/.ssh/id_ed25519"
    ssh_port: int = 22
    remote_python: str = r"C:\avbp\venv\Scripts\python.exe"
    remote_root: str = r"C:\avbp"


class LocalDesktop(DesktopEnvironment):
    options_model = LocalDesktopOptions

    @staticmethod
    def type() -> str:
        return "avb-local-desktop"

    def make_desktop(self) -> Desktop:
        o = self.options
        if o.ssh:
            user, host = o.ssh.split("@", 1)
            vm = VM(host, "", os.path.expanduser(o.ssh_key), user=user, port=o.ssh_port, known_hosts=True)
            vm.ip = host
            root = o.remote_root.rstrip("\\")
            return SshDesktop(vm, py=o.remote_python, apphost=root + r"\runtime\apphost", root=root, desktop_user=user, sandbox=False,
                              local_port=o.desktop_port, start_cu=o.cu_port, materials=o.materials, desktop_url=o.desktop_url,
                              env={"AVBP_ROOT": root, "AVBP_CU_HOST": f"127.0.0.1:{o.cu_port}",
                                   "AVBP_CU_TOKEN_FILE": root + r"\cu_token",
                                   "AVBP_APP_STATE": "wipe" if o.wipe_app_state else "backup"})
        return HostDesktop(o)


class HostDesktop(Desktop):
    """avb_pro/apphost on this machine, around the agent's turn: runtime.py prepare, gate.py (+ screen server), runtime.py collect."""

    def __init__(self, o: LocalDesktopOptions):
        self.o = o
        self.workdir = Path(o.workdir).expanduser()
        self.rd = self.workdir / "runs" / time.strftime("h%m%d-%H%M%S")
        self.token = secrets.token_hex(32)
        self.gate = None
        self.env = dict(os.environ, AVBP_ROOT=str(self.workdir), AVBP_CU_TOKEN_FILE=str(self.workdir / "cu_token"),
                        AVBP_CU_HOST=f"127.0.0.1:{o.cu_port}", AVBP_APP_STATE="wipe" if o.wipe_app_state else "backup")
        self.python = None

    def _rt(self, *args):
        r = subprocess.run([self.python, str(APPHOST / "runtime.py"), *args], env=self.env, capture_output=True, text=True)
        (self.rd.parent / f"{self.rd.name}.{args[0]}.txt").write_text(r.stdout + r.stderr)
        if r.returncode:
            raise RuntimeError(f"runtime {args[0]} failed: {(r.stdout + r.stderr)[-800:]}")
        return r.stdout

    async def acquire(self) -> DesktopHandle:
        self.rd.mkdir(parents=True, exist_ok=True)
        self.python = await asyncio.to_thread(desktop_python, self.o, self.workdir)
        cuf = self.workdir / "cu_token"
        if not cuf.exists():
            cuf.write_text(secrets.token_hex(32))
        gtf = self.rd / "gate_token"
        gtf.write_text(self.token)
        if os.name != "nt":
            cuf.chmod(0o600); gtf.chmod(0o600)
        host = self.o.desktop_url or f"http://{docker_host_addr()}:{self.o.desktop_port}"
        return DesktopHandle(url=host, token=self.token)

    async def reset(self, task_dir: Path) -> None:
        return None   # done in stage(), once the materials are here

    async def stage(self, task_dir: Path) -> None:
        mat = self.workdir / "materials" / task_dir.name
        if self.o.materials:
            await asyncio.to_thread(self._rt, "fetch", self.o.materials, str(mat))
        else:
            shutil.rmtree(mat, ignore_errors=True); mat.mkdir(parents=True)
            shutil.copyfile(task_dir / "environment" / "desktop" / "task.json", mat / "task.json")
            await asyncio.to_thread(shutil.copytree, package_dir(task_dir), mat / "agent")
        budget = json.loads((mat / "task.json").read_text()).get("deadline_min", 130) * 60
        log = open(self.rd / "gate.txt", "a")
        self.gate = subprocess.Popen([self.python, str(APPHOST / "gate.py"), "--run-dir", str(self.rd), "--host", gate_bind(),
                                      "--port", str(self.o.desktop_port), "--start-cu", str(self.o.cu_port),
                                      "--deadline-ts", str(int(time.time() + budget + 300))], env=self.env, stdout=log, stderr=log)
        for _ in range(90):
            await asyncio.sleep(1)
            if "GATE-UP" in (self.rd / "gate.txt").read_text():
                break
            if self.gate.poll() is not None:
                break
        if "GATE-UP" not in (self.rd / "gate.txt").read_text():
            tail = (self.rd / "gate.txt").read_text()[-800:]
            raise RuntimeError(f"the desktop gate did not start ({self.rd / 'gate.txt'}): {tail or 'no output'}")
        await asyncio.to_thread(self._rt, "prepare", "--materials", str(mat), "--run-dir", str(self.rd), "--harbor")

    async def brief(self) -> str | None:
        return (self.rd / "prompt.md").read_text(encoding="utf-8")

    async def harvest(self, names: list[str], dest: Path) -> None:
        await asyncio.to_thread(self._rt, "collect", "--run-dir", str(self.rd))
        for f in (self.rd / "outputs").glob("*"):
            shutil.copyfile(f, dest / f.name)

    async def logs(self, dest: Path) -> None:
        dest.mkdir(parents=True, exist_ok=True)
        for f in self.rd.glob("*"):
            if f.is_file() and f.name != "gate_token":
                shutil.copyfile(f, dest / f.name)

    async def release(self) -> None:
        if self.gate and self.gate.poll() is None:
            self.gate.terminate()
