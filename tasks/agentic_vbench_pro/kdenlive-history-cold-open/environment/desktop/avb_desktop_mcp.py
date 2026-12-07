#!/usr/bin/env python3
"""avb_desktop_mcp.py: computer-use MCP server (stdio) for a Linux X display.

One `computer` tool: screenshots on request, mouse and keyboard through xdotool, a text echo of where every action
landed, and a status line (screenshot size, the project's save state read from the app's window title, time left).
COORDINATES ARE PIXELS OF THE SCREENSHOT the tool returns (default 1600 px wide for a 1920x1200 display).

Env:
  AVB_DESKTOP_DISPLAY   X display (default :1)
  AVB_DESKTOP_APP       window-title match of the app (default Kdenlive)
  AVB_DESKTOP_LOG       action log file (optional)
  AVB_DESKTOP_REC_DIR   if set, a JPEG of the screen after every action is archived here (the agent gets nothing extra)
  AVB_DEADLINE_TS       unix time of the deadline; a minutes-left note is added to every result
  AVB_SHOT_W            width of the screenshot the agent receives (default 1600)
  AVB_MEDIA_ROOT        the staged materials folder (default /workspace/materials)
  AVB_OUTPUT_ROOT       the deliverables folder (default /workspace/output)
"""
import json
import os
import re
import subprocess
import time
from io import BytesIO
from pathlib import Path

from mcp.server.fastmcp import FastMCP, Image
from PIL import Image as PILImage


DISPLAY = os.environ.get("AVB_DESKTOP_DISPLAY", ":1")
LOG = os.environ.get("AVB_DESKTOP_LOG", "")
SHOT_DIR = os.environ.get("AVB_DESKTOP_SHOT_DIR", "")
# No screenshot budget by default (0 = unlimited); a positive value caps, for ablations only.
MAX_IMAGES = int(os.environ.get("AVB_DESKTOP_MAX_IMAGES", "0") or 0)
UNLIMITED_IMAGES = MAX_IMAGES <= 0
# Passive recorder: a frame after every action so a run can be replayed; the agent receives nothing extra.
REC_DIR = os.environ.get("AVB_DESKTOP_REC_DIR", "")
DEADLINE_TS = float(os.environ.get("AVB_DEADLINE_TS", "0") or 0)
# "inline": screenshots as MCP images. "file": saved under AVB_DESKTOP_SHOT_DIR and the path returned as text,
# for agents whose MCP client drops inline images.
IMAGE_MODE = os.environ.get("AVB_DESKTOP_IMAGE_MODE", "inline")
# If set, the only project path the agent may type into the app; other project-file paths are refused so a
# project written outside the app cannot be opened in it.
WORK_PROJ = os.environ.get("AVB_WORK_PROJ", "")
APP_NAME = os.environ.get("AVB_DESKTOP_APP", "Kdenlive")
GUARD_EXTS = tuple(e.strip().lower() for e in os.environ.get(
    "AVB_GUARD_EXTS", ".kdenlive,.mlt").split(",") if e.strip())
EXTRA_DIALOG_WORDS = tuple(w.strip().lower() for w in os.environ.get(
    "AVB_DIALOG_WORDS", "").split(",") if w.strip())
# Importable deliverable formats (subtitles, edit lists) may only be typed as paths inside the output folder or the
# materials, so a deliverable written outside the app cannot be imported and re-exported as the app's work.
DELIV_EXTS = tuple(e.strip().lower() for e in os.environ.get(
    "AVB_DELIV_EXTS",
    ".srt,.ass,.ssa,.vtt,.sub,.edl,.otio,.fcpxml,.drt,.xml").split(",")
    if e.strip())
OUTPUT_ROOT = os.environ.get("AVB_OUTPUT_ROOT", "/workspace/output")
MEDIA_ROOT = os.environ.get("AVB_MEDIA_ROOT", "/workspace/materials")


def _deliv_guard(text):
    """None if ok, else the refusal message."""
    low = text.lower()
    if not any(e in low for e in DELIV_EXTS):
        return None
    # only guard things that look like a path we could import from
    if "/" not in low:
        return None
    allowed = [p.lower() for p in (OUTPUT_ROOT, MEDIA_ROOT) if p]
    for tok in low.replace("\t", " ").split():
        if not any(e in tok for e in DELIV_EXTS):
            continue
        if any(a and a in tok for a in allowed):
            continue
        return ("[BLOCKED: that file is outside this task's own folders. "
                "Subtitle/edit-list files may only be read from, or written "
                "to, this task's output folder or "
                "the staged media folder. Produce deliverables with the "
                "application itself — importing a file you wrote elsewhere "
                "does not count as doing the work.]")
    return None

mcp = FastMCP("computer")
_S = {"images": 0, "n": 0, "frames": 0}

KEYMAP = {
    "enter": "Return", "return": "Return", "esc": "Escape",
    "escape": "Escape", "space": "space", "tab": "Tab",
    "backspace": "BackSpace", "delete": "Delete", "del": "Delete",
    "up": "Up", "down": "Down", "left": "Left", "right": "Right",
    "home": "Home", "end": "End", "pageup": "Prior", "pagedown": "Next",
    "page_up": "Prior", "page_down": "Next",
    "cmd": "ctrl", "win": "super", "option": "alt", "opt": "alt",
    "plus": "plus", "minus": "minus", "comma": "comma", "period": "period",
}
for _i in range(1, 13):
    KEYMAP[f"f{_i}"] = f"F{_i}"

# combos that leave or quit the app are refused
BLOCKED_COMBOS = {("alt", "Tab"), ("alt", "F4"), ("super",), ("ctrl", "q"),
                  ("ctrl", "alt", "t"), ("ctrl", "alt", "F1"),
                  ("ctrl", "alt", "F2")}


def _xdo(*args, timeout=15):
    return subprocess.run(["xdotool", *args], capture_output=True, text=True,
                          timeout=timeout,
                          env={**os.environ, "DISPLAY": DISPLAY})


def _log(m):
    if not LOG:
        return
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] {m}\n")
    except OSError:
        pass


def _geom():
    r = _xdo("getdisplaygeometry")
    w, h = (r.stdout or "1920 1200").split()
    return int(w), int(h)


W, H = 1920, 1200
try:
    W, H = _geom()
except Exception:                                            # noqa: BLE001
    pass

# The image the agent receives, and so the space its coordinates live in: the pixel the model names is the
# pixel that is clicked. Never wider than the screen.
SHOT_W = int(os.environ.get("AVB_SHOT_W", "1600") or 1600)


def _shot_size():
    sw = max(1, min(SHOT_W, W))
    return sw, max(1, round(H * sw / W))


def _num(v):
    """float(v) for a number or a numeric string; None otherwise."""
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _coord(v):
    """Normalise what a model sends as a point: [x, y], (x, y), "x,y",
    "[x, y]", {"x":..,"y":..}. None for null/"null"/"" or anything else."""
    if v is None:
        return None
    if isinstance(v, str):
        t = v.strip()
        if not t or t.lower() in ("null", "none"):
            return None
        try:
            return _coord(json.loads(t))
        except ValueError:
            parts = [p for p in re.split(r"[\s,;()\[\]]+", t) if p]
            return _coord(parts)
    if isinstance(v, dict):
        v = [v.get("x"), v.get("y")]
    if isinstance(v, (list, tuple)) and len(v) >= 2:
        x, y = _num(v[0]), _num(v[1])
        if x is not None and y is not None:
            return (x, y)
    return None


def _units(u):
    u = (u or "px").strip().lower()
    if u in ("grid", "g", "1000", "permille"):
        return "grid"
    return "px"


def _to_screen(pt, units="px"):
    """A point in the agent's space -> (screen_px_x, screen_px_y, note).

    px   : pixels of the screenshot image (0..shot_w, 0..shot_h), fractional ok
    grid : the 0-1000 grid (0 = left/top edge, 1000 = right/bottom)
    Out-of-range values are clamped to the image and the note says so."""
    x, y = float(pt[0]), float(pt[1])
    if units == "grid":
        lim_x = lim_y = 1000.0
        fx, fy = W / 1000.0, H / 1000.0
    else:
        sw, sh = _shot_size()
        lim_x, lim_y = float(sw), float(sh)
        fx, fy = W / sw, H / sh
    note = ""
    cx, cy = min(max(x, 0.0), lim_x), min(max(y, 0.0), lim_y)
    if (cx, cy) != (x, y):
        note = (f" [CLAMPED: ({x:g},{y:g}) is outside the "
                f"{lim_x:g}x{lim_y:g} {'grid' if units == 'grid' else 'image'}]")
    px = min(W - 1, max(0, int(cx * fx)))
    py = min(H - 1, max(0, int(cy * fy)))
    return px, py, note


def _px(coord, units="px"):
    px, py, _ = _to_screen(coord, units)
    return px, py


def _grid_of(px, py):
    return round(px * 1000 / W), round(py * 1000 / H)


def _shot_of(px, py):
    sw, sh = _shot_size()
    return round(px * sw / W, 1), round(py * sh / H, 1)


def _where(pt, units, px, py):
    """The echo for one point: what was asked, in both spaces, and the pixel."""
    gx, gy = _grid_of(px, py)
    sx, sy = _shot_of(px, py) if units == "grid" else (pt[0], pt[1])
    return f"shot({sx:g},{sy:g})=grid({gx},{gy})=pixel({px},{py})"


def _fg_window():
    r = _xdo("getactivewindow", "getwindowname")
    return (r.stdout or "").strip()


def _kd_window_id():
    r = _xdo("search", "--name", APP_NAME)
    ids = (r.stdout or "").split()
    return ids[-1] if ids else ""


def _focus_kdenlive():
    wid = _kd_window_id()
    if wid:
        _xdo("windowactivate", "--sync", wid)


def _guard(action):
    """App-focus guard: actions only go to the app or its own dialogs."""
    name = _fg_window()
    if APP_NAME.lower() in name.lower() or not name:
        return None
    # an app-owned dialog often has its own title; accept common ones
    if any(k in name.lower() for k in ("save", "open", "render", "import",
                                       "export", "project", "profile",
                                       "otio", "warning", "question")
           + EXTRA_DIALOG_WORDS):
        return None
    _focus_kdenlive()
    return (f"[BLOCKED: {APP_NAME} was not the focused window — another "
            f"application ('{name[:60]}') was in front. {APP_NAME} has been "
            f"re-focused for you. Operate ONLY inside {APP_NAME}.]")


def _budget_note():
    if not DEADLINE_TS:
        return ""
    left = (DEADLINE_TS - time.time()) / 60
    return f"\n[time left: {max(0, int(left))} min]"


# Kdenlive's main window title is KdenliveDoc::description() = "<name> [*]/ <profile>"
# and Qt turns "[*]" into "*" when the document is modified (removed otherwise), then
# appends " — Kdenlive": "cut */ HD 1080p 25 fps — Kdenlive" = unsaved changes,
# "cut / HD 1080p 25 fps — Kdenlive" = saved. Dialog titles ("Effect/Composition Stack
DOC_TITLE_RE = re.compile(r"^(?P<doc>.*?)\s*(?P<star>\*)?\s*/ (?P<profile>.+?)"
                          r"(?:\s+[—–-]\s+" + re.escape(APP_NAME) + r")?\s*$")


def _parse_doc_title(title):
    """-> {"doc", "dirty", "profile"} or None if this is not a document title."""
    t = (title or "").strip()
    if not t or "[*]" in t:
        return None
    m = DOC_TITLE_RE.match(t)
    if not m or not m.group("doc").strip():
        return None
    doc = m.group("doc").strip()
    dirty = bool(m.group("star"))
    if doc.endswith("*"):                     # "name*/ ..." without a space
        doc, dirty = doc[:-1].rstrip(), True
    if "[modified]" in doc:
        doc, dirty = doc.replace("[modified]", "").strip(), True
    return {"doc": doc, "dirty": dirty, "profile": m.group("profile").strip()}


def _doc_state():
    """The project's save state from the Kdenlive window title (None if unreadable)."""
    try:
        r = _xdo("search", "--name", APP_NAME, timeout=5)
        for wid in (r.stdout or "").split():
            st = _parse_doc_title(
                (_xdo("getwindowname", wid, timeout=5).stdout or "").strip())
            if st:
                return st
    except Exception:                                        # noqa: BLE001
        pass
    return None


def _status_note():
    """One line on EVERY result: image size + coordinate rule, save state, time."""
    sw, sh = _shot_size()
    bits = [f"screenshot {sw}x{sh} px; coordinates = pixels of that image"]
    st = _doc_state()
    if st:
        bits.append(f"project '{st['doc']}': "
                    + ("UNSAVED changes" if st["dirty"] else "saved, no unsaved changes"))
    if DEADLINE_TS:
        bits.append(f"time left: {max(0, int((DEADLINE_TS - time.time()) / 60))} min")
    return "\n[" + " | ".join(bits) + "]"


def _grab_native():
    """One scrot at the display's own resolution."""
    tmp = f"/tmp/avb_grab_{os.getpid()}.png"
    subprocess.run(["scrot", "-o", tmp], timeout=15,
                   env={**os.environ, "DISPLAY": DISPLAY}, check=True)
    im = PILImage.open(tmp)
    im.load()
    return im


def _shrink(im):
    """Native frame -> the screenshot size the agent's coordinates refer to."""
    sw, sh = _shot_size()
    if im.size != (sw, sh):
        im = im.resize((sw, sh), PILImage.LANCZOS)
    return im


def _grab_im():
    """One scrot -> a PIL image at the agent's screenshot size."""
    return _shrink(_grab_native())


ZOOM_MAX = (1600, 1000)       # never larger than what the model sees unscaled
ZOOM_MAX_SCALE = 2.0          # at most 2x the native display pixels
ZOOM_DEFAULT = (400, 250)     # screenshot px around `coordinate` if no coordinate2


def _zoom_box(p1, p2):
    """Screenshot-px corners -> (native box, output size, scale). Pure, testable."""
    sw, sh = _shot_size()
    if p2 is None:
        cx, cy = p1
        p1 = (cx - ZOOM_DEFAULT[0] / 2, cy - ZOOM_DEFAULT[1] / 2)
        p2 = (cx + ZOOM_DEFAULT[0] / 2, cy + ZOOM_DEFAULT[1] / 2)
    x0, x1 = sorted((p1[0], p2[0]))
    y0, y1 = sorted((p1[1], p2[1]))
    # at least 16 screenshot px each way, and inside the image
    if x1 - x0 < 16:
        x0, x1 = (x0 + x1) / 2 - 8, (x0 + x1) / 2 + 8
    if y1 - y0 < 16:
        y0, y1 = (y0 + y1) / 2 - 8, (y0 + y1) / 2 + 8
    dx = max(0.0, -x0) - max(0.0, x1 - sw)
    dy = max(0.0, -y0) - max(0.0, y1 - sh)
    x0, x1, y0, y1 = x0 + dx, x1 + dx, y0 + dy, y1 + dy
    x0, y0 = max(0.0, x0), max(0.0, y0)
    x1, y1 = min(float(sw), x1), min(float(sh), y1)
    nb = (int(x0 * W / sw), int(y0 * H / sh),
          min(W, int(round(x1 * W / sw))), min(H, int(round(y1 * H / sh))))
    nw, nh = max(1, nb[2] - nb[0]), max(1, nb[3] - nb[1])
    scale = min(ZOOM_MAX_SCALE, ZOOM_MAX[0] / nw, ZOOM_MAX[1] / nh)
    out = (max(1, round(nw * scale)), max(1, round(nh * scale)))
    return (x0, y0, x1, y1), nb, out, scale


def _zoom_text(box, out, scale):
    x0, y0, x1, y1 = box
    ow, oh = out
    kx, ky = (x1 - x0) / ow, (y1 - y0) / oh
    return (f"did zoom on screenshot region ({x0:g},{y0:g})-({x1:g},{y1:g}); "
            f"this image is {ow}x{oh} px at {scale:.2f}x the display's own pixels. "
            f"It is for READING only: to click something seen here, convert to screenshot "
            f"coordinates: x = {x0:g} + fx*{x1 - x0:g}, y = {y0:g} + fy*{y1 - y0:g} "
            f"(fx, fy = the point's position as a fraction 0..1 of this zoom image's "
            f"width and height; in its pixels u,v: x = {x0:g} + u*{kx:.4f}, "
            f"y = {y0:g} + v*{ky:.4f}).")


def _grab(im=None):
    buf = BytesIO()
    (im or _grab_im()).save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _record(im, act):
    """Archive a post-action frame. Never allowed to break the action."""
    if not REC_DIR:
        return
    try:
        d = Path(REC_DIR)
        d.mkdir(parents=True, exist_ok=True)
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        im.save(d / f"f{_S['n']:05d}_{act}.jpg", "JPEG", quality=82,
                optimize=True)
        _S["frames"] += 1
    except Exception as e:                                   # noqa: BLE001
        _log(f"record failed: {type(e).__name__}: {e}")


@mcp.tool()
async def computer(action: str, coordinate: list[float] | str | None = None,
                   coordinate2: list[float] | str | None = None,
                   text: str | None = None, keys: list[str] | None = None,
                   pixels: float | None = None, see: bool = False,
                   units: str | None = None) -> list:
    """Control the computer with mouse and keyboard and SEE the screen — the way to operate
    the application's interface directly. Every call returns text saying where the action landed,
    and a status line with the screenshot size, the project's save state and the time left.

    COORDINATES ARE PIXELS OF THE SCREENSHOT this tool returns: the screenshot is exactly
    1600x1000 px (the status line always states the size). x=0 is the left edge, x=1600 the
    right edge, y=0 the top, y=1000 the bottom. Read the position straight off the screenshot and
    pass it — no scaling or conversion; decimals are fine (e.g. [587.5, 48]).
    (units="grid" instead takes the old 0-1000 grid: 0 = left/top edge, 1000 = right/bottom.)

    action: one of
      screenshot    just look (no input)
      zoom          look closer, no input: `coordinate` = top-left and `coordinate2` =
                    bottom-right of a screenshot region (or only `coordinate` = the centre of a
                    400x250 region). Returns that region at up to 2x the display's own resolution,
                    for reading small text — spinbox values, timecodes, keyframe fields.
      left_click / right_click / double_click   at `coordinate`
      drag          from `coordinate` to `coordinate2` (timeline clips, trim handles)
      mouse_move    move the pointer without clicking (hover to reveal a control)
      type          type `text` at the current focus
      key           press `keys` together, e.g. ["ctrl","s"] to save the project
      hold_key / release_key   hold a modifier DOWN across later actions, then release it
      scroll        `pixels` positive scrolls up, negative down (at `coordinate` if given)
      wait          pause ~1s to let the UI settle after a heavy operation

    see: set true to get a screenshot back with the result of any action. action="screenshot"
    and action="zoom" always return an image.
    """
    _S["n"] += 1
    act = (action or "").lower().strip()
    un = _units(units)
    p1, p2 = _coord(coordinate), _coord(coordinate2)
    out = ""
    zoom = None
    try:
        if act not in ("screenshot", "wait", "zoom"):
            blocked = _guard(act)
            if blocked:
                _log(f"{act} -> {blocked[:110]}")
                if REC_DIR:
                    try:
                        _record(_grab_im(), "blocked")
                    except Exception:                        # noqa: BLE001
                        pass
                return [blocked + _status_note()]
        if act == "screenshot":
            out = "did screenshot"
        elif act == "wait":
            time.sleep(1.0)
            out = "did wait"
        elif act == "zoom":
            if p1 is None:
                return ["[computer error] zoom needs coordinate (top-left, or the "
                        "centre) and optionally coordinate2 (bottom-right), in "
                        "screenshot pixels" + _status_note()]
            if un == "grid":
                sw, sh = _shot_size()
                p1 = (p1[0] * sw / 1000, p1[1] * sh / 1000)
                p2 = p2 and (p2[0] * sw / 1000, p2[1] * sh / 1000)
            zoom = _zoom_box(p1, p2)
            box, nb, osz, scale = zoom
            out = _zoom_text(box, osz, scale)
        elif act in ("left_click", "right_click", "double_click",
                     "mouse_move"):
            if p1 is None:
                return ["[computer error] coordinate required: [x, y] in "
                        "screenshot pixels" + _status_note()]
            px, py, note = _to_screen(p1, un)
            _xdo("mousemove", str(px), str(py))
            if act == "left_click":
                _xdo("click", "1")
            elif act == "right_click":
                _xdo("click", "3")
            elif act == "double_click":
                _xdo("click", "--repeat", "2", "--delay", "120", "1")
            out = f"did {act} at {_where(p1, un, px, py)}{note}"
        elif act == "drag":
            if p1 is None or p2 is None:
                return ["[computer error] drag needs coordinate and "
                        "coordinate2" + _status_note()]
            x1, y1, n1 = _to_screen(p1, un)
            x2, y2, n2 = _to_screen(p2, un)
            _xdo("mousemove", str(x1), str(y1))
            _xdo("mousedown", "1")
            time.sleep(0.15)
            steps = 8
            for i in range(1, steps + 1):
                _xdo("mousemove",
                     str(round(x1 + (x2 - x1) * i / steps)),
                     str(round(y1 + (y2 - y1) * i / steps)))
                time.sleep(0.04)
            time.sleep(0.15)
            _xdo("mouseup", "1")
            s1, s2 = _shot_of(x1, y1), _shot_of(x2, y2)
            out = (f"did drag pixel({x1},{y1})->({x2},{y2}) = screenshot "
                   f"({s1[0]:g},{s1[1]:g})->({s2[0]:g},{s2[1]:g}){n1 or n2}")
        elif act == "type":
            if text is None:
                return ["[computer error] type needs text" + _status_note()]
            low = text.lower()
            if (WORK_PROJ and any(e in low for e in GUARD_EXTS)
                    and WORK_PROJ.lower() not in low):
                msg = ("[BLOCKED: typing a project-document path other than "
                       "the open work project is not allowed — do NOT open "
                       "or save other project files. Do the editing work "
                       "inside the already-open project.]")
                _log(f"type BLOCKED foreign work-doc path: {text[:80]}")
                return [msg + _status_note()]
            dmsg = _deliv_guard(text)
            if dmsg:
                _log(f"type BLOCKED foreign deliverable path: {text[:80]}")
                return [dmsg + _status_note()]
            _xdo("type", "--delay", "25", "--", text, timeout=60)
            out = f"did type ({len(text)} chars)"
        elif act in ("key", "hold_key", "release_key"):
            if not keys:
                return ["[computer error] keys required" + _status_note()]
            mapped = tuple(KEYMAP.get(k.lower(), k) for k in keys)
            low = tuple(k.lower() for k in mapped)
            for bad in BLOCKED_COMBOS:
                if tuple(sorted(low)) == tuple(sorted(k.lower()
                                                      for k in bad)):
                    msg = ("[BLOCKED: OS window shortcuts and app-quit "
                           "combos (Alt+Tab, Alt+F4, Ctrl+Q, Super) are "
                           f"disabled. Stay inside {APP_NAME} and use its "
                           "own UI. Save with Ctrl+S.]")
                    _log(f"{act} {keys} -> BLOCKED")
                    return [msg + _status_note()]
            combo = "+".join(mapped)
            if act == "key":
                _xdo("key", "--clearmodifiers", combo)
            elif act == "hold_key":
                _xdo("keydown", combo)
            else:
                _xdo("keyup", combo)
            out = f"did {act} {combo}"
        elif act == "scroll":
            n = max(1, round(abs(pixels or 120) / 120))
            if p1 is not None:
                px, py, _n = _to_screen(p1, un)
                _xdo("mousemove", str(px), str(py))
            btn = "4" if (pixels or 0) > 0 else "5"
            _xdo("click", "--repeat", str(n), "--delay", "60", btn)
            out = f"did scroll {'up' if btn == '4' else 'down'} x{n}"
        else:
            return [f"[computer error] unknown action '{action}'" + _status_note()]
        _log(f"{act} {list(p1) if p1 else ''}{keys or ''}"
             f"{(text or '')[:40]} -> {out[:160]}")
    except Exception as e:                                   # noqa: BLE001
        _log(f"exec FAILED {act}: {e}")
        return [f"[computer error] {type(e).__name__}: {str(e)[:250]}"]

    want = see or act in ("screenshot", "zoom")
    if want and not UNLIMITED_IMAGES and _S["images"] >= MAX_IMAGES:
        want = False
        out += (f"\n[image budget spent ({MAX_IMAGES} screenshots). Further "
                "calls return text only; the echo above says where each "
                "action landed.]")
    # ONE scrot serves both the passive recorder and (if asked for) the agent,
    native = im = None
    if REC_DIR or want:
        try:
            native = _grab_native()
            im = _shrink(native)
        except Exception as e:                               # noqa: BLE001
            _log(f"grab failed: {type(e).__name__}: {e}")
        if im is not None:
            _record(im, act)
    out += _status_note()
    if not want:
        if act != "screenshot":
            out += ("\n[no image returned — pass see=true with any action to "
                    "get one]")
        return [out]
    try:
        if im is None:
            raise RuntimeError("screen grab failed")
        if zoom is not None:
            box, nb, osz, scale = zoom
            im = native.crop(nb).resize(osz, PILImage.LANCZOS)
        data = _grab(im)
        _S["images"] += 1
        shot_path = None
        if SHOT_DIR:
            pd = Path(SHOT_DIR)
            pd.mkdir(parents=True, exist_ok=True)
            shot_path = pd / (f"shot_{_S['images']:04d}"
                              f"{'_zoom' if zoom else ''}.png")
            shot_path.write_bytes(data)
        if IMAGE_MODE == "file":
            if shot_path is None:
                return [f"{out}\n[screenshot failed: AVB_DESKTOP_SHOT_DIR unset "
                        "in file image mode]"]
            return [f"{out}\n[screenshot saved: {shot_path} — open it with "
                    "your view_image tool to look at the screen]"]
        return [out, Image(data=data, format="png")]
    except Exception as e:                                   # noqa: BLE001
        return [f"{out}\n[screenshot failed: {type(e).__name__}: "
                f"{str(e)[:200]}]"]


if __name__ == "__main__":
    _log(f"avb_desktop_mcp up display={DISPLAY} screen={W}x{H} "
         f"shot={_shot_size()[0]}x{_shot_size()[1]} coords=screenshot-px "
         f"images={'UNLIMITED' if UNLIMITED_IMAGES else MAX_IMAGES} "
         f"record={REC_DIR or 'off'}")
    mcp.run()
