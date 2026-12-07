#!/bin/bash
# Copy the canonical desktop MCP shim (avb_pro/desktop_mcp.py) into every desktop task's operator image context.
# --check: exit 1 if a copy differs.
set -euo pipefail
cd "$(dirname "$0")/../.."
SRC=scripts/pro/avb_pro/desktop_mcp.py; bad=0
for t in tasks/agentic_vbench_pro/*/; do
  [ -f "$t/environment/desktop/task.json" ] || continue   # the desktop-app tasks (a Linux task may ship its own shim)
  dst="$t/environment/avb-desktop-mcp"
  if [ "${1:-}" = --check ]; then cmp -s "$SRC" "$dst" || { echo "differs: $dst"; bad=1; }
  else cp "$SRC" "$dst"; echo "synced $dst"; fi
done
exit $bad
