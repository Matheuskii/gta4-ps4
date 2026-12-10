"""Audit producer-ring benchmarks without counting display presents as frames."""
import argparse
import json
import re
from pathlib import Path

START = re.compile(r"ps4 benchmark (\d+): started at frame (\d+);")
DISPLAY = re.compile(r"ps4 benchmark display: number=(\d+) frame=(\d+) display-frames=(\d+) display-fps=([\d.]+) history-lost=(\d+) method=producer-ring")
PROGRESS = re.compile(r"ps4 benchmark (\d+) \(so far\): (\d+) s, ([\d.]+) FPS average, worst second (\d+) FPS")
STOP = re.compile(r"ps4 benchmark (\d+)(?: \(variant [AB]\))?: (\d+) s, (\d+) frames, ([\d.]+) FPS average, worst second (\d+) FPS")

def audit(lines, target=20.0, minimum_seconds=180):
    if target <= 0 or minimum_seconds <= 0:
        raise ValueError("target and minimum duration must be positive")
    results = []
    active = None
    pending = None
    for line in lines:
        m = START.search(line)
        if m:
            if active is not None:
                raise ValueError("unfinished or overlapping benchmark")
            number, frame = map(int, m.groups())
            active = dict(number=number, start_frame=frame, windows=[])
            pending = None
            continue
        if active is None:
            continue
        m = DISPLAY.search(line)
        if m:
            n, frame, display, _, lost = m.groups()
            if int(n) != active["number"] or pending is not None:
                raise ValueError("unpaired display checkpoint")
            pending = (int(frame), int(display), int(lost))
            continue
        stop = STOP.search(line)
        progress = PROGRESS.search(line)
        m = stop or progress
        if not m:
            continue
        n, seconds = map(int, m.groups()[:2])
        if n != active["number"] or pending is None:
            raise ValueError("missing producer-ring checkpoint")
        frame, display, lost = pending
        pending = None
        prior = active["windows"][-1] if active["windows"] else None
        dt = seconds - (prior["elapsed_s"] if prior else 0)
        df = frame - (prior["frame"] if prior else active["start_frame"])
        dd = display - (prior["display_total"] if prior else 0)
        if dt <= 0 or df < 0 or dd < 0 or (prior and lost < prior["history_lost"]):
            raise ValueError("nonmonotonic producer-ring checkpoint")
        if stop and frame-active["start_frame"] != int(m.group(3)):
            raise ValueError("final producer count disagrees with frame IDs")
        # The game's elapsed times are rounded to whole seconds. A difference
        # of two rounded times can be off by up to one second. Use the lower
        # bound for acceptance, not the rounded printed average.
        error = 1.0 if prior else 0.5
        active["windows"].append(dict(elapsed_s=seconds, interval_s=dt,
            frame=frame, frames=df, fps=df/dt, fps_lower=df/(dt+error),
            fps_upper=df/(dt-error) if dt>error else None,
            display_total=display, display_interval=dd, history_lost=lost))
        if stop:
            frames = int(m.group(3))
            windows = active["windows"]
            # Include every full checkpoint and final tail >=10s.
            eligible = [w for w in windows if w["interval_s"] >= 10]
            mean_lower = frames/(seconds+0.5)
            mean_upper = frames/(seconds-0.5)
            integrity = (not any(w["history_lost"] for w in windows)
                         and all(29 <= w["interval_s"] <= 32 for w in windows[:-1])
                         and windows[-1]["interval_s"] <= 32)
            enough = seconds-0.5 >= minimum_seconds and len(eligible)>=minimum_seconds//31
            if not integrity or not enough:
                status = "insufficient"
            elif mean_lower >= target and all(w["fps_lower"] >= target for w in eligible):
                status = "pass"
            elif mean_upper < target or any(w["fps_upper"] is not None and w["fps_upper"] < target for w in eligible):
                status = "fail"
            else:
                status = "borderline"
            active.update(status=status, elapsed_s=seconds, producer_frames=frames,
                producer_fps=frames/seconds, producer_fps_lower=mean_lower,
                display_presents=display, display_fps=display/seconds,
                worst_second_reported=int(m.group(5)), history_lost=lost,
                min_checkpoint_fps=min((w["fps"] for w in eligible),default=None),
                target=target, minimum_seconds=minimum_seconds)
            results.append(active)
            active = None
    if active is not None:
        active.update(status="incomplete", target=target, minimum_seconds=minimum_seconds)
        results.append(active)
    return results

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log",type=Path)
    p.add_argument("--target",type=float,default=20)
    p.add_argument("--minimum-seconds",type=int,default=180)
    a=p.parse_args()
    rows=audit(a.log.read_text(errors="replace").splitlines(),a.target,a.minimum_seconds)
    print(json.dumps(rows,indent=2))
    return 0 if rows and all(r["status"]=="pass" for r in rows) else 1

if __name__ == "__main__":
    raise SystemExit(main())
