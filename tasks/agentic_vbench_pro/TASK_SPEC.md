---
title: Pro Task Spec Card
summary: The header every agentic_vbench_pro task fills in, with the measurements that back it.
read_when: Authoring or reviewing a pro task. Copy into the task folder as SPEC.md and fill every field.
---

# Pro Task Spec Card

Copy this into your task folder as `SPEC.md`. Every value is measured on the
shipped task (same images, same dataset revision), not estimated.

```yaml
task: agentic_vbench_pro/<task-id>
status: scaffold | calibrating | ready

app: <name and exact version, or "none">
runtime: linux-container | windows-gpu-vm | local-desktop
agent_budget_min: <agent timeout in minutes>
deliverables:                    # exactly what the instruction names
  - /workspace/output/<file>

brief: <one paragraph: the client, the edit, what "done" looks like>
materials:
  dataset: philo-labs/agentic-vbench-pro
  revision: <commit>
  licences: <every asset listed in the dataset LICENSES table>

verifier:
  deterministic_checks: <what is parsed and measured: project file, render, timing>
  judge: none | gemini-4-hydrogen
  reward: <how checks and judge combine into reward.json "reward">

calibration:
  oracle_reward: <>= 0.95>
  starter_reward: <~0: the untouched starter submitted as is>
  controls_in_band: <every control row lands in its band>
  judge_spread: <std of reward over 3 grades of one render, judged tasks only>
```

## Instruction rules

- State the brief, the materials and the exact deliverable paths.
- Name the app version the task was calibrated on.
- Never describe the scoring, its weights or the reference edit.
