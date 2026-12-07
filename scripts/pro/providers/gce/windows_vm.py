"""Optional GCE provider for the Resolve tasks: each trial gets a Windows GPU VM on Google Compute Engine, in gcloud's
current project, from the image built by build_image.sh (this folder).

    ./avb run <task> -a claude-code -e gce-windows-vm --ek gce_zone=<z> [--ek vm_image=<image>] [--ek labels=k=v]
    ./avb run <task> -a claude-code -e gce-windows-vm --ek vm=attach --ek vm_name=<vm> --ek gce_zone=<z>

vm=create (default) starts a fresh VM and deletes it at stop (--ek vm_on_stop=stop keeps it, stopped); vm=attach starts a VM
you made from the image (by name) and leaves it running. Everything after the VM is up is the cloud-neutral
avb_pro.envs.windows_vm (the same as -e windows-vm --ek vm_host=<address>).
"""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import uuid
from typing import Literal

from avb_pro.envs.desktop import Desktop
from avb_pro.envs.windows_vm import WindowsDesktop, WindowsGpuVM, WindowsVMOptions

from providers.gce.gce_run import VM


class GceWindowsVMOptions(WindowsVMOptions):
    vm: Literal["create", "attach"] = "create"
    vm_on_stop: Literal["delete", "stop"] = "delete"   # vm=create: what happens to the trial's VM at the end
    vm_name: str | None = None
    vm_image: str | None = None
    vm_image_family: str = "avb-pro-windows-gpu"
    vm_image_project: str | None = None   # the project holding the image (default: gcloud's current project)
    gce_zone: str = "us-central1-a"
    machine_type: str = "n1-standard-8"
    gpu: str = "nvidia-tesla-t4-vws"
    labels: str = ""


class GceWindowsVM(WindowsGpuVM):
    options_model = GceWindowsVMOptions

    @staticmethod
    def type() -> str:
        return "avb-gce-windows-vm"

    def make_desktop(self) -> Desktop:
        o = self.options
        if o.vm == "attach" and not o.vm_name:
            raise ValueError("gce-windows-vm: vm=attach needs --ek vm_name=<your VM> [--ek gce_zone=<zone>]")
        if not shutil.which("gcloud"):
            raise ValueError("gce-windows-vm: needs the gcloud CLI (installed, logged in, project set)")
        key = os.path.expanduser(o.ssh_key)
        if not os.path.exists(key):
            if o.vm == "attach":
                raise ValueError(f"gce-windows-vm: ssh key {key} not found; the VM accepts the key whose .pub is in its "
                                 f"avbp-ssh-pubkey metadata (--ek ssh_key=<private key>)")
            os.makedirs(os.path.dirname(key), exist_ok=True)
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "avb-pro-win", "-f", key], check=True)
        return GceWindowsDesktop(o, VM(o.vm_name or "avb-pro-win-" + uuid.uuid4().hex[:6], o.gce_zone, key))


class GceWindowsDesktop(WindowsDesktop):
    def __init__(self, o: GceWindowsVMOptions, vm: VM):
        super().__init__(o, vm)
        self.created = False

    async def acquire(self):
        o, vm = self.o, self.vm
        if o.vm == "create":
            img = (["--image", o.vm_image] if o.vm_image else ["--image-family", o.vm_image_family]) + \
                (["--image-project", o.vm_image_project] if o.vm_image_project else [])
            try:
                await asyncio.to_thread(vm.create, img, o.labels, o.machine_type, o.gpu)
            except RuntimeError as e:
                raise RuntimeError(f"gce-windows-vm: could not create VM {vm.name} from {' '.join(img[:2])} in {o.gce_zone}: {e}. "
                                   f"Build the image first (scripts/pro/providers/gce/build_image.sh), or name one with "
                                   f"--ek vm_image / vm_image_project; check GPU quota for {o.gpu} in that zone.") from e
            self.created = True
        else:
            try:
                await asyncio.to_thread(vm.start)
            except RuntimeError as e:
                raise RuntimeError(f"gce-windows-vm: VM {vm.name} not found or not startable in zone {o.gce_zone}: {e}") from e
        await asyncio.to_thread(vm.addr)
        return await super().acquire()

    async def release(self) -> None:
        await super().release()
        if self.created:
            await asyncio.to_thread(self.vm.gc, "delete" if self.o.vm_on_stop == "delete" else "stop", self.vm.name,
                                    *(["--quiet"] if self.o.vm_on_stop == "delete" else []))
