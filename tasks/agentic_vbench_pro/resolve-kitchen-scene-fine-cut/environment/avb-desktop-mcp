#!/usr/bin/env python3
"""avb-desktop-mcp computer|shell -- the operator container's stdio MCP servers for a desktop task (Harbor `windows-vm` /
`local-desktop`). Each one forwards its tool to the desktop's agent gate (scripts/pro/avb_pro/apphost/gate.py) at
$AVB_DESKTOP_URL with $AVB_DESKTOP_TOKEN (set by the environment). The gate is the only route to the desktop: screen, mouse
and keyboard (`computer`) and, on a sandboxed desktop, an inspection shell as a restricted user (`shell`) plus `view_image`
(look at an image file that user can read). It never exposes the
screen server or its token.

Canonical copy: scripts/pro/avb_pro/desktop_mcp.py; each desktop task's environment/ holds a copy for its operator image
(scripts/pro/sync_desktop_mcp.sh keeps them equal)."""
import base64, json, os, sys, urllib.error, urllib.request

URL = os.environ.get("AVB_DESKTOP_URL", "").rstrip("/")
TOKEN = os.environ.get("AVB_DESKTOP_TOKEN", "")


def call(path, body=None, timeout=1200):
    req = urllib.request.Request(URL + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "X-AVB-Desktop-Token": TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"content": [{"type": "text", "text": f"[desktop error] HTTP {e.code}: {e.read()[:300].decode('utf-8', 'replace')}"}]}
    except Exception as e:
        return {"content": [{"type": "text", "text": f"[desktop unreachable] {type(e).__name__}: {e}"}]}


def unpack(r):
    from mcp.server.fastmcp import Image   # mcp 1.x (pinned in the operator image)
    out = []
    for c in r.get("content") or []:
        if c.get("type") == "image":
            out.append(Image(data=base64.b64decode(c["data"]), format="png"))
        else:
            out.append(c.get("text", ""))
    return out or ["[no result]"]


def computer(action: str, coordinate: list[float] | None = None, coordinate2: list[float] | None = None,
             text: str | None = None, keys: list[str] | None = None, scroll_amount: int | None = None) -> list:
    """Operate the desktop with mouse and keyboard. Every call returns a fresh screenshot.

    Coordinates are PIXELS OF THE SCREENSHOT you receive (it is 1600x1000; x right, y down), not of the physical screen.

    action:
      screenshot                       just look
      left_click | right_click | double_click | triple_click   at coordinate [x, y]
      mouse_move                       hover at coordinate
      drag                             press at coordinate, move in steps, release at coordinate2
      type                             type text at the current keyboard focus
      key                              press keys together, e.g. ["ctrl","s"], ["enter"], ["delete"]
      scroll                           at coordinate, scroll_amount clicks (positive = up, negative = down)
      wait                             pause ~2 s and look again
    """
    return unpack(call("/v1/computer", dict(action=action, coordinate=coordinate, coordinate2=coordinate2, text=text, keys=keys,
                                            scroll_amount=scroll_amount)))


def shell(command: str, timeout_s: int = 300) -> list:
    """Run one PowerShell command on the desktop machine as a restricted user without a desktop (inspection only: list and
    read files, ffprobe media, notes in your working folder, `avbp-shot shots\\NN.png`, `avbp-relaunch`). Returns its output and
    exit code. timeout_s: at most 900."""
    return unpack(call("/v1/shell", dict(command=command, timeout_s=timeout_s), timeout=max(60, min(900, int(timeout_s))) + 120))


def view_image(path: str) -> list:
    """Look at an image file on the desktop machine (png, jpg, gif, bmp, webp): a frame or contact sheet you made with the shell,
    or a screenshot saved with `avbp-shot`. Opened as the same restricted user as the shell. Returns the image (longest side at
    most 1600 px)."""
    return unpack(call("/v1/view_image", dict(path=path), timeout=240))


def main():
    which = (sys.argv[1:] or ["computer"])[0]
    if not URL or not TOKEN:   # fail loudly: an agent without its desktop must not look like an agent that did nothing
        sys.exit("avb-desktop-mcp: AVB_DESKTOP_URL / AVB_DESKTOP_TOKEN not set (the desktop environment did not start; "
                 "run desktop tasks with -e windows-vm or -e local-desktop)")
    from mcp.server.fastmcp import FastMCP
    mcp = FastMCP("desktop" if which == "computer" else "desktop-shell")
    if which == "computer":
        mcp.tool()(computer)
    elif which == "shell":
        have = (call("/v1/tools", timeout=30) or {}).get("tools") or []
        if "shell" in have:
            mcp.tool()(shell)
        if "view_image" in have:
            mcp.tool()(view_image)
    else:
        sys.exit("usage: avb-desktop-mcp computer|shell")
    mcp.run()


if __name__ == "__main__":
    main()
