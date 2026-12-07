"""Windows GPU VM desktop for the DaVinci Resolve tasks.

    ./avb run <task> -a claude-code -e windows-vm --ek container=docker \
        --ek vm=create --ek gce_zone=<z> [--ek vm_image=<image>] [--ek labels=k=v]
    ./avb run <task> -a claude-code -e windows-vm --ek container=docker --ek vm=attach --ek vm_name=<vm> --ek gce_zone=<z>
    ./avb run <task> -a claude-code -e windows-vm --ek container=docker --ek vm=attach --ek vm_host=<ip>

vm=create starts a fresh VM from the image built by scripts/pro/images/windows-gpu/build_gce.sh and deletes it at stop
(--ek vm_on_stop=stop keeps it, stopped);
vm=attach uses a running VM you made from that image (by name through gcloud, or just its address with vm_host: no gcloud
rights needed on the Harbor host) and leaves it running. The desktop side is ssh_desktop.SshDesktop: the task is staged and
the app reset on the VM, and the agent in the operator container reaches the VM only through its agent gate (computer tool +
the sandboxed inspection shell), over an ssh tunnel. Premiere is not offered here: its sign-in cannot be baked into an image,
so it runs on your own machine (local_desktop.py).
"""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import uuid
from typing import Literal

from avb_pro.envs.desktop import Desktop, DesktopEnvironment, DesktopHandle, DesktopOptions
from avb_pro.envs.ssh_desktop import SshDesktop
from avb_pro.standalone.gce_run import PY, VM


class WindowsVMOptions(DesktopOptions):
    container: Literal["docker", "modal"] = "docker"
    vm: Literal["create", "attach"] = "attach"
    vm_on_stop: Literal["delete", "stop"] = "delete"   # vm=create: what happens to the trial's VM at the end
    vm_name: str | None = None
    vm_host: str | None = None            # attach by address (ssh only)
    vm_image: str | None = None
    vm_image_family: str = "avb-pro-windows-gpu"
    vm_image_project: str | None = None   # the project holding the image (default: gcloud's current project)
    gce_zone: str = "us-central1-a"
    machine_type: str = "n1-standard-8"
    gpu: str = "nvidia-tesla-t4-vws"
    labels: str = ""
    materials: str | None = None          # a prepared materials folder / gs:// / https:// (default: the task's environment/data/task)
    service_account: str | None = None
    ssh_key: str = "~/.ssh/avbp_win"
    sandbox: bool = True                  # the agent user + its inspection shell (docs/PRO_WINDOWS.md "Sandbox")
    desktop_port: int = 8000              # this host's end of the tunnel to the VM's gate (127.0.0.1:5100 on the VM)
    desktop_url: str | None = None        # how the operator container reaches that port (default: the Docker host address)


class WindowsGpuVM(DesktopEnvironment):
    options_model = WindowsVMOptions

    @staticmethod
    def type() -> str:
        return "avb-windows-vm"

    def make_desktop(self) -> Desktop:
        return GceWindowsDesktop(self.options)


def check_options(o: WindowsVMOptions) -> None:
    """clear errors for what would otherwise fail later as a raw gcloud / ssh message"""
    if o.vm == "attach" and not (o.vm_name or o.vm_host):
        raise ValueError("windows-vm: vm=attach (the default) needs the VM to use: --ek vm_name=<your VM> [--ek gce_zone=<zone>] "
                         "or --ek vm_host=<its address>. Or let the trial make one from the image built by "
                         "scripts/pro/images/windows-gpu/build_gce.sh: --ek vm=create [--ek vm_image=<image>] "
                         "[--ek vm_image_project=<project>]. docs/PRO_WINDOWS.md")
    if (o.vm == "create" or not o.vm_host) and not shutil.which("gcloud"):
        raise ValueError("windows-vm: needs the gcloud CLI (installed and logged in) to create / find the VM; "
                         "with a VM you started yourself use --ek vm=attach --ek vm_host=<address>")
    key = os.path.expanduser(o.ssh_key)
    if not os.path.exists(key):
        if o.vm != "create":
            raise ValueError(f"windows-vm: ssh key {key} not found. The VM accepts the key whose .pub is in its "
                             f"avbp-ssh-pubkey metadata; pass it with --ek ssh_key=<private key>")
        os.makedirs(os.path.dirname(key), exist_ok=True)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "avb-pro-win", "-f", key], check=True)


class GceWindowsDesktop(SshDesktop):
    def __init__(self, o: WindowsVMOptions):
        check_options(o)
        self.o = o
        self.created = False
        vm = VM(o.vm_name or "avb-pro-win-" + uuid.uuid4().hex[:6], o.gce_zone, os.path.expanduser(o.ssh_key))
        if o.vm_host:
            vm.ip = o.vm_host
        super().__init__(vm, py=PY, apphost=r"C:\avbp\runtime\apphost", root=r"C:\avbp", desktop_user="avbp", sandbox=o.sandbox,
                         local_port=o.desktop_port, materials=o.materials, desktop_url=o.desktop_url,
                         env={"AVBP_APP_STATE": "wipe"})   # the benchmark's own VM: nothing of a user's to keep

    async def acquire(self) -> DesktopHandle:
        o, vm = self.o, self.vm
        if o.vm == "create":
            img = (["--image", o.vm_image] if o.vm_image else ["--image-family", o.vm_image_family]) + \
                (["--image-project", o.vm_image_project] if o.vm_image_project else [])
            gs = (o.materials or "").startswith("gs://")
            scopes = ((["--service-account", o.service_account] if o.service_account else []) + ["--scopes", "storage-ro"]
                      if gs else ["--no-scopes", "--no-service-account"])
            try:
                await asyncio.to_thread(vm.create, img, o.labels, scopes, o.machine_type, o.gpu)
            except RuntimeError as e:
                raise RuntimeError(f"windows-vm: could not create VM {vm.name} from {' '.join(img[:2])} in {o.gce_zone}: {e}. "
                                   f"Build the image first (scripts/pro/images/windows-gpu/build_gce.sh), or name one with "
                                   f"--ek vm_image / vm_image_project; check GPU quota for {o.gpu} in that zone.") from e
            self.created = True
        elif not o.vm_host:
            try:
                await asyncio.to_thread(vm.start)
            except RuntimeError as e:
                raise RuntimeError(f"windows-vm: VM {vm.name} not found or not startable in zone {o.gce_zone} "
                                   f"(--ek vm_name / gce_zone): {e}") from e
        if not o.vm_host:
            await asyncio.to_thread(vm.addr)
        await asyncio.to_thread(vm.wait_ssh)
        await asyncio.to_thread(vm.wait_desktop)
        return await super().acquire()

    async def release(self) -> None:
        await super().release()
        if self.created:
            await asyncio.to_thread(self.vm.gc, "delete" if self.o.vm_on_stop == "delete" else "stop", self.vm.name,
                                    *(["--quiet"] if self.o.vm_on_stop == "delete" else []))
