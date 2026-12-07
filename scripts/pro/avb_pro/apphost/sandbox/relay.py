"""relay.py PIPEBASE -- the agent's `computer` MCP command in sandbox mode. A byte relay, stdio <-> two one-way named pipes
served by the runner, which runs the real MCP (cu_mcp.py) as the DESKTOP user with a config the agent never sees
(screen-server token, frames folder, log, deadline). The agent can only speak MCP to it; every action is recorded there."""
import sys, threading, time

base = sys.argv[1]; P = lambda n: r"\\.\pipe" + "\\" + n


def op(name, mode):
    for _ in range(240):
        try:
            return open(P(name), mode, buffering=0)
        except OSError:
            time.sleep(0.25)
    sys.stderr.write(f"relay: {name} not available\n"); sys.exit(2)


c2s = op(base + "-c2s", "wb"); s2c = op(base + "-s2c", "rb")


def up():
    try:
        while True:
            b = sys.stdin.buffer.read1(65536)
            if not b:
                break
            c2s.write(b)
    except OSError:
        pass
    try:
        c2s.close()
    except OSError:
        pass


threading.Thread(target=up, daemon=True).start()
try:
    while True:
        b = s2c.read(65536)
        if not b:
            break
        sys.stdout.buffer.write(b); sys.stdout.buffer.flush()
except OSError:
    pass
