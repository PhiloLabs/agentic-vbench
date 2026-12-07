#!/usr/bin/env python3
"""fetch_materials.py MATERIALS_JSON DEST: download a task image's materials from the Hugging Face dataset at the pinned
revision and check every file's size and SHA256 (stdlib only; runs inside the image build and for the oracle's reference).
A file already at DEST with the pinned size and SHA256 is kept; anything else (a partial or stale file, a leftover .part) is
fetched again, so an interrupted run can simply be repeated.

MATERIALS_JSON = {"dataset", "revision", "prefix", "files": {path under prefix: {"bytes", "sha256"}}}; each file lands at
DEST/<path>. The token for a private dataset is read from the build secret /run/secrets/hf_token, else $HF_TOKEN; a public
dataset needs neither. Any missing file, size or SHA256 mismatch fails the build."""
import concurrent.futures as cf, hashlib, json, os, sys, time, urllib.parse, urllib.request

man, dest = json.load(open(sys.argv[1])), sys.argv[2]
tok = ""
try:
    tok = open("/run/secrets/hf_token").read().strip()
except OSError:
    tok = os.environ.get("HF_TOKEN", "").strip()
base = "https://huggingface.co/datasets/%s/resolve/%s/" % (man["dataset"], man["revision"])


def sha_of(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def one(item):
    rel, meta = item
    url = base + urllib.parse.quote(man["prefix"] + rel)
    out = os.path.join(dest, rel); os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.isfile(out) and os.path.getsize(out) == meta["bytes"] and sha_of(out) == meta["sha256"]:
        return meta["bytes"]
    if os.path.exists(out):
        os.remove(out)
    for attempt in range(5):
        try:
            req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok} if tok else {})
            h = hashlib.sha256(); n = 0
            with urllib.request.urlopen(req, timeout=300) as r, open(out + ".part", "wb") as f:
                for b in iter(lambda: r.read(1 << 20), b""):
                    h.update(b); n += len(b); f.write(b)
            if n != meta["bytes"] or h.hexdigest() != meta["sha256"]:
                os.remove(out + ".part")
                raise SystemExit("MISMATCH %s: %d bytes sha256 %s (want %d %s)" % (rel, n, h.hexdigest(), meta["bytes"], meta["sha256"]))
            os.replace(out + ".part", out); return n
        except SystemExit:
            raise
        except Exception as e:  # noqa: BLE001
            err = "%s: %s" % (type(e).__name__, str(e)[:200])
            if os.path.exists(out + ".part"):
                os.remove(out + ".part")
            if getattr(e, "code", None) in (401, 403, 404): break
            time.sleep(2 ** attempt)
    hint = ("; no HF token: pass --secret id=hf_token while the dataset is private" if not tok else
            "; the HF token cannot read %s@%s (it needs read access to that dataset's organisation)" % (man["dataset"], man["revision"][:12])
            if "HTTP Error 40" in err else "")
    raise SystemExit("FAILED %s (%s)%s" % (rel, err, hint))


for root, _, fs in os.walk(dest):   # leftovers of an interrupted fetch
    for fn in fs:
        if fn.endswith(".part"):
            os.remove(os.path.join(root, fn))
with cf.ThreadPoolExecutor(8) as ex:
    total = sum(ex.map(one, sorted(man["files"].items())))
print("materials: %d files, %.1f MB, %s@%s sha256 OK" % (len(man["files"]), total / 1e6, man["dataset"], man["revision"][:12]))
