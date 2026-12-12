---
title: Pro desktop tasks on Windows (and macOS)
summary: Set up a Windows GPU machine for the DaVinci Resolve tasks (any cloud VM or PC), run a task on it or on your own machine, grade it; licences you need.
read_when: Building the Windows image, running a Resolve or Premiere task, running any desktop task on a machine where the app is installed, or checking what the sandbox enforces.
---

# Pro desktop tasks on Windows (and macOS)

Tasks: `resolve-dinner-scene-cut` and `resolve-kitchen-scene-fine-cut` (DaVinci Resolve 21 free),
`premiere-padel-club-recap` (Adobe Premiere Pro 26, local only). Harbor-level contract: `docs/PRO_RUNTIME.md`.

## Pieces

| path | runs on | what |
|---|---|---|
| `scripts/pro/images/windows-gpu/` | the Windows GPU machine | machine setup: `bootstrap.ps1`, `setup.ps1`, `setup/NN_*.ps1` (any cloud VM or PC) |
| `scripts/pro/avb_pro/apphost/` | the app machine (VM or your PC/Mac) | runtime: stage, app reset, guarded screen server, computer MCP, agent launch, sandbox, harvest |
| `scripts/pro/avb_pro/standalone/` | your machine | `local_run.py` (this machine), `grade.py` |
| `scripts/pro/avb_pro/envs/{windows_vm,local_desktop,ssh_desktop}.py` | Harbor host | Harbor's desktop environments (`-e windows-vm`, `-e local-desktop`) on the same runtime |
| `scripts/pro/providers/` | your machine | optional cloud providers that create the Windows VM for you (`gce/`: Google Compute Engine) |
| `scripts/pro/avb_pro/apphost/gate.py`, `scripts/pro/avb_pro/desktop_mcp.py` | app machine / operator container | the agent gate and its MCP shims (`avb-desktop-mcp computer|shell`) |
| `scripts/pro/avb_pro/audit.py` | anywhere | post-run audit of the agent's trajectory (clean / assisted / VOID) |
| `scripts/pro/images/grader-gui/Dockerfile` | Linux / Docker | grader for the three tasks (no app, no GPU) |

## Licences you need

- **Windows.** Windows 10/11 or Windows Server 2022 with a licence that covers how you run it. On a cloud VM, a
  licence-included Windows Server image is the simplest; client Windows on cloud hosts usually needs your own licence and the
  provider's terms for it (e.g. dedicated hosts). That is your responsibility.
- **DaVinci Resolve (free).** Blackmagic Design's installer is never bundled or redistributed. Download it yourself
  (website, or `setup/get_resolve.py` with your own registration details) and pass it to the build. The build checks it
  against the pinned SHA256 of 21.0.3 build 7; another build needs `-Sha256` and a re-check of the tasks
  (golden >= 0.95, starter ~ 0).
- **Adobe Premiere Pro.** Install and sign in yourself; your Adobe plan must allow the machine you run on. Never baked into
  an image (the sign-in cannot be).
- **NVIDIA driver.** Your GPU's own driver. Cloud virtual-workstation GPUs (e.g. T4/L4 vWS) need the provider's GRID driver,
  whose licence comes with the GPU type.

## Set up a Windows GPU machine

Any Windows machine with an NVIDIA GPU works: a VM from any cloud, or a dedicated PC. On that machine, elevated
(client Windows blocks scripts by default, hence `-ExecutionPolicy Bypass`), with this repo's `scripts/pro` copied to
`C:\avbp\src` and your installer next to it:

```
powershell -ExecutionPolicy Bypass -File C:\avbp\src\images\windows-gpu\bootstrap.ps1 C:\path\to\your_key.pub
powershell -ExecutionPolicy Bypass -File C:\avbp\src\images\windows-gpu\setup.ps1 -Installer C:\path\to\DaVinci_Resolve_21.0.3_Windows.exe
```

- `bootstrap.ps1` turns on OpenSSH (key only) for a new local admin account `avbp` with your public key. Use a dedicated
  machine: `avbp` becomes the autologon desktop user.
- `setup.ps1` stops at each reboot and prints the `-From <step>` to rerun with. `-Chain` instead runs unattended as SYSTEM
  across its own reboots, logs to `C:\avbp\runs\build.log`, writes progress to COM1 (a cloud VM's serial console) and powers
  the machine off when done, which is what a cloud image builder wants.
- GPU: an installed NVIDIA driver is kept. `-GpuDriver <path or https URL> -GpuDriverSha256 <hex>` installs that driver
  cleanly instead (e.g. your cloud's GRID driver for a virtual-workstation GPU).
- A base image that ships other software: disable its own screen server on :5000 first, or move `C:\avbp` to a data partition
  when C: cannot grow (the setup needs ~25 GB). The steps replace an older Resolve.
- Steps: `10_base` (desktop user `avbp` with autologon, password only in the LSA secret; UAC on; no lock screen),
  `20_gpu` (the NVIDIA driver, above), `30_tools` (Python 3.12.10, Node 24 + Claude Code 2.1.325, Git, ffmpeg 9.1; all
  SHA256-pinned), `40_resolve`, `50_runtime` (runtime + token-guarded screen server at logon, 1920x1200, RDP disconnect
  returns to the console), `60_firstrun` (walks Resolve's first-start screens once), `70_sandbox`, `90_verify`.
- About an hour; most of it is the driver, Resolve and the sandbox scan. Then snapshot it as an image with your cloud's
  tools if you want fresh machines per run.
- Optional: `scripts/pro/providers/gce/` does all of this on Google Compute Engine (builder VM, image, a fresh VM per trial).
  See its README.

## Materials layout

One folder per task (a dataset revision over https, or a local folder):

```
task.json        app, deadline, starter, setup steps, deliverables (with {TASK_DIR} {MEDIA_DIR} {OUT_DIR}), grader command
agent/           copied to the task folder on the app machine; brief.md has the same placeholders
reference/       the golden deliverables (the oracle)
verifier/        the grader (Linux only; never copied to the app machine)
manifest.json    for https sources: every file with bytes + sha256
```

Media paths inside starter projects are rewritten to the staged media at stage time (Resolve disk-database projects:
`apphost/dbreloc.py`; `.drp` packages: the task's own `setup_media.py`; `.prproj`: `apps.Premiere.relocate`).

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
./avb run resolve-kitchen-scene-fine-cut -a oracle -e windows-vm --ek vm_host=<machine address> --ek ssh_key=~/.ssh/k
./avb run resolve-kitchen-scene-fine-cut -a claude-code -m anthropic/<model> -e windows-vm --ek vm_host=<machine address>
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
  restricted agent user) and the `view_image` tool (an image file that user can read, returned as an image: the frames and
  contact sheets the agent makes, or `avbp-shot` screenshots). Without `view_image` an agent in the container could not look
  at the frames it makes on the desktop: the shell returns text only. The gate holds the screen-server token; the container gets a per-trial gate token and never the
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
- `windows-vm` needs only ssh to a machine set up as above, and leaves it running. A provider environment can create and
  delete a VM per trial instead (`-e gce-windows-vm`, `scripts/pro/providers/gce/`). Linux Docker hosts: the tunnel binds the docker0
  address (the container's route to the host).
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

## Sandbox (`windows-vm`, on by default)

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
- Every agent must be able to see screenshots, look at the image files it makes and run its shell. When you add another
  agent harness, check all three before a batch (one short run that runs `hostname`, opens an image it did not make with
  `view_image` or its own image tool, and takes a screenshot), and do not turn off a harness's own image tool. A harness
  whose command runner needs things a restricted, desktop-less user may not have can fail on every command (example: a runner
  that creates a hidden desktop per command fails at low integrity with "CreateDesktop: Access is denied"); find that in the
  check, not in the results.
- The transcript is written by the runner, not the agent. The API key you pass is visible to the agent process (as with any
  agent CLI): use a dedicated key with a spend limit.

## Known limits

- Resolve's first-start walk-through clicks fixed positions (21.0.3 at 1920x1200); another build needs `60_firstrun` checked.
- A cloud virtual-workstation GPU offers 1920x1200 only after its licence is checked out, which can be a minute after logon; the runtime retries
  the display mode before every reset.
- Under Harbor, deliverables are harvested when the agent's turn ends (Harbor's timeout), not from a deadline snapshot.
- The desktop user stays a local administrator (the runtime and the image steps run as it); the lockdown above closes the
  GUI routes to a shell and to elevation rather than demoting the account.
