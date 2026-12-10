# PS4 Slim performance and development tools

The Slim port is experimental. Compare real producer frames rather than display presents. A 30 FPS display cadence can include repeated images. The goal is sustained 20 FPS with continuous audio before targeting 30 FPS, without reducing the established visual reference.

## Requirements and workflow

Python 3.11+; the deployment and log tools use only the standard library. FFmpeg is optional for video sampling. Use your own Xbox 360 game data. Never put game files, installed packages, personal recordings, console credentials or crash dumps in Git.

Build and validate an Orbis package using [the PS4 instructions](../ps4/BUILD.md). Store a build in `out/<build-name>/` with `GTA4.pkg`, `native.toml` and `SHA256SUMS`. Keep the matching symbolized ELF outside Git. The build manifests in `builds/` record historical hashes; paths describe the original build host and may require adjustment.

On a private network that reaches the console, set `LIBERTY_PS4_HOST` to your console's IPv4 address. Alternatively store a JSON object with `host` and `proxy` in `~/.local/state/liberty-dev-manager/connection.json` (or the directory selected by `LIBERTY_STATE`). Do not expose GoldHEN FTP on the internet.

```sh
export LIBERTY_PS4_HOST=192.168.0.42  # example only
python3 perf/dev_manager.py --direct check
python3 perf/dev_manager.py list
python3 perf/dev_manager.py --direct deploy slim-v3.35-dev-automation
python3 perf/dev_evidence.py --direct sync --session baseline
```

For a remote development host, omit `--direct` and use a private reverse SSH dynamic forward bound to loopback. From a trusted LAN computer, for example:

```sh
ssh -N -T -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 \
  -o 'PermitRemoteOpen=192.168.0.42:*' -R 127.0.0.1:32122 user@development-host
```

Replace the example address and SSH destination. The manager routes both FTP control and passive data through this SOCKS5 listener and ignores the server-supplied PASV address. The SSH client must support reverse dynamic forwarding and PermitRemoteOpen. Keep the tunnel private. No public port is required.

Deploy verifies the build hashes, transfers through a temporary remote filename, verifies size where supported and updates TOML with a backup. Install the package manually with GoldHEN after transfer. Restore only configuration with `backups` and `restore <backup-id>`. Never assume equal package sizes establish build identity.

## Benchmarks and remote diagnostics

The v3.35 runtime introduces optional automatic segments after five seconds of eligible gameplay. The default segment is 185 seconds; menus or explicit ineligible state end it. Stale input during a freeze does not exclude the freeze. Manual L3+R3 remains available. Producer history loss invalidates sustained acceptance. Keep diagnostic sampling off for comparative performance sessions.

The developer profile is `ps4/configs/slim/dev-automation.toml`. Remote commands are opt-in: set `ps4_dev_remote_control = true` before boot only on a trusted console. Commands are session-bound and allowlisted; there is no shell execution.

```sh
python3 perf/dev_evidence.py --direct status
python3 perf/dev_evidence.py --direct command mark
python3 perf/dev_evidence.py --direct command profile 30
python3 perf/dev_evidence.py --direct sync --session test-01
python3 perf/dev_evidence.py report test-01
```

A request must be acknowledged by the running game. Profiling intentionally perturbs performance and must be evaluated separately. Use `sync --watch 60` only while explicitly collecting; stop with Ctrl+C. The ordinary workflow uses on-demand sync.

The video inventory is restricted to the GTA title capture directory; `sample 15 60 120` extracts selected stills through byte-range reads in temporary storage. Set `LIBERTY_FFMPEG` to a suitable executable if FFmpeg is not on PATH. Use `align <log> 15:1602 60:2257` with actual overlay frame numbers to estimate video/log alignment. Nearest timestamp is not exact frame synchronization. `route-compare` compares sampled coordinates, not traffic, weather, mission state or exact input. No automatic driving or temperature telemetry is implemented. Crash collection is bounded and does not decode proprietary core dumps.

## Offline analysis and symbolization

```sh
python3 perf/ps4.py import session.log --session street-01 --from-frame 1800 --to-frame 7200
python3 perf/ps4.py diagnose session.log --from-frame 1800 --to-frame 7200 --top 5
python3 perf/ps4.py compare perf/results/slim-v3.7/log016-rua.json perf/results/slim-v3.8-diag/log018-rua.json
python3 perf/critical_path.py session.log
python3 perf/sustained.py session.log --target 20 --minimum-seconds 180
python3 perf/radv.py driver.log
python3 -m unittest discover -s perf -p 'test*.py'
```

Use the matching ELF for symbolization; verify its hash against the build manifest. See `python3 perf/symbols.py --help` for manifest and ranking options. Record route, save, cache state, effective TOML, build marker, and frame interval. For ordinary frames, CPU time is not equivalent to wall time. CPU, renderer and guest waits can overlap. Audio windows are real-time intervals; separate silence, output callback and mix CPU cost. Host microbenchmarks do not establish PS4 FPS.

The [experiment log](experimentos.md) records accepted, rejected and unverified changes. Keep original recordings and raw logs outside the repository; publish only reviewed derived metrics.
