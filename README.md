# AgenticVBench Pro

<p align="center">
  <a href="https://agenticvbench.com/"><img src="https://img.shields.io/badge/🌐_Website-agenticvbench.com-green" alt="Website"></a>
  <a href="https://arxiv.org/abs/2612.14340"><img src="https://img.shields.io/badge/📖_Paper-arXiv:2612.14340-b31b1b" alt="AgenticVBench Pro paper"></a>
  <a href="https://agenticvbench.com/leaderboard"><img src="https://img.shields.io/badge/🏆_Leaderboard-Live-yellow" alt="Leaderboard"></a>
  <a href="https://huggingface.co/datasets/philo-labs/agentic-vbench-pro"><img src="https://img.shields.io/badge/🤗_Dataset-5_open_tasks-orange" alt="Dataset"></a>
</p>

**Can AI agents deliver real video post-production?** 53 tasks from real productions, done in CapCut, DaVinci Resolve, Premiere Pro and Kdenlive or with no app, and scored against the edit the client released.

<p align="center">
  <a href="https://agenticvbench.com/examples/clips/resolve_kitchen_opus_timelapse.mp4"><img src="asset/pro/clip_timelapse.webp" alt="Opus 5.5 cutting a kitchen scene in DaVinci Resolve, sped up 60 times" width="100%"></a>
  <br><sub>Opus 5.5 in Claude Code cuts a kitchen scene in DaVinci Resolve, sped up 60 times.</sub>
</p>

## 🎬 What agents are asked to make

The released edits from four tasks. Click a clip for the full video with sound.

<table>
  <tr>
    <td rowspan="2" width="30%" align="center" valign="top">
      <a href="https://huggingface.co/datasets/philo-labs/agentic-vbench-pro/resolve/main/tasks/premiere-padel-club-recap/reference/padel_club_day_recap.mp4"><img src="asset/pro/clip_padel.webp" alt="Vertical recap of a day at a padel club" width="100%"></a>
      <br><b><a href="tasks/agentic_vbench_pro/premiere-padel-club-recap">Padel club recap</a></b><br><sub>Premiere Pro</sub>
    </td>
    <td width="40%" align="center" valign="top">
      <a href="https://huggingface.co/datasets/philo-labs/agentic-vbench-pro/resolve/main/tasks/resolve-dinner-scene-cut/reference/dinner_cut.mp4"><img src="asset/pro/clip_dinner.webp" alt="Dialogue scene at a dinner table" width="100%"></a>
      <br><b><a href="tasks/agentic_vbench_pro/resolve-dinner-scene-cut">Dinner scene</a></b><br><sub>DaVinci Resolve</sub>
    </td>
    <td rowspan="2" width="30%" align="center" valign="top">
      <a href="https://huggingface.co/datasets/philo-labs/agentic-vbench-pro/resolve/main/tasks/noapp-studio-story-reel/reference/final.mp4"><img src="asset/pro/clip_studio.webp" alt="Vertical brand-story reel with moving 3D text" width="100%"></a>
      <br><b><a href="tasks/agentic_vbench_pro/noapp-studio-story-reel">Studio story reel</a></b><br><sub>No app</sub>
    </td>
  </tr>
  <tr>
    <td align="center" valign="top">
      <a href="https://huggingface.co/datasets/philo-labs/agentic-vbench-pro/resolve/main/tasks/kdenlive-history-cold-open/reference/emperors_cold_open_cut.mp4"><img src="asset/pro/clip_coldopen.webp" alt="Animated cold open for a history lesson" width="100%"></a>
      <br><b><a href="tasks/agentic_vbench_pro/kdenlive-history-cold-open">History cold open</a></b><br><sub>Kdenlive</sub>
    </td>
  </tr>
</table>

## 🧭 How it works

- **Input.** The agent gets the client's brief, the source media and, on app tasks, a starter project.
- **Coding agents** (41 tasks in an app) edit through the app's GUI with screenshots, mouse and keyboard. They also have a command line to check their work, but not to render video or write project files.
- **Video agents** can't open these apps, so 12 app-independent tasks need none. The agents built into Luma, Runway and Descript take the same 12 tasks as the coding agents, which work from the command line.
- **Output.** The agent delivers a rendered video and its saved project (an edit list on app-independent tasks) before a deadline of 65 to 310 minutes.
- **Grading.** Both are scored against the released edit, with partial credit per post-production skill. The untouched starter scores 0 and the released edit scores 1.

<p align="center">
  <img src="asset/pro/fig0_overview.png" alt="Inputs, agents, two outputs per task, and grading against the released edit; 53 tasks by video type" width="85%">
</p>

## 📊 Results

- **Agents complete the task but miss the craft.** The best coding agent in each category averages 0.39 on creator and brand videos and 0.29 on short films.
- **Video agents show no advantage over coding agents yet.** On the 12 app-independent tasks, the best coding agent averages 0.41, against 0.31 for Luma Agents, 0.24 for Runway Agent and 0.08 for Descript's Underlord. Luma and Runway worked from 720p copies because of their upload limits.

<p align="center">
  <img src="asset/pro/fig1_categories.png" alt="Mean score per coding agent in each task category" width="100%">
</p>

These results are from the paper. Newer agents are on the [leaderboard](https://agenticvbench.com/leaderboard).

## 🚀 Run a task

```bash
git clone https://github.com/PhiloLabs/agentic-vbench.git && cd agentic-vbench
curl -LsSf https://astral.sh/uv/install.sh | sh     # ./avb runs Harbor through uvx
uvx modal setup                                     # or use local Docker with -e docker

export ANTHROPIC_API_KEY=...
./avb run kdenlive-history-cold-open -a claude-code -m anthropic/claude-opus-5-5
```

Five tasks are open. Keys, Windows and Premiere setup, and grading your own output: [Pro guide](tasks/agentic_vbench_pro/README.md).

## 🔥 News

- **2026.12.07** AgenticVBench Pro is launched.
- **2026.09.25** AgenticVBench is cited in the [Qwen3.8-Omni-Flash release](https://qwen.ai/blog?id=qwen3.8-omni-flash).
- **2026.09.24** AgenticVBench is accepted to NeurIPS 2026.
- **2026.06.01** The AgenticVBench paper is on [arXiv](https://arxiv.org/abs/2605.27705).

Looking for the original 100-task benchmark? See [AgenticVBench v1](docs/V1.md).
