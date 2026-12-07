#!/usr/bin/env python3
"""pin_materials.py MANIFEST REVISION TASK...: write <context>/materials.json (dataset revision + bytes/SHA256 per file,
from the dataset's manifest.json) and <context>/fetch_materials.py for each image of each task that bakes materials:
steps/solve/tests (dataset part verifier/ -> /tests/data), steps/solve/solution (reference/ -> solution/data, fetched
by `./avb run -a oracle`) and, when the agent image bakes them, environment (agent/task/)."""
import json, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent; TASKS = HERE.parents[2] / "tasks/agentic_vbench_pro"
man = json.load(open(sys.argv[1])); rev = sys.argv[2]
for t in sys.argv[3:]:
    T = TASKS / t
    parts = [("steps/solve/tests", "verifier/"), ("steps/solve/solution", "reference/")]
    if "/baked" in (T / "environment/Dockerfile").read_text(): parts.append(("environment", "agent/task/"))
    for ctx, part in parts:
        pre = "tasks/%s/%s" % (t, part)
        files = {k[len(pre):]: v for k, v in man["files"].items() if k.startswith(pre)}
        if not files: raise SystemExit("no files under " + pre)
        json.dump(dict(dataset=man["dataset"], revision=rev, prefix=pre, files=files), open(T / ctx / "materials.json", "w"), indent=1, sort_keys=True)
        shutil.copyfile(HERE / "fetch_materials.py", T / ctx / "fetch_materials.py")
        print(t, ctx, len(files), "files", round(sum(v["bytes"] for v in files.values()) / 1e6, 1), "MB")
