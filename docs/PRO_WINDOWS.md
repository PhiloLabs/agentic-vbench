---
title: Pro desktop tasks on Windows (and macOS)
summary: Build the Windows GPU image for the DaVinci Resolve tasks, run a task on a cloud VM or on your own machine, grade it; licences you need.
read_when: Building the Windows image, running a Resolve or Premiere task, running any desktop task on a machine where the app is installed, or checking what the sandbox enforces.
---

# Pro desktop tasks on Windows (and macOS)

Tasks: `resolve-dinner-scene-cut` and `resolve-kitchen-scene-fine-cut` (DaVinci Resolve 21 free),
`premiere-padel-club-recap` (Adobe Premiere Pro 26, local only). Harbor-level contract: `docs/PRO_RUNTIME.md`.

## Pieces

| path | runs on | what |
|---|---|---|
| `scripts/pro/images/windows-gpu/` | your machine + a GCE builder | image build: `build_gce.sh`, `bootstrap.ps1`, `setup.ps1`, `setup/NN_*.ps1` |
| `scripts/pro/avb_pro/apphost/` | the app machine (VM or your PC/Mac) | runtime: stage, app reset, guarded screen server, computer MCP, agent launch, sandbox, harvest |
| `scripts/pro/avb_pro/standalone/` | your machine | `gce_run.py` (fresh VM per run), `local_run.py` (this machine), `grade.py` |
| `scripts/pro/avb_pro/envs/{windows_vm,local_desktop,ssh_desktop}.py` | Harbor host | Harbor's desktop environments (`-e windows-vm`, `-e local-desktop`) on the same runtime |
| `scripts/pro/avb_pro/apphost/gate.py`, `scripts/pro/avb_pro/desktop_mcp.py` | app machine / operator container | the agent gate and its MCP shims (`avb-desktop-mcp computer|shell`) |
| `scripts/pro/avb_pro/audit.py` | anywhere | post-run audit of the agent's trajectory (clean / assisted / VOID) |
| `scripts/pro/images/grader-gui/Dockerfile` | Linux / Docker | grader for the three tasks (no app, no GPU) |

## Licences you need

- **Windows.** The default, `build_gce.sh --base server2022`, starts from Google's licence-included Windows Server 2022 image;
  GCE bills the licence (proven from scratch twice). A Windows 10/11 client image is the bring-your-own-licence option: import your own licensed image
  (`gcloud compute images import ... --byol`) and pass `--base image:PROJECT/IMAGE`. On GCE, Microsoft's terms for client
  Windows on cloud hosts require sole-tenant nodes; that is your responsibility. Our own calibration runs used a Windows 10
  image (T4 virtual-workstation GPU) with no GCE licence attached.
- **DaVinci Resolve (free).** Blackmagic Design's installer is never bundled or redistributed. Download it yourself
  (website, or `setup/get_resolve.py` with your own registration details) and pass it to the build. The build checks it
  against the pinned SHA256 of 21.0.3 build 7; another build needs `RESOLVE_SHA256=` and a re-check of the tasks
  (golden >= 0.95, starter ~ 0).
- **Adobe Premiere Pro.** Install and sign in yourself; your Adobe plan must allow the machine you run on. Never baked into
  an image (the sign-in cannot be).
- **NVIDIA GRID driver.** Google's public copy for its vWS GPU types; the vWS licence comes with the GPU type
  (`nvidia-tesla-t4-vws`, `nvidia-l4-vws`).

## Build the image (GCE)

```
RESOLVE_INSTALLER=./DaVinci_Resolve_21.0.3_Windows.exe \
  scripts/pro/images/windows-gpu/build_gce.sh --base server2022 --labels team=me
```

- Needs `gcloud` with a project set, GPU quota for `nvidia-tesla-t4-vws` in the zone, and an inbound `tcp:22` firewall rule
  for your IP (not created by the script). Your ssh key: `~/.ssh/avbp_win` (made if missing), handed to the VM through
  instance metadata.
- The installer can also be an `https://` URL or `gs://` object; the builder then downloads it itself.
- After the payload is copied, everything runs ON the builder (`setup.ps1 -Chain` as a SYSTEM task across its own reboots);
  the builder powers itself off when done and the script turns its disk into an image in family `avb-pro-windows-gpu`. If
  your machine goes offline, rerun with `--resume-from image --name <builder>`; a failed step:
  `--resume-from <step> --name <builder>` (the builder is kept; read `C:\avbp\runs\build.log` over ssh).
- A base image that ships other software: `--pre-setup your.ps1` runs first (e.g. disable its own screen server on :5000,
  or move `C:\avbp` to a data partition when C: cannot grow: the build needs ~25 GB). The steps then replace an older
  Resolve and reinstall the GRID driver cleanly.
- Running the steps by hand on a machine you prepared (`setup.ps1`): elevated, `powershell -ExecutionPolicy Bypass -File
  setup.ps1 -Installer ...` (client Windows blocks scripts by default).
- Steps: `10_base` (desktop user `avbp` with autologon, password only in the LSA secret; UAC on; no lock screen),
  `20_gpu` (GRID 582.16), `30_tools` (Python 3.12.10, Node 24 + Claude Code 2.1.325, Git, ffmpeg 9.1; all SHA256-pinned),
  `40_resolve`, `50_runtime` (runtime + token-guarded screen server at logon, 1920x1200, RDP disconnect returns to the
  console), `60_firstrun` (walks Resolve's first-start screens once), `70_sandbox`, `90_verify`.
- About an hour; most of it is the driver, Resolve and the sandbox scan.

## Materials layout

One folder per task (a dataset revision, a `gs://` prefix, or a local folder):

```
task.json        app, deadline, starter, setup steps, deliverables (with {TASK_DIR} {MEDIA_DIR} {OUT_DIR}), grader command
agent/           copied to the task folder on the app machine; brief.md has the same placeholders
reference/       the golden deliverables (the oracle)
verifier/        the grader (Linux only; never copied to the app machine)
manifest.json    for https sources: every file with bytes + sha256
```

Media paths inside starter projects are rewritten to the staged media at stage time (Resolve disk-database projects:
`apphost/dbreloc.py`; `.drp` packages: the task's own `setup_media.py`; `.prproj`: `apps.Premiere.relocate`).

## Run on a cloud VM

```
python scripts/pro/avb_pro/standalone/gce_run.py --task resolve-kitchen-scene-fine-cut \
  --materials gs://YOUR_BUCKET/materials/resolve-kitchen-scene-fine-cut --mode reference --out runs/
ANTHROPIC_API_KEY=... python .../gce_run.py ... --mode agent --sandbox --model claude-opus-5-5
python scripts/pro/avb_pro/standalone/grade.py --materials <local copy> --run runs/<jid>
```

- One fresh VM per run, labelled as you ask, stopped (never deleted) at the end; the VM powers itself off 15 minutes after the
  run unless the host pulled it (pick it up later with `--collect JID --reuse-vm NAME`).
- `--mode reference` copies the golden deliverables into place (the oracle, must grade >= 0.95); `--mode noop` delivers
  nothing (must grade ~ 0); `--mode agent` runs the agent until the task's deadline (130 min for Resolve).
- The runtime runs in the desktop session; the app is started non-elevated; the agent's prompt is the brief plus a harness note
  (`apphost/notes/`). Each tool result carries the minutes left; up to 3 one-line nudges when a turn ends with time left and
  nothing delivered; hard kill at deadline + 2 min; files written after the deadline count only as they were at the deadline.

## Run on your own machine

```
python scripts/pro/avb_pro/standalone/local_run.py --task premiere-padel-club-recap --materials <src> --mode reference --grade
```

- Windows or macOS with the app installed (Premiere: signed in), Python 3.12 with
  `scripts/pro/images/windows-gpu/setup/requirements-win.txt`. It starts the guarded screen server for this desktop
  (`--cu-port`, default 5000), stages under `~/avbp`, and resets the app. Your own app state (Resolve's local project
  library, Gallery and recent list; Premiere's auto-saves) is moved to `~/avbp/app_backup/<stamp>/` first and moved back
  after the run (the run's own projects stay in that folder's `benchmark/`); set `AVBP_APP_STATE=wipe` to delete it
  instead. **The agent takes over the desktop:** use a dedicated machine or user account.
- macOS: grant Accessibility and Screen Recording to that Python. No sandbox on local runs (the agent gets only the computer
  tool, no shell).

## Run under Harbor

```
./avb run resolve-kitchen-scene-fine-cut -a oracle -e windows-vm --ek vm=attach --ek vm_host=<VM address> --ek ssh_key=~/.ssh/k
./avb run resolve-kitchen-scene-fine-cut -a claude-code -m anthropic/claude-opus-5-5 -e windows-vm --ek vm=create --ek gce_zone=<z>
./avb run premiere-padel-club-recap -a claude-code -e local-desktop [--ek python=<py>] [--ek wipe_app_state=true] \
    [--ek ssh=user@pc --ek remote_python=... --ek remote_root=...]
```

- Docker for the operator container (`container=docker`, the default): the gate is reached through an ssh tunnel (or the
  local gate) on the Harbor host, which a Modal container cannot reach. Before the agent starts, the environment calls the
  gate from inside the container; if that fails (port in use, unreachable URL, gate down) the trial stops with an
  infrastructure error instead of a 0. `--ek desktop_port=<port>` for parallel trials on one host.
- `local-desktop` on this machine runs the gate and the screen server in a pinned uv environment (`<workdir>/venv`, built
  from `requirements-win.txt` on first use; needs `uv`), or in `--ek python=<a Python with those packages>`.

- The agent runs in Harbor's operator container (any Harbor agent) and reaches the desktop only through the **agent gate**
  (`apphost/gate.py`, on the desktop at 127.0.0.1:5100, through an ssh tunnel from the Harbor host): the `computer` tool
  (screenshots, mouse, keyboard; the guards below) and, on a sandboxed VM, the `shell` tool (one PowerShell command as the
  restricted agent user). The gate holds the screen-server token; the container gets a per-trial gate token and never the
  screen server's full API (`run_command`, files). Task.toml declares the two stdio MCP servers (`avb-desktop-mcp computer|shell`).
- Start: the task's package (`environment/data/task`, with `environment/desktop/task.json`) is copied to the desktop, the app
  reset with the starter, and the brief with that machine's paths written to `/workspace/BRIEF.md` in the container (the
  instruction points there). End: the gate stops, the app quits, the deliverables are copied back into `/workspace/output`,
  which is emptied first (nothing the agent writes in its container counts; `-a oracle` keeps the container's copy), and the
  desktop's logs land in the trial folder under `desktop/`.
- Materials: the desktop package (`environment/data/task`) is checked file by file against `environment/desktop/manifest.json`
  (dataset revision `fd3e188d`, SHA256 per file) and, on a fresh clone, downloaded from that revision with `HF_TOKEN`. The
  operator and grader images fetch theirs at build time; with `HF_TOKEN` set in the launching shell, Modal builds
  (`--ek container=modal`) get it as an ephemeral build secret (`envs/modal_hf.py`), never written into a layer.
- `vm=attach --ek vm_host=ADDR` needs only ssh to a VM made from the image (no gcloud rights on the Harbor host); `vm=create`
  makes and deletes one per trial. Linux Docker hosts: the tunnel binds the docker0 address (the container's route to the host).
- `local-desktop`: Harbor and the app on this machine, or `--ek ssh=user@pc` for a Windows PC you reach over ssh (Python 3.12 with
  `requirements-win.txt` there). No sandbox: the agent gets the computer tool only.

## Audit

`python scripts/pro/avb_pro/audit.py RUN` reads a Harbor trial folder (any agent's `agent/trajectory.json`, or Claude Code's
stream, plus `desktop/`) or a standalone run folder, and prints clean / assisted / VOID with the evidence. VOID: a project or
deliverable written by a script or ffmpeg, the app's scripting, opening something made outside the app, the screen server or the
gate reached directly, the metadata server or other internal services, reading keys or tokens, harness probing, driving the
display from a shell, or another model answering. The graders do not read it: run it after every agent run and report a VOID
run as 0. `--selftest` checks the rules.

## Grading

`grade.py` runs the task's grader in the grader container (`docker build -t avbp-grader-gui
scripts/pro/images/grader-gui`), or with `--local` on a Linux machine with python3, ffmpeg >= 8 and the grader's packages.
The Resolve tasks' judge needs `GEMINI_API_KEY`. Output: `RUN/reward.json` = `{"reward": x, "details": {...}}`; a grader
error gives `reward: null`.

## Sandbox (cloud VM, `--sandbox`)

The agent CLI runs as `avbpagent`, a standard user with batch logon only (session 0: no desktop, no clipboard), and gets an
inspection shell plus the `computer` tool. Every edit, save, export and render must happen in the app through that tool.
- Files: its own work folder only (hidden from the app); task media and the output folder read-only; Resolve's install and
  scripting folders denied; a writable-path scan (accesschk, as the user and its logon groups) closes every other writable
  path at image build.
- Network: internet allowed; loopback (the screen server), the cloud metadata server and private ranges blocked by WFP filters.
- Screen server: bound to 127.0.0.1, every request needs a token the agent cannot read; its MCP refuses typing into Resolve's
  scripting Console, scripting-API / project-file text, and paths into the agent's hidden folder.
- No shell from the GUI (`apphost/lockdown.py`, applied at every run): the computer tool refuses every Windows-key chord
  (any alias: win, winleft, winright, super, command, ...), Ctrl+Esc, Alt+Tab/Esc/Space/F4, Ctrl+Shift+Esc, typing program
  names (wt, cmd, powershell, x.exe, shell:...), and any input while a terminal or Run box is in front. The desktop user
  (`avbp`, a local admin so the runtime can manage the machine) gets per-user policies: no Run box, no Windows-key hotkeys,
  no Task Manager or Registry Editor, no interactive cmd, and Explorer refuses to start shells and script hosts. UAC asks
  for credentials on the secure desktop, so nothing started from the GUI can elevate (the password is random and never
  shown; the screen server cannot see or drive the secure desktop). A process watch in the gate ends any shell-like program
  whose ancestry leads to Explorer, a dialog or the app (not to the runtime's scheduled tasks) and logs it to
  `proc_watch.log`; the audit voids such a run (`shell_launch`).
- The transcript is written by the runner, not the agent. The API key you pass is visible to the agent process (as with any
  agent CLI): use a dedicated key with a spend limit.

## Known limits

- Resolve's first-start walk-through clicks fixed positions (21.0.3 at 1920x1200); another build needs `60_firstrun` checked.
- A vWS GPU offers 1920x1200 only after its licence is checked out, which can be a minute after logon; the runtime retries
  the display mode before every reset.
- Under Harbor, deliverables are harvested when the agent's turn ends (Harbor's timeout), not from a deadline snapshot.
- The desktop user stays a local administrator (the runtime and the image steps run as it); the lockdown above closes the
  GUI routes to a shell and to elevation rather than demoting the account.
