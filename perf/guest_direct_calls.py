#!/usr/bin/env python3
"""Restrict direct guest calls to same-TU weak aliases proven by the linked ELF.
No edits to mappings, hooks, indirect calls, guest LR or register semantics.
A release must pass verify on its final linked ELF, not only its baseline.
"""
import argparse
import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

NAME = r"sub_[0-9A-Fa-f]{8}"
FUNC = re.compile(r"^DEFINE_REX_FUNC\((" + NAME + r")\) \{", re.M)
CALL = re.compile(r"(?m)^(\s*)(" + NAME + r")\(ctx, base\);")
ROOT = Path(__file__).resolve().parent.parent
GEN = ROOT / "glue/rexglue-sdk-main/gta4-recomp/generated"
ORDER = ROOT / "ps4/configs/slim/guest-order.txt"

def aliases(elf, nm="llvm-nm-19"):
    out = subprocess.check_output([nm, "--defined-only", "-n", str(elf)], text=True)
    symbols = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 3 and re.fullmatch(r"(?:__imp__)?" + NAME, parts[2]):
            address, typ, name = parts
            if name in symbols and symbols[name] != (address, typ):
                raise ValueError("Ambiguous symbol: " + name)
            symbols[name] = (address, typ)
    return {n for n, (a, t) in symbols.items()
            if n.startswith("sub_") and t in ("W", "w")
            and symbols.get("__imp__" + n, ("", "")) == (a, "T")}

def transform(src, proven, hot):
    defs = set(FUNC.findall(src))
    targets = defs & proven
    matches = list(FUNC.finditer(src))
    parts = []
    cursor = 0
    changes = Counter()
    for i, match in enumerate(matches):
        start = match.start()
        end = matches[i+1].start() if i+1 < len(matches) else len(src)
        caller = match.group(1)
        parts.append(src[cursor:start])
        def replace(m):
            target = m.group(2)
            if target != caller and target in targets and (caller in hot or target in hot):
                changes[target] += 1
                return m.group(1) + "__imp__" + target + "(ctx, base);"
            return m.group(0)
        parts.append(CALL.sub(replace, src[start:end]))
        cursor = end
    parts.append(src[cursor:])
    return "".join(parts), dict(sorted(changes.items()))

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("apply", "verify"))
    p.add_argument("--elf", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--backup", type=Path)
    p.add_argument("--units", default="73,74,5")
    p.add_argument("--nm", default="llvm-nm-19")
    a=p.parse_args()
    proven=aliases(a.elf,a.nm)
    if a.mode=="verify":
        m=json.loads(a.manifest.read_text())
        failed=[]
        for unit in m["units"]:
            failed.extend(set(unit["targets"]) - proven)
            if digest(GEN/unit["file"])!=unit["after_sha256"]:
                failed.append("source changed: "+unit["file"])
        if failed: raise SystemExit("Verification failed: "+str(sorted(set(failed))))
        print("Final ELF preserves every optimized weak alias; source hashes match.")
        return
    if a.manifest.exists() or not a.backup:
        raise SystemExit("Choose a new manifest and backup directory")
    hot={x.strip().removeprefix("__imp__") for x in ORDER.read_text().splitlines()}
    a.backup.mkdir(parents=True,exist_ok=True)
    results=[]
    for unit in a.units.split(","):
        if not unit.isdecimal(): raise SystemExit("Invalid unit")
        f=GEN/("gta4_recomp."+unit+".cpp")
        src=f.read_text()
        dst, changes=transform(src,proven,hot)
        if not changes: continue
        back=a.backup/f.name
        if back.exists(): raise SystemExit("Backup exists "+str(back))
        back.write_text(src)
        before=digest(f)
        f.write_text(dst)
        results.append({"file":f.name,"before_sha256":before,"after_sha256":digest(f),"targets":changes,"sites":sum(changes.values())})
    a.manifest.write_text(json.dumps({"baseline_sha256":digest(a.elf),"units":results},indent=2)+"\n")
    print(json.dumps([{"file":r["file"],"sites":r["sites"],"targets":len(r["targets"])} for r in results],indent=2))
if __name__=="__main__":main()
