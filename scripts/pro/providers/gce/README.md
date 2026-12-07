# GCE provider (optional)

Runs the Windows desktop tasks on Google Compute Engine: builds the Windows GPU image with the cloud-neutral setup in
`scripts/pro/images/windows-gpu/`, and gives each trial a fresh VM from it. Needs the `gcloud` CLI (logged in, project set),
GPU quota for `nvidia-tesla-t4-vws` in your zone, and an inbound `tcp:22` firewall rule for your IP (not created here).

| file | what |
|---|---|
| `build_image.sh` | builder VM -> setup steps on the VM itself -> image family `avb-pro-windows-gpu` |
| `metadata_key.ps1` | startup-script prelude: your ssh public key from instance metadata, then `bootstrap.ps1` |
| `windows_vm.py` | Harbor environment `-e gce-windows-vm` (a VM per trial, or `vm=attach` by name) |
| `gce_run.py` | the same without Harbor: one run on a fresh VM, run folder back to this machine |

## Build the image

```
RESOLVE_INSTALLER=./DaVinci_Resolve_21.0.3_Windows.exe \
  scripts/pro/providers/gce/build_image.sh --base server2022 --labels team=me
```

- `--base server2022` (default) starts from Google's licence-included Windows Server 2022 image; GCE bills the licence. A
  Windows 10/11 client image is bring-your-own-licence: import your own (`gcloud compute images import ... --byol`) and pass
  `--base image:PROJECT/IMAGE`; Microsoft's terms for client Windows on cloud hosts require sole-tenant nodes.
- GPU driver: NVIDIA's GRID 582.16 for the T4/L4 virtual-workstation types, from Google's public driver bucket (pinned
  SHA256; `GPU_DRIVER=` / `GPU_DRIVER_SHA256=` to change it). The vWS licence comes with the GPU type.
- Your ssh key: `~/.ssh/avbp_win` (made if missing), handed to the VM through instance metadata. The installer can be a local
  path or an `https://` URL. Another Resolve build: `RESOLVE_SHA256=`.
- Everything after the payload runs ON the builder (`setup.ps1 -Chain`, progress on serial port 1); the builder powers itself
  off and the script turns its disk into the image. If your machine goes offline, rerun with
  `--resume-from image --name <builder>`; a failed step: `--resume-from <step> --name <builder>` (the builder is kept; read
  `C:\avbp\runs\build.log` over ssh). `--pre-setup your.ps1` runs first on a base image that needs cleaning.

## Run under Harbor

```
./avb run resolve-kitchen-scene-fine-cut -a oracle -e gce-windows-vm --ek gce_zone=<zone>
./avb run resolve-kitchen-scene-fine-cut -a claude-code -m anthropic/<model> -e gce-windows-vm --ek gce_zone=<zone> --ek labels=team=me
./avb run resolve-kitchen-scene-fine-cut -a oracle -e gce-windows-vm --ek vm=attach --ek vm_name=<vm> --ek gce_zone=<zone>
```

`vm=create` (default) makes a VM from the image family (or `--ek vm_image=`, `vm_image_project=`) and deletes it at stop
(`--ek vm_on_stop=stop` keeps it, stopped). The VM gets no service account. Everything else is `-e windows-vm`.

## Run without Harbor

```
python scripts/pro/providers/gce/gce_run.py --task resolve-kitchen-scene-fine-cut \
  --materials https://huggingface.co/datasets/philo-labs/agentic-vbench-pro/resolve/<rev>/tasks/resolve-kitchen-scene-fine-cut/ \
  --mode reference --out runs/
ANTHROPIC_API_KEY=... python scripts/pro/providers/gce/gce_run.py ... --mode agent --sandbox --model <model>
python scripts/pro/avb_pro/standalone/grade.py --materials <local copy> --run runs/<jid>
```

- One fresh VM per run, labelled as you ask, stopped (never deleted) at the end; the VM powers itself off 15 minutes after the
  run unless this machine pulled it (pick it up later with `--collect JID --reuse-vm NAME`).
- `--mode reference` copies the golden deliverables into place (must grade >= 0.95); `--mode noop` delivers nothing (must
  grade ~ 0); `--mode agent` runs the agent until the task's deadline (130 min for Resolve).
