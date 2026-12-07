#!/bin/bash
# Pre-agent stage: copy the baked materials into the agent's workspace.
set -euo pipefail
mkdir -p /workspace/materials /workspace/output /workspace/work
cp -a /baked/. /workspace/materials/
rm -- "$0"
