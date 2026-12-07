"""Harbor environment for GUI-app tasks whose app runs on a separate desktop.

One trial has two machines:

- operator container: Linux, built from the task's `environment/Dockerfile`
  by a stock Harbor provider (`container=docker|modal`). Harbor installs and
  runs the agent CLI here, exactly as for any other task.
- desktop: the machine running the editing app (a Windows GPU VM, or the
  user's own computer). The agent reaches it only through the task's
  `desktop` MCP server (screenshot, mouse, keyboard), whose stdio shim in the
  container reads AVB_DESKTOP_URL and AVB_DESKTOP_TOKEN.

Every Harbor call goes to the operator container. The desktop is touched at
three points: `start` (acquire, reset, stage), the first download of
OUTPUT_DIR (harvest the deliverables named in the task's
`environment/desktop/manifest.json` into the container) and `stop` (release). Harbor creates the separate verifier through this same class;
that instance is a plain pass-through to the container provider.

Subclasses supply the desktop by implementing `Desktop`. The contract is
documented in docs/PRO_RUNTIME.md.
"""
from __future__ import annotations

import asyncio
import json
import shlex
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from harbor.environments.base import BaseEnvironment, ExecResult
from harbor.environments.factory import EnvironmentFactory
from harbor.environments.options import EnvironmentOptions
from harbor.models.environment_type import EnvironmentType

OUTPUT_DIR = "/workspace/output"
BRIEF_PATH = "/workspace/BRIEF.md"


@dataclass
class DesktopHandle:
    url: str
    token: str


class Desktop(ABC):
    """The machine that runs the app. One instance per trial."""

    @abstractmethod
    async def acquire(self) -> DesktopHandle:
        """Make the desktop reachable from the operator container."""

    @abstractmethod
    async def reset(self, task_dir: Path) -> None:
        """Bring the app to the task's start state (both implementations do this inside `stage`, once the materials
        are on the desktop)."""

    @abstractmethod
    async def stage(self, task_dir: Path) -> None:
        """Put the task materials on the desktop (from
        `environment/desktop/manifest.json`: pinned URL + sha256 per file)."""

    @abstractmethod
    async def harvest(self, names: list[str], dest: Path) -> None:
        """Copy the named deliverables, as they are when the harvest runs
        (after the agent step), into the local directory `dest`."""

    @abstractmethod
    async def release(self) -> None:
        """Undo `acquire` (stop or delete a VM the trial created)."""

    async def brief(self) -> str | None:
        """The task brief with this desktop's paths and the harness notes (written to BRIEF_PATH in the container)."""
        return None

    async def logs(self, dest: Path) -> None:
        """Copy the desktop side's run logs (gate, computer actions, shell calls) into the local directory `dest`."""
        return None


class DesktopOptions(EnvironmentOptions):
    container: Literal["docker", "modal"] = "docker"
    # The deliverables come from the desktop: the container's OUTPUT_DIR is emptied before they are uploaded, so nothing the
    # agent writes in its container can stand in for them. True keeps the container's files (the oracle agent: its
    # solve.sh copies the reference into the container).
    keep_container_output: bool = False


class DesktopEnvironment(BaseEnvironment):
    options_model = DesktopOptions

    def __init__(self, *args: Any, **kwargs: Any):
        own = {k: kwargs.pop(k) for k in list(kwargs)
               if k in self.options_model.model_fields and k != "auto_mounting"}
        container = own.get("container", self.options_model().container)
        if container == "modal":   # task images fetch materials from the dataset: the HF token as a Modal build secret
            import avb_pro.envs.modal_hf  # noqa: F401  (patches modal.Image.from_dockerfile when HF_TOKEN is set)
        inner_cls = EnvironmentFactory.get_environment_class(EnvironmentType(container))
        if container == "docker":   # the separate verifier's image fetches from the dataset: the HF token as a build secret
            from avb_pro.envs.docker_hf import DockerHF
            inner_cls = DockerHF
        self.inner: BaseEnvironment = inner_cls(*args, **kwargs)
        super().__init__(*args, **kwargs, **own)
        # Harbor 0.28 names the separate verifier's session "<trial>__verifier" (trial.py); pinned in scripts/install-harbor.sh
        self.is_verifier = "__verifier" in self.session_id
        self.desktop: Desktop | None = None if self.is_verifier else self.make_desktop()
        self._harvested = False

    def make_desktop(self) -> Desktop:
        raise NotImplementedError

    @staticmethod
    def type() -> str:
        return "avb-desktop"

    @property
    def capabilities(self):
        return self.inner.capabilities

    def _validate_definition(self) -> None:
        pass

    async def start(self, force_build: bool) -> None:
        await self.inner.start(force_build)
        if self.desktop is None:
            return
        handle = await self.desktop.acquire()
        task_dir = self.environment_dir.parent
        await self.desktop.reset(task_dir)
        await self.desktop.stage(task_dir)
        brief = await self.desktop.brief()
        if brief:
            local = self.trial_paths.trial_dir / "BRIEF.md"
            local.write_text(brief, encoding="utf-8")
            await self.inner.upload_file(local, BRIEF_PATH)
        env = {"AVB_DESKTOP_URL": handle.url, "AVB_DESKTOP_TOKEN": handle.token}
        await self._preflight(env)
        # Harbor 0.28 private API (base.py `_persistent_env`, pinned in scripts/install-harbor.sh): env for every later exec
        self.inner._persistent_env.update(env)

    async def _preflight(self, env: dict[str, str], tries: int = 6) -> None:
        """The agent must reach the desktop gate from inside the container before it starts: a failure here is an
        infrastructure error, never a run the agent scores 0 on."""
        probe = ("python3 -c " + shlex.quote(
            "import os, json, urllib.request as u; r = u.Request(os.environ['AVB_DESKTOP_URL'].rstrip('/') + '/v1/tools', "
            "headers={'X-AVB-Desktop-Token': os.environ['AVB_DESKTOP_TOKEN']}); "
            "print(json.loads(u.urlopen(r, timeout=15).read())['tools'])"))
        last = None
        for i in range(tries):
            last = await self.inner.exec(probe, env=env, timeout_sec=60)
            if last.return_code == 0 and "computer" in (last.stdout or ""):
                print(f"desktop preflight: gate reachable from the container ({(last.stdout or '').strip()})")
                return
            await asyncio.sleep(5)
        out = ((last.stdout or "") + (last.stderr or "")).strip()[-600:] if last else ""
        raise RuntimeError(
            f"desktop preflight failed: the operator container cannot reach the desktop gate at {env['AVB_DESKTOP_URL']} "
            f"({out}). Common causes: another trial or a stale ssh tunnel holds desktop_port (pass --ek desktop_port=<free port>); "
            f"container=modal with a desktop URL that only this host's Docker network can reach (use container=docker, or "
            f"--ek desktop_url=<an address the container can reach>); the gate did not start on the desktop (see the trial's "
            f"desktop/ logs).")

    async def stop(self, delete: bool) -> None:
        try:
            if self.desktop is not None:
                await self.desktop.release()
        finally:
            await self.inner.stop(delete)

    async def _harvest_once(self) -> None:
        if self.desktop is None or self._harvested:
            return
        staging = self.trial_paths.trial_dir / "desktop_harvest"
        staging.mkdir(parents=True, exist_ok=True)
        await self.desktop.harvest(self.deliverables(), staging)
        try:
            await self.desktop.logs(self.trial_paths.trial_dir / "desktop")
        except Exception as e:   # logs are evidence, not the result
            print(f"desktop logs: {e}")
        if not self.options.keep_container_output:
            await self.inner.exec(f"rm -rf {OUTPUT_DIR} && mkdir -p {OUTPUT_DIR}", user="root")
        if any(staging.iterdir()):
            await self.inner.upload_dir(staging, OUTPUT_DIR)
        self._harvested = True   # only after success: a failed harvest is retried, and the container's files never stand in

    def deliverables(self) -> list[str]:
        manifest = self.environment_dir / "desktop" / "manifest.json"
        return json.loads(manifest.read_text())["deliverables"]

    async def upload_file(self, source_path: Path | str, target_path: str) -> None:
        await self.inner.upload_file(source_path, target_path)

    async def upload_dir(self, source_dir: Path | str, target_dir: str) -> None:
        await self.inner.upload_dir(source_dir, target_dir)

    async def download_file(self, source_path: str, target_path: Path | str) -> None:
        if source_path.startswith(OUTPUT_DIR):
            await self._harvest_once()
        await self.inner.download_file(source_path, target_path)

    async def download_dir(self, source_dir: str, target_dir: Path | str) -> None:
        if source_dir.startswith(OUTPUT_DIR):
            await self._harvest_once()
        await self.inner.download_dir(source_dir, target_dir)

    async def exec(
        self,
        command: str,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: int | None = None,
        user: str | int | None = None,
    ) -> ExecResult:
        return await self.inner.exec(command, cwd=cwd, env=env,
                                     timeout_sec=timeout_sec, user=user)
