"""The agent-visible task package a desktop environment stages: environment/data/task/, pinned by
environment/desktop/manifest.json (dataset, revision, prefix, bytes + SHA256 per file).

package_dir(task_dir) returns that folder after checking every file against the manifest; on a fresh clone (no data/ yet) it
first downloads the files from the dataset revision on Hugging Face (HF_TOKEN from the environment while the dataset is
private). Fails on any mismatch, so a desktop is never staged with other materials than the pinned ones."""
from __future__ import annotations

import hashlib
import json
import os
import urllib.request
from pathlib import Path


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def package_dir(task_dir: Path) -> Path:
    m = json.loads((task_dir / "environment" / "desktop" / "manifest.json").read_text())
    files = m.get("files") or {}
    d = task_dir / "environment" / "data" / "task"
    if not files:
        if not d.is_dir():
            raise RuntimeError(f"{d} missing and the desktop manifest pins no files")
        return d
    tok = os.environ.get("HF_TOKEN")
    for q in d.rglob("*.part"):   # leftovers of an interrupted download
        q.unlink()
    for rel, v in files.items():
        p = d / rel
        if not (p.is_file() and p.stat().st_size == v["bytes"] and _sha(p) == v["sha256"]):   # missing, partial or stale: fetch again
            url = f"https://huggingface.co/datasets/{m['dataset']}/resolve/{m['revision']}/{m['prefix']}{rel}"
            p.parent.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}"} if tok else {})
            with urllib.request.urlopen(req, timeout=600) as r, open(str(p) + ".part", "wb") as f:
                while b := r.read(1 << 20):
                    f.write(b)
            os.replace(str(p) + ".part", p)
        if p.stat().st_size != v["bytes"] or _sha(p) != v["sha256"]:
            raise RuntimeError(f"{p}: does not match the pinned dataset revision {m['revision'][:8]}")
    extra = [str(q.relative_to(d)) for q in d.rglob("*") if q.is_file() and str(q.relative_to(d)).replace(os.sep, "/") not in files]
    if extra:
        raise RuntimeError(f"{d}: files not in the pinned package: {extra[:5]}")
    return d
