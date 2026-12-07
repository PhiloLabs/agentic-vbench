"""dbreloc.py PROJECT_DB NEW_MEDIA_DIR [--check] -- point a DaVinci Resolve disk-database project (Project.db, SQLite) at a new
media folder. Media file locations live in BtVideoInfo / BtAudioInfo .Clip blobs: an 8-byte header (version, big-endian length),
then one zstd frame around a protobuf whose length-delimited fields hold the folder and the file name. Every folder field that
contains a `media` path component is rewritten to NEW_MEDIA_DIR + the part after it (the same rule the package's setup_media.py
applies to .drp/.drt); a changed blob is written back as a zstd frame of raw (stored) blocks, a form Resolve itself writes.
Needs zstd: Python >= 3.14 (compression.zstd) or the `zstandard` package (in the runtime venv). Fails loudly on anything it
cannot rewrite exactly."""
import re, sqlite3, struct, sys

ZMAGIC = b"\x28\xb5\x2f\xfd"
MEDIA = re.compile(r"^(.*?[\\/])media([\\/].*)?$", re.I | re.S)


def _varint(b, i):
    v = s = 0
    while True:
        x = b[i]; i += 1; v |= (x & 0x7F) << s; s += 7
        if not x & 0x80:
            return v, i


def _enc_varint(v):
    out = bytearray()
    while True:
        x = v & 0x7F; v >>= 7
        out.append(x | (0x80 if v else 0))
        if not v:
            return bytes(out)


def _zstd_decompress(fr):
    try:
        from compression import zstd
        return zstd.decompress(fr)
    except ImportError:
        import zstandard
        return zstandard.ZstdDecompressor().decompress(fr, max_output_size=1 << 26)


def zraw_decode(fr):
    """(payload, frame_len) for a single-segment zstd frame of raw blocks; ValueError otherwise"""
    if fr[:4] != ZMAGIC:
        raise ValueError("no zstd magic")
    fhd = fr[4]
    if fhd & 0x1F or not fhd & 0x20:
        raise ValueError(f"unsupported frame header {fhd:#x}")
    i = 5 + {0: 1, 1: 2, 2: 4, 3: 8}[fhd >> 6]
    out = bytearray()
    while True:
        h = fr[i] | fr[i + 1] << 8 | fr[i + 2] << 16; i += 3
        last, bt, size = h & 1, (h >> 1) & 3, h >> 3
        if bt != 0:
            raise ValueError(f"compressed block type {bt} (only raw blocks are rewritten)")
        out += fr[i:i + size]; i += size
        if last:
            return bytes(out), i


def zraw_encode(p):
    n = len(p); out = bytearray(ZMAGIC)
    if n <= 255:
        out += bytes([0x20, n])
    elif n <= 65535 + 256:
        out += bytes([0x60]) + struct.pack("<H", n - 256)
    else:
        out += bytes([0xA0]) + struct.pack("<I", n)
    MAX = 1 << 17; off = 0
    while True:
        chunk = p[off:off + MAX]; off += len(chunk); last = off >= n
        h = (len(chunk) << 3) | int(last)
        out += bytes([h & 0xFF, (h >> 8) & 0xFF, (h >> 16) & 0xFF]) + chunk
        if last:
            return bytes(out)


def pb_rewrite(b, newdir):
    """rewrite top-level length-delimited UTF-8 path fields that contain a media component; returns (bytes, n_changed, olds)"""
    i, out, n, olds = 0, bytearray(), 0, []
    while i < len(b):
        tag, j = _varint(b, i); wt = tag & 7
        if wt == 0:
            _, k = _varint(b, j); out += b[i:k]; i = k
        elif wt == 1:
            out += b[i:j + 8]; i = j + 8
        elif wt == 5:
            out += b[i:j + 4]; i = j + 4
        elif wt == 2:
            ln, k = _varint(b, j); val = b[k:k + ln]; i = k + ln
            try:
                s = val.decode("utf-8")
            except UnicodeDecodeError:
                s = None
            m = MEDIA.match(s) if s and (":" in s[:3] or s.startswith(("/", "\\\\"))) else None
            if m:
                new = newdir.rstrip("\\/") + (m.group(2) or "")
                if new != s:
                    olds.append(s); n += 1
                val = new.encode("utf-8")
            out += _enc_varint(tag) + _enc_varint(len(val)) + val
        else:
            raise ValueError(f"protobuf wire type {wt}")
    return bytes(out), n, olds


def fix_blob(blob, newdir):
    k = blob.find(ZMAGIC)
    if k < 0 or len(blob) < 8 or struct.unpack(">I", blob[4:8])[0] != len(blob) - 8:
        return blob, 0, []
    try:
        payload, flen = zraw_decode(blob[k:])
        if k + flen != len(blob):
            raise ValueError("trailing bytes after the frame")
    except ValueError:
        payload = _zstd_decompress(blob[k:])
    newp, n, olds = pb_rewrite(payload, newdir)
    if not n:
        return blob, 0, []
    body = blob[8:k] + zraw_encode(newp)
    return blob[:4] + struct.pack(">I", len(body)) + body, n, olds


def relocate(db, newdir, check=False):
    c = sqlite3.connect(db)
    changed, olds = 0, set()
    for t in ("BtVideoInfo", "BtAudioInfo"):
        rows = c.execute(f'SELECT rowid, Clip FROM "{t}"').fetchall()
        for rid, blob in rows:
            if not isinstance(blob, bytes):
                continue
            nb, n, o = fix_blob(blob, newdir)
            if n:
                changed += n; olds |= set(o)
                if not check:
                    c.execute(f'UPDATE "{t}" SET Clip = ? WHERE rowid = ?', (nb, rid))
    if not check:
        c.commit()
    c.close()
    return changed, sorted(olds)


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    n, olds = relocate(a[0], a[1], check="--check" in sys.argv)
    print(f"relocated {n} media folder fields -> {a[1]} (old: {olds[:4]}{' ...' if len(olds) > 4 else ''})")
