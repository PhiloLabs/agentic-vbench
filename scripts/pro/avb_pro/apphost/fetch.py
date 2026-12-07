"""fetch.py SRC DST -- materials for one task into DST (incremental: a file is kept when it has the listed size and, when the
listing has one, the listed SHA256; anything else is fetched again).
SRC: a local folder | https://.../ with a manifest.json listing the files, as {"files": [{"path", "bytes", "sha256"}]} or
{"files": {path: {"bytes", "sha256"}}} (e.g. a Hugging Face dataset revision:
https://huggingface.co/datasets/<org>/<name>/resolve/<rev>/tasks/<slug>/; $HF_TOKEN is sent while the dataset is private).
Stdlib only."""
import hashlib, json, os, shutil, sys, urllib.parse, urllib.request


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _have(p, size, sha=None):
    return os.path.isfile(p) and os.path.getsize(p) == size and (not sha or _sha(p) == sha)


def _download(url, dst, headers=None):
    tmp = dst + ".part"
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=300) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, 8 << 20)
    os.replace(tmp, dst)


def fetch(src, dst, log=print):
    os.makedirs(dst, exist_ok=True)
    n = skipped = 0
    if src.startswith(("https://", "http://")):
        base = src.rstrip("/") + "/"
        tok = os.environ.get("HF_TOKEN", "").strip() if "huggingface.co/" in base else ""
        hdr = {"Authorization": f"Bearer {tok}"} if tok else {}
        man = json.loads(urllib.request.urlopen(urllib.request.Request(base + "manifest.json", headers=hdr), timeout=60).read())
        files = man["files"]
        if isinstance(files, dict):
            files = [dict(v, path=k) for k, v in files.items()]
        for f in files:
            p = os.path.join(dst, *f["path"].split("/"))
            if _have(p, f["bytes"], f.get("sha256")):
                skipped += 1; continue
            _download(base + urllib.parse.quote(f["path"]), p, hdr)
            if not _have(p, f["bytes"], f.get("sha256")):
                os.remove(p); raise RuntimeError(f"size / sha256 mismatch {f['path']}")
            n += 1
    else:
        for root, _, fs in os.walk(src):
            for fn in fs:
                s = os.path.join(root, fn); p = os.path.join(dst, os.path.relpath(s, src))
                if os.path.exists(p) and os.path.getsize(p) == os.path.getsize(s):
                    skipped += 1; continue
                os.makedirs(os.path.dirname(p), exist_ok=True); shutil.copy2(s, p); n += 1
    log(f"fetch {src} -> {dst}: {n} new, {skipped} kept")
    return dict(src=src, dst=dst, new=n, kept=skipped)


if __name__ == "__main__":
    fetch(sys.argv[1], sys.argv[2])
