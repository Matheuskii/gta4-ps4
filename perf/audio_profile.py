#!/usr/bin/env python3
"""Read v3.24 audio diagnostics. Stages are inclusive, overlapping samples.
Never sum estimates across stages, or infer FPS or audio causality from them.
"""
import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

FIELDS = re.compile(r"([a-z][a-z0-9-]*)=([^\s]+)")
MARKERS = ("ps4 audio-stage:", "ps4 audio-profile-window:",
           "ps4 audio-gap:", "ps4 audio-queue:")

def parse(lines):
    stages, windows, gaps, queues = [], [], [], []
    for line in lines:
        for marker, dest in zip(MARKERS, (stages, windows, gaps, queues)):
            if marker not in line:
                continue
            fields = dict(FIELDS.findall(line.split(marker, 1)[1]))
            dest.append(fields)
            break
    by_stamp = {int(w["stamp-ns"]): w for w in windows}
    duration = sum(float(w["nominal-seconds"]) for w in by_stamp.values())
    skipped = sum(int(w["skipped-cells"]) for w in by_stamp.values())
    grouped = defaultdict(lambda: dict(samples=0, valid_cpu=0, wall_us=0,
                valid_wall_us=0, cpu_us=0, dropped=0, max_wall_us=0, max_cpu_us=0,
                estimates_cpu_us=0, estimates_wall_us=0, rows=0))
    unmatched = 0
    for row in stages:
        if int(row["stamp-ns"]) not in by_stamp:
            unmatched += 1
            continue
        k = row["role"], row["stage"]
        v = grouped[k]
        for field in ("samples", "valid-cpu", "wall-us", "valid-wall-us",
                      "cpu-us", "dropped"):
            v[field.replace("-", "_")] += int(row[field])
        for field in ("max-wall-us", "max-cpu-us"):
            key = field.replace("-", "_")
            v[key] = max(v[key], int(row[field]))
        v["rows"] += 1
        v["estimates_cpu_us"] += int(row["divisor"])*int(row["cpu-us"])
        v["estimates_wall_us"] += int(row["divisor"])*int(row["wall-us"])
    results = []
    for (role, stage), v in sorted(grouped.items()):
        # Count invalid CPU reads separately; do not scale invalid samples as if valid.
        ok = (v["valid_cpu"] == v["samples"] and v["samples"] > 0
              and not v["dropped"] and not skipped and not unmatched)
        v["estimated_cpu_us"] = v.pop("estimates_cpu_us") if ok else None
        v.pop("estimates_cpu_us", None)
        v["estimated_wall_us"] = v.pop("estimates_wall_us") if not v["dropped"] and not skipped and not unmatched else None
        v["estimated_core_pct"] = (100*v["estimated_cpu_us"]/(duration*1e6)
                                    if ok and duration else None)
        results.append({"role": role, "stage": stage, **v})
    gap_results = []
    for row in gaps:
        tick = int(row["tick-ns"])
        ages = {}
        for name in ("last-mix-idle-ns", "last-callback-end-ns", "last-submit-ns", "last-present-ns"):
            stamp = int(row[name])
            ages[name.replace("-ns", "-age-ms")] = (tick-stamp)/1e6 if 0 < stamp <= tick else None
        gap_results.append({**row, **ages})
    return {"windows": len(by_stamp), "nominal_seconds": duration,
            "skipped_cells": skipped, "unmatched_stage_rows": unmatched,
            "stages": results, "gap_records": gap_results, "queue_windows": queues,
            "caveat": "Sampling estimates, inclusive overlapping stages. Boundary carry, overhead, low sample counts and blocked spans can bias individual windows. Missing/invalid/dropped samples are not zero CPU. No direct causality or FPS inference."}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", type=Path)
    args = p.parse_args()
    with args.log.open(errors="replace") as f:
        result = parse(f)
    print(json.dumps(result, indent=2))
    if not result["windows"]:
        raise SystemExit("No complete diagnostic window; check ps4_audio_profile and session length.")

if __name__ == "__main__":
    main()
