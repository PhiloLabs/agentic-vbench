# Optional cloud providers

The Windows desktop tasks (DaVinci Resolve) run on any Windows GPU machine set up with `scripts/pro/images/windows-gpu/`,
reached with `-e windows-vm --ek vm_host=<address>` (`docs/PRO_WINDOWS.md`). Nothing outside this folder depends on a cloud.

A provider here automates the machine for one cloud: build an image with the same setup steps, and create a fresh VM per
trial. Each is self-contained and optional.

| provider | what |
|---|---|
| [`gce/`](gce/README.md) | Google Compute Engine: image builder, `-e gce-windows-vm`, standalone runner |
