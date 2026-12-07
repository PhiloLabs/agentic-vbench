---
title: Pro family runtime
summary: How agentic_vbench_pro runs on Harbor 0.28 — Linux tasks, desktop-app tasks on a Windows GPU VM or the user's machine, separate verifiers and grade-only.
read_when: Running or building a pro task, implementing the desktop environments or the Windows image, or grading a deliverable made outside the benchmark.
---

# Pro family runtime

## Harbor version

Every family runs on the Harbor version `scripts/install-harbor.sh` pins
(0.28.0). `./avb` runs it as `uvx --from harbor[modal]==<pin> harbor`
(`HARBOR` in `scripts/avb.py`), with `scripts/pro` on `PYTHONPATH` so Harbor
can import the support code below by path.

## The trial, by task kind

| kind | tasks | `-e` | agent runs in | app runs on |
|---|---|---|---|---|
| Linux | Kdenlive, no-app | `docker`, `modal`, any Harbor executor | the task container | the task container (Kdenlive on Xvfb) |
| desktop, Windows GPU machine | Resolve | `windows-vm` | operator container | a Windows GPU VM or PC |
| desktop, local | Premiere, and any app installed locally | `local-desktop` | operator container on local Docker | the user's machine |

In all three, the verifier is **separate**: Harbor builds it from
`steps/solve/tests/Dockerfile`, copies in only `/workspace/output` (the step's
`artifacts`) and runs `tests/test.sh`. Grading never needs the app, a GPU or
the agent's container.

## Desktop environments

Code: `scripts/pro/avb_pro/envs/`. Implemented on the desktop runtime
(`scripts/pro/avb_pro/apphost/`); details, the agent gate and the audit:
`docs/PRO_WINDOWS.md`.

`DesktopEnvironment` (`desktop.py`) is a Harbor environment that wraps a stock
provider (`--ek container=docker|modal`) for the operator container and adds a
`Desktop`:

| step | Harbor call | what happens |
|---|---|---|
| start | `start()` | container starts; `Desktop.acquire()` returns a URL + token; `stage(task_dir)` puts the task package pinned by `environment/desktop/manifest.json` (dataset revision + SHA256 per file) on the desktop, resets the app to the task's starter and starts the agent gate; then a **preflight** inside the container calls the gate (`/v1/tools`) with that URL and token and the trial fails with an infrastructure error if it cannot (port in use, a URL the container cannot reach, a gate that did not start); only then are `AVB_DESKTOP_URL` / `AVB_DESKTOP_TOKEN` set for the agent |
| agent | `exec()` | forwarded to the container. The agent reaches the app only through the task's `desktop` MCP server (`avb-desktop-mcp`, a stdio shim in the operator image that speaks to the gate on the desktop; it exits with an error if the env vars are missing) |
| harvest | first `download_*()` of `/workspace/output` | `Desktop.harvest(names, dir)` stops the gate, quits the app and copies the deliverables listed in `manifest.json` as they are at that moment (after the agent step; see `docs/PRO_WINDOWS.md`, Known limits), then replaces the container's `/workspace/output` with them. A failed harvest raises and is retried on the next download; the container's own files never stand in |
| verify | — | Harbor's separate verifier; the same class passes it straight to the container provider |
| stop | `stop()` | `Desktop.release()`, then the container stops |

The app reset is part of `stage` in both implementations (`Desktop.reset` is a no-op): it needs the materials on the desktop.

Implementations:

- `WindowsGpuVM` (`windows_vm.py`, `-e windows-vm`): a Windows GPU machine set up with `scripts/pro/images/windows-gpu/`
  (any cloud VM or PC), reached over ssh: `--ek vm_host=<address> [--ek ssh_key=<key>]`. Used as it is and left running.
  Missing options give a usage error before anything starts. Use `container=docker`: the gate is reached through an ssh
  tunnel on the Harbor host, which a Modal container cannot reach.
- Optional cloud providers subclass it to create the machine per trial: `GceWindowsVM` (`scripts/pro/providers/gce/`,
  `-e gce-windows-vm`) makes a fresh GCE VM from its image and deletes it at stop.
- `LocalDesktop` (`local_desktop.py`, `-e local-desktop`): the user's machine,
  any OS with the app installed and signed in. The gate runs on the host and
  listens on this host only (127.0.0.1 on macOS / Windows, reached from the
  container as `host.docker.internal`; the docker0 address on Linux);
  `desktop_port` (default 8000), `desktop_url` to override. The gate and
  screen server run in a pinned uv environment (`<workdir>/venv`, from
  `requirements-win.txt`, built on first use) or `--ek python=<Python with those
  packages>`; a Python without them fails at start with that message. The app's
  own projects (Resolve's local library, Gallery, recent list; Premiere's
  auto-saves) are moved to `<workdir>/app_backup/` before the reset and moved
  back after the run; `--ek wipe_app_state=true` deletes them instead.
  Materials and deliverables live in `workdir`.

## Windows GPU image

`scripts/pro/images/windows-gpu/`: `bootstrap.ps1` (ssh + the desktop user) and `setup.ps1` (the `setup/` steps) on any
Windows 10/11 or Server 2022 machine with an NVIDIA GPU. Resolve comes from your own installer (checked against the pinned
SHA256; never redistributed). `scripts/pro/providers/gce/build_image.sh` runs the same steps on a GCE builder and saves an
image; proven from scratch. See `docs/PRO_WINDOWS.md`.

## Materials and the HF token

Task images bake their materials from `philo-labs/agentic-vbench-pro` at a pinned
revision, checking a SHA256 per file. While the dataset is private, the download
needs a Hugging Face token. It is passed as an optional **build secret** and
never written into a layer:

```dockerfile
RUN --mount=type=secret,id=hf_token,required=false \
    TOKEN="$(cat /run/secrets/hf_token 2>/dev/null || true)"; \
    curl -fsSL ${TOKEN:+-H "Authorization: Bearer $TOKEN"} "$URL" -o "$OUT" \
 && echo "$SHA256  $OUT" | sha256sum -c -
```

- Docker: `./avb` runs pro tasks with `avb_pro.envs.docker_hf:DockerHF`, which adds a compose overlay mounting `HF_TOKEN` as the build secret `hf_token` (by hand: `docker build --secret id=hf_token,env=HF_TOKEN …`).
- Modal: a Modal secret holding `HF_TOKEN`, attached to the image build (`avb_pro.envs.modal_hf:ModalHF`).
- The token needs read access to the dataset's organisation; a user-scoped token gets HTTP 404 and the build names that.
- Public dataset: no token, no secret; the same Dockerfile works unchanged.

## Grade-only

```bash
./avb grade <task> <deliverable-dir> [-e docker|modal]
```

Builds a throwaway task under `jobs/.grade/` from `scripts/pro/grade_task/`:
the real task's `steps/solve/tests/` (grader image and all) behind an empty
Debian agent container. The `Submission` agent
(`scripts/pro/avb_pro/agents/submission.py`) copies `<deliverable-dir>` into
`/workspace/output`, then Harbor runs the separate verifier exactly as in a
benchmark run. This works for every pro task, because the verifier's only
input is `/workspace/output`.

## Verifier contract

- In: `/workspace/output/<deliverables>`.
- Out: `/logs/verifier/reward.json`, flat numbers only (`{"reward": 0.42}`);
  anything else in `/logs/verifier/details.json`.
- Judge: `gemini-4-hydrogen` on the Gemini API, key from `GEMINI_API_KEY`
  (forwarded by `./avb` with `--ve`).
