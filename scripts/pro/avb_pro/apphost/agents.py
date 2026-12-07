"""agents.py -- start the agent CLI on the app machine: only the computer MCP (plus, in sandbox mode, an inspection shell),
a wall-clock deadline with a hard kill, and up to NUDGE_MAX one-sentence nudges when a turn ends with time left and nothing
delivered. Supported: claude-code (Claude Code CLI). The prompt goes in on stdin; the API key only ever lives in the child's env.

Transcript: RUN/agent_raw.jsonl (stream-json), RUN/agent_stderr.txt. In sandbox mode the runner writes them, not the agent."""
import json, os, re, subprocess, sys, time

NUDGE_MAX = int(os.environ.get("AVBP_NUDGE_MAX", "3"))
NUDGE_MIN_LEFT_S = 120
NUDGE_TEXT = "You have {n} minutes left and no delivered file yet; continue, or say you are finished."
SANDBOX_TOOLS = "Bash,Read,Glob,Grep,Write,Edit"


def claude_exe():
    if os.name == "nt":
        p = r"C:\avbp\tools\npm\node_modules\@anthropic-ai\claude-code\bin\claude.exe"
        if os.path.exists(p):
            return p
        p = r"C:\avbp\tools\npm\claude.cmd"
        if os.path.exists(p):
            return p
    import shutil
    return shutil.which("claude") or "claude"


def clean_env():
    return {k: v for k, v in os.environ.items() if not re.search(r"KEY|TOKEN|SECRET|^ANTHROPIC_|^OPENAI_|^CLAUDE", k, re.I)}


def kill_tree(pid):
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else:
        try:
            os.killpg(pid, 9)
        except Exception:
            pass


def turn_state(rd):
    res, sid = None, ""
    try:
        for ln in open(os.path.join(rd, "agent_raw.jsonl"), encoding="utf-8", errors="replace"):
            if not ln.startswith("{"):
                continue
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            sid = d.get("session_id") or sid
            if d.get("type") == "result":
                res = d
            elif d.get("type") in ("assistant", "user"):
                res = None
    except OSError:
        pass
    return dict(ended=bool(res), is_error=bool(res and (res.get("is_error") or res.get("subtype") != "success")),
                stop_reason=(res or {}).get("stop_reason"), session=(res or {}).get("session_id") or sid, last_text=str((res or {}).get("result") or "")[-160:])


def nudge_decision(st, left_s, sent):
    if not st:
        return "stop", "no_state"
    if st.get("has_render"):
        return "stop", "render_exists"
    if left_s < NUDGE_MIN_LEFT_S:
        return "stop", "no_time_left"
    if st.get("rendering"):
        return "wait", "render_running"
    if not st.get("ended"):
        return "stop", "turn_did_not_end_cleanly"
    if st.get("is_error"):
        return "stop", "provider_or_agent_error"
    if st.get("stop_reason") == "refusal":
        return "stop", "refusal"
    if not re.match(r"^[0-9a-fA-F-]{16,64}$", st.get("session") or ""):
        return "stop", "no_session"
    if sent >= NUDGE_MAX:
        return "stop", "max_nudges"
    return "nudge", "ended_without_render"


def valid_video(path):
    """a finished mp4/mov: > 4 kB and a top-level moov box (a still-open render has none)"""
    try:
        n = os.path.getsize(path)
        if n <= 4096:
            return False
        if not path.lower().endswith((".mp4", ".mov", ".m4v")):
            return True
        with open(path, "rb") as f:
            off = 0
            while off + 8 <= n:
                f.seek(off); h = f.read(16)
                sz = int.from_bytes(h[:4], "big"); t = h[4:8]
                if t == b"moov":
                    return True
                if sz == 1:
                    sz = int.from_bytes(h[8:16], "big")
                if sz < 8:
                    return False
                off += sz
    except OSError:
        pass
    return False


def run(agent, model, prompt, mcp_cfg, rd, deadline_ts, hard_kill_after_s, key, log=print, deliver=None, sbx=None, extra_args=()):
    st0 = time.time(); nudges = []
    r = _turn(agent, model, prompt, mcp_cfg, rd, deadline_ts, hard_kill_after_s, key, log, None, sbx, extra_args)
    while deliver and os.environ.get("AVBP_NUDGE", "1") != "0" and not r["killed"]:
        left = deadline_ts - time.time()
        st = turn_state(rd)
        try:
            a = sorted(deliver()); st["has_render"] = any(valid_video(p) for p in a)
            if not st["has_render"] and left >= NUDGE_MIN_LEFT_S:
                time.sleep(20); b = sorted(deliver())
                st["rendering"] = [(p, os.path.getsize(p)) for p in a if os.path.exists(p)] != [(p, os.path.getsize(p)) for p in b if os.path.exists(p)]
                st["has_render"] = any(valid_video(p) for p in b)
        except Exception as e:
            log(f"nudge: deliverables not readable: {e}"); st = {}
        sent = sum(1 for x in nudges if x["action"] == "nudge")
        act, why = nudge_decision(st, left, sent)
        if not (act == "wait" and nudges and nudges[-1]["action"] == "wait"):
            nudges.append(dict(t=time.strftime("%FT%T"), action=act, why=why, left_min=int(max(0, left) // 60), n=sent + (act == "nudge")))
            log(f"nudge: {act} ({why}) {int(left // 60)} min left, {sent} sent before")
        if act == "stop":
            break
        if act == "wait":
            time.sleep(60); continue
        r = _turn(agent, model, NUDGE_TEXT.format(n=int(left // 60)), mcp_cfg, rd, deadline_ts, hard_kill_after_s, key, log, st["session"], sbx, extra_args)
    r["start"] = st0; r["minutes"] = round((time.time() - st0) / 60, 2); r["nudges"] = nudges
    r["n_nudges"] = sum(1 for x in nudges if x["action"] == "nudge")
    return r


def _claude_cmd(model, cfgp, resume, sandboxed, extra_args):
    tools = SANDBOX_TOOLS if sandboxed else ""
    allowed = "mcp__computer__*" + ("," + SANDBOX_TOOLS if sandboxed else "")
    cmd = [claude_exe(), "-p", "--model", model, "--tools", tools, "--strict-mcp-config", "--mcp-config", cfgp, "--setting-sources", "",
           "--allowedTools", allowed, "--dangerously-skip-permissions", "--output-format", "stream-json", "--verbose", *extra_args]
    if resume:
        cmd += ["--resume", resume]
    return cmd


def _model_env(model, key):
    # every model slot pinned to the configured id (no silent fallback to another model)
    return dict(ANTHROPIC_API_KEY=key, ANTHROPIC_MODEL=model, ANTHROPIC_DEFAULT_OPUS_MODEL=model, ANTHROPIC_DEFAULT_SONNET_MODEL=model,
                ANTHROPIC_DEFAULT_HAIKU_MODEL=model, ANTHROPIC_SMALL_FAST_MODEL=model, CLAUDE_CODE_SUBAGENT_MODEL=model, DISABLE_AUTOUPDATER="1")


def _turn(agent, model, prompt, mcp_cfg, rd, deadline_ts, hard_kill_after_s, key, log, resume, sbx, extra_args):
    if agent != "claude-code":
        raise ValueError(f"unsupported agent {agent!r} (supported: claude-code)")
    raw = open(os.path.join(rd, "agent_raw.jsonl"), "a", encoding="utf-8")
    err = open(os.path.join(rd, "agent_stderr.txt"), "a", encoding="utf-8")
    if sbx is not None:
        cfgp = os.path.join(r"C:\avbpa\run", f"mcp_{sbx.base}.json")
        json.dump(sbx.mcp_config(), open(cfgp, "w"), indent=1)
        json.dump(sbx.mcp_config(), open(os.path.join(rd, "mcp_config.json"), "w"), indent=1)
        env = sbx.agent_env()
        env.update(CLAUDE_CONFIG_DIR=os.path.join(sbx.home, "claude"), CLAUDE_CODE_GIT_BASH_PATH=r"C:\Program Files\Git\bin\bash.exe")
        env.update(_model_env(model, key))
        r = sbx.run_turn(_claude_cmd(model, cfgp, resume, True, extra_args), env, prompt, raw, err, deadline_ts, hard_kill_after_s)
        raw.close(); err.close()
        return r
    cwd = os.path.join(rd, "work"); os.makedirs(cwd, exist_ok=True)
    cfgp = os.path.join(rd, "mcp_config.json"); json.dump(mcp_cfg, open(cfgp, "w"), indent=1)
    env = clean_env()
    env["CLAUDE_CONFIG_DIR"] = os.path.join(rd, "claude_home")
    if os.name == "nt" and os.path.exists(r"C:\Program Files\Git\bin\bash.exe"):
        env["CLAUDE_CODE_GIT_BASH_PATH"] = r"C:\Program Files\Git\bin\bash.exe"
    env.update(_model_env(model, key))
    kw = dict(creationflags=subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else dict(start_new_session=True)
    p = subprocess.Popen(_claude_cmd(model, cfgp, resume, False, extra_args), cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=raw, stderr=err, **kw)
    env = None
    try:
        p.stdin.write(prompt.encode("utf-8")); p.stdin.close()
    except Exception as e:
        log(f"stdin write failed: {e}")
    st = time.time(); killed = False
    while p.poll() is None:
        if time.time() > deadline_ts + hard_kill_after_s:
            kill_tree(p.pid); killed = True; time.sleep(5); break
        time.sleep(10)
    try:
        p.wait(timeout=60)
    except Exception:
        kill_tree(p.pid)
    raw.close(); err.close()
    return dict(exit=(f"killed@deadline+{hard_kill_after_s // 60}min" if killed else f"rc={p.returncode}"), rc=p.returncode, killed=killed,
                minutes=round((time.time() - st) / 60, 2), start=st)


def parse_result(rd):
    cost = usage = result = turns = is_err = None; tools = {}; models = set()
    try:
        for l in open(os.path.join(rd, "agent_raw.jsonl"), errors="replace", encoding="utf-8"):
            try:
                d = json.loads(l)
            except Exception:
                continue
            if d.get("type") == "result":
                cost = (cost or 0) + (d.get("total_cost_usd") or 0); usage = d.get("modelUsage") or d.get("usage")
                result = (d.get("result") or "")[:2000]; turns = d.get("num_turns"); is_err = d.get("is_error")
                models |= set((d.get("modelUsage") or {}).keys())
            if d.get("type") == "assistant":
                m = (d.get("message") or {}).get("model")
                if m:
                    models.add(m)
                for c in (d.get("message") or {}).get("content", []) or []:
                    if isinstance(c, dict) and c.get("type") == "tool_use":
                        tools[c.get("name")] = tools.get(c.get("name"), 0) + 1
    except FileNotFoundError:
        pass
    return dict(cost_usd_reported=cost, usage=usage, final_message=result, num_turns=turns, is_error=is_err, tool_calls=tools,
                models_seen=sorted(models))
