# SUPREMO — PS4 Slim consolidated candidate

Base: v3.22 CPU and all cumulative fixes through v3.15–v3.22, not a fresh port. Goal: >=20 sustained produced FPS on busy avenues while retaining v3.15 settings. Release candidate, not a proven performance milestone.

## New compiled changes
- Recorder split: dormant diagnostics use an atomic active-frame gate before accessing emulated TLS; disabled frames avoid TSC setup. Default vertex batching false and prewarm zero (the v3.22 main profile already disabled these).
- MGR-inspired selective direct calls: 75 static call sites across generated units 73 (34), 74 (3), 5 (38), selected using the existing guest symbol order. Each target is defined in the same TU and the v3.22 ELF proves its weak alias names the same strong implementation; each call has a hot caller or callee. No hooks, dispatch table, guest LR, volatile loads, MMIO or register allocation rules modified. The final linked ELF independently proves all optimized aliases still match. Source hashes and target counts in DIRECT_CALLS.json. This enables optimization/inlining but is not a measured speedup.
- gdsistemas-web 4c7b40d9: routine SDL event formatting/logging compiled out; actual processing, GNM heartbeat and errors preserved. Semaphore tracing already guarded in the local runtime.
- Read statistics disabled in main, preserving the 64 MiB cache. TimedPread reads the clock only when statistics are enabled.
- Kauanbraga fe2b7855: optional direct index state omission ported with stricter capture/replay/trace exclusion. Default off: worker pipeline state / replay equivalence not established on console. Independent direct-index-audit profile.
- BenFreedomWalker 04bb5d26 scratch reuse and Kauan PS9/stencil/phone gates were already present; no duplicate implementation.
- Prior RADV lifetime/live-map/VA retry, SSBO detile, immutable 2 MiB constants, SIMD/CRT, audio, pipeline persistence, and all other v3.22 mechanisms retained.

## Research choices
MGR frame_traffic explicitly warns of stale-stack-content regressions from eliding saves; no blanket elision of guest LR/nonvolatile/back-chain saves. pch_no_volatile risks hoisting guest polls; not enabled. flush-mode dataflow and loop/leaf-local transformations need separate correctness validation for this ReXGlue revision. Pinyon instruction reductions on a different platform do not establish PS4 FPS. GoW Ascension runtime PGO is a promising reference, but the current toolchain is actually Clang 19.1.7 (/usr/local/bin/clang++ -> clang++-19), not Clang 18 as previously recorded; use matching LLVM19. No genuine guest profile collected, no PGO in this PKG. Full independent Vulkan pass recording and broad state transport refactor remain incomplete. Do not claim experimental MDI or parallel paths as main gains; GFX6/7 restrictions remain.

## Validation
- 34 Python host tests, including selective direct calls; both Orbis incremental builds exit 0 (7/7 then 4/4). Final symbol/manifest checks passed.
- Package stage matches EBOOT; 29 game-free entries. PkgTool validates 28 checks [OK], zero [FAIL]. PKG 150405120 bytes (144 MiB); SHA256 in SHA256SUMS.
- v3.15 and v3.22 published PKG/TOML checksums unchanged. Shared profile values v3.15 -> SUPREMO differ only by log_file, texture full audit, recorder stall split, read stats. Visual equivalence still requires actual console test.
- Main cap 30, host cap 30, distance 1.0 fixed, shadows every frame, original reflections, FXAA, stock streaming. Population settings unchanged. No new display-FPS or frame generation trick.
- ELF archive: /workspaces/ps4-work/slim-supremo/package-final/gta4.elf. Build logs, source backups and manifest retained. Staging and redundant rebuildable intermediates temporarily in /tmp/gta4-supremo due to disk constraint; package and ELF are persistent under /workspaces. No commit/push.

## Install and benchmark
Install GTA4.pkg; replace /data/LibertyRecomp/native.toml with the main native.toml (do not use test subfolders on first run). Keep existing game data and shader cache. Load same save, warm cache, drive same busy avenue, start and stop benchmark L3+R3 (>=210 seconds), repeat 3 times. Logs: /data/LibertyRecomp/logs/teste-supremo.log; keep relevant RADV/crash logs and video. Run python3 perf/sustained.py LOG --target 20 --minimum-seconds 180. Only consider 20 FPS reached after three controlled passing sessions plus visual verification. Additional independent TOMLs for diagnosis; do not combine. No console connected to Codespace; FPS and actual image quality unverified.
