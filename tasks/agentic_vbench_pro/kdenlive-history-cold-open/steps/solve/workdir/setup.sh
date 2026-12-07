#!/bin/bash
# Pre-agent stage: copy the baked materials into the agent's workspace, then start Kdenlive on the virtual desktop.
set -euo pipefail
mkdir -p /workspace/materials /workspace/output /workspace/work
cp -a /baked/. /workspace/materials/
/opt/avb/start_desktop.sh
rm -- "$0"
