# Spec Card — resolve-kitchen-scene-fine-cut

Fill every TODO from measurements before review (template: `../TASK_SPEC.md`).

```yaml
task: agentic_vbench_pro/resolve-kitchen-scene-fine-cut
status: verifier and oracle proven (Harbor windows-vm 1.0, vm=create 1.0); first agent run 0.374 (claude-opus-5-5, Harbor, 23 min of actions)

app: DaVinci Resolve 21.0.x (free)
runtime: windows-gpu-vm  # image from scripts/pro/images/windows-gpu (Server 2022, T4 vWS, Resolve 21.0.3.7 free); project kitchen_comehome listed in the Project Manager
desktop: avb-desktop-mcp via the desktop's agent gate (`computer`: screenshot 1600x1000, click, drag, type, key, scroll, wait ; `shell`: one PowerShell command as the restricted agent user)
shell: yes  # computer use plus an inspection shell on the VM as a restricted user (sandbox), as in the record runs
agent_budget_min: 130
deliverables:
  - /workspace/output/kitchen_comes_home.drt
  - /workspace/output/kitchen_comes_home.mp4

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
  oracle_reward: 1.0          # ./avb run -a oracle -e windows-vm (attach, and vm=create from the Mac); reference through the VM path 1.0 (P2 0.998) x3 images
  starter_reward: 0.0         # nothing delivered (gated_zero), x3 images
  controls_in_band: TODO     # every control lands in its band
  judge_spread: TODO         # std of reward over 3 grades of one render
  first_agent_run: 0.374 claude-opus-5-5 via Harbor (claude-code), 260 computer actions, audit assisted (ASR)
```
