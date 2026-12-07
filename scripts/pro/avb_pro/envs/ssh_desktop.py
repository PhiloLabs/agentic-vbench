"""A Windows desktop reached over ssh: a machine set up from the image scripts (windows_vm.py) or your own Windows PC
(local_desktop.py, ssh=...).

On the desktop, in its logged-on session (one-shot interactive scheduled tasks), this runs avb_pro/apphost:
  stage    materials -> runtime.py prepare (task folder, app reset with the starter, the brief with this machine's paths)
  gate     gate.py on 127.0.0.1:<gate_port>: the agent's only route to the desktop (computer tool; shell tool when sandboxed)
  harvest  runtime.py collect (stops the gate, quits the app, copies the deliverables) -> scp back
The operator container reaches the gate through an ssh tunnel from the Harbor host (no inbound port on the desktop besides ssh).
The container gets the gate token only; the screen-server token never leaves the desktop."""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from pathlib import Path

from avb_pro.envs.desktop import Desktop, DesktopHandle
from avb_pro.envs.package import package_dir
from avb_pro.sshhost import SshHost

PRO = Path(__file__).resolve().parents[2]            # scripts/pro
LOGS = ["prompt.md", "prepare.json", "meta.json", "gate.log", "cu_mcp.log", "cu_guard.log", "proc_watch.log", "shell_calls.jsonl", "sandbox_helper.log",
        "start.png", "end.png", "prep.txt", "collect.txt"]


def docker_host_addr() -> str:
    """the address the operator container uses for this host (and the tunnel's bind address)"""
    if sys.platform in ("darwin", "win32"):
        return "host.docker.internal"
    r = subprocess.run(["ip", "-4", "-o", "addr", "show", "docker0"], capture_output=True, text=True)
    for tok in r.stdout.split():
        if "/" in tok and tok[0].isdigit():
            return tok.split("/")[0]
    return "172.17.0.1"


class SshDesktop(Desktop):
    def __init__(self, vm: SshHost, *, py: str, apphost: str, root: str, desktop_user: str, sandbox: bool, local_port: int,
                 gate_port: int = 5100, start_cu: int | None = None, env: dict | None = None, materials: str | None = None,
                 desktop_url: str | None = None, push_runtime: bool = True):
        self.vm, self.py, self.apphost, self.root = vm, py, apphost.rstrip("\\"), root.rstrip("\\")
        self.user, self.sandbox, self.local_port, self.gate_port, self.start_cu = desktop_user, sandbox, local_port, gate_port, start_cu
        self.env, self.materials, self.desktop_url, self.push = dict(env or {}), materials, desktop_url, push_runtime
        self.jid = time.strftime("h%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
        self.rd = rf"{self.root}\runs\{self.jid}"
        self.token = secrets.token_hex(32)
        self.tunnel = None

    # -- remote helpers ---------------------------------------------------------------------------------------------------
    def _ps(self, script, stdin=None, timeout=900, check=True):
        return self.vm.ps(script, stdin, timeout, check)

    def _desk_task(self, name: str, args: str, out: str) -> None:
        """run `python args` in the desktop session (interactive task as the desktop user, elevated), output to `out`"""
        sets = "".join(f'@set "{k}={v}"\r\n' for k, v in self.env.items())
        cmd = f'{sets}@"{self.py}" {args} > "{out}" 2>&1\r\n'
        f = rf"{self.rd}.{name}.cmd"
        self._ps(f"New-Item -ItemType Directory -Force '{self.rd}' | Out-Null; [IO.File]::WriteAllText('{f}', [Console]::In.ReadToEnd()); "
                 f"schtasks /Create /F /TN {name} /TR '{f}' /SC ONCE /ST 23:59 /IT /RU {self.user} /RL HIGHEST | Out-Null; "
                 f"schtasks /Run /TN {name} | Out-Null; 'ok'", cmd)

    async def _wait_for(self, path: str, done: str, fail: tuple[str, ...], mins: float) -> str:
        t0 = time.time()
        while time.time() - t0 < mins * 60:
            await asyncio.sleep(5)
            out = await asyncio.to_thread(self._ps, f"Get-Content '{path}' -ea 0 -Raw", None, 120, False)
            if done in out:
                return out
            if any(f in out for f in fail):
                raise RuntimeError(f"desktop step failed ({path}): {out[-800:]}")
        raise RuntimeError(f"desktop step did not finish in {mins} min ({path})")

    def _push_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            t = os.path.join(d, "rt.tgz")
            with tarfile.open(t, "w:gz") as z:
                z.add(PRO / "avb_pro" / "apphost", arcname="apphost", filter=lambda i: None if "__pycache__" in i.name else i)
            self._ps(f"New-Item -ItemType Directory -Force '{self.root}\\runs' | Out-Null; 'ok'")
            self.vm.put(t, self.root.replace("\\", "/") + "/runs/rt.tgz")
        self._ps(f"cd '{self.root}\\runs'; tar -xzf rt.tgz; robocopy apphost '{self.apphost}' /MIR /NFL /NDL /NJH /NJS /NP | Out-Null; "
                 f"Remove-Item -Recurse -Force apphost, rt.tgz; 'ok'")

    # -- the Desktop contract ---------------------------------------------------------------------------------------------
    async def acquire(self) -> DesktopHandle:
        if self.push:
            await asyncio.to_thread(self._push_runtime)
        bind = docker_host_addr()
        host = self.desktop_url or f"http://{bind}:{self.local_port}"
        fwd = f"{'127.0.0.1' if bind == 'host.docker.internal' else bind}:{self.local_port}:127.0.0.1:{self.gate_port}"
        self.tunnel_err = tempfile.TemporaryFile()
        self.tunnel = subprocess.Popen(self.vm.ssh_base()[:-1] + ["-N", "-o", "ExitOnForwardFailure=yes", "-L", fwd, self.vm.ssh_base()[-1]],
                                       stdout=subprocess.DEVNULL, stderr=self.tunnel_err)
        await asyncio.sleep(3)
        if self.tunnel.poll() is not None:
            self.tunnel_err.seek(0)
            why = self.tunnel_err.read().decode("utf-8", "replace").strip()[-400:]
            raise RuntimeError(f"ssh tunnel to the desktop gate exited ({self.tunnel.returncode}): {why or 'no message'}. "
                               f"Is {fwd.rsplit(':', 2)[0]} already in use (another trial, a stale tunnel)? "
                               f"Pass --ek desktop_port=<free port>.")
        return DesktopHandle(url=host, token=self.token)

    async def reset(self, task_dir: Path) -> None:
        return None   # part of stage(): the app is reset once the materials are on the desktop

    async def stage(self, task_dir: Path) -> None:
        mat = rf"{self.root}\materials\{task_dir.name}"
        if self.materials:   # a prepared materials folder / URL (runtime layout: task.json + agent/)
            await asyncio.to_thread(self._ps, f"& '{self.py}' '{self.apphost}\\runtime.py' fetch '{self.materials}' '{mat}'", None, 3600)
        else:                # the task's own package: environment/data/task as agent/, environment/desktop/task.json
            with tempfile.TemporaryDirectory() as d:
                m = Path(d) / "m"; m.mkdir()
                shutil.copyfile(task_dir / "environment" / "desktop" / "task.json", m / "task.json")
                os.symlink(package_dir(task_dir).resolve(), m / "agent")
                await asyncio.to_thread(self._put_dir_deref, m, mat)
        args = f'"{self.apphost}\\runtime.py" prepare --materials "{mat}" --run-dir "{self.rd}" --harbor' + (" --sandbox" if self.sandbox else "")
        spec = task_dir / "environment" / "desktop" / "task.json"
        budget = json.loads(spec.read_text()).get("deadline_min", 130) * 60 if spec.exists() else 0
        if self.start_cu:   # no screen server at logon on this machine: the gate brings one up, before the app reset needs it
            await self._start_gate(time.time() + budget + 300 if budget else 0)
        await asyncio.to_thread(self._desk_task, "avb-prep", args, rf"{self.rd}.prep.txt")
        await self._wait_for(rf"{self.rd}.prep.txt", "PREPARE-DONE", ("Traceback", "RUN-ERROR"), 40)
        if not self.start_cu:
            await self._start_gate(time.time() + budget if budget else 0)

    def _put_dir_deref(self, m: Path, remote: str) -> None:
        with tempfile.TemporaryDirectory() as d:
            t = os.path.join(d, "m.tar")
            with tarfile.open(t, "w", dereference=True) as z:
                z.add(str(m), arcname="m")
            self.vm.put(t, self.root.replace("\\", "/") + "/runs/m.tar")
        self._ps(f"cd '{self.root}\\runs'; if (Test-Path m) {{ Remove-Item -Recurse -Force m }}; tar -xf m.tar; "
                 f"New-Item -ItemType Directory -Force '{remote}' | Out-Null; robocopy m '{remote}' /MIR /NFL /NDL /NJH /NJS /NP | Out-Null; "
                 f"Remove-Item -Recurse -Force m, m.tar; 'ok'", timeout=3600)

    async def _start_gate(self, deadline_ts: float) -> None:
        tokf = self.env.get("AVBP_CU_TOKEN_FILE")
        if self.start_cu and tokf:   # the screen server this gate starts reads its own token (made once, desktop-side only)
            await asyncio.to_thread(self._ps, f"if (-not (Test-Path '{tokf}')) {{ New-Item -ItemType Directory -Force (Split-Path '{tokf}') | Out-Null; "
                                    f"[IO.File]::WriteAllText('{tokf}', (-join ((1..32) | % {{ '{{0:x2}}' -f (Get-Random -Max 256) }}))) }}; 'ok'")
        await asyncio.to_thread(self._ps, f"New-Item -ItemType Directory -Force '{self.rd}' | Out-Null; "
                                f"[IO.File]::WriteAllText('{self.rd}\\gate_token', [Console]::In.ReadToEnd().Trim()); 'ok'", self.token)
        # a gate left over from an earlier trial on this desktop holds the port: stop that process (only the port's owner)
        await asyncio.to_thread(self._ps, f"Get-NetTCPConnection -LocalPort {self.gate_port} -State Listen -ea 0 | % {{ Stop-Process -Id $_.OwningProcess -Force -ea 0 }}; 'ok'")
        args = (f'"{self.apphost}\\gate.py" --run-dir "{self.rd}" --port {self.gate_port}' + (" --sandbox" if self.sandbox else "")
                + (f" --deadline-ts {int(deadline_ts)}" if deadline_ts else "") + (f" --start-cu {self.start_cu}" if self.start_cu else ""))
        await asyncio.to_thread(self._desk_task, "avb-gate", args, rf"{self.rd}.gate.txt")
        await self._wait_for(rf"{self.rd}.gate.txt", "GATE-UP", ("Traceback",), 5)

    async def brief(self) -> str | None:
        return await asyncio.to_thread(self._ps, f"Get-Content '{self.rd}\\prompt.md' -Raw -Encoding utf8")

    async def harvest(self, names: list[str], dest: Path) -> None:
        await asyncio.to_thread(self._desk_task, "avb-collect", f'"{self.apphost}\\runtime.py" collect --run-dir "{self.rd}"', rf"{self.rd}.collect.txt")
        await self._wait_for(rf"{self.rd}.collect.txt", "COLLECT-DONE", ("Traceback",), 15)
        try:
            await asyncio.to_thread(self.vm.get_dir, self.rd.replace("\\", "/") + "/outputs", str(dest))
        except RuntimeError as e:   # nothing delivered
            print(f"desktop harvest: {e}")
        missing = [n for n in names if not (dest / n).exists()]
        if missing:
            print(f"desktop harvest: missing {missing}")

    async def logs(self, dest: Path) -> None:
        dest.mkdir(parents=True, exist_ok=True)
        for f in ("prep.txt", "collect.txt", "gate.txt"):
            await asyncio.to_thread(self._ps, f"Copy-Item '{self.rd}.{f}' '{self.rd}\\{f}' -ea 0; 'ok'", None, 60, False)
        for f in LOGS:
            r = subprocess.run(["scp", "-P", str(self.vm.port), *self.vm.opts(),
                                f"{self.vm.user}@{self.vm.ip}:{self.rd.replace(chr(92), '/')}/{f}", str(dest / f)], capture_output=True)

    async def release(self) -> None:
        if self.tunnel:
            self.tunnel.terminate()
