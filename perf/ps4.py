#!/usr/bin/env python3
"""Import and compare PS4 hardware sessions. Python 3.11+, standard library."""
import argparse
from bisect import bisect_left
from collections import Counter
from datetime import datetime
import ftplib
import getpass
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import median
import sys
import tempfile
import os
import tomllib

ROOT = Path(__file__).resolve().parent
SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\Z")
LINE = re.compile(r"^\[([^\]]+)\].*?\[t(\d+)\] (.*)$")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def keys(line):
    return dict(re.findall(r"([\w-]+)=([^\s;]+)", line))


def numbers(fields, names):
    return [int(fields[name]) for name in names.split()]


def label(value):
    if not SAFE.fullmatch(value):
        raise ValueError(f"Identificador inválido: {value!r}")
    return value


def write_new(path, data):
    """Publish complete files; repeated identical imports are idempotent."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        staging = Path(tmp.name)
    try:
        staging.write_bytes(data)
        try:
            os.link(staging, path)
        except FileExistsError:
            if path.read_bytes() != data:
                raise ValueError(f"{path} já existe com conteúdo diferente; use outro nome")
    finally:
        staging.unlink()
    print(path)


def save_json(path, result):
    write_new(path, (json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True,
                                allow_nan=False) + "\n").encode())


def read_build(lines):
    builds = [re.search(r"ps4 build: (\S+)", l) for l in lines if "ps4 build:" in l]
    if len(builds) != 1 or not builds[0]:
        raise ValueError("Esperada exatamente uma sessão com a linha 'ps4 build:'")
    return label(builds[0][1])


def window_stats(rows):
    if not rows:
        return None
    n = sum(r['n'] for r in rows)
    result = dict(windows=len(rows), samples=n, first_end=rows[0]['frame'], last_end=rows[-1]['frame'],
                median_of_p50_ms=median(r['p50'] for r in rows) / 1000,
                median_of_p95_ms=median(r['p95'] for r in rows) / 1000,
                over50=sum(r['over50'] for r in rows) if 'over50' in rows[0] else None,
                over100=sum(r['over100'] for r in rows))
    if all('p99' in r for r in rows):
        result['median_of_p99_ms'] = median(r['p99'] for r in rows) / 1000
    if all('max' in r for r in rows):
        result['max_ms'] = max(r['max'] for r in rows) / 1000
    if all(r.get('rate') for r in rows):
        seconds = sum(r['n']/r['rate'] for r in rows)
        result['over100_per_minute'] = result['over100'] * 60 / seconds
    return result


def parse(path, first, last):
    lines = path.read_text(encoding='utf-8-sig', errors='replace').splitlines()
    build = read_build(lines)
    marks, windows, pending = {}, {'legacy': [], 'pacing': []}, {}
    waits, releases, textures, cpu, hitches = [], [], [], [], []
    recorder_stalls = {}
    recorder_phases, texture_audits = {}, []
    audio_windows = []
    actual_audio = []
    memory_rows, resident_rows, publish_failures, upload_errors = [], [], [], []
    va_rows, va_failures, va_transitions, display_rows = [], [], [], []
    va_polls, hdr_admission, ring_memo = [], [], []
    worker_streams, frame_prewarm, vertex_bindings = [], [], []
    permanent_constants, parallel_signatures, mdi_rows = [], [], []
    probe_events, object_signals, probe_drops, object_drops = [], [], [], []
    audio_reports = []
    hitch_times = []
    slow_textures = []
    header = {}
    dropped = []
    def inside(frame):
        return first <= frame and (last is None or frame <= last)
    def checkpoint(frame, stamp):
        if marks and (frame <= next(reversed(marks)) or stamp <= next(reversed(marks.values()))):
            raise ValueError("Marcas de quadro/tempo duplicadas ou fora de ordem")
        marks[frame] = stamp
    for line_no, line in enumerate(lines, 1):
        match = LINE.match(line)
        if not match:
            continue
        clock, tid, body = match.groups()
        try:
            if body.startswith('ps4 build:'):
                header = keys(body)
            elif body.startswith(('ps4 profile:', 'ps4 unified:', 'ps4 reference:')):
                header.update(keys(body))
            elif body.startswith('ps4 recorder slow phases:'):
                fields = keys(body)
                frame = int(fields['frame'])
                if inside(frame):
                    if str(frame) in recorder_phases:
                        raise ValueError("Quadro repetido nos tempos por fase")
                    recorder_phases[str(frame)] = {k:int(v) for k,v in fields.items() if k != 'frame'}
            elif body.startswith(('ps4 va poll:', 'ps4 hdr admission:', 'ps4 ring memo:',
                                  'ps4 worker streams:', 'ps4 frame prewarm:', 'ps4 vertex bindings:',
                                  'ps4 permanent constants:', 'ps4 parallel signatures:', 'ps4 mdi:')):
                fields = keys(body)
                row = {k:int(v) for k,v in fields.items()}
                if 'frame' not in row or inside(row['frame']):
                    if body.startswith('ps4 va poll:'): va_polls.append(row)
                    elif body.startswith('ps4 hdr admission:'): hdr_admission.append(row)
                    elif body.startswith('ps4 worker streams:'): worker_streams.append(row)
                    elif body.startswith('ps4 frame prewarm:'): frame_prewarm.append(row)
                    elif body.startswith('ps4 vertex bindings:'): vertex_bindings.append(row)
                    elif body.startswith('ps4 permanent constants:'): permanent_constants.append(row)
                    elif body.startswith('ps4 parallel signatures:'): parallel_signatures.append(row)
                    elif body.startswith('ps4 mdi:'): mdi_rows.append(row)
                    else: ring_memo.append(row)
            elif body.startswith('ps4 va config:'):
                header.update(keys(body))
            elif body.startswith(('ps4 va:', 'ps4 va failure:', 'ps4 va transition:')):
                fields = keys(body)
                if inside(int(fields['frame'])):
                    row = {k:(v == 'true' if k == 'pressure' else int(v)) for k,v in fields.items()}
                    if body.startswith('ps4 va failure:'): va_failures.append(row)
                    elif body.startswith('ps4 va transition:'): va_transitions.append(row)
                    else: va_rows.append(row)
            elif body.startswith('ps4 benchmark display:'):
                fields = keys(body)
                if inside(int(fields['frame'])):
                    display_rows.append(dict(number=int(fields['number']), frame=int(fields['frame']),
                        display_frames=int(fields['display-frames']), display_fps=float(fields['display-fps']),
                        history_lost=int(fields['history-lost']), method=fields['method']))
            elif body.startswith('ps4 resident:'):
                fields = keys(body)
                if inside(int(fields['frame'])):
                    resident_rows.append({k:(v == 'true' if k == 'paging' else int(v))
                                          for k,v in fields.items()})
            elif body.startswith('ps4 publish:'):
                m = re.search(r'frame (\d+) failed at ([\w-]+)', body)
                if m and inside(int(m[1])):
                    publish_failures.append(dict(frame=int(m[1]), stage=m[2]))
            elif body.startswith('ps4 upload allocation:'):
                upload_errors.append(dict(time=clock, **keys(body)))
            elif body.startswith('ps4 texture audit:'):
                fields = keys(body)
                if inside(int(fields['frame'])):
                    texture_audits.append({k:int(v) for k,v in fields.items()})
            elif body.startswith('ps4 frame times:'):
                m = re.search(r'samples=(\d+) median=(\d+)us p95=(\d+)us over100ms=(\d+)', body)
                if not m:
                    raise ValueError("formato de frame times")
                pending[tid] = (datetime.fromisoformat(clock), list(map(int, m.groups())))
            elif body.startswith('ps4 memory:'):
                fields = keys(body)
                frame = int(fields['frame'])
                if inside(frame) and 'dmem-free-extent' in fields:
                    row = dict(frame=frame)
                    for field in ('dmem-free-extent', 'flexible-free', 'texture-usage'):
                        if field in fields:
                            row[field] = int(fields[field].removesuffix('MB'))
                    for field in ('alloc-retries','alloc-failures','evictions'):
                        if field in fields:
                            row[field] = int(fields[field])
                    refused = re.search(r'\(\+\d+MB cached, (\d+) refused\)', body)
                    if refused: row['heap-refused'] = int(refused[1])
                    memory_rows.append(row)
                stamp = datetime.fromisoformat(clock)
                checkpoint(frame, stamp)
                prior = pending.pop(tid, None)
                if prior and 0 <= (stamp - prior[0]).total_seconds() <= 1 and inside(frame):
                    n, p50, p95, over100 = prior[1]
                    if n:
                        windows['legacy'].append(dict(frame=frame, n=n, p50=p50, p95=p95, over100=over100))
            elif body.startswith('ps4 pacing:'):
                fields = keys(body)
                f, n, p50, p95, o50, o100 = numbers(fields,
                    'last-frame n p50_us p95_us over_50ms over_100ms')
                if inside(f):
                    if n != 256 or not 0 <= o100 <= o50 <= n:
                        raise ValueError("Janela de pacing incompleta ou com contagens inválidas")
                    if windows['pacing'] and f <= windows['pacing'][-1]['frame']:
                        raise ValueError("Janela de pacing duplicada ou fora de ordem")
                    rate = float(fields['fps']) if 'fps' in fields else None
                    if rate is not None and (not math.isfinite(rate) or rate <= 0):
                        raise ValueError("FPS de pacing inválido")
                    row = dict(frame=f, n=n, p50=p50, p95=p95, over50=o50, over100=o100, rate=rate)
                    for field, name in [('p99_us','p99'),('max_us','max')]:
                        if field in fields:
                            row[name] = int(fields[field])
                    windows['pacing'].append(row)
            elif body.startswith('ps4 audio window:'):
                frame, gaps, silent, longest, mixer = numbers(keys(body),
                    'present gaps silent-blocks longest-gap-blocks mixer-max-us')
                audio_reports.append((datetime.fromisoformat(clock), gaps, silent, longest, mixer))
                if inside(frame):
                    audio_windows.append((gaps, silent, longest, mixer))
                    fields = keys(body)
                    if 'window-wall-us' in fields and 'submitted' in fields:
                        actual_audio.append(numbers(fields, 'window-wall-us submitted'))
            elif body.startswith('ps4 recorder stall:'):
                frame, wall, cost, pacer, busy, fence, image, skipped = numbers(keys(body),
                    'frame wall-us cpu-us pacer-us busy-us fence-counter-us image-counter-us skipped')
                if inside(frame):
                    if str(frame) in recorder_stalls:
                        raise ValueError("Quadro repetido nos eventos do gravador")
                    recorder_stalls[str(frame)] = dict(wall_us=wall, cpu_us=cost, pacer_us=pacer,
                        busy_us=busy, fence_us=fence, image_us=image, skipped=skipped)
                    fields = keys(body)
                    for key in ('recipe-visits', 'recipe-scan-us', 'pipeline-wait-us',
                                'memo-hits', 'map-hits', 'map-misses', 'demand-waits', 'sync-creates'):
                        if key in fields:
                            recorder_stalls[str(frame)][key] = int(fields[key])
                    if 'pipeline-counts' in fields:
                        recorder_stalls[str(frame)]['pipeline-counts'] = fields['pipeline-counts'] == 'true'
            elif body.startswith('ps4 probe dropped:'):
                probe_drops.append(int(body.rsplit(':',1)[-1]))
            elif body.startswith('ps4 probe ') and 'duration_us=' in body:
                fields = keys(body)
                # The log is flushed later; keep the actual monotonic interval.
                kind = body.split()[2].rstrip(':')
                probe_events.append(dict(kind=kind, **fields))
            elif body.startswith('ps4 object signal:'):
                object_signals.append(keys(body))
            elif body.startswith('ps4 object signal samples dropped:'):
                object_drops.append(int(body.rsplit(':',1)[-1]))
            elif body.startswith('ps4 frame cpu:'):
                k = keys(body)
                if inside(int(k['end-frame'])):
                    cpu.append(k)
            elif body.startswith('ps4 waits:'):
                m = re.search(r'ps4 waits: (\S+) thread waited (\d+) ms of ([\d.]+) s', body)
                if m:
                    sites = re.findall(r'([0-9A-Fa-f]+/[\w-]+):(\d+)ms/(\d+)', body)
                    waits.append((datetime.fromisoformat(clock), m[1], int(m[2]), float(m[3]), sites))
            elif body.startswith(('ps4 hitch:', 'ps5 hitch:')):
                m = re.search(r'frame (\d+) took (\d+) ms', body)
                if m and inside(int(m[1])):
                    hitch = dict(frame=int(m[1]), wall_ms=int(m[2]), detail=keys(body))
                    # Each of these is elapsed time as logged. Intervals can overlap.
                    for name, pattern in (
                        ('renderer_wait_ms', r'waited ([\d.]+) ms of it for the renderer'),
                        ('guest_wait_ms', r'([\d.]+) ms on its own other threads'),
                        ('last_recorder_ms', r"recorder's last frame ([\d.]+) ms"),
                        ('longest_kernel_wait_ms', r'longest guest kernel wait ([\d.]+) ms'),
                    ):
                        duration = re.search(pattern, body)
                        if duration:
                            hitch[name] = float(duration[1])
                    hitches.append(hitch)
                    hitch_times.append(datetime.fromisoformat(clock))
            elif body.startswith('ps4 semaphore release:'):
                releases.append((datetime.fromisoformat(clock), keys(body)))
            elif body.startswith('ps4 semaphore samples dropped:'):
                dropped.append(int(body.split(':')[-1]))
            elif body.startswith('ps4 slow texture:'):
                cost = re.search(r'stage=\d+ (\d+) us', body)
                if cost:
                    slow_textures.append((datetime.fromisoformat(clock),
                                          {**keys(body), 'wall_us':int(cost[1])}))
            elif body.startswith('ps4 capture detail:'):
                textures.append((datetime.fromisoformat(clock), keys(body)))
        except (ValueError, KeyError) as exc:
            raise ValueError(f'{path.name}, linha {line_no}: {exc}') from exc
    checkpoints = [(f, t) for f, t in marks.items() if inside(f)]
    if not (checkpoints or windows['pacing'] or hitches or recorder_stalls or recorder_phases):
        raise ValueError("Nenhuma janela de quadros no recorte")
    span = fps = None
    if len(checkpoints) >= 2:
        (f0, t0), (f1, t1) = checkpoints[0], checkpoints[-1]
        span = dict(first=f0, last=f1, seconds=(t1-t0).total_seconds())
        fps = (f1-f0) / span['seconds']
    def in_time(stamp):
        if first == 0 and last is None:
            return True
        return bool(span and t0 < stamp <= t1)
    wait_data = {}
    for t, role, total, secs, sites in waits:
        if not in_time(t):
            continue
        w = wait_data.setdefault(role, dict(total_ms=0, reported_seconds=0, sites=Counter()))
        w['total_ms'] += total
        w['reported_seconds'] += secs
        for site, ms, _ in sites:
            w['sites'][site] += int(ms)
    cpu_data = {}
    for k in cpu:
        role = cpu_data.setdefault(k['role'], Counter())
        for field in ('ordinary-count','wall-sum-us','cpu-sum-us','over100-count',
                      'over100-wall-sum-us','over100-cpu-sum-us'):
            role[field] += int(k[field])
    signals = Counter()
    signal_details = []
    for t, k in releases:
        selected = inside(int(k['last-present'])) if 'last-present' in k else in_time(t)
        if selected:
            if 'producer-site' in k:
                signal_details.append(k)
            signals['/'.join(k.get(x, '?') for x in ('handle','guest-thread','producer-site'))] += 1
    # Audio "present" and guest submitted_frame use different counters. Bracket
    # the hitch by report timestamps; a missing endpoint leaves the window unknown.
    audio_reports.sort()
    ends = [row[0] for row in audio_reports]
    for hitch, stamp in zip(hitches, hitch_times):
        idx = bisect_left(ends, stamp)
        if 0 < idx < len(ends):
            seconds = (ends[idx] - ends[idx-1]).total_seconds()
            if 8 <= seconds <= 12:
                end, gaps, silence, longest, mixer = audio_reports[idx]
                hitch['audio_context'] = dict(end=end.isoformat(), seconds=seconds, gaps=gaps,
                        silent_blocks=silence, longest_gap_blocks=longest, max_mixer_us=mixer)
    summaries = {}
    if recorder_stalls:
        summaries['recorder_stalls'] = recorder_stalls
    if recorder_phases:
        summaries['recorder_slow_phases'] = recorder_phases
    if texture_audits:
        summaries['texture_audit'] = dict(samples=len(texture_audits),
            first=texture_audits[0], last=texture_audits[-1])
    pacing = windows['pacing']
    if pacing and all(row['rate'] is not None for row in pacing):
        # The console rounds each window rate to two decimal places.
        summaries['pacing_fps'] = sum(row['n'] for row in pacing) / sum(
            row['n'] / row['rate'] for row in pacing)
    if resident_rows:
        resident = dict(samples=len(resident_rows), first=resident_rows[0], last=resident_rows[-1])
        for name in ('persistent-mib','surface-mib','constant-mib','worker-ring-mib',
                     'upload-mib','texture-pool-mib','reclaimer-mib'):
            values = [r[name] for r in resident_rows if name in r]
            if values: resident['max_'+name] = max(values)
        # Samples reset the counters; the first report may straddle the chosen start.
        complete = resident_rows[1:]
        draws = sum(r.get('ring-draws',0) for r in complete)
        fallback = sum(r.get('ring-fallbacks',0) for r in complete)
        if draws + fallback:
            resident.update(ring_draws=draws, ring_fallbacks=fallback,
                            ring_hit_fraction=draws/(draws+fallback))
        summaries['resident'] = resident
    if va_rows or va_failures or va_transitions:
        valid = [r for r in va_rows if r.get('capacity',0) and
                 0 <= r.get('largest',0) <= r.get('free',0) <= r['capacity']]
        summaries['va'] = dict(samples=len(va_rows), valid=len(valid), failures=va_failures,
            transitions=va_transitions, pressure_samples=sum(bool(r.get('pressure')) for r in valid),
            min_free_bytes=min((r['free'] for r in valid),default=None),
            min_largest_bytes=min((r['largest'] for r in valid),default=None),
            max_occupied_bytes=max((r['occupied'] for r in valid),default=None),
            last=valid[-1] if valid else None)
    if display_rows: summaries['benchmark_display'] = display_rows
    if va_polls: summaries['va_polls'] = va_polls
    if hdr_admission: summaries['hdr_admission'] = hdr_admission
    if ring_memo: summaries['ring_memo'] = ring_memo
    if worker_streams: summaries['worker_streams'] = worker_streams
    if frame_prewarm: summaries['frame_prewarm'] = frame_prewarm
    if vertex_bindings: summaries['vertex_bindings'] = vertex_bindings
    if permanent_constants: summaries['permanent_constants'] = permanent_constants
    if parallel_signatures: summaries['parallel_signatures'] = parallel_signatures
    if mdi_rows: summaries['mdi'] = mdi_rows
    summaries['publish_failures'] = dict(count=len(publish_failures),
        stages={stage:sum(r['stage']==stage for r in publish_failures)
                for stage in sorted({r['stage'] for r in publish_failures})},
        events=publish_failures)
    if upload_errors:
        # The allocation-error reporter is rate limited and carries no frame.
        summaries['whole_log_upload_errors'] = upload_errors
    if memory_rows:
        memory = dict(samples=len(memory_rows))
        for field in ('dmem-free-extent','flexible-free'):
            values = [row[field] for row in memory_rows if field in row]
            if values: memory['min_'+field+'_mb'] = min(values)
        for field in ('alloc-failures','alloc-retries','heap-refused'):
            values = [row[field] for row in memory_rows if field in row]
            if values:
                memory['max_'+field] = max(values)
        summaries['memory'] = memory
    if hitches:
        summaries['published_hitches_ge500ms'] = sum(h['wall_ms'] >= 500 for h in hitches)
    if probe_events or probe_drops or object_signals or object_drops:
        # Probe/chain records are asynchronously flushed; whole-log only.
        summaries['whole_log_probes'] = dict(events=probe_events, object_signals=object_signals,
                                            probe_drops=sum(probe_drops), object_drops=sum(object_drops))
    if audio_windows:
        gaps, silence, longest, mixer = zip(*audio_windows)
        summaries['audio'] = dict(windows=len(audio_windows), gaps=sum(gaps),
                                  silent_blocks=sum(silence), longest_gap_blocks=max(longest),
                                  max_mixer_us=max(mixer))
        if len(actual_audio) == len(audio_windows):
            elapsed = sum(row[0] for row in actual_audio)
            submitted = sum(row[1] for row in actual_audio)
            if elapsed > 0:
                summaries['audio'].update(real_window_seconds=elapsed/1e6, submitted=submitted,
                                          submitted_per_real_10s=submitted*1e7/elapsed)
    return dict(**summaries, build=build, startup=header, requested_range=[first, last], span=span, fps=fps,
                frame_windows={k:window_stats(v) for k,v in windows.items()},
                waits=wait_data, frame_cpu=cpu_data, sampled_hitches=hitches,
                sampled_signals=dict(signals), producer_events=signal_details, signal_drops_whole_log=sum(dropped) if dropped else None,
                slow_textures=[k for t,k in slow_textures if in_time(t)],
                slow_captures=[k for t,k in textures if
                               (inside(int(k['last-present'])) if 'last-present' in k else in_time(t))])


# Only these settings are echoed by the PS4 startup marker.
STARTUP_KEYS = {
    'pacing': 'ps4_frame_pacing_stats',
    'capture-split': 'ps4_capture_split',
    'cpu-sampler': 'ps4_cpu_sampler',
    'texture-stall': 'ps4_texture_stall_stats',
    'semaphore-history': 'ps4_semaphore_history',
    'shadow-interval': 'gta4_native_shadow_interval',
    'draw-distance': 'gta4_draw_distance_scale',
    'dynamic-lod': 'gta4_dynamic_draw_distance',
    'min-factor': 'gta4_dynamic_draw_distance_min',
    'shadow-min-indices': 'gta4_native_shadow_min_indices',
    'gpu-capture-frame': 'ps4_gpu_capture_frame',
    'legacy-draw-diag': 'ps4_legacy_draw_diagnostics',
    'timed-multiwait': 'ps4_timed_multiwait_events',
    'tutorial-backdrop': 'ps4_help_backdrop',
}


def startup_mismatches(startup, values):
    differences = []
    for field, key in STARTUP_KEYS.items():
        if field not in startup or key not in values:
            continue
        try:
            observed = tomllib.loads('v=' + startup[field])['v']
        except tomllib.TOMLDecodeError:
            observed = startup[field]
        expected = values[key]
        if isinstance(expected, float) and isinstance(observed, (int, float)):
            equal = abs(expected - observed) <= 0.00000051
        else:
            equal = expected == observed
        if not equal:
            differences.append(f'{key}: perfil={expected}, log={observed}')
    return differences


def import_session(a):
    if a.first < 0 or a.last is not None and a.last < a.first:
        raise ValueError("Faixa de quadros inválida")
    result = parse(a.log, a.first, a.last)
    manifest_path = a.builds / (result['build'] + '.json')
    identity = json.loads(manifest_path.read_text()) if manifest_path.exists() else None
    if identity and identity['build'] != result['build']:
        raise ValueError("Identidade de build incompatível")
    profile = None
    if a.profile:
        profile = {'sha256':digest(a.profile), 'values':tomllib.loads(a.profile.read_text())}
    guard = []
    if identity and profile:
        shipped = identity['profile_values']
        supplied = profile['values']
        for key in sorted(shipped.keys() | supplied.keys()):
            if shipped.get(key) != supplied.get(key):
                guard.append(f"{key}: {shipped.get(key)} → {supplied.get(key)}")
    for message in guard:
        print("Perfil diverge do distribuído ·", message)
    expected = profile['values'] if profile else (identity or {}).get('profile_values', {})
    observed_changes = startup_mismatches(result['startup'], expected)
    for message in observed_changes:
        print("Configuração registrada no console diverge ·", message)
    log_hash = digest(a.log)
    result.update(schema=1, session=label(a.session or log_hash[:12]), log_sha256=log_hash,
                  route=a.route, cache=a.cache, profile=profile, profile_changes_from_reference=guard,
                  startup_changes=observed_changes, reference_build=identity)
    save_json(a.results / result['build'] / (result['session'] + '.json'), result)


def compare(a):
    runs = [json.loads(p.read_text()) for p in (a.a, a.b)]
    if any(r['schema'] != 1 for r in runs):
        raise ValueError("Versão de JSON incompatível")
    def show(metric, vals, digits=2):
        def val(x):
            return 'n/d' if x is None else f'{x:.{digits}f}'
        x,y = vals
        print(f'{metric:<43} {val(x):>12} {val(y):>12} {val(None if x is None or y is None else y-x):>12}')
    print('A/B:', ' → '.join(f"{r['build']} / {r['session']}" for r in runs))
    for key in ['route','cache','requested_range']:
        vals = [r[key] for r in runs]
        if vals[0] != vals[1] or vals[0] in (None, 'unknown'):
            print(f'Atenção — {key}: {vals[0]} / {vals[1]}')
    spans = [(r['span']['first'],r['span']['last']) if r['span'] else None for r in runs]
    print('Quadros usados para FPS:', *(s or 'n/d' for s in spans))
    if spans[0] != spans[1]:
        print('Atenção — a cobertura de quadros difere.')
    profiles = [r['profile'] for r in runs]
    if not all(profiles):
        print('Perfil completo desconhecido em pelo menos uma sessão.')
    else:
        print('SHA-256 dos perfis fornecidos:', *[p['sha256'] for p in profiles])
    for title, pair in [('config na inicialização',[r['startup'] for r in runs]),
                         ('TOML',[p['values'] for p in profiles] if all(profiles) else [{},{}])]:
        x,y = pair
        for k in sorted(x.keys() | y.keys()):
            if x.get(k) != y.get(k):
                print(f'  {title} · {k}: {x.get(k)} → {y.get(k)}')
    print(f"{'Métrica':43} {'A':>12} {'B':>12} {'B − A':>12}")
    show('FPS sustentado', [r['fps'] for r in runs])
    if any('pacing_fps' in run for run in runs):
        show('FPS estimado nas janelas de pacing', [run.get('pacing_fps') for run in runs])
    for source in ['pacing','legacy']:
        rows=[r['frame_windows'][source] or {} for r in runs]
        if not any(rows):
            continue
        coverage = [f"{w['windows']} / {w['samples']} quadros" if w else 'n/d' for w in rows]
        print(f'Janelas {source}: A = {coverage[0]}, B = {coverage[1]}')
        for k, title in [('median_of_p50_ms','Mediana dos p50 (ms)'),('median_of_p95_ms','Mediana dos p95 (ms)'),
                         ('median_of_p99_ms','Mediana dos p99 (ms)'),('max_ms','Maior quadro (ms)'),
                         ('over100_per_minute','>100 ms por minuto')] :
            show(title, [r.get(k) for r in rows])
        for k, title in [('over50','>50 ms por mil'),('over100','>100 ms por mil')]:
            show(title,[r[k]*1000/r['samples'] if r.get(k) is not None else None for r in rows])
    if any('published_hitches_ge500ms' in r for r in runs):
        show('Travadas publicadas >=500 ms', [r.get('published_hitches_ge500ms') for r in runs], 0)
    for role in sorted(set().union(*(r['frame_cpu'] for r in runs))):
        costs = [r['frame_cpu'].get(role,{}) for r in runs]
        for title, count, total in [('≤100ms','ordinary-count','cpu-sum-us'),
                                    ('>100ms','over100-count','over100-cpu-sum-us')]:
            show(f'CPU/quadro {title} · {role} (ms)',
                 [c[total]/c[count]/1000 if c.get(count) else None for c in costs])
    audio = [run.get('audio') for run in runs]
    if any(audio):
        show('Janelas de áudio de 10 s', [row['windows'] if row else None for row in audio], 0)
        show('Falhas de áudio por janela de 10 s',
             [row['gaps'] / row['windows'] if row else None for row in audio])
        show('Blocos de silêncio por janela de 10 s',
             [row['silent_blocks'] / row['windows'] if row else None for row in audio])
        show('Maior falha de áudio (blocos)',
             [row['longest_gap_blocks'] if row else None for row in audio], 0)
        show('Maior callback do mixer (ms)',
             [row['max_mixer_us'] / 1000 if row else None for row in audio])
    memory = [run.get('memory',{}) for run in runs]
    if any(memory):
        for field,title in [('min_dmem-free-extent_mb','Menor extensão direta livre (MB)'),
                            ('min_flexible-free_mb','Menor memória flexível livre (MB)'),
                            ('max_alloc-failures','Falhas de alocação de textura (cumulativas)'),
                            ('max_heap-refused','Recusas do heap direto (cumulativas)')]:
            show(title,[row.get(field) for row in memory],0)
    if any(row and 'submitted_per_real_10s' in row for row in audio):
        show('Áudio: frames produzidos por 10 s reais',
             [row.get('submitted_per_real_10s') if row else None for row in audio])
    for tag,r in zip('AB',runs):
        for change in r.get('startup_changes', []):
            print(f'{tag} · Configuração registrada no console diverge · {change}')
        for change in r.get('profile_changes_from_reference', []):
            print(f'{tag} · Perfil diverge do distribuído · {change}')
        print(f"{tag} · esperas nas janelas observadas (ms por segundo):")
        for role,w in sorted(r['waits'].items()):
            if w['reported_seconds']:
                top=sorted(w['sites'].items(),key=lambda item:-item[1])[:3]
                print(' ', role, ', '.join(f'{s} {ms/w["reported_seconds"]:.1f}' for s,ms in top))
        print(f"  Linhas de travada: {len(r['sampled_hitches'])}; de textura lenta: {len(r['slow_textures'])}; "
              f"de captura com instrumentação detalhada: {len(r['slow_captures'])}")
        worst = max(r['sampled_hitches'], key=lambda h: h['wall_ms'], default=None)
        if worst:
            print(f"  Maior travada registrada: quadro {worst['frame']} · {worst['wall_ms']} ms")
            for field, title in (('renderer_wait_ms','espera pelo renderizador'),
                                 ('guest_wait_ms','espera por threads do jogo'),
                                 ('last_recorder_ms','último quadro do gravador'),
                                 ('longest_kernel_wait_ms','maior espera no kernel')):
                if field in worst:
                    print(f"    {title}: {worst[field]:g} ms")
        slowest = max(r['slow_textures'], key=lambda t:t['wall_us'], default=None)
        if slowest:
            print(f"  Maior captura lenta registrada: formato {slowest.get('format','?')} · "
                  f"{slowest['wall_us']/1000:.1f} ms decorridos")
        for site,n in sorted(r['sampled_signals'].items(),key=lambda it:-it[1])[:3]:
            print(f'  Semáforo/thread/produtor {site}: {n} sinais registrados')


def diagnose(a):
    if a.top < 1 or a.first < 0 or (a.last is not None and a.last < a.first):
        raise ValueError("Limite ou faixa de quadros inválidos")
    if a.input.suffix.lower() == '.json':
        if a.first or a.last is not None:
            raise ValueError("O JSON já tem um recorte. Use o .log para escolher outra faixa")
        run = json.loads(a.input.read_text())
        if run.get('schema') != 1:
            raise ValueError("Versão de JSON incompatível")
    else:
        run = parse(a.input, a.first, a.last)
    events = sorted(run['sampled_hitches'], key=lambda h: (-h['wall_ms'], h['frame']))
    stalls = run.get('recorder_stalls', {})
    print(f"{run['build']} · {len(events)} travadas publicadas · {len(stalls)} eventos do gravador")
    print("Os tempos podem se sobrepor. Os contadores de cerca e imagem são globais.")
    print("Eventos de textura e semáforo usam a última apresentação observada.")
    probes = run.get('whole_log_probes')
    if probes:
        print("Sondas e sinais: sessão inteira; timestamps de emissão podem estar atrasados.")
        by_kind = Counter(row['kind'] for row in probes['events'])
        print("  Sondas por tipo:", dict(by_kind), "· descartes:", probes['probe_drops'])
        print("  Sinais:", len(probes['object_signals']), "· descartes:", probes['object_drops'])
        for row in sorted(probes['events'], key=lambda x: -int(x['duration_us']))[:a.top]:
            print(f"    {row['kind']} · {int(row['duration_us'])/1000:.1f} ms · tid {row.get('tid')} "
                  f"· t0 {row.get('t0_us')}us · escopo CPU {row.get('usage')}")
        for row in sorted(probes['object_signals'], key=lambda x: -int(x['wait-us']))[:a.top]:
            print(f"    Objeto {row.get('handle')} · espera {int(row['wait-us'])/1000:.1f} ms "
                  f"· {row.get('waiter')} <- {row.get('signaler')} · {row.get('op')}")
    waits = Counter()
    observations = {}
    for source, rows in [('textura',run['slow_captures']), ('semáforo',run['producer_events'])]:
        for row in rows:
            if 'last-present' in row:
                observations.setdefault(int(row['last-present']), []).append((source,row))
    for hitch in events:
        detail = hitch['detail']
        caller, obj = detail.get('caller'), detail.get('first')
        if caller and obj and hitch.get('longest_kernel_wait_ms',0) >= hitch['wall_ms'] / 2:
            waits[(caller,obj)] += 1
    for (caller,obj), count in waits.most_common(a.top):
        print(f"  Espera no kernel ≥ metade da travada · {caller} {obj} · {count} ocorrências publicadas")

    def ms(value):
        return 'n/d' if value is None or int(value) < 0 else f'{int(value)/1000:.2f} ms'

    def show_recorder(frame, row, label):
        print(f"  {label} #{frame} · total {ms(row['wall_us'])} · CPU {ms(row['cpu_us'])} · "
              f"limitador {ms(row['pacer_us'])} · cerca {ms(row['fence_us'])} · imagem {ms(row['image_us'])}"
              f" · eventos omitidos desde o anterior {row['skipped']}")
        if 'recipe-visits' in row:
            print(f"    Receitas examinadas {row['recipe-visits']} · varredura {ms(row.get('recipe-scan-us'))}"
                  f" · espera pela compilação {ms(row.get('pipeline-wait-us'))}")
        if row.get('pipeline-counts'):
            print(f"    Pipelines: memo={row.get('memo-hits')} map-hit={row.get('map-hits')} "
                  f"map-miss={row.get('map-misses')} wait={row.get('demand-waits')} "
                  f"sync-create={row.get('sync-creates')}")

    for h in events[:a.top]:
        frame, detail = h['frame'], h['detail']
        print(f"\nQuadro {frame} · {h['wall_ms']} ms")
        if 'prev3-us' in detail:
            print("  Três intervalos anteriores, do mais antigo ao mais recente:",
                  ' / '.join(ms(v) for v in detail['prev3-us'].split(',')))
        print(f"  CPU da thread de renderização do jogo: {ms(detail.get('guest-cpu-us'))}")
        for key, title in [('renderer_wait_ms','Espera pelo renderizador'),
                           ('guest_wait_ms','Espera por threads do jogo'),
                           ('longest_kernel_wait_ms','Maior espera no kernel')]:
            if key in h:
                print(f"  {title}: {h[key]:g} ms")
        if detail.get('caller'):
            print(f"  Chamador guest {detail['caller']} · primeiro objeto {detail.get('first','n/d')}")
        for key in ('poll-us','queue-full-us','capture-lock-us','queue-lock-us','texture-reply-us'):
            if key in detail and int(detail[key]) > 0:
                print(f"  {key}: {ms(detail[key])}")
        last = detail.get('recorder-frame')
        if last == '-1':
            print("  Nenhum quadro concluído pelo gravador na leitura")
        elif 'last_recorder_ms' in h:
            print(f"  Último quadro concluído pelo gravador: {last or 'ID indisponível'} · "
                  f"{h['last_recorder_ms']:g} ms descontando o limitador")
        if last in stalls and last != str(frame):
            show_recorder(last,stalls[last],'Último concluído')
        if str(frame) in stalls:
            show_recorder(frame,stalls[str(frame)],'Gravação do próprio quadro')
        audio = h.get('audio_context')
        if audio:
            print(f"  Áudio na janela de {audio['seconds']:.1f} s até {audio['end']} · "
                  f"{audio['gaps']} falhas · {audio['silent_blocks']} blocos de silêncio · "
                  f"pico do mixer {ms(audio['max_mixer_us'])}")
        for observed in (frame - 1, frame):
            for source, row in observations.get(observed, []):
                if source == 'textura':
                    print(f"  Textura {row.get('handle','?')} · última apresentação {observed} · "
                          f"formato {row.get('format','?')} · total {ms(row.get('wall-us'))} · "
                          f"lock {ms(row.get('texture-lock-wait-us'))} · CPU conversão {ms(row.get('convert-cpu-us'))}")
                    if 'publish-us' in row:
                        print(f"    Hash e identificação de fonte {ms(row.get('hash-font-us'))} · "
                              f"publicação {ms(row.get('publish-us'))} · limpeza {ms(row.get('cleanup-us'))}")
                else:
                    print(f"  Sinal {row.get('handle','?')} · última apresentação {observed} · "
                          f"produtor {row.get('producer-site','?')} · espera anterior {ms(row.get('wait-us'))} · "
                          f"CPU desde a espera {ms(row.get('producer-cpu-since-wait-us'))}")
    if stalls:
        print("\nMaiores tempos do gravador na faixa:")
        for frame, row in sorted(stalls.items(),key=lambda item:-item[1]['wall_us'])[:a.top]:
            show_recorder(frame,row,'Gravador')
    if run.get('signal_drops_whole_log'):
        print(f"Sinais descartados durante o log inteiro: {run['signal_drops_whole_log']}")


def fetch(a):
    if any(ch in a.remote for ch in '\r\n') or not a.remote.lower().endswith('.log'):
        raise ValueError('Indique o caminho FTP de um arquivo .log')
    import io
    buf = io.BytesIO()
    with ftplib.FTP() as ftp:
        ftp.connect(a.host, a.port, timeout=30)
        ftp.login(a.user, getpass.getpass() if a.user != 'anonymous' else '')
        ftp.retrbinary('RETR ' + a.remote, buf.write)
    write_new(a.output, buf.getvalue())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='cmd',required=True)
    p=sub.add_parser('import'); p.add_argument('log',type=Path); p.add_argument('--session')
    p.add_argument('--from-frame',dest='first',type=int,default=0); p.add_argument('--to-frame',dest='last',type=int)
    p.add_argument('--route'); p.add_argument('--cache',choices=['warm','cold','unknown'],default='unknown')
    p.add_argument('--profile',type=Path); p.add_argument('--results',type=Path,default=ROOT/'results')
    p.add_argument('--builds',type=Path,default=ROOT/'builds'); p.set_defaults(run=import_session)
    p=sub.add_parser('compare'); p.add_argument('a',type=Path); p.add_argument('b',type=Path); p.set_defaults(run=compare)
    p=sub.add_parser('diagnose', help='Investigar travadas publicadas e trabalhos do gravador')
    p.add_argument('input',type=Path); p.add_argument('--top',type=int,default=5)
    p.add_argument('--from-frame',dest='first',type=int,default=0); p.add_argument('--to-frame',dest='last',type=int)
    p.set_defaults(run=diagnose)
    p=sub.add_parser('fetch'); p.add_argument('host'); p.add_argument('remote'); p.add_argument('output',type=Path)
    p.add_argument('--port',type=int,default=21); p.add_argument('--user',default='anonymous'); p.set_defaults(run=fetch)
    args=parser.parse_args()
    try:
        args.run(args)
    except (ValueError, KeyError, OSError, ftplib.Error) as exc:
        parser.exit(1,f'Erro: {exc}\n')


if __name__ == '__main__':
    main()
