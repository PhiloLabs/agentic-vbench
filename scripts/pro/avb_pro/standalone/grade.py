"""grade.py -- grade one run of a Windows/macOS app task: RUN_DIR/outputs (from runtime.py) -> RUN_DIR/reward.json.

  python grade.py --materials MATERIALS_DIR --run RUN_DIR [--image avbp-grader-gui | --local]

The task's grader (materials/verifier, command and flags in materials/task.json "grade") runs in a scratch copy of the verifier
inside the grader container (Linux/Docker; build it from scripts/pro/images/grader-gui) or, with --local, with this machine's python3 and
ffmpeg. The judge key is passed through from the environment variable the task names (GEMINI_API_KEY); it is never written.
reward.json = {"reward": 0..1 or null, "details": <the grader's own JSON>}; a grader error gives reward null and exit 2."""
import argparse, json, os, shutil, subprocess, sys, tempfile


def prepare(mat, run, ws):
    task = json.load(open(os.path.join(mat, "task.json"), encoding="utf-8"))
    g = task["grade"]
    shutil.copytree(os.path.join(mat, "verifier"), os.path.join(ws, "verifier"), symlinks=True)
    for link, target in (g.get("links") or {}).items():
        p = os.path.join(ws, link)
        if os.path.lexists(p):
            os.remove(p) if not os.path.isdir(p) or os.path.islink(p) else shutil.rmtree(p)
        os.symlink(os.path.join(mat, target), p)
    return task, g


def inside(mat, run, name):
    ws = tempfile.mkdtemp(prefix="avbp_grade_")
    task, g = prepare(mat, run, ws)
    ctx = {"RUN": run, "RUN_NAME": name}
    cmd = [x.replace("{RUN}", ctx["RUN"]).replace("{RUN_NAME}", name) for x in g["cmd"]]
    env = dict(os.environ, **(g.get("env") or {}))
    r = subprocess.run(cmd, cwd=os.path.join(ws, g.get("cwd", ".")), env=env)
    out = os.path.join(run, "grade.json")
    details = json.load(open(out)) if os.path.exists(out) else {"error": f"grader exit {r.returncode}, no grade.json"}
    score = details.get(g["score"]) if isinstance(details, dict) else None
    rew = {"reward": score, "details": details, "grader_exit": r.returncode, "task": task["slug"]}
    json.dump(rew, open(os.path.join(run, "reward.json"), "w"), indent=1, default=str)
    print(f"REWARD {task['slug']} {name}: {score} (grader exit {r.returncode})")
    shutil.rmtree(ws, ignore_errors=True)
    return 0 if score is not None else 2


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--materials", required=True); ap.add_argument("--run", required=True); ap.add_argument("--name")
    ap.add_argument("--image", default="avbp-grader-gui"); ap.add_argument("--local", action="store_true")
    ap.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()
    mat, run = os.path.abspath(a.materials), os.path.abspath(a.run)
    name = a.name or os.path.basename(run.rstrip("/"))
    if a.inside or a.local:
        sys.exit(inside(mat, run, name))
    keyenv = json.load(open(os.path.join(mat, "task.json")))["grade"].get("judge_key_env", "GEMINI_API_KEY")
    cmd = ["docker", "run", "--rm", "-e", keyenv, "-v", f"{mat}:/m:ro", "-v", f"{run}:/r", "-v", f"{os.path.dirname(os.path.abspath(__file__))}:/avbp:ro",
           a.image, "python3", "/avbp/grade.py", "--inside", "--materials", "/m", "--run", "/r", "--name", name]
    sys.exit(subprocess.run(cmd).returncode)


if __name__ == "__main__":
    main()
