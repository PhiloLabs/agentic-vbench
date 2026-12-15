# AgenticVBench Pro

<p align="center">
  <a href="https://agenticvbench.com/"><img src="https://img.shields.io/badge/🌐_Website-agenticvbench.com-green" alt="Website"></a>
  <a href="https://arxiv.org/abs/2612.14340"><img src="https://img.shields.io/badge/📖_Paper-arXiv:2612.14340-b31b1b" alt="AgenticVBench Pro paper"></a>
  <a href="https://agenticvbench.com/leaderboard"><img src="https://img.shields.io/badge/🏆_Leaderboard-Live-yellow" alt="Leaderboard"></a>
  <a href="https://arxiv.org/abs/2605.27705"><img src="https://img.shields.io/badge/📖_AgenticVBench-arXiv:2605.27705-lightgrey" alt="AgenticVBench paper"></a>
</p>

**Can AI agents deliver real post-production jobs in professional apps?**

**AgenticVBench Pro** is a video editing and post-production benchmark for AI agents, with 53 complete tasks from real productions. Agents work in CapCut, DaVinci Resolve, Premiere Pro and Kdenlive as computer-use agents, through the app's GUI plus a command line. Each task is graded against the edit the client released, with partial credit for each post-production skill: the untouched starter scores 0 and the released edit scores 1. In a blind study, professional editors rank agents the same way our graders do (Spearman 0.97).

<p align="center">
  <img src="asset/pro/fig0_overview.png" alt="AgenticVBench Pro overview: inputs, agents, two outputs per task, grading against the released edit; 53 tasks by video type" width="100%">
</p>

📖 Paper: [arXiv:2612.14340](https://arxiv.org/abs/2612.14340) ([PDF](paper/agenticvbench-pro.pdf))

---

## 🔥 News

*   **`2026.12.07`** 🚀 **AgenticVBench Pro** is launched: 53 client-style post-production tasks in real editing apps (CapCut, Kdenlive, Premiere Pro, DaVinci Resolve) or with no app. 5 of them are open-sourced in [`tasks/agentic_vbench_pro/`](tasks/agentic_vbench_pro/README.md).
*   **`2026.09.25`** 📊 AgenticVBench is cited in the [Qwen3.8-Omni-Flash release](https://qwen.ai/blog?id=qwen3.8-omni-flash) from the Qwen team.
*   **`2026.09.24`** 🎉 AgenticVBench has been accepted to **NeurIPS 2026**!
*   **`2026.06.01`** 📖 The AgenticVBench paper is public on [arXiv](https://arxiv.org/abs/2605.27705).

---

## 📊 The 53 tasks

| Video type | Environment | Tasks | What the tasks ask for | Deadline (min) |
|---|---|---:|---|---|
| Creator and brand videos | CapCut | 5 | cuts on the beat, speed ramps, captions and graphics, a first-pass assembly | 80–100 |
| | Resolve | 5 | cuts, a finish, an end-to-end teaser | 100–130 |
| | Premiere Pro | 5 | a cut and four finishes: animated text, sound effects, the mix | 120 |
| | Kdenlive | 5 | cuts and finishes, including a 12-minute documentary assembly | 65 |
| Short films | Resolve | 15 | live action: scene editing, the mix, the color grade, a trailer, a revision from director's notes | 130–310 |
| | Kdenlive | 6 | AI-generated: best take per shot, removing generation failures, pacing, music cues | 130 |
| App-independent | CLI-only, video agents | 12 | ten creator and brand tasks and two short-film tasks, with ffmpeg, melt, HyperFrames and Python | 120–130 |

- **Real productions.** Every task comes from a real professional production and is scored against the edit the client approved and released. The film tasks were built with their production teams.
- **Professional apps.** Agents operate the apps through screenshots, mouse and keyboard. They may use a command line to check their work, but not to render video or write project files.
- **Partial credit per skill.** Exact requirements (the brief's words, loudness targets, a locked cut left untouched) are checked directly. Judgment-heavy items, such as where a cut lands, earn partial credit for coming close. Every grader is validated before any agent runs, against the released edit, the untouched starter, and edits with deliberate flaws.

---

## 🏆 Results

We evaluate 12 frontier coding agents, each in its native harness (Claude Code, Codex, Antigravity, Grok Build, Kimi Code, Muse Code, Mistral Vibe). On the app-independent tasks we also compare three video agents: Luma Agents, Runway Agent and Descript's Underlord.

<p align="center">
  <img src="asset/pro/fig1_categories.png" alt="Mean score per agent in each task category" width="100%">
</p>

- **Four agents deliver acceptable edits.** Fable 5.2, GPT-6.2 Astra, Sonnet 5.5 and Opus 5.5 return a render and a saved project on 97% of their app runs. The best agent still averages only 0.39 on creator and brand videos and 0.29 on short films, where the released edit scores 1.0.
- **Agents complete the task but miss the craft.** The top four score well on what a brief can state and a meter can confirm (audio specifications, 0.85) and worst on where each cut lands (0.34). Told exactly what to cut, they score 0.79; choosing the cut themselves, 0.33.
- **Agents measure their edit but cannot watch or hear it.** No harness we tested plays the edit back to the model. Adding a command line beside the app raises two of the three agents we ablated by about 0.1.
- **Video-specific harnesses show no advantage yet.** On the 12 app-independent tasks, Luma Agents averages 0.31, Runway Agent 0.24 and Underlord 0.08, against 0.41 for the best coding agent.

<p align="center">
  <img src="asset/pro/fig18_craft_profile.png" alt="Mean check score by post-production skill" width="100%">
</p>

<p align="center">
  <img src="asset/pro/fig21_pareto.png" alt="Cost per run against score" width="70%">
</p>

These results are from the paper. The [leaderboard](https://agenticvbench.com/leaderboard) has newer agents, including GPT-6.3 Astra.

---

## 🚀 Run the open-sourced Pro tasks

5 of the 53 tasks are open-sourced in [`tasks/agentic_vbench_pro/`](tasks/agentic_vbench_pro/README.md), with their data on [Hugging Face](https://huggingface.co/datasets/philo-labs/agentic-vbench-pro):

| Task | App | Agent works in |
|---|---|---|
| `kdenlive-history-cold-open` | Kdenlive 26.08.1 | Linux container (Kdenlive on a virtual desktop) |
| `noapp-studio-story-reel` | none (shell, ffmpeg) | Linux container |
| `premiere-padel-club-recap` | Premiere Pro 26.x | your own machine, signed in |
| `resolve-dinner-scene-cut` | DaVinci Resolve 21.0.x (free) | Windows GPU VM, or your own machine |
| `resolve-kitchen-scene-fine-cut` | DaVinci Resolve 21.0.x (free) | Windows GPU VM, or your own machine |

```bash
git clone https://github.com/PhiloLabs/agentic-vbench.git && cd agentic-vbench
curl -LsSf https://astral.sh/uv/install.sh | sh     # ./avb runs Harbor 0.28.0 through uvx
uvx modal setup                                     # or use local Docker with -e docker

./avb run kdenlive-history-cold-open -a claude-code -m anthropic/claude-opus-5-5
./avb run kdenlive-history-cold-open -a oracle      # the reference solution; scores ~1.0
./avb grade noapp-studio-story-reel path/to/deliverables/   # grade output made by anything
```

Keys, Windows/Premiere setup, results and calibration: [`tasks/agentic_vbench_pro/README.md`](tasks/agentic_vbench_pro/README.md). Runtime and grader contract: [`docs/PRO_RUNTIME.md`](docs/PRO_RUNTIME.md).

---

## 🎬 AgenticVBench (v1)

<p align="center">
  <img src="asset/overall_fig.png" alt="AgenticVBench: four task families — Assembly, Repair, Sequencing, Repurpose" width="100%">
</p>

[**AgenticVBench**](https://arxiv.org/abs/2605.27705) (NeurIPS 2026) is a 100-task video production benchmark for AI agents working in a command line. Tasks are authored by 20 industry experts (avg. 6 years of professional experience) and scored 0–1 with programmatic verifiers and rubric-based LLM judges.

| Family | Count | What the agent does |
|---|---:|---|
| `agentic_vbench_repair` | 18 | Restore a localized corruption (color shift, blur, low-res, swapped object, glitch, content cut, disfluency, or audio defect) in a clip. |
| `agentic_vbench_assembly` | 18 | Pick 4 candidate clips from a pool and place them in the correct slot order to satisfy a prompt. |
| `agentic_vbench_sequencing` | 28 | Re-order a set of shuffled clips into the correct narrative sequence. |
| `agentic_vbench_repurpose` | 36 | Re-cut a long-form source video into a short vertical clip that satisfies a per-task creative brief. |

`repair`, `assembly` and `sequencing` score with deterministic per-family judges and ship an **oracle solver** (scores 1.0) and a **broken baseline** (scores 0.0); see [`docs/VERIFIER_DESIGN.md`](docs/VERIFIER_DESIGN.md). `repurpose` uses a rubric-based LLM judge and needs `GEMINI_API_KEY` and `ANTHROPIC_API_KEY` on the verifier side.

### Install

```bash
git clone https://github.com/PhiloLabs/agentic-vbench.git
cd agentic-vbench
./scripts/install-harbor.sh
python3 -m venv .venv && .venv/bin/pip install --upgrade pip
```

### Run one task

Any Harbor agent works (`claude-code`, `codex`, `gemini-cli`, `opencode`, …). `./avb` wraps `harbor run` and forwards the agent's and the family's keys:

```bash
export ANTHROPIC_API_KEY=...
./avb run exp-codec-restore-task01 -a claude-code -m anthropic/claude-sonnet-4-6

./avb run exp-codec-restore-task01 -a oracle            # free smoke test on Modal (the default executor)
./avb run exp-codec-restore-task01 -a oracle -e docker  # or on local Docker
```

`./avb` runs every family on the Harbor version pinned in `scripts/install-harbor.sh` (0.28.0) via `uvx`, and defaults to `-e modal` (set `MODAL_TOKEN_ID` / `MODAL_TOKEN_SECRET`, or run `modal setup`). `./avb tasks env <task>` shows the keys a task and agent need. Custom agents plug in through a [Harbor adapter](https://www.harborframework.com/docs/agents).

A real-agent rollout on Modal takes about 10 min per task; cost is roughly $0.10–$2 per task with mid-tier models. Each task's brief is at `tasks/<family>/<task>/steps/solve/instruction.md`.

### Read the results

Each trial writes to `jobs/<job-name>/<trial-id>/`:

| File | What it is |
|---|---|
| `steps/solve/verifier/reward.json` | Final score, `{"reward": x}` (the only file Harbor parses). |
| `steps/solve/verifier/details.json` | Per-metric breakdown from the verifier. |
| `steps/solve/agent/trajectory.json` | The agent's full event stream. |
| `result.json` | Per-trial Harbor summary (timings, exit codes, exceptions). |
| `trial.log` | Combined stdout/stderr for the trial. |

`./avb results show` prints rewards from the latest job. Run `./avb -h` for every subcommand.

### Run a full family

```bash
./avb rollout --family repair --agent claude-code --env modal --max-parallel 20
```

Per-task rewards land in `logs/rollout-results.tsv`.

### Submit to the leaderboard

Run all 100 tasks, zip `jobs/`, and follow the submission flow at [agenticvbench.com](https://agenticvbench.com/). Reviewers check that every task has an intact trajectory and a score in `[0, 1]`, then publish to the [leaderboard](https://agenticvbench.com/leaderboard).

### Executors

Any [Harbor](https://www.harborframework.com/) executor works: pass `-e <executor>`.

| Executor | Use when | Required env |
|---|---|---|
| `docker` | Local sanity checks, single-task debugging | none |
| `modal` | Large parallel runs | `MODAL_TOKEN_ID`, `MODAL_TOKEN_SECRET` |
| `daytona` | Cloud sandboxes | `DAYTONA_API_KEY` |
| `e2b` | Sandbox-as-a-service | `E2B_API_KEY` |
| `runloop` | Long-running cloud workspaces | `RUNLOOP_API_KEY` |

Task materials are on Hugging Face under [`ameddserM/agentic_vbench_video_*`](https://huggingface.co/ameddserM) and baked into each task's Docker image, so the same image runs on any executor.

---

## 📁 Repo layout

```
agentic-vbench/
├── tasks/
│   ├── agentic_vbench_pro/             # 5 open-sourced Pro tasks (of 53)
│   ├── agentic_vbench_repair/          # 18 v1 repair tasks
│   ├── agentic_vbench_assembly/        # 18 v1 assembly tasks
│   ├── agentic_vbench_sequencing/      # 28 v1 sequencing tasks
│   └── agentic_vbench_repurpose/       # 36 v1 repurpose tasks
├── scripts/                            # ./avb, Harbor pin, rollout, Pro runtime (scripts/pro/)
├── docs/                               # VERIFIER_DESIGN.md, PRO_RUNTIME.md, PRO_WINDOWS.md
├── paper/                              # agenticvbench-pro.pdf, paper.pdf (v1)
└── README.md, LICENSE, AGENTS.md
```
