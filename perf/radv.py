"""Analyze the pinned Orbis RADV driver's own diagnostic file."""
import argparse
import json
import re
from pathlib import Path

BUDGET = re.compile(
    r'BUDGET over (\d+) ms and (\d+) submissions: this process burned (\d+) ms of CPU,'
    r'.*?of which (\d+) ms was inside this driver.s submit path; and it waited (\d+) ms for the GPU across (\d+) presents')
RECORD = re.compile(r'and recording: (\d+) draws and (\d+) descriptor-set binds a frame, inside (\d+) command buffers whose Begin-to-End spans total (\d+) us a frame.*?against (\d+) us of submit')
FLAT = re.compile(r'submit #(\d+): flattened (\d+) chunk\(s\) and (\d+) chain\(s\) into (\d+) dwords')
VA_INDEX = re.compile(r'VA index ranges=(\d+) retired=(\d+) allocations=(\d+) search-steps=(\d+)')
VA_FAILURE = re.compile(r'out of (device|32-bit) VA for (\d+) bytes; reserved=(\d+) occupied=(\d+) largest=(\d+) ranges=(\d+) retired=(\d+)')
LIVE_INDEX = re.compile(r"live-index indexed=(\d+) linear=(\d+) overlap=(\d+)")
LIVE_MAP = re.compile(r"live-map active=(\d+) capacity=(\d+) checks=(\d+) scanned=(\d+) duplicates=(\d+)")
SIGNALS = {
    'staging_overflow': 'submission does not fit',
    'va_exhaustion': 'out of device VA',
    'va_32bit_exhaustion': 'out of 32-bit VA',
    'retire_queue_full': 'retiring the oldest EARLY',
    'retire_queue_growth': 'retire queue grew safely',
    'retire_fail_closed': 'refusing unsafe early retirement',
    'va_index_mismatch': 'VA index disagrees',
    'backing_restore_failed': 'refusing unsafe reuse',
    'live_map_tracking_failure': 'live-map tracking allocation failed',
    'fence_slot_timeout': 'is still owed to submission',
    'gpu_stall': 'THE GPU HAS NOT FINISHED',
    'dead_pointer': 'POINTS AT A DEAD BUFFER',
    'possible_use_after_free': 'USE AFTER FREE',
    'unmapped_address': 'NOT MAPPED',
    'malformed_stream': 'OUR OWN STREAM IS MALFORMED',
    'stream_overrun': 'OUR OWN STREAM RUNS PAST ITS END',
    'submit_refused': 'sceGnmSubmitCommandBuffers(',
    'garlic_fallback': 'no GARLIC for',
}
def parse(lines):
    windows, events, flattened, va_index, va_failures = [], [], [], [], []
    live_map, live_index = [], []
    for n, line in enumerate(lines, 1):
        match = BUDGET.search(line)
        if match:
            wall, submits, cpu, submit, wait, presents = map(int, match.groups())
            windows.append(dict(line=n, wall_ms=wall, submissions=submits, cpu_ms=cpu,
                submit_ms=submit, present_wait_ms=wait, presents=presents,
                cpu_cores=cpu/wall if wall else None,
                present_rate=1000*presents/wall if wall else None))
        match = RECORD.search(line)
        if match and windows:
            draws, binds, buffers, span, submit = map(int, match.groups())
            windows[-1].update(draws_per_present=draws, binds_per_present=binds,
                buffers_per_present=buffers, recording_span_us=span, submit_per_present_us=submit)
        match = FLAT.search(line)
        if match:
            seq, chunks, chains, dwords = map(int, match.groups())
            flattened.append(dict(line=n, submission=seq, chunks=chunks, chains=chains, bytes=dwords*4))
        match = LIVE_INDEX.search(line)
        if match:
            indexed, linear, overlap = map(int, match.groups())
            live_index.append(dict(line=n, indexed=indexed, linear=linear, overlap=bool(overlap)))
        match = LIVE_MAP.search(line)
        if match:
            active, capacity, checks, scanned, duplicates = map(int, match.groups())
            live_map.append(dict(line=n, active=active, capacity=capacity, checks=checks, scanned=scanned, duplicates=duplicates))
        match = VA_INDEX.search(line)
        if match:
            ranges, retired, allocations, steps = map(int, match.groups())
            va_index.append(dict(line=n, ranges=ranges, retired=retired, allocations=allocations, search_steps=steps))
        match = VA_FAILURE.search(line)
        if match:
            kind, *values = match.groups()
            requested, reserved, occupied, largest, ranges, retired = map(int, values)
            va_failures.append(dict(line=n, kind=kind, requested=requested, reserved=reserved,
                occupied=occupied, largest=largest, ranges=ranges, retired=retired))
        for kind, phrase in SIGNALS.items():
            if phrase in line and (kind != 'submit_refused' or 'failed:' in line):
                events.append(dict(line=n, kind=kind, text=line.strip()))
    return dict(windows=windows, events=events, flattened=flattened, va_index=va_index, va_failures=va_failures, live_map=live_map, live_index=live_index,
                staging_bytes=2*1024*1024,
                max_observed_flattened_bytes=max((x['bytes'] for x in flattened), default=None),
                warning='Driver recording spans include application work. Missing trace is not proof of zero oversized submissions or invalid pointers.')
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('log', type=Path)
    a=p.parse_args()
    print(json.dumps(parse(a.log.read_text(errors='replace').splitlines()), indent=2))
if __name__=='__main__':
    main()
