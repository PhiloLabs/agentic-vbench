"""sbx.py -- runner side of sandbox mode (Windows): the agent CLI runs as the low-privilege user avbpagent in session 0, with a
shell for inspection; the computer tool is the only way to the desktop.

  sys_run(mode)   sandbox\\sandbox.ps1 -Mode setup|prerun|harvest as SYSTEM (one-shot task); raises unless SBX-OK (fail closed)
  Run             one run: the MCP relay server (cu_mcp.py as the desktop user behind two named pipes), the helper verbs
                  (avbp-shot / avbp-relaunch), and run_turn() = one agent CLI process as avbpagent (batch-logon task) whose
                  stdout/stderr come back over runner-owned pipes into the transcript (the agent cannot rewrite it)."""
import base64, json, os, subprocess, sys, threading, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "sandbox"))
import winpipe

A = "avbpagent"
AV = r"C:\avbp"
PYA = AV + r"\py312\python.exe"           # the agent's python (stdlib + its own user installs)
AH = r"C:\avbpa"
PD = r"C:\ProgramData\avbp"
SANDBOX = os.path.join(HERE, "sandbox", "sandbox.ps1")
RELAUNCH_MAX, RELAUNCH_GAP_S = 5, 60


def _ps(cmd, timeout=600, stdin=None):
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd], capture_output=True, text=True,
                       timeout=timeout, input=stdin)
    return (r.stdout or "") + (r.stderr or "")


def sys_run(mode, log=print, timeout=4 * 3600, **kw):
    n = uuid.uuid4().hex; resp = PD + r"\sbx_resp.json"
    args = " ".join(f'-{k} "{v}"' for k, v in kw.items() if v not in (None, "", False))
    open(PD + r"\sbx_req.cmd", "w").write(f'@powershell -NoProfile -ExecutionPolicy Bypass -File "{SANDBOX}" -Mode {mode} -Nonce {n} {args} > "{PD}\\sbx_last_{mode}.txt" 2>&1\r\n')
    subprocess.run(["schtasks", "/Create", "/F", "/TN", "avbp-sbx", "/TR", PD + r"\sbx_req.cmd", "/SC", "ONCE", "/SD", "01/01/2030", "/ST", "00:00",
                    "/RU", "SYSTEM", "/RL", "HIGHEST"], capture_output=True)
    subprocess.run(["schtasks", "/Run", "/TN", "avbp-sbx"], capture_output=True)
    t = time.time()
    while time.time() - t < timeout:
        time.sleep(2)
        try:
            j = json.load(open(resp, encoding="utf-8-sig"))
        except Exception:
            continue
        if j.get("nonce") == n:
            log(f"sandbox {mode}: {'OK' if j['ok'] else 'FAIL'} {time.time() - t:.0f}s " + json.dumps(j.get("facts"), default=str)[:900])
            if not j["ok"]:
                raise RuntimeError(f"sandbox {mode} failed (fail closed): " + "; ".join(j["fails"])[:600])
            return j
    raise RuntimeError(f"sandbox {mode}: no answer from the SYSTEM task")


def kill_agent(log=print):
    """stop the agent task and every process the agent user owns"""
    o = _ps(f"Stop-ScheduledTask avbp-agent -ea 0; Get-CimInstance Win32_Process | % {{ $w = Invoke-CimMethod -InputObject $_ -MethodName GetOwner -ea 0; "
            f"if ($w.User -eq '{A}') {{ Stop-Process -Id $_.ProcessId -Force -ea 0; 'killed ' + $_.ProcessId + ' ' + $_.Name }} }}")
    log("sandbox kill agent: " + " | ".join(o.split("\n"))[:300])


def agent_sid():
    return _ps(f"(Get-LocalUser {A}).SID.Value").strip()


class Run:
    def __init__(self, rd, jid, log, cu, mcp_cmd, mcp_env, relaunch_fn):
        self.rd, self.jid, self.log, self.cu = rd, jid, log, cu
        self.mcp_cmd, self.mcp_env, self.relaunch_fn = mcp_cmd, mcp_env, relaunch_fn
        self.sddl = winpipe.sddl_for(agent_sid())
        self.base = "avbpsbx-" + uuid.uuid4().hex[:16]
        self.work = rf"{AH}\w\{jid}\work"; self.tmp = rf"{AH}\w\{jid}\tmp"; self.home = rf"{AH}\w\{jid}\home"
        self.stop = threading.Event(); self.relaunches = []; self.shots = 0; self.mcp_sessions = 0
        self.hlog = open(os.path.join(rd, "sandbox_helper.log"), "a", encoding="utf-8")

    def _h(self, m):
        self.hlog.write(time.strftime("%H:%M:%S ") + m + "\n"); self.hlog.flush()

    def _mcp_loop(self):
        while not self.stop.is_set():
            try:
                c2s = winpipe.Pipe(self.base + "-mcp-c2s", "in", self.sddl); s2c = winpipe.Pipe(self.base + "-mcp-s2c", "out", self.sddl)
                fin, pid = c2s.accept(); fout, _ = s2c.accept()
            except Exception as e:
                if not self.stop.is_set():
                    self._h(f"mcp pipe error {e}"); time.sleep(2)
                continue
            if self.stop.is_set():
                break
            self.mcp_sessions += 1
            self._h(f"mcp session {self.mcp_sessions} client pid {pid} ({winpipe.client_pid_user(pid)})")
            env = {k: v for k, v in os.environ.items() if not any(s in k.upper() for s in ("KEY", "TOKEN", "SECRET"))}
            env.update(self.mcp_env)
            m = subprocess.Popen(self.mcp_cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(os.path.join(self.rd, "mcp_stderr.txt"), "a"), env=env)

            def down():
                try:
                    while True:
                        b = m.stdout.read1(65536)
                        if not b:
                            break
                        fout.write(b)
                except Exception:
                    pass
            t = threading.Thread(target=down, daemon=True); t.start()
            try:
                while True:
                    b = fin.read(65536)
                    if not b:
                        break
                    m.stdin.write(b); m.stdin.flush()
            except Exception:
                pass
            try:
                m.stdin.close(); m.wait(timeout=20)
            except Exception:
                m.kill()
            t.join(5); c2s.close(); s2c.close()
            self._h(f"mcp session {self.mcp_sessions} ended")

    def _helper_loop(self):
        while not self.stop.is_set():
            try:
                q = winpipe.Pipe(self.base + "-req", "in", self.sddl); r = winpipe.Pipe(self.base + "-resp", "out", self.sddl)
                fin, pid = q.accept()
                line = b""
                while not line.endswith(b"\n") and len(line) < 4096:
                    b = fin.read(4096)
                    if not b:
                        break
                    line += b
                fout, _ = r.accept()
            except Exception as e:
                if not self.stop.is_set():
                    self._h(f"helper pipe error {e}"); time.sleep(2)
                continue
            try:
                verb = json.loads(line.decode() or "{}").get("verb")
            except ValueError:
                verb = None
            body = b""
            if verb == "shot":
                try:
                    j = self.cu("screenshot"); body = base64.b64decode(j["image_data"]); self.shots += 1
                    from PIL import Image
                    import io
                    w, h = Image.open(io.BytesIO(body)).size
                    hdr = {"ok": True, "w": w, "h": h, "bytes": len(body)}
                except Exception as e:
                    hdr = {"ok": False, "error": str(e)[:200]}
            elif verb == "relaunch":
                now = time.time()
                if len(self.relaunches) >= RELAUNCH_MAX:
                    hdr = {"ok": False, "error": f"relaunch limit {RELAUNCH_MAX} reached"}
                elif self.relaunches and now - self.relaunches[-1] < RELAUNCH_GAP_S:
                    hdr = {"ok": False, "error": f"wait {int(RELAUNCH_GAP_S - (now - self.relaunches[-1]))} s"}
                else:
                    self.relaunches.append(now)
                    try:
                        hdr = {"ok": bool(self.relaunch_fn()), "n": len(self.relaunches), "note": "the app restarted; open your project again"}
                    except Exception as e:
                        hdr = {"ok": False, "error": str(e)[:200]}
            else:
                hdr = {"ok": False, "error": "unknown verb"}
            self._h(f"helper {verb} pid {pid} -> {json.dumps(hdr)[:200]}")
            try:
                fout.write(json.dumps(hdr).encode() + b"\n" + body)
            except Exception:
                pass
            q.close(); r.close()

    def start(self):
        threading.Thread(target=self._mcp_loop, daemon=True).start()
        threading.Thread(target=self._helper_loop, daemon=True).start()

    def close(self):
        self.stop.set()
        for nm in (self.base + "-mcp-c2s", self.base + "-req"):
            try:
                open(r"\\.\pipe" + "\\" + nm, "wb").close()
            except OSError:
                pass
        for nm in (self.base + "-mcp-s2c", self.base + "-resp"):
            try:
                open(r"\\.\pipe" + "\\" + nm, "rb").close()
            except OSError:
                pass
        self.hlog.close()

    def mcp_config(self):
        return {"mcpServers": {"computer": {"command": PYA, "args": [AV + r"\agentbin\relay.py", self.base + "-mcp"]}}}

    def agent_env(self):
        path = ";".join([AV + r"\agentbin", AV + r"\py312", AV + r"\tools\node", AV + r"\tools\npm", r"C:\Program Files\Git\cmd",
                         r"C:\Program Files\Git\usr\bin", r"C:\Windows\System32", r"C:\Windows", r"C:\Windows\System32\WindowsPowerShell\v1.0"])
        pyu = self.home + r"\pyuser"
        return {"PATH": pyu + r"\Python312\Scripts;" + path, "TEMP": self.tmp, "TMP": self.tmp, "AVBP_HELPER": self.base,
                "PYTHONIOENCODING": "utf-8", "PYTHONUSERBASE": pyu, "PIP_CACHE_DIR": self.home + r"\pipcache",
                "PIP_DISABLE_PIP_VERSION_CHECK": "1", "HF_HOME": self.home + r"\hf", "HF_HUB_DISABLE_XET": "1",
                "XDG_CACHE_HOME": self.home + r"\cache", "TORCH_HOME": self.home + r"\torch",
                "DISABLE_TELEMETRY": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}

    def run_turn(self, cmd, env, prompt, raw, err, deadline_ts, hard_kill_after_s):
        k = uuid.uuid4().hex[:12]; sd = rf"{AH}\run\{k}"; os.makedirs(sd)
        pf = os.path.join(sd, "prompt.txt"); open(pf, "w", encoding="utf-8").write(prompt)
        spec = dict(cmd=cmd, cwd=self.work, env=env, prompt_file=pf, pipe_out=f"{self.base}-{k}-out", pipe_err=f"{self.base}-{k}-err")
        specf = os.path.join(sd, "spec.json")
        json.dump(spec, open(specf, "w", encoding="utf-8"), indent=1)
        po = winpipe.Pipe(spec["pipe_out"], "in", self.sddl); pe = winpipe.Pipe(spec["pipe_err"], "in", self.sddl)
        connected = threading.Event()

        def pump(p, sink, first):
            import codecs
            dec = codecs.getincrementaldecoder("utf-8")("replace")
            try:
                f, pid = p.accept()
                if first:
                    connected.set()
                self._h(f"turn {k} pipe {p.name[-8:]} client pid {pid}")
                while True:
                    b = f.read(65536)
                    if not b:
                        break
                    sink.write(dec.decode(b)); sink.flush()
            except Exception as e:
                self._h(f"pump {p.name[-8:]}: {e}")
            finally:
                p.close()
        t1 = threading.Thread(target=pump, args=(po, raw, True), daemon=True); t1.start()
        t2 = threading.Thread(target=pump, args=(pe, err, False), daemon=True); t2.start()
        hrs = max(1, int((deadline_ts + hard_kill_after_s - time.time()) / 3600) + 1)
        # a batch logon of avbpagent = session 0, no desktop, no clipboard; a fresh random password per turn, set and used here
        # through stdin, never written anywhere
        o = self._start_task(specf, hrs)
        self.log(f"sandbox agent turn {k}: task avbp-agent as {A} (batch logon, session 0): {o.strip()[-160:]}")
        if connected.wait(180):
            for f in (specf, pf):   # the spec carries the agent's own API key: gone once the CLI has started
                try:
                    os.remove(f)
                except OSError:
                    pass
        st = time.time(); killed = False
        while t1.is_alive():
            if time.time() > deadline_ts + hard_kill_after_s:
                killed = True; self.kill_agent(); break
            t1.join(10)
        t1.join(30); t2.join(30)
        rc = None
        for _ in range(10):
            o = _ps("$i = Get-ScheduledTaskInfo avbp-agent; (Get-ScheduledTask avbp-agent).State.ToString() + ' ' + $i.LastTaskResult").split()
            if o and o[0] != "Running":
                try:
                    rc = int(o[-1])
                except ValueError:
                    pass
                break
            time.sleep(3)
        else:
            self.kill_agent()
        return dict(exit=(f"killed@deadline+{hard_kill_after_s // 60}min" if killed else f"rc={rc}"), rc=rc, killed=killed,
                    minutes=round((time.time() - st) / 60, 2), start=st)

    def _start_task(self, specf, hrs):
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "-"], capture_output=True, text=True, timeout=300,
                           input=f"""Add-Type -AssemblyName System.Web; $pw = [System.Web.Security.Membership]::GeneratePassword(40, 8)
Set-LocalUser {A} -Password (ConvertTo-SecureString $pw -AsPlainText -Force)
$a = New-ScheduledTaskAction -Execute '{PYA}' -Argument '"{AV}\\agentbin\\wrap.py" "{specf}"' -WorkingDirectory '{self.work}'
$s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours {hrs}) -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -Priority 5
Register-ScheduledTask -TaskName avbp-agent -Action $a -User {A} -Password $pw -RunLevel Limited -Settings $s -Force | Out-Null
$pw = $null; Start-ScheduledTask avbp-agent; 'started'
exit
""")
        return (r.stdout or "") + (r.stderr or "")

    def kill_agent(self):
        kill_agent(self.log)

    def facts(self):
        return dict(mcp_sessions=self.mcp_sessions, shots=self.shots, relaunches=len(self.relaunches))
