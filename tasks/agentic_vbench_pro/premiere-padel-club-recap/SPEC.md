# Spec Card — premiere-padel-club-recap

Fill every TODO from measurements before review (template: `../TASK_SPEC.md`).

```yaml
task: agentic_vbench_pro/premiere-padel-club-recap
status: verifier and oracle proven (Harbor local-desktop 1.0); first agent run 0.0434 (claude-opus-5-5, Harbor, 47 min of actions)

app: Adobe Premiere Pro 26.x
runtime: local-desktop  # your Windows/macOS machine with Premiere installed and signed in (Harbor on the same machine, or the PC over ssh); proven on Windows 10 + Premiere Pro 26.0.2
desktop: avb-desktop-mcp via the desktop's agent gate (`computer`: screenshot 1600x1000, click, drag, type, key, scroll, wait)
shell: no  # computer use only (no sandbox on a local desktop)
agent_budget_min: 120
deliverables:
  - /workspace/output/padel_club_day_recap.prproj
  - /workspace/output/padel_club_day_recap.mp4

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
  judge: none
  reward: TODO  # how checks and judge combine into reward.json "reward"

calibration:
  oracle_reward: 1.0          # ./avb run -a oracle -e local-desktop (ssh to a Windows PC); reference through the local runner 1.0
  starter_reward: 0.0         # nothing delivered (local runner noop)
  controls_in_band: TODO     # every control lands in its band
  judge_spread: TODO         # std of reward over 3 grades of one render
  first_agent_run: 0.0434 claude-opus-5-5 via Harbor (claude-code), 795 computer actions, audit clean
```
