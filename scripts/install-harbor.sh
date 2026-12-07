#!/usr/bin/env bash
# Pin Harbor to a known version so trial outputs are reproducible.
# Bump HARBOR_VERSION when intentionally upgrading; check release notes at
# https://github.com/laude-institute/harbor/releases. `./avb` reads the pin
# from this file and runs that exact version through `uvx`.
set -euo pipefail

HARBOR_VERSION="0.28.0"

uv tool install --force "harbor[modal]==${HARBOR_VERSION}"
harbor --version
