# Spec Card — noapp-studio-story-reel

Fill every TODO from measurements before review (template: `../TASK_SPEC.md`).

```yaml
task: agentic_vbench_pro/noapp-studio-story-reel
status: v3.5 verifier proven offline (./avb grade, docker, no judge key); first agent run 0.2926

app: none (shell, ffmpeg, any CLI)
runtime: linux-container
agent_budget_min: 120
deliverables:
  - /workspace/output/final.mp4
  - /workspace/output/edl.json
  - /workspace/output/project/

brief: a vertical brand-story reel for a product studio, built from photos, clips, 3D models, narration, music and sound effects with no editing application (brief.md, knowledge.md)
materials:
  dataset: philo-labs/agentic-vbench-pro
  revision: fd3e188dc95a54857af8423135b8ae33f911320d
  licences:
    data: CC BY-NC 4.0 (the dataset: media, starters, references, verifier data)
    apps: third-party apps are not included; each user installs and licenses their own
    fonts: Inter, Anton, Bodoni Moda (SIL OFL 1.1, media/fonts/OFL.txt + LICENSES.txt)

verifier:
  deterministic_checks: shot identification against the approved film, sound stems, picture/text/number measures, edit-list checks, render-side ceilings (beat timing, music holes, declared sound effects, upscaled picture, watermark/overlay)
  judge: gemini-4-hydrogen  # picture (sheet, segments, second look) and craft passes vote 3x; flaw verdicts: median of 3 (AVBP_JUDGE_SAMPLES=1 -> one call)
  reward: the checker's aggregation of measures and judge passes (0-1); reward.json also carries gradeable and lower_bound

calibration:
  oracle_reward: 0.9891       # reference through ./avb grade
  starter_reward: 0.0          # empty output (ctl:empty)
  controls_in_band: 22/22 stored control rows + 11/11 probe fixtures (verifier/fixtures, bands.json)
  judge_spread: lag05 (judge-only) .77 / .91 / .82 over three single-call grades; others .000 at their ceilings
```

## Disclosures (verifier v3.5)

- **Upscale detector margin is thin.** The upscaled-picture ceiling (F5) is calibrated on one film: the 360p-upscaled
  fixture reads .60 against a threshold of .68, and the lowest honest render reads .74. 540p upscales also read about .60
  and are charged too. Expect false charges on unusually soft but honest renders.
- **The 0.5 s lag row is judge-only.** No deterministic timing charge applies below a 0.80 s median beat offset, so the
  lag05 fixture's score comes only from the judge. Three independent single-call grades of the original render read
  .77 / .91 / .82, across the lower edge of its band .80-.95. Its shipped reading (stored answers, median of 3) is .9029.
- **Stored judgements.** Judge answers of the shipped control rows were recorded before the flaw judge used three samples
  (one call per verdict); the probe fixtures' answers were recorded with three. All grade offline from the package.
