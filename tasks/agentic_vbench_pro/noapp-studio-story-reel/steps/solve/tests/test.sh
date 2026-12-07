#!/bin/bash
# Grades /workspace/output with the task's own checker and writes a flat reward.json; the full result (every check,
# judge note and render measure) goes to details.json.
# Known control renders and the probe fixtures grade from stored judge answers (offline); a new render needs the key.
set -uo pipefail
mkdir -p /logs/verifier
export GOOGLE_AI_STUDIO_API_KEY="${GEMINI_API_KEY:-}"
OUT=/workspace/output
[ -f "$OUT/out/final.mp4" ] && OUT="$OUT/out"
python3 /tests/data/verifier/check.py "$OUT" --json /logs/verifier/details.json \
    > /logs/verifier/check.log 2>&1
rc=$?
echo "check.py exit $rc" >> /logs/verifier/check.log
# A grader crash, a missing details.json or a grader-reported error is not a score: gradeable 0 (reward 0 only because
# reward.json must hold numbers), the reason in grading_error.json, and this script exits 1.
python3 - "$rc" score lower_bound <<'PY'
import json, sys
rc, key = int(sys.argv[1]), sys.argv[2]
err = None
try:
    d = json.load(open("/logs/verifier/details.json"))
except Exception as e:
    d, err = {}, f"no readable details.json ({type(e).__name__})"
if err is None and d.get("error"):
    err = str(d["error"])[:500]
if err is None and rc != 0:
    err = f"grader exited {rc}"
if err is None and d.get("gradeable") is False:
    err = "the grader marked the result ungradeable"
if err is None and d.get(key) is None:
    err = f"details.json has no {key}"
out = {"reward": 0.0 if err else float(d[key]), "gradeable": 0.0 if err else 1.0}
if "lower_bound" in sys.argv[3:]:
    out["lower_bound"] = 1.0 if d.get("lower_bound") else 0.0
json.dump(out, open("/logs/verifier/reward.json", "w"))
if err:
    json.dump({"error": err, "grader_exit": rc}, open("/logs/verifier/grading_error.json", "w"))
    print(f"GRADING ERROR (not a score): {err}; see /logs/verifier/check.log", file=sys.stderr)
    sys.exit(1)
PY
st=$?
cat /logs/verifier/reward.json
exit $st
