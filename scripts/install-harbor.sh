#!/usr/bin/env bash
# Pin Harbor to a known version so trial outputs are reproducible.
# Bump HARBOR_VERSION when intentionally upgrading; check release notes at
# https://github.com/laude-institute/harbor/releases.
set -euo pipefail

# Stays 0.6.6: the v1.0 reward.json shape fails under 0.28 (docs/PRO_RUNTIME.md).
# The pro family runs 0.28.0 through uvx instead (FAMILY_HARBOR in scripts/avb.py).
# 0.6.6 no longer runs on Modal (Modal retired the sandbox filesystem API it
# calls); use -e docker for these families.
HARBOR_VERSION="0.6.6"

uv tool install --force "harbor[modal]==${HARBOR_VERSION}"
harbor --version
