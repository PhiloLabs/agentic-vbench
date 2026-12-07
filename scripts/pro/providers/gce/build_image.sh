#!/usr/bin/env bash
# build_image.sh -- optional GCE provider: build the Windows GPU image for the app tasks on Google Compute Engine
# (gcloud + PowerShell over ssh). The setup itself is the cloud-neutral scripts/pro/images/windows-gpu/ (docs/PRO_WINDOWS.md).
#
#   RESOLVE_INSTALLER=<path|https URL> ./build_image.sh [--base server2022|image:PROJECT/IMAGE] [--zone Z] [--name N]
#        [--image-name I] [--labels k=v,...] [--delete-builder] [--resume-from STEP|image --name EXISTING_BUILDER]
#        [--pre-setup FILE.ps1]   (your own first step for a base image that needs cleaning, e.g. a pre-loaded Windows 10 image)
#
# Steps: builder VM (n1-standard-8 + 1x T4 virtual-workstation GPU, 200 GB) from the base image -> bootstrap.ps1 (sshd, desktop
# user) -> payload over ssh -> setup.ps1 -Chain runs the rest ON the builder (SYSTEM task, survives its own reboots and this
# machine going offline; progress on serial port 1): setup\10_base (autologon, UAC on, no lock screen) -> 20_gpu (NVIDIA GRID driver for the T4 vWS GPU, below) -> reboot -> 30_tools (Python,
# Node + Claude Code, Git, ffmpeg) -> 40_resolve (YOUR installer, sha256-pinned) -> 50_runtime (task runtime, token-guarded screen
# server) -> reboot -> 60_firstrun (Resolve's first-start dialogs) -> 70_sandbox (agent sandbox, writable-path scan) ->
# 90_verify -> the builder powers itself off -> image (family avb-pro-windows-gpu).
# Needs: gcloud (project set), ssh/scp, an inbound tcp:22 firewall rule for your IP on the VPC (not created here).
# Windows licence: --base server2022 uses Google's licence-included Windows Server 2022 image (licence billed by GCE).
# --base image:... is your own image (e.g. an imported Windows 10/11): you must hold the licence for it (docs/PRO_WINDOWS.md).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); PRO=$(cd "$HERE/../.." && pwd); WIN="$PRO/images/windows-gpu"
BASE=server2022; ZONE=${ZONE:-us-central1-a}; NAME=avbp-win-build-$(date +%m%d%H%M); IMAGE=""; LABELS=""; DELETE=0; RESUME=""
MT=${MT:-n1-standard-8}; GPU=${GPU:-nvidia-tesla-t4-vws}; DISK=${DISK:-200}
while [ $# -gt 0 ]; do case "$1" in
  --base) BASE=$2; shift 2;; --zone) ZONE=$2; shift 2;; --name) NAME=$2; shift 2;; --image-name) IMAGE=$2; shift 2;;
  --labels) LABELS=$2; shift 2;; --delete-builder) DELETE=1; shift;; --resume-from) RESUME=$2; shift 2;; --pre-setup) PRE=$2; shift 2;;
  *) echo "unknown arg $1"; exit 2;; esac; done
: "${RESOLVE_INSTALLER:?set RESOLVE_INSTALLER to your DaVinci Resolve 21.0.3 Windows installer (path or https URL)}"
# NVIDIA GRID (vWS) driver for GCE's T4/L4 virtual-workstation GPUs, from Google's public driver bucket. 582.16 = vGPU 19.4,
# the build the calibration runs used.
GPU_DRIVER=${GPU_DRIVER:-https://storage.googleapis.com/nvidia-drivers-us-public/GRID/vGPU19.4/582.16_grid_win10_win11_server2022_server2025_dch_64bit_international.exe}
GPU_DRIVER_SHA256=${GPU_DRIVER_SHA256:-23758d7365f3e421d481b5c40290f0cc6a1ff44dcf0f50add1d06761cf2a7ae8}
IMAGE=${IMAGE:-avbp-win-resolve-$(date +%Y%m%d-%H%M)}
KEY=${AVBP_SSH_KEY:-$HOME/.ssh/avbp_win}
[ -f "$KEY" ] || ssh-keygen -q -t ed25519 -N '' -C avbp-win -f "$KEY"
LOG=${AVBP_BUILD_LOG:-$PWD/build_$NAME.log}
say() { echo "$(date +%H:%M:%S) $*" | tee -a "$LOG"; }
case "$BASE" in
  server2022) SRC=(--image-family windows-2022 --image-project windows-cloud);;
  image:*) P=${BASE#image:}; if [[ $P == */* ]]; then SRC=(--image "${P#*/}" --image-project "${P%%/*}"); else SRC=(--image "$P"); fi;;
  *) echo "--base server2022|image:[PROJECT/]IMAGE"; exit 2;;
esac
STARTUP=$(mktemp -t avbp_startup.XXXXXX); cat "$HERE/metadata_key.ps1" "$WIN/bootstrap.ps1" > "$STARTUP"
if [ -z "$RESUME" ]; then
say "builder $NAME in $ZONE from $BASE ($MT + $GPU)"
gcloud compute instances create "$NAME" --zone "$ZONE" --machine-type "$MT" --accelerator "type=$GPU,count=1" \
  --maintenance-policy TERMINATE "${SRC[@]}" --boot-disk-size "${DISK}GB" --boot-disk-type pd-balanced --no-scopes --no-service-account \
  --metadata-from-file windows-startup-script-ps1="$STARTUP" --metadata avbp-ssh-pubkey="$(cat "$KEY.pub")" \
  ${LABELS:+--labels "$LABELS"} >>"$LOG" 2>&1
elif [ "$RESUME" = image ]; then say "waiting for builder $NAME (setup chain already started)"
else say "resuming builder $NAME from $RESUME"; gcloud compute instances start "$NAME" --zone "$ZONE" >>"$LOG" 2>&1 || true; fi
IP=$(gcloud compute instances describe "$NAME" --zone "$ZONE" --format='value(networkInterfaces[0].accessConfigs[0].natIP)')
SSH=(ssh -i "$KEY" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=15 -o ServerAliveInterval=30 "avbp@$IP")
rps() { "${SSH[@]}" "$@" 2>&1 | tee -a "$LOG"; return "${PIPESTATUS[0]}"; }
wait_ssh() {  # up to 25 min (first boot of a Windows image)
  for i in $(seq 1 100); do "${SSH[@]}" 'echo ready' >/dev/null 2>&1 && { say "ssh up ($IP)"; return 0; }; sleep 15; done
  say "ssh never came up"; return 1; }
if [ "$RESUME" != image ]; then
wait_ssh
say "payload"
tar -C "$PRO" -czf /tmp/avbp_payload_$$.tgz --exclude __pycache__ images/windows-gpu avb_pro/apphost
"${SSH[@]}" 'New-Item -ItemType Directory -Force C:\avbp\src | Out-Null' >/dev/null
scp -i "$KEY" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR /tmp/avbp_payload_$$.tgz "avbp@$IP:C:/avbp/src/payload.tgz"
rm -f /tmp/avbp_payload_$$.tgz
rps 'cd C:\avbp\src; tar -xzf payload.tgz; Remove-Item payload.tgz; "payload ok"'
if [ -n "${PRE:-}" ]; then   # idempotent: also on a resume
  say "== pre-setup $(basename "$PRE")"
  scp -i "$KEY" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR "$PRE" "avbp@$IP:C:/avbp/src/pre_setup.ps1"
  rps 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\avbp\src\pre_setup.ps1' || { say "FAILED pre-setup"; exit 1; }
fi
# the setup runs ON the builder as a SYSTEM task chain (setup.ps1 -Chain) that reboots itself where needed and powers the VM
# off when done: nothing below depends on this machine staying online. Re-run with --resume-from image to pick it up again.
  INST="$RESOLVE_INSTALLER"
  if [ -f "$RESOLVE_INSTALLER" ]; then
    say "uploading installer (from this machine)"
    scp -i "$KEY" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR "$RESOLVE_INSTALLER" "avbp@$IP:C:/avbp/src/DaVinci_Resolve_Windows.exe"
    INST='C:\avbp\src\DaVinci_Resolve_Windows.exe'
  fi
  FROM=${RESUME:-10_base.ps1}
  # lines already on the serial port (an earlier chain on this builder) are not this chain's result
  BASE_LINES=$(gcloud compute instances get-serial-port-output "$NAME" --zone "$ZONE" --port 1 2>/dev/null | grep -a -c 'AVBP-BUILD-' || true)
  say "starting the setup chain on the builder from $FROM"
  printf '%s\n%s\n%s\n%s\n%s\n' "$FROM" "$INST" "${RESOLVE_SHA256:-}" "$GPU_DRIVER" "$GPU_DRIVER_SHA256" | rps 'shutdown /a 2>$null; $l = @([Console]::In.ReadToEnd() -split "`n" | % { $_.Trim() });
    @{ next = $l[0]; installer = $l[1]; sha256 = $l[2]; gpu_driver = $l[3]; gpu_driver_sha256 = $l[4] } | ConvertTo-Json | Set-Content C:\avbp\build_state.json -Encoding ascii
    $a = New-ScheduledTaskAction -Execute powershell.exe -Argument "-NoProfile -ExecutionPolicy Bypass -File C:\avbp\src\images\windows-gpu\setup.ps1 -Chain"
    $t = New-ScheduledTaskTrigger -AtStartup; $t.Delay = "PT90S"
    Register-ScheduledTask -TaskName avbp-build-chain -Action $a -Trigger $t -User SYSTEM -RunLevel Highest -Force | Out-Null
    Start-ScheduledTask avbp-build-chain; "chain started"'
fi
seen=0; ok=0; BASE_LINES=${BASE_LINES:-0}
while true; do   # poll: the guest's progress lines (serial port 1) and the VM state; ssh only to show the log tail
  sleep 60
  st0=$(gcloud compute instances describe "$NAME" --zone "$ZONE" --format='value(status)')
  [ "$RESUME" = image ] && [ "$st0" = TERMINATED ] && [ "$seen" = 0 ] && { ok=1; say "builder already off: taking its disk (check C:\\avbp\\runs\\BUILD-OK on a VM from the image)"; }
  ser=$(gcloud compute instances get-serial-port-output "$NAME" --zone "$ZONE" --port 1 2>/dev/null | grep -a -o 'AVBP-BUILD-.*' |
        tail -n +$((BASE_LINES + 1)) || true)
  # resuming an image wait without knowing which chain wrote what: the last result line decides
  [ "$RESUME" = image ] && ser=$(printf '%s\n' "$ser" | grep -E 'AVBP-BUILD-(OK|FAIL)' | tail -1)
  n=$(printf '%s\n' "$ser" | grep -c . || true)
  if [ "$n" -gt "$seen" ]; then printf '%s\n' "$ser" | tail -n $((n - seen)) | while read -r l; do say "guest: $l"; done; seen=$n; fi
  st=$(gcloud compute instances describe "$NAME" --zone "$ZONE" --format='value(status)')
  if [ "$RESUME" = image ] && [ "$st" != TERMINATED ]; then continue; fi   # image wait: decide once the builder is off
  if printf '%s' "$ser" | grep -q 'AVBP-BUILD-FAIL'; then say "BUILD FAILED on the builder (C:\avbp\runs\build.log; builder $NAME kept)"; exit 1; fi
  printf '%s' "$ser" | grep -q 'AVBP-BUILD-OK' && ok=1   # sticky: a powered-off VM's serial log can no longer be read
  if [ "$ok" = 1 ]; then
    [ "$st" = TERMINATED ] && break
  elif [ "$st" = TERMINATED ]; then say "builder is off without a result line: start it and read C:\avbp\runs\build.log"; exit 1; fi
done
say "setup chain finished (BUILD-OK); builder powered itself off"
say "creating image $IMAGE"
gcloud compute images create "$IMAGE" --source-disk "$NAME" --source-disk-zone "$ZONE" --family avb-pro-windows-gpu \
  --guest-os-features WINDOWS,UEFI_COMPATIBLE,GVNIC,VIRTIO_SCSI_MULTIQUEUE ${LABELS:+--labels "$LABELS"} \
  --description "agentic-vbench-pro Windows app image: $BASE + NVIDIA GRID 582.16 + DaVinci Resolve (user-supplied) + runtime" >>"$LOG" 2>&1
say "IMAGE-OK $IMAGE"
if [ "$DELETE" = 1 ]; then gcloud compute instances delete "$NAME" --zone "$ZONE" --quiet >>"$LOG" 2>&1; say "builder deleted"
else say "builder $NAME left STOPPED (delete it with: gcloud compute instances delete $NAME --zone $ZONE)"; fi
