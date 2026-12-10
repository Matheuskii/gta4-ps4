#!/usr/bin/env python3
"""Benchmark-aligned CPU/audio/constant windows; never count display as game FPS."""
import argparse
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median

from sustained import START, STOP

FIELDS = re.compile(r"([\w-]+)=(\d+)(?=\s|$)")
def fields(line):
    return {key: int(value) for key, value in FIELDS.findall(line)}

def stamp(line):
    try:
        return datetime.fromisoformat(line[1:24]) if line.startswith("[") else None
    except ValueError:
        return None

def summarize(start, stop, rows):
    number, first, begin = start
    last, elapsed, end = stop if stop is not None else (None, None, None)
    def contained(frame, count):
        return frame-count >= first and (last is None or frame <= last)
    def role(name):
        selected = []
        for line in rows:
            if f"ps4 frame cpu: role={name} " not in line:
                continue
            x = fields(line)
            count = x.get("ordinary-count", 0)
            if count and contained(x["end-frame"], count+x["over100-count"]):
                selected.append(x)
        n = sum(x["ordinary-count"] for x in selected)
        return {"windows":len(selected), "ordinary_frames":n,
                "cpu_ms_per_frame":sum(x["cpu-sum-us"] for x in selected)/n/1000 if n else None,
                "wall_ms_per_frame":sum(x["wall-sum-us"] for x in selected)/n/1000 if n else None}
    audio = []
    for line in rows:
        if "ps4 audio window:" not in line:
            continue
        x = fields(line)
        t = stamp(line)
        if (not t or not begin or "window-wall-us" not in x or
                t-timedelta(microseconds=x["window-wall-us"]) < begin or
                (end and t > end)):
            continue
        audio.append(x)
    duration = sum(x["window-wall-us"] for x in audio)/1e6
    submitted = sum(x["submitted"] for x in audio)
    cpu = sum(x["mix-cpu-us"] for x in audio)
    pacing = []
    for line in rows:
        if "ps4 pacing:" not in line:
            continue
        x = fields(line)
        if contained(x["last-frame"],x["n"]):
            pacing.append(x)
    n = sum(x["n"] for x in pacing)
    def counters(marker, keys):
        values = [fields(l) for l in rows if marker in l]
        values = [x for x in values if "serial" in x and contained(x["serial"],0)]
        if len(values)<2 or any(b["serial"]<=a["serial"] for a,b in zip(values,values[1:])):
            return None
        a,b=values[0],values[-1]
        if any(k not in a or k not in b or b[k]<a[k] for k in keys):
            return None
        return {"serial_first":a["serial"],"serial_last":b["serial"],
                **{k:b[k]-a[k] for k in keys}}
    frames = last-first if last is not None else None
    return {"benchmark":number,"status":"complete" if stop else "incomplete",
            "first_frame":first,"last_frame":last,"seconds_rounded":elapsed,
            "producer_fps":frames/elapsed if elapsed else None,
            "cpu":{r:role(r) for r in ("recorder","guest-render")},
            "audio":{"windows":len(audio),"seconds":duration,"submitted":submitted,
                     "blocks_per_s":submitted/duration if duration else None,
                     "mix_cpu_ms_per_block":cpu/submitted/1000 if submitted else None,
                     "mix_core_pct":100*cpu/(duration*1e6) if duration else None,
                     "silent_blocks":sum(x["silent-blocks"] for x in audio),
                     "gaps":sum(x["gaps"] for x in audio),
                     "median_queue_peak":median(x["queue-peak"] for x in audio) if audio else None,
                     "max_mixer_callback_ms":max((x["mixer-max-us"]/1000 for x in audio),default=None),
                     "max_output_tick_ms":max((x["output-tick-max-us"]/1000 for x in audio),default=None)},
            "pacing":{"windows":len(pacing),"frames":n,
                      "over50_pct":100*sum(x["over_50ms"] for x in pacing)/n if n else None,
                      "over100_pct":100*sum(x["over_100ms"] for x in pacing)/n if n else None},
            "ring":counters("ps4 ring memo:",("identity","content","copies","bytes","collisions")),
            "permanent":counters("ps4 permanent constants:",("hits","admits","saved")),
            "prefix":counters("ps4 ring prefix:",("opportunities","reused","logical-bytes","audit-copies","audit-bytes"))}

def parse(lines):
    results = []
    active, rows = None, []
    for line in lines:
        m=START.search(line)
        if m:
            if active:
                results.append(summarize(active,None,rows))
            active=(int(m[1]),int(m[2]),stamp(line)); rows=[]
            continue
        if active is None:
            continue
        if "ps4 build:" in line:
            results.append(summarize(active,None,rows))
            active=None; rows=[]
            continue
        m=STOP.search(line)
        if m and int(m[1])==active[0]:
            elapsed,frames=int(m[2]),int(m[3])
            results.append(summarize(active,(active[1]+frames,elapsed,stamp(line)),rows))
            active=None; rows=[]
        else:
            rows.append(line)
    if active:
        results.append(summarize(active,None,rows))
    return results

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("logs",type=Path,nargs="+")
    a=p.parse_args()
    print(json.dumps({str(path):parse(path.read_text(errors="replace").splitlines()) for path in a.logs},indent=2))
if __name__=="__main__":
    main()
