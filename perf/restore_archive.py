#!/usr/bin/env python3
"""Restore archived historical ELF/SELF files without changing their bytes.
Usage: python3 perf/restore_archive.py --list
       python3 perf/restore_archive.py /workspaces/ps4-work/.../gta4.elf
Original file is restored atomically; compressed backup is retained.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

MANIFEST = Path(__file__).resolve().parent / "storage-archives.jsonl"

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("original", nargs="?")
    p.add_argument("--list", action="store_true")
    args = p.parse_args()
    entries = [json.loads(line) for line in MANIFEST.read_text().splitlines() if line.strip()]
    if args.list:
        for entry in entries:
            print(entry["original"], entry["bytes"], "bytes", entry["sha256"])
        return
    if not args.original:
        p.error("supply an original absolute path or --list")
    original = Path(args.original).resolve()
    matches = [e for e in entries if Path(e["original"]) == original]
    if len(matches) != 1:
        p.error("path must match exactly one recorded original")
    entry = matches[0]
    archive = Path(entry["archive"])
    if original.exists():
        if digest(original) == entry["sha256"]:
            print("Original already restored and verified:", original)
            return
        raise SystemExit("Refusing to overwrite a different file: " + str(original))
    if shutil.disk_usage(original.parent).free < entry["bytes"] + 16 * 1024 * 1024:
        raise SystemExit("Insufficient space to restore")
    fd, temp = tempfile.mkstemp(prefix=original.name + ".", suffix=".restore", dir=original.parent)
    tmp = Path(temp)
    try:
        with os.fdopen(fd, "wb") as f:
            subprocess.run(["zstd", "-dc", str(archive)], stdout=f, check=True)
            f.flush()
            os.fsync(f.fileno())
        if tmp.stat().st_size != entry["bytes"] or digest(tmp) != entry["sha256"]:
            raise SystemExit("Decompressed file failed SHA256/size validation")
        os.chmod(tmp, entry["mode"])
        os.utime(tmp, ns=(entry["mtime_ns"], entry["mtime_ns"]))
        # Avoid overwrite even if original appeared while restoring.
        os.link(tmp, original)
        print("Restored and verified:", original)
    finally:
        tmp.unlink(missing_ok=True)

if __name__ == "__main__":
    main()
