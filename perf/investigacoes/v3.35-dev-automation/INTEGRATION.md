# Slim v3.35 — development automation
Built on v3.34 structural, not claimed to be a performance improvement. No changes to the graphics, population, audio tuning, driver or streaming configuration. Relative runtime log paths are now resolved under /data/LibertyRecomp/logs.
 
## Runtime
- Existing checked Sony local-player snapshot supplies the frontend and gameplay-control candidate flag, position, vehicle, wanted level and episode. No new guest pointer reads from the diagnostics thread. The automatic measurement requires 5 s of fresh candidate state, stops on an explicit frontend/unknown candidate observation or at 185 s, and re-arms. A stale poll during a freeze does not by itself stop the benchmark. L3+R3 remains available.
- Only 185 s automatic segments are the default, to clear the 180 s sustained gate even with elapsed-time rounding. Shorter segments and incomplete sessions are retained, not interpreted as sustained passes.
- The existing producer-ring measures real frames. Display presents are reported separately. Top five >=100ms frames use the same validated history window. Route samples at ~2 s while candidate/running provide spatial comparison, not automatic steering.
- Optional bounded local diagnostic mailbox under /data/LibertyRecomp: dev-status.txt and dev-command.txt. Session ID plus monotonic request ID, strict allowed commands start, stop, auto-on, auto-off, profile 20–60s, mark and status. Acknowledgement required. No arbitrary cvar writes or shell commands. Default sampler stays off; remote profiles intentionally perturb performance and should be analyzed separately.
- Status heartbeat ~30s; remote command check ~1s. No remote network service in runtime. FTP is through the existing restricted reverse SSH SOCKS tunnel (127.0.0.1:32122).

## Host
- perf/dev_manager.py: deploy/config/check/logs/analyze; scans primary, title-specific and legacy log dirs.
- perf/dev_evidence.py: identity, status, command, videos, crashes, sample, correlate, align, route-compare, report, sync. Sync is on demand or opt-in watch >=60 seconds; no persistent background watcher required. Video sampling uses temporary localhost HTTP byte-range proxy/FTP REST and FFmpeg, max 96 MiB transferred per invocation, no full video download requirement. Only GTA-specific video directory is scanned. Crash inventory limits automatic small artifact collection to 4 MiB each and never downloads large core dumps.
- Coordinates are compared by discrete Frechet distance, not automatic driving, and traffic/time/weather are not guaranteed identical. Temperature not sampled: SDK does not provide a confirmed safe in-game API and public reports describe privilege crashes. See https://github.com/hudsonbrendon/ps4-mqtt-plugin (roadmap).
- Existing PS4 logs may span different builds and clocks. Align overlays using recognized producer frame fields, not texture counts or render serials. Known v3.34 video anchors 15:1602,60:2257,120:2969 align around log clock 2026-12-09T23:23:46.220 with max residual 1.324s (nearest log samples, not exact video sync).

## Validation
Ninja 4/4, exit 0; packaging validated 29 game-free entries, exit 0. 61 Python unit tests passed; C++ controller/allowlist/top-5/route publication test compiled with clang++-19 -march=btver2 -mno-avx -fsanitize=address,undefined, 100000 position publications passed. Host reports parsed actual PS4 logs. No hardware validation of the new runtime yet. v3.34 original PKG and TOML SHA256 unchanged. Only one new PKG and one TOML.
