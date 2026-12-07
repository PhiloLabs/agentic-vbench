"""holes.py SCAN_OUT ALLOWED... -- topmost agent-writable paths outside the allowed roots, from accesschk -w -s output (one per line)"""
import sys
allowed = [a.rstrip("\\").lower() for a in sys.argv[2:] if a]
paths = []
for ln in open(sys.argv[1], encoding="utf-8", errors="replace"):
    ln = ln.strip()
    if ln[:3] in ("RW ", " W ") or ln[:2] == "W ":
        paths.append(ln.split(" ", 1)[1].strip())
holes = [p for p in paths if not any(p.lower() == a or p.lower().startswith(a + "\\") for a in allowed)]
top = []
for p in sorted(set(holes), key=lambda s: s.lower()):
    if top and p.lower().startswith(top[-1].lower().rstrip("\\") + "\\"):
        continue
    top.append(p)
print(f"#writable={len(paths)} holes={len(holes)} top={len(top)}")
for p in top:
    print(p)
