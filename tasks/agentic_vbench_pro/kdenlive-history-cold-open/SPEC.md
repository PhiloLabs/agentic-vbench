# Spec Card — kdenlive-history-cold-open

Fill every TODO from measurements before review (template: `../TASK_SPEC.md`).

```yaml
task: agentic_vbench_pro/kdenlive-history-cold-open
status: verifier and oracle proven; first agent run 0.2421 (claude-opus-5-5, 20 min)

app: Kdenlive 26.08.1 (AppImage)
supported_kdenlive:  # the grader re-renders the delivered project and compares; calibrated on these builds
  - Kdenlive 26.08.1 Linux AppImage (melt 7.41, ffmpeg 8.1): reference 1.0; genuine renders <= 1.3 / 3 levels
  - Kdenlive 26.08.1 Windows installer (melt 7.41, ffmpeg 8.1.1): golden rendered on Windows Server 2022 scores 1.0;
    0/60 samples differ (mean abs diff <= 1.33, p98 3 levels; thresholds 2 / 6)
  - macOS (Kdenlive 26.08.1 .dmg): expected to match (same release, melt 7.41) but untested
  - other Kdenlive versions: not supported for scored runs
runtime: linux-container  # Xvfb 1920x1200 + openbox; Kdenlive opened on the starter before the agent starts
desktop: avb-desktop-mcp (one `computer` tool: screenshot 1600x1000, zoom, click, drag, type, key, scroll, wait)
agent_budget_min: 65  # instruction says ~60; +5 min grace, as in the record harness
shell: yes  # computer use plus the container shell, as in the record runs
deliverables:
  - /workspace/output/emperors_cold_open_cut.kdenlive
  - /workspace/output/emperors_cold_open_cut.mp4

brief: cut the history-lesson cold open from the starter project and narration (brief.md, knowledge.md)
materials:
  dataset: philo-labs/agentic-vbench-pro
  revision: fd3e188dc95a54857af8423135b8ae33f911320d
  licences:
    data: CC BY-NC 4.0 (the dataset: media, starters, references, verifier data)
    apps: third-party apps are not included; each user installs and licenses their own
    fonts: Montserrat-Black.ttf (SIL OFL 1.1, assets/fonts/OFL.txt)

verifier:
  deterministic_checks: the delivered project is re-rendered with melt 7.41 and compared to the delivered mp4 (identity), then checked against the answer key (cuts, order, timing, titles, audio)
  judge: none
  reward: the checker's score (0-1), written flat to reward.json

calibration:
  oracle_reward: 1.0          # ./avb run -a oracle (Modal) and ./avb grade on the reference
  starter_reward: 0.0          # starter and empty output both 0
  controls_in_band: 33/33
  judge_spread: 0            # no judge: deterministic
```
