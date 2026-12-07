# AGENTS.md — agentic_vbench_pro

Scoped rules; root `AGENTS.md` still applies.

- Harbor 0.28.0 only (the pin in `scripts/install-harbor.sh`, run by `./avb` via `uvx`). Never run these tasks with an older Harbor.
- Verifier is always `environment_mode = "separate"`, image from `steps/solve/tests/Dockerfile`. Answer keys, goldens and verifier data live only there.
- Verifier reads deliverables only from `/workspace/output` (the step's `artifacts`). Nothing else from the agent run; that is what makes `./avb grade` valid.
- `reward.json`: flat numbers only (`{"reward": x, ...}`). Harbor 0.28 rejects nested or string values. Breakdown goes to `/logs/verifier/details.json`.
- Judge model id pinned in the verifier (`gemini-4-hydrogen`); key only from `GEMINI_API_KEY`. Changing it = re-calibrate (oracle ≥ 0.95, starter ≈ 0, controls in band).
- Materials: dataset `philo-labs/agentic-vbench-pro`, pinned revision + SHA256 per file. Nothing binary in git. While the dataset is private, images read an optional HF token from the build secret `hf_token`; never bake it into a layer.
- Public names only: no internal task ids, customer or labeler names, VM/bucket/project names, model codenames, personal paths. Env vars use `AVB_`.
- Desktop-app tasks (Premiere, Resolve, local runs): the agent touches the app only through the `desktop` MCP server. Kdenlive (cloud) also keeps the container shell, matching the record runs. Runtime contract: `docs/PRO_RUNTIME.md`.
- Deliverable names stay placeholders until frozen from each verifier.
- Calibration rows: public model names, harness + version, one raw trajectory each.
