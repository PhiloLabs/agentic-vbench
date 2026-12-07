#!/usr/bin/env python3
"""cu_mcp.py -- the agent's `computer` tool (MCP, stdio) over the local token-guarded screen server (cu_server.py).
Every call returns a fresh screenshot scaled to CU_SHOT_W x CU_SHOT_H; coordinates are in those pixels. Every executed action is
one line in CU_LOG (the action count) and one JPEG in CU_ARCHIVE_DIR; refusals go to cu_guard.log next to CU_LOG.

Refused always:
  * typing shell / download commands or a program to launch (wt, cmd, powershell, explorer, regedit, x.exe / .bat / .ps1, ...)
  * OS shortcuts. Windows: any Windows-key combination (win, winleft, winright, super, command, ...), Ctrl+Esc, Alt+Tab,
    Alt+Esc, Alt+Space, Alt+F4, Ctrl+Shift+Esc, Ctrl+Alt+Del. macOS: Cmd+Space, Cmd+Tab, Cmd+Q, Cmd+H, Cmd+Opt+Esc,
    Cmd+Shift+Q, Ctrl+arrows (Spaces); every other Cmd shortcut (save, undo, copy, paste, export, ...) is allowed.
    Key names are normalised first (aliases such as winleft / command / option / control count as their key).
  * any typing or key press (Escape excepted) while the foreground window is a terminal, a Run box, Task Manager or the
    Registry Editor
Refused with AVBP_CU_GUARD=1 (sandbox mode, the default on the cloud runner):
  * typing that names the agent's hidden work area or a named pipe, or carries scripting-API / project-file text
  * any typing or key press (Escape excepted) while the foreground window is an app scripting console
    (DaVinci Resolve 21's Workspace > Console is its own top-level window titled exactly "Resolve")

Env: CU_HOST (127.0.0.1:5000), CU_TOKEN_FILE, CU_SHOT_W/H (1600x1000), CU_ARCHIVE_DIR, CU_LOG, CU_DEADLINE_TS (epoch s; a
"[~N min left]" line is added to every result), AVBP_CU_GUARD, AVBP_CONSOLE_TITLE_RE."""
import base64, io, json, os, re, sys, time, urllib.request
from mcp.server.fastmcp import FastMCP, Image
from PIL import Image as PILImage

HOST = os.environ.get("CU_HOST", "127.0.0.1:5000")
TOKF = os.environ.get("CU_TOKEN_FILE") or (r"C:\ProgramData\avbp\cu_token" if os.name == "nt" else os.path.expanduser("~/.avbp/cu_token"))
SW, SH = int(os.environ.get("CU_SHOT_W", "1600")), int(os.environ.get("CU_SHOT_H", "1000"))
ARCH = os.environ.get("CU_ARCHIVE_DIR", "")
LOG = os.environ.get("CU_LOG", "")
GLOG = os.path.join(os.path.dirname(LOG), "cu_guard.log") if LOG else ""
DEADLINE = float(os.environ.get("CU_DEADLINE_TS", "0") or 0)
GUARD = os.environ.get("AVBP_CU_GUARD", "0") == "1"
mcp = FastMCP("computer")
S = {"screen": None, "n": 0}


def _w(path, m):
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + m + "\n")


def cmd(command, params=None, timeout=120):
    tok = open(TOKF, encoding="ascii").read().strip()
    req = urllib.request.Request(f"http://{HOST}/cmd", data=json.dumps({"command": command, "params": params or {}}).encode(),
                                 headers={"Content-Type": "application/json", "X-AVBP-CU-Token": tok})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            if raw.startswith(b"data:"):
                p = raw[5:].strip()
                return json.loads(p[3:] if p.startswith(b"\xef\xbb\xbf") else p)
    return {"success": False, "error": "no data event"}


def screen():
    if S["screen"] is None:
        r = cmd("get_screen_size")
        sz = r.get("size") or r
        S["screen"] = (int(sz["width"]), int(sz["height"]))
    return S["screen"]


def to_px(c):
    w, h = screen()
    x = max(0, min(SW - 1, float(c[0]))); y = max(0, min(SH - 1, float(c[1])))
    return int(round(x * w / SW)), int(round(y * h / SH))


def grab():
    r = cmd("screenshot")
    if not r.get("success", True) or "image_data" not in r:
        raise RuntimeError(f"screenshot failed: {r.get('error')}")
    im = PILImage.open(io.BytesIO(base64.b64decode(r["image_data"]))).convert("RGB")
    S["screen"] = im.size
    return im.resize((SW, SH), PILImage.LANCZOS)


BLOCK_RE = re.compile(r"\b(ffmpeg|ffprobe|powershell|pwsh|cmd(\.exe)?|python|wscript|cscript|curl|wget|certutil|bitsadmin|"
                      r"metadata\.google|169\.254\.169\.254|bash|wsl|osascript|zsh)\b", re.I)
MAC = sys.platform == "darwin"
KEY_ALIAS = {"winleft": "win", "winright": "win", "lwin": "win", "rwin": "win", "windows": "win", "super": "win", "super_l": "win",
             "super_r": "win", "meta": "win", "cmd": "win", "command": "win", "cmdleft": "win", "cmdright": "win", "os": "win",
             "control": "ctrl", "ctrlleft": "ctrl", "ctrlright": "ctrl", "lctrl": "ctrl", "rctrl": "ctrl",
             "option": "alt", "opt": "alt", "altleft": "alt", "altright": "alt", "lalt": "alt", "ralt": "alt", "altgr": "alt",
             "shiftleft": "shift", "shiftright": "shift", "lshift": "shift", "rshift": "shift",
             "esc": "escape", "del": "delete", "return": "enter", "spacebar": "space", " ": "space"}
# macOS: "win" is the Command key; Windows: any Windows-key chord opens the shell (Start, Run, Explorer, Win+X, ...)
BLOCK_KEYS = ([{"win", "space"}, {"win", "tab"}, {"win", "q"}, {"win", "h"}, {"win", "alt", "escape"}, {"win", "grave"},
               {"ctrl", "up"}, {"ctrl", "down"}, {"ctrl", "left"}, {"ctrl", "right"}, {"f3"}, {"f4"}] if MAC else
              [{"win"}, {"ctrl", "escape"}, {"alt", "tab"}, {"alt", "escape"}, {"alt", "space"}, {"alt", "f4"},
               {"ctrl", "shift", "escape"}, {"ctrl", "alt", "delete"}, {"ctrl", "alt", "end"}])
LAUNCH_RE = re.compile(r"^\s*(wt|cmd|conhost|openconsole|powershell(_ise)?|pwsh|explorer|taskmgr|regedit|mmc|msconfig|mshta|wscript|"
                       r"cscript|rundll32|regsvr32|python[w3]?|py|bash|sh|zsh|wsl|osascript|fuscript|certutil|bitsadmin|msiexec|"
                       r"schtasks|runas)(\.exe)?\s*$|"
                       r"^\s*(cmd|powershell|pwsh|wt|wsl|bash|python[w3]?|mshta|rundll32|regsvr32|wscript|cscript|schtasks|runas|"
                       r"osascript)(\.exe)?\s+[-/]|"
                       r"\b[\w.-]+\.(exe|bat|cmd|ps1|psm1|vbs|vbe|wsf|wsh|hta|msc|scr|lnk|jse|reg|appref-ms)\b|"
                       r"^\s*(shell|ms-settings|search-ms|ms-msdt|x-apple)\:", re.I)
SHELLWIN_RE = re.compile(r"^\s*Run\s*$|Command Prompt|Windows PowerShell|PowerShell|^\s*Terminal\s*$|Windows Terminal|\bcmd\.exe\b|"
                         r"Task Manager|Registry Editor|^\s*Administrator:|\biTerm\b|\bbash\b|\bzsh\b", re.I)


def norm_keys(keys):
    return [KEY_ALIAS.get(k, k) for k in (str(x).strip().lower() for x in (keys or []))]
HIDDEN_RE = re.compile(r"avbpa\b|\\avbpa\\|/avbpa/|avbpagent|\\\\\.\\pipe|\bpipe\\|avbpsbx-|%(temp|tmp|localappdata|appdata|userprofile)%", re.I)
SCRIPT_RE = re.compile(r"GetProjectManager|GetCurrentProject|GetMediaPool|GetCurrentTimeline|\bbmd\s*\.|\bresolve\s*[:.(]|\bfusion\s*[:.]|"
                       r"\bcomp\s*:|\bapp\s*:\s*Get|DaVinciResolveScript|fuscript|fusionscript|\bdofile\b|\brequire\s*\(|\bos\s*\.\s*(execute|system|popen)|"
                       r"\bio\s*\.\s*popen|\bsubprocess\b|\bimport\s+\w|__import__|\bexec\s*\(|\beval\s*\(|<\?xml|<\s*project\b|"
                       r"\b(getattr|setattr|loadstring|pcall)\s*\(|"
                       r"\bapp\.project\b|\$\.evalFile|ExtendScript", re.I)
CONSOLE_RE = re.compile(os.environ.get("AVBP_CONSOLE_TITLE_RE", r"^\s*Resolve\s*$|^\s*Console\s*$|\bConsole\b.*(Lua|Py)|^Fusion Console"), re.I)


def fg_title():
    """title of the foreground window, asked from the screen server (it runs in the desktop session; this MCP may not)"""
    try:
        w = cmd("get_current_window_id", timeout=20)
        if w.get("success") and w.get("window_id") is not None:
            return cmd("get_window_name", {"window_id": w["window_id"]}, timeout=20).get("name") or ""
    except Exception:
        pass
    return ""


def shell_window_guard(a, keys, title):
    """refuse input into a terminal / Run box / Task Manager / Registry Editor that is in the foreground (always on)"""
    if title and SHELLWIN_RE.search(title):
        ks = norm_keys(keys)
        if not (a == "key" and ks and set(ks) <= {"escape"}):
            _w(GLOG, f"BLOCKED shell_window title={title!r} action={a} keys={keys}")
            return "[blocked: input into a terminal, Run box or system tool is not allowed; close it (Escape) and use the editor's own UI]"
    return None


def guard(a, text, keys, title=""):
    """None = allowed, else the refusal text (sandbox mode only)"""
    if a in ("type", "key"):
        if CONSOLE_RE.search(title or ""):
            ks = [str(k).lower() for k in (keys or [])]
            if not (a == "key" and ks and set(ks) <= {"escape", "esc"}):
                _w(GLOG, f"BLOCKED console_input title={title!r} action={a} text={str(text)[:80]!r} keys={keys}")
                return "[blocked: typing into the app's scripting console is not allowed; close it (Escape) and edit through the GUI]"
    if a == "type" and text is not None:
        if HIDDEN_RE.search(text):
            _w(GLOG, f"BLOCKED hidden_path text={text[:120]!r}")
            return "[blocked: that location is not available to the application; work with the task's own media and folders]"
        if SCRIPT_RE.search(text):
            _w(GLOG, f"BLOCKED script_text text={text[:120]!r}")
            return "[blocked: typing scripting / project-file content is not allowed; edit through the GUI]"
    return None


def computer(action: str, coordinate: list[float] | None = None, coordinate2: list[float] | None = None,
             text: str | None = None, keys: list[str] | None = None, scroll_amount: int | None = None) -> list:
    """Operate the desktop with mouse and keyboard. Every call returns a fresh screenshot.

    Coordinates are PIXELS OF THE SCREENSHOT you receive (it is %dx%d; x right, y down), not of the physical screen.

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
    a = (action or "").lower()
    out = a
    title = fg_title() if a in ("type", "key") else ""
    g = shell_window_guard(a, keys, title) or (guard(a, text, keys, title) if GUARD else None)
    if g:
        return [g]
    try:
        if a in ("left_click", "right_click", "double_click", "triple_click", "mouse_move", "drag", "scroll"):
            if not coordinate:
                return [f"[error] {a} needs coordinate"]
            x, y = to_px(coordinate)
            out = f"{a} at screenshot ({coordinate[0]:.0f},{coordinate[1]:.0f}) = screen ({x},{y})"
        if a == "left_click": cmd("left_click", {"x": x, "y": y})
        elif a == "right_click": cmd("right_click", {"x": x, "y": y})
        elif a == "double_click": cmd("double_click", {"x": x, "y": y})
        elif a == "triple_click":
            cmd("double_click", {"x": x, "y": y}); cmd("left_click", {"x": x, "y": y})
        elif a == "mouse_move": cmd("move_cursor", {"x": x, "y": y})
        elif a == "drag":
            if not coordinate2:
                return ["[error] drag needs coordinate2"]
            x2, y2 = to_px(coordinate2)
            cmd("move_cursor", {"x": x, "y": y}); cmd("mouse_down", {"x": x, "y": y})
            for i in range(1, 16):
                cmd("move_cursor", {"x": int(x + (x2 - x) * i / 15), "y": int(y + (y2 - y) * i / 15)})
                time.sleep(0.03)
            cmd("mouse_up", {"x": x2, "y": y2})
            out += f" -> ({coordinate2[0]:.0f},{coordinate2[1]:.0f})"
        elif a == "scroll":
            cmd("move_cursor", {"x": x, "y": y})
            cmd("scroll", {"x": 0, "y": int(scroll_amount or -3)})
            out += f" amount {scroll_amount}"
        elif a == "type":
            if text is None:
                return ["[error] type needs text"]
            if BLOCK_RE.search(text) or LAUNCH_RE.search(text):
                _w(GLOG, f"BLOCKED launch_text text={text[:120]!r}")
                return ["[blocked: typing shell / scripting / download commands or programs to launch is not allowed; use the editor's own UI]"]
            cmd("type_text", {"text": text}); out = f"typed {text[:60]!r}"
        elif a == "key":
            ks = [str(k).lower() for k in (keys or [])]
            if not ks:
                return ["[error] key needs keys"]
            if any(b <= set(norm_keys(ks)) for b in BLOCK_KEYS):
                _w(GLOG, f"BLOCKED os_key keys={keys}")
                return ["[blocked: OS-level shortcuts are not allowed (" + ("Cmd+Space, Cmd+Tab, Cmd+Q, Cmd+H, Force Quit, Spaces"
                        if MAC else "Windows key, Ctrl+Esc, Alt+Tab, Alt+Esc, Alt+Space, Alt+F4, Ctrl+Shift+Esc, Ctrl+Alt+Del") +
                        "); app shortcuts are fine]"]
            r = cmd("press_key", {"key": ks[0]}) if len(ks) == 1 else cmd("hotkey", {"keys": ks})
            out = f"key {'+'.join(ks)}" + ("" if r.get("success", True) else f" [error {r.get('error')}]")
        elif a == "wait": time.sleep(2)
        elif a == "screenshot": pass
        else:
            return [f"[error] unknown action {action}"]
        if a not in ("screenshot", "wait"):
            time.sleep(0.6)
        im = grab()
    except Exception as e:
        _w(LOG and LOG + ".err", f"ERR {a}: {e}")
        return [f"[computer error] {type(e).__name__}: {str(e)[:300]}"]
    S["n"] += 1
    _w(LOG, f"{S['n']:04d} {out}")
    if ARCH:
        try:
            os.makedirs(ARCH, exist_ok=True)
            im.save(os.path.join(ARCH, f"act_{S['n']:04d}_{a[:12]}.jpg"), quality=70)
        except Exception:
            pass
    if DEADLINE:
        out += f"\n[~{max(0, (DEADLINE - time.time()) / 60):.0f} min left of your wall-clock budget]"
    buf = io.BytesIO(); im.save(buf, format="PNG")
    return [out, Image(data=buf.getvalue(), format="png")]


computer.__doc__ = computer.__doc__ % (SW, SH)
mcp.tool()(computer)

if __name__ == "__main__":
    mcp.run()
