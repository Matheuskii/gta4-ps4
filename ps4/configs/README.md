# Console config

`native.toml` is the config in use with build CX (2026-11-04): it goes to the
console at `/data/LibertyRecomp/native.toml`. Draw distance and densities are at
0.5 (0.6/0.75 looks fuller for 1-2 FPS less); the sun shadow map is redrawn every
second frame. `ps4/HANDOFF-2026-11-02.md` has the history of every setting.

## PS4 Slim

The experimental [Slim profile](slim/native.toml) uses a base draw-distance
scale of 0.45 and lets the dynamic controller reduce it to 0.80 of that value
under sustained load. This differs from the fixed-distance visual reference
profile below; distant detail may pop, and lower values can break dynamic
shadows. Ambient traffic, parked cars and pedestrians use a
density of 0.35. The sun shadow map updates every frame at stock range, with
two cascades and small indexed casters culled. For a shadow-only comparison,
keep the character stationary and pan across the same wall in both runs.

Close the game, back up your current `/data/LibertyRecomp/native.toml`, copy
`slim/native.toml` to that same path and relaunch. To compare profiles, drive
the same route from the docks to Roman's apartment in each run and check
the on-screen FPS and audio dropouts. Restore your backup and restart to switch
back. Console performance with this profile still needs to be measured. On the
current PS4 build, the main log is under `/data/LibertyRecomp/logs/` as
`Liberty Recompiled_NNN.log`; the startup record now prints its target and
rotation settings. Earlier builds placed it under `/data/Liberty Recompiled/logs/`.
Keep `log_level = "warn"`: `info` produced hundreds of frame-pacer lines per
second on older builds. The Slim profile retains larger log files instead and
rate-limits repeated stale-page warnings while preserving sampled counts.

The PS4 executable has conservative defaults when the external config is absent.
Our Slim integration uses the new SSBO detiler explicitly; the built-in default
remains CPU for recovery. Mixer helpers are opt-in and use a separate profile.

## Combined v3.14 candidate

The candidate in `out/slim-v3.14-integration/native.toml` preserves 30 FPS,
fixed original draw distance (1.0), stock streaming and the new SSBO compute
detiler. This is a visual-correctness reference, not a measured FPS preset.
It differs from the older canonical Slim distance preset above. The mixer
helpers are off in the primary candidate; the `testes/mixer-helpers` profile
opts into the upstream mask 0x16, no reserved audio core, priority 610 and 32
audio frames. The `testes/cpu-detile` profile changes only the detile path and
log filename relative to the primary candidate. Do not deploy candidate TOMLs
with an older PKG; the matching combined executable must first be linked and
validated.

## Development automation (v3.35)

Use `slim/dev-automation.toml` for automatic benchmark segments and route
telemetry. It retains the v3.34 performance settings; it is not a claim of
improved FPS. Remote diagnostic control is disabled in the checked-in profile
and requires explicit opt-in. See [the tooling guide](../../perf/README.md).
