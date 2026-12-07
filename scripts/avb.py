#!/usr/bin/env python3
"""avb — agentic-vbench CLI.

Thin discoverability + ergonomics layer over the Harbor harness.
Sandbox execution and scoring still happen through `harbor run` /
`harbor check`; this CLI just lists tasks, knows the env-var
requirements per family, and aggregates per-trial rewards.

Usage:
    avb tasks list [--family FAMILY]
    avb tasks check <task>
    avb tasks env   <task>
    avb run     <task> --agent AGENT [-m MODEL] [-e EXECUTOR]
    avb grade   <task> <deliverable-dir> [-e EXECUTOR]
    avb rollout --family FAMILY [--agent AGENT] [--env ENV]
    avb results show [--job JOB | --task TASK]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
from _task_paths import FAMILIES, all_tasks, family_dir, task_dir  # noqa: E402


# ---- env-var matrices ------------------------------------------------------
# Per-agent: which env var Harbor needs `--ae` to inject for the agent step.
AGENT_ENV = {
    "claude-code": "ANTHROPIC_API_KEY",
    "codex":       "OPENAI_API_KEY",
    "gemini-cli":  "GEMINI_API_KEY",
    "opencode":    None,   # provider depends on -m flag; see _agent_key
    "openhands":   None,   # provider depends on -m flag; see _agent_key
    "oracle":      None,
}

# Model-prefix fallback for agents whose provider follows -m (opencode, openhands).
MODEL_PREFIX_ENV = {
    "openrouter/": "OPENROUTER_API_KEY",
    "anthropic/":  "ANTHROPIC_API_KEY",
    "openai/":     "OPENAI_API_KEY",
    "gemini/":     "GEMINI_API_KEY",
    "google/":     "GEMINI_API_KEY",
}

# Per-family: which env var Harbor needs `--ve` to inject for the verifier.
# repurpose runs a Gemini-based rubric judge; others use deterministic CPU code.
FAMILY_VERIFIER_ENV = {
    "agentic_vbench_repurpose": ["GEMINI_API_KEY"],
    "agentic_vbench_pro":       ["GEMINI_API_KEY"],
}

# Families pinned to a different Harbor than the one `scripts/install-harbor.sh`
# puts on PATH. They run through `uvx`, so both versions coexist.
FAMILY_HARBOR = {
    "agentic_vbench_pro": "0.28.0",
}

# Support code Harbor imports by path for the pro family (custom environments,
# the grade-only agent). See docs/PRO_RUNTIME.md.
PRO_SUPPORT = REPO / "scripts" / "pro"

# `-e` aliases for environments Harbor does not ship; pro family only.
CUSTOM_ENVS = {
    "windows-vm":    "avb_pro.envs.windows_vm:WindowsGpuVM",
    "local-desktop": "avb_pro.envs.local_desktop:LocalDesktop",
}
EXECUTORS = ["docker", "modal", *CUSTOM_ENVS]
MODAL_HF = "avb_pro.envs.modal_hf:ModalHF"
DOCKER_HF = "avb_pro.envs.docker_hf:DockerHF"

SUBMISSION_AGENT = "avb_pro.agents.submission:Submission"


def _harbor(fam: str) -> list[str]:
    ver = FAMILY_HARBOR.get(fam)
    if ver is None:
        return ["harbor"]
    return ["uvx", "--from", f"harbor[modal]=={ver}", "harbor"]


def _harbor_env(fam: str) -> dict[str, str] | None:
    if fam not in FAMILY_HARBOR:
        return None
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        p for p in (str(PRO_SUPPORT), env.get("PYTHONPATH")) if p)
    return env


def _agent_key(agent: str, model: str | None) -> str | None:
    key = AGENT_ENV.get(agent)
    if key is None and model:
        for prefix, env_key in MODEL_PREFIX_ENV.items():
            if model.startswith(prefix):
                return env_key
    return key


def _shown(cmd: list[str]) -> str:
    """The command as printed: values of --ae/--ve are masked."""
    out = []
    for prev, arg in zip([None, *cmd], cmd):
        if prev in ("--ae", "--ve") and "=" in arg:
            arg = arg.split("=", 1)[0] + "=***"
        out.append(arg)
    return " ".join(out)


def _verifier_env_args(fam: str, cfg: dict, allow_missing: bool = False) -> list[str] | None:
    """--ve args for the verifier. A pro task whose metadata names a judge cannot be graded without the key: None (the
    caller stops) unless allow_missing; a pro task with judge = "none" needs no key."""
    args: list[str] = []
    judge = str(cfg.get("metadata", {}).get("judge", "")).lower()
    for key in FAMILY_VERIFIER_ENV.get(fam, []):
        if os.environ.get(key):
            args += ["--ve", f"{key}={os.environ[key]}"]
        elif fam in FAMILY_HARBOR and judge == "none":
            continue
        elif fam in FAMILY_HARBOR and not allow_missing:
            print(f"error: {cfg.get('task', {}).get('name', 'this task')} is graded with the {judge or 'LLM'} judge, "
                  f"which needs {key}; set it, or pass --allow-no-judge-key to grade only what needs no new judge call "
                  f"(anything else then reports gradeable 0)", file=sys.stderr)
            return None
        else:
            print(f"warning: family {fam} verifier needs {key} — not set in env",
                  file=sys.stderr)
    return args


def _warn_legacy_modal(fam: str | None, env: str) -> None:
    if env == "modal" and fam not in FAMILY_HARBOR:
        print("warning: Modal retired the sandbox filesystem API that Harbor 0.6.6 "
              "uses; this run will fail on Modal. Use -e docker.", file=sys.stderr)


def _resolve_env(fam: str, cfg: dict, env: str | None) -> str | None:
    """Map an `-e` value (or the task's default) to what Harbor's -e takes."""
    default = "modal" if fam in FAMILY_HARBOR else "docker"
    env = env or cfg.get("metadata", {}).get("default_env") or default
    _warn_legacy_modal(fam, env)
    if env in CUSTOM_ENVS:
        if fam not in FAMILY_HARBOR:
            print(f"error: -e {env} is only available for the pro family", file=sys.stderr)
            return None
        return CUSTOM_ENVS[env]
    if fam in FAMILY_HARBOR and os.environ.get("HF_TOKEN") and env in ("modal", "docker"):
        return MODAL_HF if env == "modal" else DOCKER_HF   # task images fetch materials from the private dataset
    return env


def _fetch_reference(task: Path) -> int:
    """The oracle copies solution/data: check it against solution/materials.json every time (files with the pinned size
    and SHA256 are kept; missing, partial or stale ones are fetched again)."""
    sol = task / "steps" / "solve" / "solution"
    if not (sol / "materials.json").exists():
        return 0
    print(f"checking the reference in {sol.relative_to(REPO)}/data against the pinned dataset revision", file=sys.stderr)
    return subprocess.call([sys.executable, str(sol / "fetch_materials.py"), str(sol / "materials.json"), str(sol / "data")])


def _deliverable_names(task: Path) -> list[str]:
    """What /workspace/output must hold: the desktop manifest's deliverables, else the reference's file names."""
    man = task / "environment" / "desktop" / "manifest.json"
    if man.exists():
        return json.loads(man.read_text()).get("deliverables") or []
    ref = task / "steps" / "solve" / "solution" / "materials.json"
    if ref.exists():
        return sorted({k.split("/")[0] for k in json.loads(ref.read_text()).get("files", {})})
    return []


def _family_of(task_name: str) -> str:
    return family_dir(task_name).name


# ---- tasks list ------------------------------------------------------------
def cmd_tasks_list(args: argparse.Namespace) -> int:
    fam_arg = args.family
    if fam_arg and not fam_arg.startswith("agentic_vbench_"):
        fam_arg = f"agentic_vbench_{fam_arg}"
    if fam_arg and fam_arg not in FAMILIES:
        print(f"unknown family: {args.family}", file=sys.stderr)
        return 2
    grouped: dict[str, list[str]] = {}
    for p in all_tasks(family=fam_arg):
        grouped.setdefault(p.parent.name, []).append(p.name)
    for fam in FAMILIES:
        if fam not in grouped:
            continue
        names = sorted(grouped[fam])
        print(f"{fam}  ({len(names)} tasks)")
        for n in names:
            print(f"  {n}")
    return 0


# ---- tasks check -----------------------------------------------------------
def cmd_tasks_check(args: argparse.Namespace) -> int:
    p = task_dir(args.task)
    fam = p.parent.name
    # On Harbor 0.28 `check` is an LLM rubric review; `lint` is the static
    # check this command is meant to be.
    sub = "lint" if fam in FAMILY_HARBOR else "check"
    return subprocess.call([*_harbor(fam), sub, str(p)], env=_harbor_env(fam))


# ---- tasks env -------------------------------------------------------------
def cmd_tasks_env(args: argparse.Namespace) -> int:
    p = task_dir(args.task)
    fam = p.parent.name
    cfg = tomllib.loads((p / "task.toml").read_text())
    agent_env = list(cfg.get("environment", {}).get("env", {}).keys())
    verifier_env = FAMILY_VERIFIER_ENV.get(fam, [])
    print(f"task:                 {args.task}")
    print(f"family:                {fam}")
    print(f"agent --ae (task-declared):   {', '.join(agent_env) if agent_env else '(none)'}")
    print(f"verifier --ve (family-implied): {', '.join(verifier_env) if verifier_env else '(none)'}")
    print(f"harbor:                {FAMILY_HARBOR.get(fam, 'PATH (scripts/install-harbor.sh)')}")
    meta = cfg.get("metadata", {})
    if meta.get("runtime"):
        print(f"runtime:               {meta['runtime']} (default -e {meta.get('default_env', 'modal')})")
    # Agent-side credential matrix — what `./avb run` injects automatically
    # based on the -a flag. Even when the task itself declares no env, the
    # agent runtime still needs its own API key.
    print()
    print("agent-side keys (auto-injected by `./avb run` based on -a):")
    for ag, key in AGENT_ENV.items():
        if key is not None:
            print(f"  -a {ag:<12s} {key}")
        elif ag in ("opencode", "openhands"):
            print(f"  -a {ag:<12s} from -m prefix, e.g. openrouter/... -> OPENROUTER_API_KEY")
        else:
            print(f"  -a {ag:<12s} (no key needed)")
    return 0


# ---- run -------------------------------------------------------------------
def cmd_run(args: argparse.Namespace) -> int:
    p = task_dir(args.task)
    fam = p.parent.name
    cfg = tomllib.loads((p / "task.toml").read_text())
    env = _resolve_env(fam, cfg, args.env)
    if env is None:
        return 2
    ve = _verifier_env_args(fam, cfg, args.allow_no_judge_key)
    if ve is None:
        return 2
    # Deterministic job name so the user can tail the trial log from a
    # known path. Harbor still creates a child trial dir under this name.
    job_name = f"avb-{args.task}-{int(time.time())}"
    cmd = [
        *_harbor(fam), "run",
        "-p", str(p),
        "-e", env,
        "-a", args.agent,
        "--job-name", job_name,
    ]
    if args.model:
        cmd += ["-m", args.model]
    for kv in args.ek or []:
        cmd += ["--ek", kv]
    if args.agent == "oracle" and fam in FAMILY_HARBOR and _fetch_reference(p) != 0:
        return 1
    if args.agent == "oracle" and env in CUSTOM_ENVS.values():
        # the oracle's solve.sh copies the reference into the container; a desktop env otherwise empties it before harvest
        cmd += ["--ek", "keep_container_output=true"]
    # Inject agent env if we know what the agent expects and the user has it.
    agent_key = _agent_key(args.agent, args.model)
    if agent_key and os.environ.get(agent_key):
        cmd += ["--ae", f"{agent_key}={os.environ[agent_key]}"]
    elif agent_key:
        print(f"warning: {args.agent} typically needs {agent_key} — not set in env",
              file=sys.stderr)
    cmd += ve
    if args.yes:
        cmd += ["--yes"]
    print("+", _shown(cmd), file=sys.stderr)
    print(f"  tail this trial:  tail -F jobs/{job_name}/*/trial.log", file=sys.stderr)
    rc = subprocess.call(cmd, env=_harbor_env(fam))
    return _report(job_name, rc) if fam in FAMILY_HARBOR else rc


# ---- grade -----------------------------------------------------------------
GRADE_TEMPLATE = PRO_SUPPORT / "grade_task"


def _grade_task(p: Path, cfg: dict, out: Path) -> None:
    """Build a throwaway task that keeps `p`'s verifier but swaps its agent
    environment for an empty container, so grading never needs the app."""
    step = cfg["steps"][0]
    ver = step.get("verifier", {})
    venv = ver.get("environment", {})
    shutil.copytree(GRADE_TEMPLATE, out)
    shutil.copytree(p / "steps" / step["name"] / "tests", out / "steps" / "solve" / "tests")
    toml = (out / "task.toml.in").read_text().format(
        name=cfg["task"]["name"] + "-grade",
        verifier_timeout=float(ver.get("timeout_sec", 3600.0)),
        cpus=venv.get("cpus", 2),
        memory_mb=venv.get("memory_mb", 4096),
        storage_mb=venv.get("storage_mb", 10240),
    )
    (out / "task.toml").write_text(toml)
    (out / "task.toml.in").unlink()


def cmd_grade(args: argparse.Namespace) -> int:
    p = task_dir(args.task)
    fam = p.parent.name
    if fam not in FAMILY_HARBOR:
        print("error: grade-only needs a separate-verifier task (pro family)", file=sys.stderr)
        return 2
    deliverable = Path(args.deliverable).resolve()
    if not deliverable.is_dir():
        print(f"error: not a directory: {deliverable}", file=sys.stderr)
        return 2
    cfg = tomllib.loads((p / "task.toml").read_text())
    ve = _verifier_env_args(fam, cfg, args.allow_no_judge_key)
    if ve is None:
        return 2
    names = _deliverable_names(p)
    if names:
        print(f"expected deliverables: {', '.join(names)}", file=sys.stderr)
        missing = [n for n in names if not (deliverable / n).exists()]
        if missing:
            print(f"warning: not in {deliverable}: {', '.join(missing)} (the verifier will grade without them)",
                  file=sys.stderr)
    stamp = f"{int(time.time())}-{os.getpid()}"
    work = REPO / "jobs" / ".grade" / f"{args.task}-{stamp}"
    _grade_task(p, cfg, work)
    job_name = f"avb-grade-{args.task}-{stamp}"
    cmd = [
        *_harbor(fam), "run",
        "-p", str(work),
        "-e", ({"modal": MODAL_HF, "docker": DOCKER_HF}[args.env] if os.environ.get("HF_TOKEN") else args.env),
        "-a", SUBMISSION_AGENT,
        "--ak", f"deliverable={deliverable}",
        "--job-name", job_name,
        *ve,
        "--yes",
    ]
    print("+", _shown(cmd), file=sys.stderr)
    print(f"  reward:  jobs/{job_name}/*/steps/solve/verifier/reward.json", file=sys.stderr)
    return _report(job_name, subprocess.call(cmd, env=_harbor_env(fam)))


def _report(job_name: str, rc: int) -> int:
    """Harbor exits 0 even when a trial raised or the grade failed: say so, and exit non-zero."""
    job = REPO / "jobs" / job_name
    bad = rc
    for t in sorted(p for p in job.glob("*/") if p.is_dir()):
        rf = next(iter(t.glob("steps/*/verifier/reward.json")), None)
        if (t / "exception.txt").exists():
            last = (t / "exception.txt").read_text(errors="replace").strip().splitlines()[-1:]
            print(f"TRIAL ERROR (no score): {t.relative_to(REPO)}/exception.txt: {' '.join(last)[:300]}", file=sys.stderr)
            bad = bad or 1
        elif rf is None:
            print(f"TRIAL ERROR (no score): no reward.json under {t.relative_to(REPO)}", file=sys.stderr)
            bad = bad or 1
        else:
            r = json.loads(rf.read_text())
            if r.get("gradeable") == 0:
                err = rf.parent / "grading_error.json"
                why = json.loads(err.read_text()).get("error") if err.exists() else "see check.log"
                print(f"GRADING ERROR (not a score): {why}\n  {rf.parent.relative_to(REPO)}/check.log", file=sys.stderr)
                bad = bad or 1
            else:
                print(f"reward {r.get('reward')}  ({t.name})", file=sys.stderr)
    return bad


# ---- rollout ---------------------------------------------------------------
def cmd_rollout(args: argparse.Namespace) -> int:
    fam = args.family
    if fam and not fam.startswith("agentic_vbench_"):
        fam = f"agentic_vbench_{fam}"
    if fam and fam not in FAMILIES:
        print(f"unknown family: {args.family}", file=sys.stderr)
        return 2
    if fam in FAMILY_HARBOR:
        print(f"error: {fam} runs on its own Harbor; use `avb run` per task", file=sys.stderr)
        return 2
    _warn_legacy_modal(fam, args.env)
    tasks = [p.name for p in all_tasks(family=fam)]
    if not tasks:
        print(f"no tasks found for family {fam}", file=sys.stderr)
        return 2
    cmd = [
        sys.executable, str(REPO / "scripts" / "parallel_rollout.py"),
        "--mode", "claude" if args.agent == "claude-code" else args.agent,
        "--env", args.env,
        "--max-parallel", str(args.max_parallel),
        "--tasks", *tasks,
    ]
    print("+", " ".join(cmd), file=sys.stderr)
    return subprocess.call(cmd)


# ---- results show ----------------------------------------------------------
def _reward_files(job_dir: Path) -> list[Path]:
    return sorted(job_dir.glob("*/steps/solve/verifier/reward.json"))


def cmd_results_show(args: argparse.Namespace) -> int:
    jobs_dir = REPO / "jobs"
    if not jobs_dir.is_dir():
        print("no jobs/ dir yet", file=sys.stderr)
        return 1

    # Build (job_path, reward_file) pairs to show.
    pairs: list[tuple[Path, Path]] = []
    if args.job:
        job = jobs_dir / args.job
        if not job.is_dir():
            print(f"no such job: {args.job}", file=sys.stderr)
            return 1
        pairs = [(job, rf) for rf in _reward_files(job)]
    elif args.task:
        # Trial dirs "<task>__*", and "<task>-<stamp>__*" from ./avb grade (its task dir is a throwaway copy).
        for rf in sorted({*jobs_dir.glob(f"*/{args.task}__*/steps/solve/verifier/reward.json"),
                          *jobs_dir.glob(f"*/{args.task}-[0-9]*__*/steps/solve/verifier/reward.json")}):
            pairs.append((rf.parents[4], rf))
        pairs.sort(key=lambda x: x[1].stat().st_mtime, reverse=True)
        if not pairs:
            print(f"no rewards found for task {args.task}", file=sys.stderr)
            return 1
    else:
        # Latest job by mtime.
        candidates = [d for d in jobs_dir.iterdir()
                      if d.is_dir() and not d.name.startswith(".")]
        if not candidates:
            print("no jobs yet", file=sys.stderr)
            return 1
        latest = max(candidates, key=lambda d: d.stat().st_mtime)
        pairs = [(latest, rf) for rf in _reward_files(latest)]
        if not pairs:
            print(f"latest job {latest.name} has no reward.json yet", file=sys.stderr)
            return 1

    print(f"{'job':<55s}  {'trial':<45s}  {'reward':>8s}")
    print("-" * 115)
    for job, rf in pairs:
        trial = rf.parents[3].name
        try:
            data = json.loads(rf.read_text())
            r = data.get("reward", "?")
            r_str = f"{r:.4f}" if isinstance(r, (int, float)) else str(r)
            if data.get("gradeable") == 0:
                r_str = "UNGRADEABLE"
        except Exception as e:
            r_str = f"<err:{type(e).__name__}>"
        print(f"{job.name:<55s}  {trial:<45s}  {r_str:>8s}")
    return 0


# ---- arg parsing -----------------------------------------------------------
def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="avb",
        description="agentic-vbench CLI — list / check / run tasks via Harbor.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    # tasks subtree
    p_tasks = sub.add_parser("tasks", help="Inspect the task tree.")
    sub_tasks = p_tasks.add_subparsers(dest="sub", required=True)
    s = sub_tasks.add_parser("list", help="List task names (optionally by family).")
    s.add_argument("--family", "-f", help="repair|assembly|sequencing|repurpose|understanding|pro")
    s.set_defaults(func=cmd_tasks_list)
    s = sub_tasks.add_parser("check", help="Validate a task dir via `harbor check`.")
    s.add_argument("task")
    s.set_defaults(func=cmd_tasks_check)
    s = sub_tasks.add_parser("env", help="Show env-var requirements for a task.")
    s.add_argument("task")
    s.set_defaults(func=cmd_tasks_env)

    # run
    s = sub.add_parser("run", help="Run a single task via Harbor.")
    s.add_argument("task")
    s.add_argument("--agent", "-a", required=True,
                   help=f"one of: {', '.join(AGENT_ENV)}")
    s.add_argument("--model", "-m", help="model id (e.g. anthropic/claude-sonnet-4-6)")
    s.add_argument("--env", "-e", choices=EXECUTORS,
                   help="default: the task's metadata.default_env, else modal "
                        "(pro) or docker (Harbor 0.6.6 families)")
    s.add_argument("--ek", action="append", metavar="KEY=VALUE",
                   help="environment kwarg passed to harbor (repeatable)")
    s.add_argument("--yes", "-y", action="store_true", default=True,
                   help="pass --yes to harbor (default)")
    s.add_argument("--allow-no-judge-key", action="store_true",
                   help="pro judge tasks: run without GEMINI_API_KEY (only stored judge answers grade)")
    s.set_defaults(func=cmd_run)

    # grade
    s = sub.add_parser("grade", help="Run a task's verifier on a deliverable made by any tool.")
    s.add_argument("task")
    s.add_argument("deliverable", help="dir holding what the task asks for in /workspace/output")
    s.add_argument("--env", "-e", default="modal", choices=["docker", "modal"])
    s.add_argument("--allow-no-judge-key", action="store_true",
                   help="judge tasks: grade without GEMINI_API_KEY (only stored judge answers grade)")
    s.set_defaults(func=cmd_grade)

    # rollout
    s = sub.add_parser("rollout", help="Run an entire family in parallel.")
    s.add_argument("--family", "-f", required=True)
    s.add_argument("--agent", "-a", default="claude-code")
    s.add_argument("--env", "-e", default="docker", choices=["docker", "modal"])
    s.add_argument("--max-parallel", type=int, default=20)
    s.set_defaults(func=cmd_rollout)

    # results
    p_res = sub.add_parser("results", help="Inspect reward.json files.")
    sub_res = p_res.add_subparsers(dest="sub", required=True)
    s = sub_res.add_parser("show", help="Print per-trial rewards.")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--job", help="job dir name under jobs/")
    g.add_argument("--task", help="show rewards for a specific task across jobs")
    s.set_defaults(func=cmd_results_show)

    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        return args.func(args)
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
