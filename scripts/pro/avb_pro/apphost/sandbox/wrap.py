"""wrap.py SPEC -- runs AS THE AGENT USER (avbpagent, session 0, batch-logon task avbp-agent). Starts the agent CLI described in
SPEC (runner-written C:\\avbpa\\run\\<id>\\spec.json: cmd, cwd, env, prompt file, pipe names) with stdout/stderr on the runner's
one-way named pipes (the runner, not the agent, writes the transcript) and the prompt on stdin. Exit code = the CLI's."""
import json, os, subprocess, sys, time

spec = json.load(open(sys.argv[1], encoding="utf-8"))
prompt = open(spec["prompt_file"], "rb").read()   # read before the pipes connect: the runner removes both files then
P = lambda n: r"\\.\pipe" + "\\" + n


def op(name, mode):
    for _ in range(120):
        try:
            return open(P(name), mode, buffering=0)
        except OSError:
            time.sleep(0.5)
    raise SystemExit(f"pipe {name} not available")


out = op(spec["pipe_out"], "wb"); err = op(spec["pipe_err"], "wb")
env = {k: v for k, v in os.environ.items() if not any(s in k.upper() for s in ("KEY", "TOKEN", "SECRET"))}
env.update(spec["env"])
for k in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "TEMP", "PYTHONUSERBASE", "PIP_CACHE_DIR", "HF_HOME", "XDG_CACHE_HOME"):   # made here, as the agent
    if env.get(k):
        os.makedirs(env[k], exist_ok=True)
# Python 3.12 tempfile.mkdtemp creates its folder with mode 0o700 (an owner-only DACL); in the agent area that create is refused
# (the OWNER RIGHTS ACE that stops the agent re-ACLing its files) and mkdtemp retries forever, so pip and huggingface_hub hang.
# When a 0o700 mkdir fails in the run folder, TEMP and the tool caches move to the agent's own profile (%LOCALAPPDATA%\avbpa,
# denied to the desktop user like the whole profile; prerun empties it). Work files stay in the work folder.
try:
    _t = os.path.join(env["TEMP"], "probe700_" + str(os.getpid())); os.mkdir(_t, 0o700); os.rmdir(_t)
except Exception:
    _la = os.environ.get("LOCALAPPDATA") or os.path.join(os.environ["USERPROFILE"], "AppData", "Local")
    _pb = os.path.join(_la, "avbpa"); _rh = os.path.dirname(env.get("PYTHONUSERBASE", "")) if env.get("PYTHONUSERBASE") else None
    env["TEMP"] = env["TMP"] = os.path.join(_pb, "tmp")
    if _rh:
        for k in ("PYTHONUSERBASE", "PIP_CACHE_DIR", "HF_HOME", "XDG_CACHE_HOME", "TORCH_HOME"):
            if env.get(k, "").lower().startswith(_rh.lower()):
                env[k] = _pb + env[k][len(_rh):]
        env["PATH"] = env.get("PATH", "").replace(_rh, _pb)
    for k in ("TEMP", "PYTHONUSERBASE", "PIP_CACHE_DIR", "HF_HOME", "XDG_CACHE_HOME", "TORCH_HOME"):
        if env.get(k):
            os.makedirs(env[k], exist_ok=True)
try:
    p = subprocess.Popen(spec["cmd"], cwd=spec["cwd"], env=env, stdin=subprocess.PIPE, stdout=out, stderr=err)
except Exception as e:
    err.write(f"wrap: start failed: {e}\n".encode()); sys.exit(97)
try:
    p.stdin.write(prompt); p.stdin.close()
except Exception as e:
    err.write(f"wrap: stdin: {e}\n".encode())
rc = p.wait()
out.close(); err.close()
sys.exit(rc if 0 <= rc < 256 else 98)
