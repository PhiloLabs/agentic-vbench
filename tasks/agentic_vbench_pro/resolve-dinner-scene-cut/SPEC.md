# Spec Card — resolve-dinner-scene-cut

Fill every TODO from measurements before review (template: `../TASK_SPEC.md`).

```yaml
task: agentic_vbench_pro/resolve-dinner-scene-cut
status: verifier and oracle proven (Harbor windows-vm 1.0); first agent run 0.3064 (claude-opus-5-5, Harbor, 30 min of actions)

app: DaVinci Resolve 21.0.x (free)
runtime: windows-gpu-vm  # image from scripts/pro/images/windows-gpu (Server 2022, T4 vWS, Resolve 21.0.3.7 free); Resolve opened at the empty Project Manager
desktop: avb-desktop-mcp via the desktop's agent gate (`computer`: screenshot 1600x1000, click, drag, type, key, scroll, wait ; `shell`: one PowerShell command as the restricted agent user)
shell: yes  # computer use plus an inspection shell on the VM as a restricted user (sandbox), as in the record runs
agent_budget_min: 130
deliverables:
  - /workspace/output/dinner_cut.drt
  - /workspace/output/dinner_cut.mp4

brief: TODO
materials:
  dataset: philo-labs/agentic-vbench-pro
  revision: fd3e188dc95a54857af8423135b8ae33f911320d
  licences:
    data: CC BY-NC 4.0 (the dataset: media, starters, references, verifier data)
    apps: third-party apps are not included; each user installs and licenses their own
    fonts: none shipped

verifier:
  deterministic_checks: TODO
  judge: gemini-4-hydrogen
  reward: TODO  # how checks and judge combine into reward.json "reward"

calibration:
  oracle_reward: 1.0          # ./avb run -a oracle -e windows-vm (attach and vm=create); reference copied through the VM path 1.0 x3 from-scratch images
  starter_reward: 0.0         # nothing delivered (graders' named zero), x3 images
  controls_in_band: TODO     # every control lands in its band
  judge_spread: TODO         # std of reward over 3 grades of one render
  first_agent_run: 0.3064 claude-opus-5-5 via Harbor (claude-code), 211 computer actions, audit assisted (ASR); an earlier run 0.1634 was hampered by a guard bug (paths with 'resolve' refused), fixed
```
