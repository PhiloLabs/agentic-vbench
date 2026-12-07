#!/bin/bash
# Oracle: copy the reference deliverables into the output folder.
set -euo pipefail
mkdir -p /workspace/output
cp -a /solution/data/. /workspace/output/
ls -la /workspace/output
