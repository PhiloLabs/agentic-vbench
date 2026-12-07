"""cu_server.py [--port 5000] -- the cua computer-server app (unchanged package, pinned in requirements-win.txt) behind a bearer
token, bound to 127.0.0.1. The stock server listens on all interfaces without auth and its API includes a shell
(run_command), so: every request except GET /status needs header X-AVBP-CU-Token = the token file (readable by the desktop user,
SYSTEM and admins only; re-read per request). Runs in the desktop session (scheduled task avbp-cu-server)."""
import hmac, os, sys
import uvicorn
from computer_server.main import app

TOKF = os.environ.get("AVBP_CU_TOKEN_FILE") or (r"C:\ProgramData\avbp\cu_token" if os.name == "nt" else os.path.expanduser("~/.avbp/cu_token"))
PORT = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 5000


def _tok():
    try:
        return open(TOKF, encoding="ascii").read().strip()
    except OSError:
        return None


class Guard:
    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            if not (scope["type"] == "http" and scope.get("method") == "GET" and scope.get("path") == "/status"):
                got = dict(scope.get("headers") or []).get(b"x-avbp-cu-token", b"").decode("latin-1")
                want = _tok()
                if not want or not hmac.compare_digest(got, want):
                    if scope["type"] == "websocket":
                        await send({"type": "websocket.close", "code": 4401})
                        return
                    body = b'{"success": false, "error": "unauthorized"}'
                    await send({"type": "http.response.start", "status": 401,
                                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
                    await send({"type": "http.response.body", "body": body})
                    return
        await self.inner(scope, receive, send)


if __name__ == "__main__":
    uvicorn.run(Guard(app), host="127.0.0.1", port=PORT, log_level="warning")
