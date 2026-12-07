"""Windows GPU machine desktop for the DaVinci Resolve tasks: any machine set up with scripts/pro/images/windows-gpu/
(a cloud VM from any provider, or a PC), reached over ssh.

    ./avb run <task> -a claude-code -e windows-vm --ek vm_host=<address> [--ek ssh_key=~/.ssh/avbp_win]

The machine is used as it is and left running. The desktop side is ssh_desktop.SshDesktop: the task is staged and the app
reset on the machine, and the agent in the operator container reaches it only through its agent gate (computer tool + the
sandboxed inspection shell), over an ssh tunnel. To have each trial create its own cloud VM, use a provider environment
(scripts/pro/providers/). Premiere is not offered here: its sign-in cannot be baked into an image, so it runs on your own
machine (local_desktop.py).
"""
from __future__ import annotations

import os
from typing import Literal

from avb_pro.envs.desktop import Desktop, DesktopEnvironment, DesktopOptions
from avb_pro.envs.ssh_desktop import SshDesktop
from avb_pro.sshhost import PY, SshHost


class WindowsVMOptions(DesktopOptions):
    container: Literal["docker", "modal"] = "docker"
    vm_host: str | None = None            # the machine's address (ssh)
    ssh_key: str = "~/.ssh/avbp_win"      # the private key whose .pub you gave bootstrap.ps1
    ssh_port: int = 22
    materials: str | None = None          # a prepared materials folder / https:// (default: the task's environment/data/task)
    sandbox: bool = True                  # the agent user + its inspection shell (docs/PRO_WINDOWS.md "Sandbox")
    desktop_port: int = 8000              # this host's end of the tunnel to the machine's gate (127.0.0.1:5100 there)
    desktop_url: str | None = None        # how the operator container reaches that port (default: the Docker host address)


class WindowsGpuVM(DesktopEnvironment):
    options_model = WindowsVMOptions

    @staticmethod
    def type() -> str:
        return "avb-windows-vm"

    def make_desktop(self) -> Desktop:
        o = self.options
        if not o.vm_host:
            raise ValueError("windows-vm: needs the machine to use: --ek vm_host=<address> of a Windows GPU machine set up with "
                             "scripts/pro/images/windows-gpu/ (docs/PRO_WINDOWS.md)")
        return WindowsDesktop(o, SshHost(o.vm_host, check_key(o.ssh_key), port=o.ssh_port))


def check_key(path: str) -> str:
    key = os.path.expanduser(path)
    if not os.path.exists(key):
        raise ValueError(f"windows-vm: ssh key {key} not found; pass the private key whose .pub the machine accepts "
                         f"(bootstrap.ps1) with --ek ssh_key=<private key>")
    return key


class WindowsDesktop(SshDesktop):
    """the machine is benchmark-only (bootstrap.ps1's desktop user): the app's own state is wiped, not backed up"""

    def __init__(self, o: WindowsVMOptions, host: SshHost):
        self.o = o
        super().__init__(host, py=PY, apphost=r"C:\avbp\runtime\apphost", root=r"C:\avbp", desktop_user="avbp", sandbox=o.sandbox,
                         local_port=o.desktop_port, materials=o.materials, desktop_url=o.desktop_url,
                         env={"AVBP_APP_STATE": "wipe"})

    async def acquire(self):
        import asyncio
        await asyncio.to_thread(self.vm.wait_ssh)
        await asyncio.to_thread(self.vm.wait_desktop)
        return await super().acquire()
