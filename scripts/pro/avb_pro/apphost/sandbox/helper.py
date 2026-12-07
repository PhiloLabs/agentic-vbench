"""helper.py shot [PNG|-] | relaunch -- the agent's two helper verbs in sandbox mode, served by the runner over named pipes
(AVBP_HELPER = pipe base). shot: a screenshot of the desktop (the agent has no desktop and no screen-server access), written to
PNG (default shots\\shot_<time>.png) or stdout. relaunch: the runner restarts the app at its start screen (crash recovery; at most
5 per run, 60 s apart); the agent then reopens its project through the computer tool."""
import json, os, sys, time

base = os.environ.get("AVBP_HELPER", ""); P = lambda n: r"\\.\pipe" + "\\" + n


def op(name, mode):
    for _ in range(240):
        try:
            return open(P(name), mode, buffering=0)
        except OSError:
            time.sleep(0.25)
    sys.exit(f"helper not available ({name})")


def call(verb):
    q = op(base + "-req", "wb"); q.write((json.dumps({"verb": verb}) + "\n").encode()); q.close()
    r = op(base + "-resp", "rb"); data = b""
    while True:
        b = r.read(1 << 20)
        if not b:
            break
        data += b
    hdr, _, body = data.partition(b"\n")
    return json.loads(hdr), body


if __name__ == "__main__":
    if not base:
        sys.exit("AVBP_HELPER not set")
    verb = (sys.argv[1:] or ["?"])[0]
    if verb == "shot":
        h, png = call("shot")
        if not h.get("ok"):
            sys.exit("shot failed: " + str(h.get("error")))
        dst = sys.argv[2] if len(sys.argv) > 2 else os.path.join("shots", time.strftime("shot_%H%M%S.png"))
        if dst == "-":
            sys.stdout.buffer.write(png)
        else:
            os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
            open(dst, "wb").write(png); print(f"{dst} {h.get('w')}x{h.get('h')}")
    elif verb == "relaunch":
        h, _ = call("relaunch")
        print(json.dumps(h)); sys.exit(0 if h.get("ok") else 1)
    else:
        sys.exit("usage: avbp-shot [file.png|-] | avbp-relaunch")
