# PS4 Slim experiment log

Development checkpoints, not a release changelog. Host tests demonstrate specific invariants, not hardware throughput. Historical routes, cache states and instrumentation differ; do not treat these observations as controlled A/B results.

| Checkpoint | Work and evidence |
|---|---|
| v3.6–v3.8 | At frames 1800–7200, v3.6 and v3.7 produced 17.94 and 18.00 FPS; legacy samples over 100 ms rose from 135 to 234 of 4864. v3.8-diag produced 18.97 FPS and 125/4864 in a different session. Added guest wait and recorder correlation. |
| v3.9–v3.10 | Texture row-copy, vertex preparation, source identity and publication diagnostics; audio work. Host row-copy checks passed. Not a controlled hardware gain. |
| v3.11–v3.13 | Pacing, bounded speculative pipelines, audio FIFO, allocator and wait fixes; reference profile restored fixed draw distance 1.0, stock streaming and 30 FPS cap. Investigated missing geometry, phone artifacts and texture stalls. |
| v3.14–v3.15 | Integrated selected changes from ronansonir-a11y, CaptainTuckerRvB and Intar1990-cell; SSBO detiling, audio DSP, mixer helpers, native CRT, read cache and synchronization changes. Reverb disabled after divergent tests. v3.15 remains the strongest early visual reference, not a stable 20 FPS build. |
| v3.16–v3.19 | Ring-aware constants, preventive memory pressure, indexed bindings, image allocation and RADV VA lifetime/guard patches. Physical tests showed lower throughput in several sessions. Retain lifetime safety; do not assume pressure policy is an optimization. |
| v3.20–v3.22 | Prepared bindings, stream memo, exact identity, dense/sorted RADV live maps, endian SIMD, constant cache and snapshot pooling. Disable ineffective prewarm and vertex batching. MDI and parallel depth remain experimental; no production PGO profile. |
| Selective codegen and combined experiments | Direct same-translation-unit calls, reduced diagnostic overhead, additional wait/renderer changes. Combined candidate regressed on hardware; rolled back to v3.22. Preserve rejected hypotheses and avoid blindly re-enabling them. |
| v3.23 | Orbis XMA raw-frame MDCT initialization limited to reachable transform sizes. Host 16,384 transforms and 768 synthetic frames matched; median initialization/free time fell by 75.25%. No standalone hardware gain established. |
| v3.24–v3.30 | Stage/role audio diagnostics, exact SSE peak limiter, sparse XMA kick and batched decoder retirement. Host 80k limiter windows, 1M masks and 108,414 modeled retirements checked. Async XMA and divergent reverb not enabled. |
| v3.31–v3.32 | Producer/display accounting and optional mixer/callback core isolation. No standalone physical validation. |
| v3.33 | Exact same-version constant prefix reuse within segment lifetime; 200k synthetic uploads checked. Reuse mode must not overwrite live storage. |
| v3.34 | Backport XMA loop ABI correction; MDCT, peak, sparse kick and retire batching; prepared indexed binding fast path, 64 MiB pressure cache, prefix reuse. Console result below; no aggregate FPS improvement. |
| v3.35 | Development automation only: automatic benchmark segments, scene and route telemetry, bounded diagnostic mailbox, video/log tools. Runtime hardware acceptance pending. |

## Hardware evidence

| Metric | v3.15 | v3.18 CPU profile | Audio Lab control | v3.34 |
|---|---:|---:|---:|---:|
| Producer FPS | 15.59 | 14.51 | 14.92 | 14.70 (partial) |
| Recorder CPU / ordinary frame (ms) | 43.57 | 53.26 | 57.78 | 61.38 |
| Mixer CPU / submitted block (ms) | 4.97 | 5.09 | 5.23 | 3.05 (mixed scene states) |
| Audio silence / session | 12.2% | 17.0% | 24.6% | 10.6% (partial) |

The v3.34 benchmark was not formally stopped; its last progress report covers 1293 seconds. Full-window summaries include the tail of the log, so denominators differ. Audio CPU cost varied substantially: approximately 4.97 ms/block in the first three minutes, 1.47–1.86 ms/block from minutes 3–15, then 5.07–5.20 ms/block. Gameplay versus menu state was not recorded, so do not infer a mixer speedup from the session mean. In v3.34, 90.99% of sampled frames exceeded 50 ms and 4.20% exceeded 100 ms. The comparison control had 81.88% and 5.27%, respectively. The largest free direct-memory extent reached 21 MiB; the allocation failure counter reached six. Prefix reuse recorded 3.71 million opportunities and 1.74 GB of logical bytes avoided in the analyzed interval, not measured DRAM traffic.

Prioritize recorder and guest CPU work, sustained audio production, and memory lifetime/pressure. A 20 FPS target has a 50 ms frame budget; 30 FPS has 33.33 ms. Do not infer GPU utilization from zero recorded fence wait. Use the sustained gate and compare routes under similar conditions.

## Attribution and research

Selected integrations retain upstream notices and are based on:

- [ronansonir-a11y/gta4-ps4](https://github.com/ronansonir-a11y/gta4-ps4), revision `9a60fa56cf4f8505415531f8514378a750000c9a` (SSBO detiling, render/addressing and audio work).
- [CaptainTuckerRvB/gta4-ps4](https://github.com/CaptainTuckerRvB/gta4-ps4), revision `d0780fbba82605753fba0bba82d197c9d9c52675` (mixer helpers and XMA changes).
- Intar1990-cell, revision `e8012d81` (native CRT, read cache, biquad and synchronization).
- [ReXGlue](https://github.com/rexglue/rexglue-sdk), XMA loop-data ABI correction from PR #707 / `c170d3f`.
- [Xbox360 Native Ports](https://github.com/CrownParkComputing/Xbox360-Native-Ports) and [MGR-PS4](https://github.com/iHaiDeeZ/MGR-PS4), research references. Results from other engines and platforms are not PS4 GTA IV measurements.

Record new experiments with build identifier, package/configuration hash, route and cache state, measured interval, hypothesis, evidence, and decision. Keep diagnostic and normal gameplay results separate. Full local working notes and raw evidence are intentionally outside the public checkpoint.
