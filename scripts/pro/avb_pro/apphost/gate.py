"""gate.py -- the agent gate of a desktop (Harbor's `windows-vm` and `local-desktop` environments).

The agent runs elsewhere (Harbor's operator container) and reaches this machine ONLY through the gate:

  computer   screenshots, mouse and keyboard: cu_mcp.computer(), with its guards on (no scripting-console input, no shell or
             scripting text, no OS shortcuts, no input into a terminal or Run box), every action logged and archived in the run
             folder; on a sandboxed machine lockdown.Watch ends any shell-like program started from the desktop
  shell      (sandboxed machines only) one PowerShell command as the restricted agent user (batch logon, session 0, no desktop,
             the sandbox's file and network rules), stdout + stderr returned; the helper verbs avbp-shot / avbp-relaunch work
  view_image (sandboxed machines only) one image file the agent user can read (its frames, contact sheets, avbp-shot shots),
             read AS that user and returned as an image (PNG, longest side <= VIEW_MAX_PX), so the agent can look at what it made

The gate holds the screen-server token; the agent side gets only the gate token. The screen server's full API (run_command,
file access, ...) is never reachable from the agent side.

  python gate.py --run-dir DIR [--port 5100] [--host 127.0.0.1] [--token-file F] [--sandbox] [--deadline-ts EPOCH]
                 [--start-cu PORT]      (also start the screen server on 127.0.0.1:PORT, for a machine without one at logon)

HTTP (every request needs header X-AVB-Desktop-Token):
  GET  /v1/tools                        {"tools": ["computer", "shell"?]}
  POST /v1/computer  {action, coordinate, coordinate2, text, keys, scroll_amount}
  POST /v1/shell     {command, timeout_s}
  POST /v1/view_image {path}
  -> {"content": [{"type": "text", "text": ...} | {"type": "image", "data": <base64 png>, "mimeType": "image/png"}]}
Runs in the desktop session (it drives the screen through the screen server and, for the shell, registers the agent user's task:
admin rights on a sandboxed machine)."""
import argparse, base64, hmac, io, json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
WIN = os.name == "nt"
SHELL_MAX_S, OUT_MAX = 900, 60000
VIEW_MAX_BYTES, VIEW_MAX_PX = 25 << 20, 1600
IMG_MAGIC = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"BM", b"RIFF")


class _Sink(io.StringIO):
    def flush(self):
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", required=True); ap.add_argument("--port", type=int, default=5100)
    ap.add_argument("--host", default="127.0.0.1"); ap.add_argument("--token-file")
    ap.add_argument("--sandbox", action="store_true"); ap.add_argument("--deadline-ts", type=float, default=0)
    ap.add_argument("--start-cu", type=int)
    a = ap.parse_args()
    rd = os.path.abspath(a.run_dir); os.makedirs(rd, exist_ok=True)
    tokf = a.token_file or os.path.join(rd, "gate_token")
    want = open(tokf, encoding="ascii").read().strip()
    logf = open(os.path.join(rd, "gate.log"), "a", encoding="utf-8")

    def log(m):
        logf.write(time.strftime("%m-%d %H:%M:%S ") + m + "\n"); logf.flush()

    if a.start_cu:
        os.environ["AVBP_CU_HOST"] = f"127.0.0.1:{a.start_cu}"
        import uvicorn, cu_server
        threading.Thread(target=lambda: uvicorn.run(cu_server.Guard(cu_server.app), host="127.0.0.1", port=a.start_cu, log_level="warning"),
                         daemon=True).start()
        time.sleep(3)
    import runtime   # screen-server address + token file, the same as the run that staged this machine
    os.environ.update({"CU_HOST": runtime.CU, "CU_TOKEN_FILE": runtime.TOKF, "CU_SHOT_W": "1600", "CU_SHOT_H": "1000",
                       "CU_ARCHIVE_DIR": os.path.join(rd, "frames"), "CU_LOG": os.path.join(rd, "cu_mcp.log"),
                       "CU_DEADLINE_TS": str(int(a.deadline_ts or 0)), "AVBP_CU_GUARD": "1"})
    import cu_mcp
    clock, slock = threading.Lock(), threading.Lock()
    sbx_run = None
    if a.sandbox:
        import sbx, apps
        prep = json.load(open(os.path.join(rd, "prepare.json")))
        task = json.load(open(os.path.join(prep["materials"], "task.json"), encoding="utf-8"))
        app = apps.APPS[task["app"]]()
        sbx_run = sbx.Run(rd, prep["jid"], log, runtime.cu, None, {}, lambda: app.relaunch(log))
        threading.Thread(target=sbx_run._helper_loop, daemon=True).start()   # avbp-shot / avbp-relaunch; no MCP pipes here
        import lockdown   # anything shell-like started from the desktop (Explorer, a file dialog, the app) is ended and logged
        lockdown.Watch(rd, log).start()
        open(os.path.join(rd, "gate_sandbox.json"), "w").write(json.dumps({"work": sbx_run.work}))
    tools = ["computer"] + (["shell", "view_image"] if sbx_run else [])
    shell_log = os.path.join(rd, "shell_calls.jsonl")

    def do_computer(args):
        keep = {k: args.get(k) for k in ("action", "coordinate", "coordinate2", "text", "keys", "scroll_amount")}
        with clock:
            res = cu_mcp.computer(**keep)
        out = []
        for x in res:
            if isinstance(x, str):
                out.append({"type": "text", "text": x})
            else:
                out.append({"type": "image", "data": base64.b64encode(x.data).decode(), "mimeType": "image/png"})
        return out

    def do_shell(args):
        cmd = str(args.get("command") or "")
        t = max(5, min(SHELL_MAX_S, int(args.get("timeout_s") or 300)))
        if not cmd.strip():
            return [{"type": "text", "text": "[error] empty command"}]
        if a.deadline_ts and time.time() > a.deadline_ts:
            return [{"type": "text", "text": "[the time budget is over]"}]
        raw, err = _Sink(), _Sink()
        ps = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
              "$ErrorActionPreference='Continue'; $s = [Console]::In.ReadToEnd(); Invoke-Expression $s; if ($LASTEXITCODE) { exit $LASTEXITCODE }"]
        with slock:
            st = time.time()
            r = sbx_run.run_turn(ps, sbx_run.agent_env(), cmd, raw, err, time.time() + t, 0)
        o, e = raw.getvalue(), err.getvalue()
        with open(shell_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "command": cmd, "rc": r.get("rc"), "killed": r.get("killed"),
                                "s": round(time.time() - st, 1), "stdout": o[-20000:], "stderr": e[-5000:]}) + "\n")
        body = (o if not e else o + "\n[stderr]\n" + e)
        if len(body) > OUT_MAX:
            body = body[:OUT_MAX // 2] + f"\n[... {len(body) - OUT_MAX} characters cut ...]\n" + body[-OUT_MAX // 2:]
        tail = f"\n[exit {r.get('rc')}" + (f", stopped after {t} s" if r.get("killed") else "") + "]"
        if a.deadline_ts:
            tail += f"\n[~{max(0, (a.deadline_ts - time.time()) / 60):.0f} min left of your wall-clock budget]"
        return [{"type": "text", "text": body + tail}]

    def do_view_image(args):
        """read the file AS the agent user (its sandbox rules decide what it may open), check it is an image, return it as PNG"""
        path = str(args.get("path") or "").strip()
        if not path or "\n" in path or "\r" in path:
            return [{"type": "text", "text": "[error] give one image file path"}]
        q = path.replace("'", "''")
        cmd = (f"$f = Get-Item -LiteralPath '{q}' -ea Stop; if ($f.Length -gt {VIEW_MAX_BYTES}) {{ 'TOO-LARGE ' + $f.Length; exit 3 }}; "
               "[Convert]::ToBase64String([IO.File]::ReadAllBytes($f.FullName))")
        raw, err = _Sink(), _Sink()
        ps = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
              "$ErrorActionPreference='Stop'; $s = [Console]::In.ReadToEnd(); Invoke-Expression $s; if ($LASTEXITCODE) { exit $LASTEXITCODE }"]
        with slock:
            r = sbx_run.run_turn(ps, sbx_run.agent_env(), cmd, raw, err, time.time() + 120, 0)
        o, e = raw.getvalue().strip(), err.getvalue().strip()
        with open(shell_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "view_image": path, "rc": r.get("rc"), "bytes": len(o) * 3 // 4,
                                "stderr": e[-2000:]}) + "\n")
        if r.get("rc") or not o or o.startswith("TOO-LARGE"):
            return [{"type": "text", "text": f"[cannot open {path}] " + (o if o.startswith("TOO-LARGE") else (e or "no output"))[:500]}]
        try:
            data = base64.b64decode(o)
        except ValueError:
            return [{"type": "text", "text": f"[cannot open {path}] not readable as a file"}]
        bad = [{"type": "text", "text": f"[cannot open {path}] not an image (png, jpg, gif, bmp, webp)"}]
        if not data.startswith(IMG_MAGIC) or (data.startswith(b"RIFF") and data[8:12] != b"WEBP"):   # RIFF: webp only, not wav/avi
            return bad
        from PIL import Image as PILImage
        try:
            im = PILImage.open(io.BytesIO(data)); im.load()
        except Exception:   # a damaged or truncated file, or one too large to decode safely
            return bad
        w, h = im.size
        if max(w, h) > VIEW_MAX_PX:
            im = im.resize((max(1, w * VIEW_MAX_PX // max(w, h)), max(1, h * VIEW_MAX_PX // max(w, h))), PILImage.LANCZOS)
        buf = io.BytesIO(); im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB").save(buf, "PNG")
        return [{"type": "text", "text": f"{path} ({w}x{h})"}, {"type": "image", "data": base64.b64encode(buf.getvalue()).decode(), "mimeType": "image/png"}]

    class H(BaseHTTPRequestHandler):
        def log_message(self, *x):
            pass

        def _send(self, code, obj):
            b = json.dumps(obj).encode()
            self.send_response(code); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

        def _auth(self):
            got = self.headers.get("X-AVB-Desktop-Token", "")
            if got.isascii() and hmac.compare_digest(got, want):
                return True
            log(f"401 {self.command} {self.path}")
            self._send(401, {"error": "unauthorized"})
            return False

        def do_GET(self):
            if not self._auth():
                return
            if self.path == "/v1/tools":
                return self._send(200, {"tools": tools})
            self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._auth():
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 1 << 20:
                    return self._send(413, {"error": "request too large"})
                args = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._send(400, {"error": "bad json"})
            try:
                if self.path == "/v1/computer":
                    return self._send(200, {"content": do_computer(args)})
                if self.path == "/v1/shell" and sbx_run:
                    log(f"shell {str(args.get('command'))[:200]!r}")
                    return self._send(200, {"content": do_shell(args)})
                if self.path == "/v1/view_image" and sbx_run:
                    log(f"view_image {str(args.get('path'))[:200]!r}")
                    return self._send(200, {"content": do_view_image(args)})
            except Exception as e:
                log(f"ERR {self.path}: {type(e).__name__}: {e}")
                return self._send(200, {"content": [{"type": "text", "text": f"[desktop error] {type(e).__name__}: {str(e)[:300]}"}]})
            self._send(404, {"error": "no such tool on this desktop"})

    srv = ThreadingHTTPServer((a.host, a.port), H)
    log(f"gate on {a.host}:{a.port} tools={tools} deadline={a.deadline_ts}")
    open(os.path.join(rd, "gate.pid"), "w").write(str(os.getpid()))
    if WIN:   # this gate's console (elevated) took the foreground when it started: hand it back to the app
        try:
            import apps
            prep = json.load(open(os.path.join(rd, "prepare.json")))
            apps.focus(apps.APPS[prep["app"]]().proc, log)
        except Exception as e:
            log(f"focus: {e}")
    print("GATE-UP", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    if WIN:   # started by a desktop-session task: keep its console off the agent's screen
        try:
            import ctypes
            hw = ctypes.windll.kernel32.GetConsoleWindow()
            if hw:
                ctypes.windll.user32.ShowWindow(hw, 0)
        except Exception:
            pass
    main()
