#!/usr/bin/env python3
"""get_resolve.py OUT_FILE --first NAME --last NAME --email E --phone P --country CC --city C --street S --state ST [--platform Windows|Mac OS X]
Download DaVinci Resolve (free) 21.0.3 from Blackmagic Design yourself: Blackmagic's site asks for a registration before every
download, and this script submits YOUR details (nothing is filled in for you) to the same endpoint the website's form uses,
then downloads the installer and checks its SHA256. Use is subject to Blackmagic Design's terms. Stdlib only."""
import argparse, hashlib, json, shutil, sys, urllib.request

DOWNLOAD_IDS = {"Windows": "707e26ccda60438f8cdf4d926cd43c7d", "Mac OS X": "445d72f4f0154711b19e2b11c7d47f69"}   # 21.0.3 build 7
SHA256 = {"Windows": "9d766e30a6e170980f679053ac36321d933d423a7b967e905b40b2bb7ac5b548"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    for k in ("first", "last", "email", "phone", "country", "city", "street", "state"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--platform", default="Windows", choices=sorted(DOWNLOAD_IDS))
    a = ap.parse_args()
    body = json.dumps({"firstname": a.first, "lastname": a.last, "email": a.email, "phone": a.phone, "country": a.country,
                       "city": a.city, "street": a.street, "state": a.state, "product": "DaVinci Resolve"}).encode()
    req = urllib.request.Request(f"https://www.blackmagicdesign.com/api/register/us/download/{DOWNLOAD_IDS[a.platform]}", data=body,
                                 headers={"Content-Type": "application/json;charset=UTF-8", "User-Agent": "Mozilla/5.0",
                                          "Referer": "https://www.blackmagicdesign.com/support/"})
    url = urllib.request.urlopen(req, timeout=60).read().decode().strip()
    if not url.startswith("https://"):
        sys.exit(f"registration refused: {url[:200]}")
    h = hashlib.sha256()
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=600) as r, open(a.out, "wb") as f:
        while True:
            b = r.read(8 << 20)
            if not b:
                break
            h.update(b); f.write(b)
    want = SHA256.get(a.platform)
    got = h.hexdigest()
    print(f"{a.out}: sha256 {got}" + ("" if not want else " (pinned: OK)" if got == want else f" (pinned {want}: MISMATCH)"))
    if want and got != want:
        sys.exit(1)


if __name__ == "__main__":
    main()
