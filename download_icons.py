# -*- coding: utf-8 -*-
"""
Downloads ARC preview photos (360px WebP) and white class emblem icons (70px WebP)
for ARES ARC Spawner into ./icons/ and ./icons/classes/.
Zero third-party dependencies (stdlib only).

By default, fetches the pre-packaged archive from Google Drive (works even when
arcraiders.wiki is unreachable). Pass --source wiki to download directly from
https://arcraiders.wiki/wiki/ARC instead.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import io
import os
import re
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict

DEFAULT_FILE_ID = "18KBdOtsDU39wkddyTKUyoKWAGykyEGHG"
TOOL_DIR = Path(__file__).resolve().parent
DEFAULT_OUT_DIR = TOOL_DIR / "icons"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

# Direct public URLs from https://arcraiders.wiki/wiki/ARC (360px WebP preview photos)
WIKI_ICON_URLS: Dict[str, str] = {
    "Wasp": "https://arcraiders.wiki/w/images/thumb/1/17/ARC_Wasp.png/360px-ARC_Wasp.png.webp",
    "Hornet": "https://arcraiders.wiki/w/images/thumb/f/f7/ARC_Hornet.png/360px-ARC_Hornet.png.webp",
    "Firefly": "https://arcraiders.wiki/w/images/thumb/b/b8/ARC_Firefly.png/360px-ARC_Firefly.png.webp",
    "Rocketeer": "https://arcraiders.wiki/w/images/thumb/5/57/ARC_Rocketeer.png/360px-ARC_Rocketeer.png.webp",
    "Snitch": "https://arcraiders.wiki/w/images/thumb/c/c6/ARC_Snitch.png/360px-ARC_Snitch.png.webp",
    "Spotter": "https://arcraiders.wiki/w/images/thumb/0/02/ARC_Spotter.png/360px-ARC_Spotter.png.webp",
    "Skulker": "https://arcraiders.wiki/w/images/thumb/2/2c/ARC_Skulker.png/360px-ARC_Skulker.png.webp",
    "Pop": "https://arcraiders.wiki/w/images/thumb/f/ff/ARC_Pop.png/360px-ARC_Pop.png.webp",
    "Fireball": "https://arcraiders.wiki/w/images/thumb/2/26/ARC_Fireball.png/360px-ARC_Fireball.png.webp",
    "Tick": "https://arcraiders.wiki/w/images/thumb/1/17/ARC_Tick.png/360px-ARC_Tick.png.webp",
    "Comet": "https://arcraiders.wiki/w/images/thumb/c/cc/ARC_Comet.png/360px-ARC_Comet.png.webp",
    "Surveyor": "https://arcraiders.wiki/w/images/thumb/c/c3/ARC_Surveyor.png/360px-ARC_Surveyor.png.webp",
    "Shredder": "https://arcraiders.wiki/w/images/thumb/e/e3/ARC_Shredder.png/360px-ARC_Shredder.png.webp",
    "Turret": "https://arcraiders.wiki/w/images/thumb/c/c1/ARC_Turret.png/360px-ARC_Turret.png.webp",
    "Sentinel": "https://arcraiders.wiki/w/images/thumb/f/f1/ARC_Sentinel.png/360px-ARC_Sentinel.png.webp",
    "Leaper": "https://arcraiders.wiki/w/images/thumb/0/06/ARC_Leaper.png/360px-ARC_Leaper.png.webp",
    "Bastion": "https://arcraiders.wiki/w/images/thumb/4/47/ARC_Bastion.png/360px-ARC_Bastion.png.webp",
    "Bombardier": "https://arcraiders.wiki/w/images/thumb/7/76/ARC_Bombardier.png/360px-ARC_Bombardier.png.webp",
    "Queen": "https://arcraiders.wiki/w/images/thumb/1/1d/ARC_Queen.png/360px-ARC_Queen.png.webp",
    "Bully": "https://arcraiders.wiki/w/images/thumb/9/97/ARC_Bully.png/360px-ARC_Bully.png.webp",
    "Matriarch": "https://arcraiders.wiki/w/images/thumb/4/49/ARC_Matriarch.png/360px-ARC_Matriarch.png.webp",
}

# Direct public URLs from https://arcraiders.wiki/wiki/ARC (70px WebP white class icons)
WIKI_CLASS_ICON_URLS: Dict[str, str] = {
    "Wasp": "https://arcraiders.wiki/w/images/thumb/7/7f/Icon_ARC_Wasp.png/70px-Icon_ARC_Wasp.png.webp",
    "Hornet": "https://arcraiders.wiki/w/images/thumb/6/6d/Icon_ARC_Hornet.png/70px-Icon_ARC_Hornet.png.webp",
    "Firefly": "https://arcraiders.wiki/w/images/thumb/c/c6/Icon_ARC_Firefly.png/70px-Icon_ARC_Firefly.png.webp",
    "Rocketeer": "https://arcraiders.wiki/w/images/thumb/1/17/Icon_ARC_Rocketeer.png/70px-Icon_ARC_Rocketeer.png.webp",
    "Snitch": "https://arcraiders.wiki/w/images/thumb/5/5e/Icon_ARC_Snitch.png/70px-Icon_ARC_Snitch.png.webp",
    "Spotter": "https://arcraiders.wiki/w/images/thumb/c/ca/Icon_ARC_Spotter.png/70px-Icon_ARC_Spotter.png.webp",
    "Skulker": "https://arcraiders.wiki/w/images/thumb/6/63/Icon_ARC_Skulker.png/70px-Icon_ARC_Skulker.png.webp",
    "Pop": "https://arcraiders.wiki/w/images/thumb/5/57/Icon_ARC_Pop.png/70px-Icon_ARC_Pop.png.webp",
    "Fireball": "https://arcraiders.wiki/w/images/thumb/c/cc/Icon_ARC_Fireball.png/70px-Icon_ARC_Fireball.png.webp",
    "Tick": "https://arcraiders.wiki/w/images/thumb/7/7c/Icon_ARC_Tick.png/70px-Icon_ARC_Tick.png.webp",
    "Comet": "https://arcraiders.wiki/w/images/thumb/5/59/Icon_ARC_Comet.png/70px-Icon_ARC_Comet.png.webp",
    "Surveyor": "https://arcraiders.wiki/w/images/thumb/b/b1/Icon_ARC_Surveyor.png/70px-Icon_ARC_Surveyor.png.webp",
    "Shredder": "https://arcraiders.wiki/w/images/thumb/b/b6/Icon_ARC_Shredder.png/70px-Icon_ARC_Shredder.png.webp",
    "Turret": "https://arcraiders.wiki/w/images/thumb/5/54/Icon_ARC_Turret.png/70px-Icon_ARC_Turret.png.webp",
    "Sentinel": "https://arcraiders.wiki/w/images/thumb/f/f1/Icon_ARC_Sentinel.png/70px-Icon_ARC_Sentinel.png.webp",
    "Leaper": "https://arcraiders.wiki/w/images/thumb/2/2e/Icon_ARC_Leaper.png/70px-Icon_ARC_Leaper.png.webp",
    "Bastion": "https://arcraiders.wiki/w/images/thumb/b/b8/Icon_ARC_Bastion.png/70px-Icon_ARC_Bastion.png.webp",
    "Bombardier": "https://arcraiders.wiki/w/images/thumb/0/07/Icon_ARC_Bombardier.png/70px-Icon_ARC_Bombardier.png.webp",
    "Queen": "https://arcraiders.wiki/w/images/thumb/3/3f/Icon_ARC_Queen.png/70px-Icon_ARC_Queen.png.webp",
    "Bully": "https://arcraiders.wiki/w/images/thumb/0/04/Icon_ARC_Bully.png/70px-Icon_ARC_Bully.png.webp",
    "Matriarch": "https://arcraiders.wiki/w/images/thumb/2/26/Icon_ARC_Matriarch.png/70px-Icon_ARC_Matriarch.png.webp",
}

_ALLOWED_EXTS = (".webp", ".png", ".jpg", ".jpeg")


def _extract_drive_file_id(url_or_id: str) -> str:
    s = url_or_id.strip()
    m = re.search(r"/d/([A-Za-z0-9_\-]+)", s)
    if m:
        return m.group(1)
    m = re.search(r"[?&]id=([A-Za-z0-9_\-]+)", s)
    if m:
        return m.group(1)
    return s


def _download_from_gdrive(file_id: str) -> bytes:
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    opener.addheaders = [("User-Agent", USER_AGENT)]

    url = f"https://drive.google.com/uc?export=download&id={urllib.parse.quote(file_id)}"
    with opener.open(url, timeout=60) as resp:
        data = resp.read()
        ct = (resp.headers.get("Content-Type") or "").lower()

    if "text/html" in ct and b"confirm=" in data:
        text = data.decode("utf-8", errors="ignore")
        m_confirm = re.search(r"name=\"confirm\"\s+value=\"([^\"]+)\"", text)
        m_uuid = re.search(r"name=\"uuid\"\s+value=\"([^\"]+)\"", text)
        params = {"export": "download", "id": file_id, "confirm": m_confirm.group(1) if m_confirm else "t"}
        if m_uuid:
            params["uuid"] = m_uuid.group(1)
        url2 = "https://drive.usercontent.google.com/download?" + urllib.parse.urlencode(params)
        with opener.open(url2, timeout=60) as resp:
            data = resp.read()
    elif "text/html" in ct:
        m = re.search(r"confirm=([0-9A-Za-z_\-]+)", data.decode("utf-8", errors="ignore"))
        token = m.group(1) if m else "t"
        url2 = f"https://drive.google.com/uc?export=download&confirm={token}&id={urllib.parse.quote(file_id)}"
        with opener.open(url2, timeout=60) as resp:
            data = resp.read()

    if data[:2] != b"PK":
        raise RuntimeError("Downloaded payload is not a valid ZIP archive.")
    return data


def _unpack_zip(raw: bytes, out_dir: Path) -> tuple[int, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    cls_dir = out_dir / "classes"
    cls_dir.mkdir(parents=True, exist_ok=True)
    previews = 0
    classes = 0
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            norm = info.filename.replace("\\", "/").lstrip("/")
            name = os.path.basename(norm)
            if not name or not name.lower().endswith(_ALLOWED_EXTS):
                continue
            if norm.startswith("classes/"):
                dest = cls_dir / name
                classes += 1
            else:
                dest = out_dir / name
                previews += 1
            with zf.open(info) as src, dest.open("wb") as dst:
                dst.write(src.read())
    return previews, classes


def _download_from_wiki(out_dir: Path) -> tuple[int, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    cls_dir = out_dir / "classes"
    cls_dir.mkdir(parents=True, exist_ok=True)
    previews = 0
    classes = 0
    for name, url in WIKI_ICON_URLS.items():
        ext = ".webp" if url.lower().endswith(".webp") else ".png"
        dest = out_dir / f"{name}{ext}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=20) as resp:
            dest.write_bytes(resp.read())
        print(f"OK {dest.name}")
        previews += 1
    for name, url in WIKI_CLASS_ICON_URLS.items():
        ext = ".webp" if url.lower().endswith(".webp") else ".png"
        dest = cls_dir / f"{name}{ext}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=20) as resp:
            dest.write_bytes(resp.read())
        print(f"OK classes/{dest.name}")
        classes += 1
    return previews, classes


def main() -> int:
    ap = argparse.ArgumentParser(description="Download ARC preview photos and class icons for ARES ARC Spawner.")
    ap.add_argument("--source", choices=("gdrive", "wiki"), default="gdrive", help="Download source (default: gdrive)")
    ap.add_argument("--file-id", default=DEFAULT_FILE_ID, help="Google Drive file ID or share URL")
    ap.add_argument("--out", default=str(DEFAULT_OUT_DIR), help="Output directory (default: ./icons)")
    args = ap.parse_args()

    out_dir = Path(args.out).resolve()
    if args.source == "wiki":
        print(f"Downloading ARC images and class icons from arcraiders.wiki into {out_dir} ...")
        previews, classes = _download_from_wiki(out_dir)
    else:
        fid = _extract_drive_file_id(args.file_id)
        print(f"Downloading icon pack ({fid}) from Google Drive ...")
        raw = _download_from_gdrive(fid)
        print(f"Downloaded {len(raw) / 1024:.1f} KB, extracting into {out_dir} ...")
        previews, classes = _unpack_zip(raw, out_dir)

    print(f"Done! Extracted {previews} previews + {classes} class icons into {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
