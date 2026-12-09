# AgenticVBench Pro — real editing apps

AgenticVBench Pro has 53 client-style post-production tasks in real editing apps (CapCut, Kdenlive, Premiere Pro,
DaVinci Resolve) or with no app. This folder open-sources 5 of them, with their data on
[Hugging Face](https://huggingface.co/datasets/philo-labs/agentic-vbench-pro). The agent finishes each one in a
professional editing app (Kdenlive, Premiere Pro, DaVinci Resolve) or with no app at all, and delivers a project and a
render to `/workspace/output`. A separate grader scores
them (0–1). The grader runs in a Linux container and never needs the app or a GPU.

| task | app | agent works in | judge | agent budget |
|---|---|---|---|---|
| `kdenlive-history-cold-open` | Kdenlive 26.08.1 | Linux container (Kdenlive on a virtual desktop) | none | 60 min |
| `noapp-studio-story-reel` | none (shell, ffmpeg) | Linux container | Gemini | 120 min |
| `premiere-padel-club-recap` | Premiere Pro 26.x | your own machine, signed in | none | 120 min |
| `resolve-dinner-scene-cut` | DaVinci Resolve 21.0.x (free) | Windows GPU VM, or your own machine | Gemini | 130 min |
| `resolve-kitchen-scene-fine-cut` | DaVinci Resolve 21.0.x (free) | Windows GPU VM, or your own machine | Gemini | 130 min |

## 1. Install

```bash
git clone https://github.com/PhiloLabs/agentic-vbench.git && cd agentic-vbench
curl -LsSf https://astral.sh/uv/install.sh | sh     # ./avb runs Harbor 0.28.0 through uvx
uvx modal setup                                     # or use local Docker with -e docker
```

Keys, exported in the shell that runs `./avb`:

| variable | needed for |
|---|---|
| `HF_TOKEN` | building task images while the dataset `philo-labs/agentic-vbench-pro` is private (read access) |
| `GEMINI_API_KEY` | grading the three judged tasks (forwarded to the grader only; `./avb run` / `grade` stop without it, unless `--allow-no-judge-key`) |
| your agent's key, e.g. `ANTHROPIC_API_KEY` | running an agent |

Nothing else to download. Each image fetches its materials from the dataset at a pinned revision and checks every
file's SHA256 (`materials.json` + `fetch_materials.py` beside each Dockerfile). On Modal, `./avb` passes `HF_TOKEN`
to the image build as a build secret. With local Docker the dataset must be public, or build the image yourself with
`docker build --secret id=hf_token,env=HF_TOKEN`.

## 2. Run one task with an agent

```bash
./avb tasks list --family pro
./avb run kdenlive-history-cold-open -a claude-code -m anthropic/claude-opus-5-5
./avb run noapp-studio-story-reel   -a codex       -m openai/<model>
./avb run kdenlive-history-cold-open -a oracle      # the reference solution; scores ~1.0
```

Any Harbor agent works (`claude-code`, `codex`, `gemini-cli`, `opencode`, `openhands`, …). Its key is forwarded
from your shell; for `opencode` and `openhands` it follows the `-m` prefix (`openrouter/...` → `OPENROUTER_API_KEY`).
The oracle copies the reference deliverables; `./avb` first fetches them (pinned, SHA256-checked) into
`steps/solve/solution/data/`. In the Kdenlive task, Kdenlive is already open on the starter project. The agent drives it through the `desktop` MCP
server (a `computer` tool) and also has a shell.

## 3. Read the results

```bash
./avb results show --task kdenlive-history-cold-open
```

Each trial writes to `jobs/<job>/<trial>/`:

- `steps/solve/verifier/reward.json`: the score (`reward`) and `gradeable`. `gradeable: 0` means the grade failed (the
  grader crashed, wrote no details, or reported an error such as a judge outage): that `reward` is not a score. The
  reason is in `grading_error.json` and `check.log`; `./avb results show` prints UNGRADEABLE. The no-app task adds
  `lower_bound`.
- `steps/solve/verifier/details.json`: every check, judge note and charge.
- `steps/solve/artifacts/workspace/output/`: what the agent delivered.
- `steps/solve/agent/`: the agent's trajectory.

`details.json` also says `pass` against the task's threshold (0.7 for the Linux tasks).

## 4. Grade anything: `./avb grade`

```bash
./avb grade noapp-studio-story-reel path/to/deliverables/        # -e modal (default) or -e docker
```

This runs a task's grader on a folder made by anything: a web agent, a desktop tool or a person. The folder must hold
the task's deliverables under their exact names; `./avb grade` prints the expected names (from
`environment/desktop/manifest.json`, else the reference) and warns about any that are missing. No app, VM or model is
started; only the judged tasks call Gemini.

## 5. Desktop tasks: Resolve and Premiere

- **Resolve.** The agent's container drives Resolve on a Windows GPU machine (a VM on any cloud, or a dedicated PC) over a
  computer-use MCP and a shell: `./avb run resolve-dinner-scene-cut -a claude-code -m <model> -e windows-vm --ek vm_host=<address>`.
  You set the machine up once from your own Resolve installer (`scripts/pro/images/windows-gpu/`, `docs/PRO_WINDOWS.md`).
  Optional: `scripts/pro/providers/gce/` creates a fresh Google Compute Engine VM per trial.
- **Premiere, or any app on your own machine.** `-e local-desktop`, or
  `scripts/pro/avb_pro/standalone/local_run.py`. The run takes over the desktop and resets the app's local projects,
  so use a dedicated machine or user account.

Image build, licences, local setup (Windows and macOS) and the sandbox: [`docs/PRO_WINDOWS.md`](../../docs/PRO_WINDOWS.md).
Runtime and grader contract: [`docs/PRO_RUNTIME.md`](../../docs/PRO_RUNTIME.md).

## Calibration

Graded through `./avb grade`. The full table for each task is in its `SPEC.md`. For model scores, see the
[leaderboard](https://agenticvbench.com/leaderboard).

| task | reference | starter / empty | control renders in band |
|---|---|---|---|
| Kdenlive | 1.0 | 0 / 0 | 33/33 |
| no-app | 0.9891 | – / 0 | 22/22 + 11/11 probe fixtures |
| Premiere | 1.0 | 0 / 0 | 52/52 |
| Resolve dinner | 1.0 (×3) | – / 0 | 18/19 |
| Resolve kitchen | 1.0 (×3) | 0 / 0 | 50/54 |

## Disclosures

- **Judge.** The judged tasks call `gemini-4-hydrogen` with your `GEMINI_API_KEY`. Each judge question takes the median
  of 3 samples (`AVBP_JUDGE_SAMPLES=1` asks once). Judged scores move a little between grades; deterministic ones do
  not. Stored judge answers let the shipped control renders grade offline.
- **Kdenlive.** The grader re-renders the delivered project and compares it with the delivered MP4. It is calibrated on
  Kdenlive 26.08.1: the Linux AppImage and the Windows installer both verified, macOS expected but untested. Other
  versions are not supported for scored runs.
- **No-app.** The upscaled-picture check is calibrated on one film, and its margin is thin: a 360p upscale reads .60
  against a threshold of .68, and the softest honest render reads .74. The 0.5 s-lag probe is judge-only: three
  single-call grades read .77, .91 and .82 around its band's lower edge of .80.
- **Resolve.** In dinner, one judge-only control (a non-speaker reaction) reads .605, outside its band. In kitchen, the
  four controls outside their bands are judge-sensitive edge cases.
- **Premiere** is local only: it needs your own signed-in Adobe account.

## Task layout

```
tasks/agentic_vbench_pro/<task>/
├── SPEC.md                         # spec card: app, budget, verifier, calibration, disclosures
├── task.toml                       # Harbor 0.28 schema; separate verifier
├── environment/                    # agent image (Linux tasks) or operator image (desktop tasks)
└── steps/solve/
    ├── instruction.md              # the brief and the exact deliverables
    ├── workdir/setup.sh            # Linux tasks: copy materials into the workspace, start the desktop
    ├── tests/                      # grader image (Dockerfile, materials.json) + test.sh
    └── solution/solve.sh           # oracle: writes the reference deliverables
```
