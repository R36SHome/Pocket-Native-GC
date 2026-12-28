# Pocket Native GC v0.0.11-dev8 — GX Draw Submission Optimization

Experimental GameCube runtime compatibility diagnostic for R36S / ArcherOS.
Not a playable port; no game files are distributed. Upstream:
[gekko-recomp](https://github.com/Producdevity/gekko-recomp) and Starlet
(GPL-3.0), pinned by upstream.lock and its submodules.

## Results from v0.0.3 on the handheld

SDL Wayland and GLES 3.2 on Mali-G31 delivered a 640x480 drawable and a green
clear/readback probe. Audio and controller response were reported. The
runtime logged two display copies, one GX draw, two swaps and ~60 VI fields/s;
no additional copies arrived over the 120-second run. The two captured
images were identical. The profiler collected 65,536 samples; addresses
alone cannot establish which guest functions are responsible.

## v0.0.4 changes

The default GPU-resident mode retains the direct GLES rendering path,
synchronous first-use shaders, cache, audio, saves and controls. Once per
60 VI fields it synchronously samples the current XFB RAM span, records
a fingerprint (not image bytes), and forces a presentation even when the
address/copy serial is unchanged. This measures the presentation path
independently of whether new GX commands arrive; forced swaps are **not** new
guest frames. A stable RAM hash does not imply a stable GPU-resident XFB.

The runtime logs bytes gathered by the CPU FIFO, linked/unlinked bytes,
backend-decoded bytes, pending/queued work, CP pointers/control, PE token
and status, deferred interrupts, draw completions and texture/display copies.

The optional RAM XFB comparison materializes EFB display copies into
canonical YUYV guest RAM with synchronous GPU readback and uploads that RAM
through the existing GLES presentation shader, bypassing the resident XFB
texture. It automatically runs GX on the guest thread to prevent concurrent
guest writes during a synchronous readback. This is a **diagnostic**, not a
software renderer; readbacks and forced presentation can reduce performance.

## v0.0.5 changes

On the v0.0.4 handheld run the drawable was 640x480, GLES clear/readback
passed, and 7,867,456 CPU FIFO bytes were gathered. 7,726,176 were
recorded while unlinked; only one draw and two display copies reached the
backend. The CP control was 0x0001 (read enabled, link disabled), with
empty backend queues. This is evidence for investigating split FIFOs,
not proof that every unlinked byte should be submitted: display lists
and other CPU-side recordings must remain in RAM until referenced.

The public upstream revision fbe643b used as a reference also gates
the direct gather-to-backend path on CP read + link enable; its
package-specific changes are unknown. We retain the current pin.

The default recovery consumes the CP's **programmed** RAM ring when
read is enabled and link is disabled. It checks ring bounds, 32-byte
alignment, RAM range and distance/pointer consistency, wraps at the
end, advances the read pointer and subtracts consumed bytes. The linked
fast path remains unchanged. It drains outstanding work before active
CP control changes and reports transitions, ring registers, recovered
bytes and rejected distances. Invalid states are not guessed or replayed.
No CP interrupts are fabricated. PE event handling is unchanged.
This is an experimental incremental model, not full CP cycle emulation.

The synthetic probe uses only invented bytes and verifies disabled read,
wrap, no duplicate, invalid distance, unlinked recording and a linked
burst. The existing GLES/XFB smoke test remains. The existing shader
cache is preserved; no shader lists or game-specific native hooks from
other ports are copied.

## v0.0.6 changes

The v0.0.5 handheld run gathered 9,107,808 bytes, 8,941,568 unlinked;
it decoded only 166,240 bytes and produced one draw and two copies.
The split FIFO recovery consumed zero bytes. CP logs showed alternating
rings, each programmed with nonzero CP distance while read was disabled
and link enabled (0x0014). Enabling read (0x0015) left recorded commands
in RAM; subsequent direct gather writes advanced read/write and zeroed
the distance. This explains why unlinked-only recovery missed that case.

Replay now honors valid programmed distance when switching to linked
read-enabled mode, before a live linked burst may update CP pointers,
and at normal flushes. The existing RAM range, alignment, distance and
wrap safeguards apply; already submitted bytes are not replayed. Recovered
linked and split bytes are reported separately. The synthetic FIFO probe
adds a second ring filled with disabled CPU gather writes, enabling link
then read before a new direct burst, and verifies exact order and counts.
This is still an experimental CP model and is not a guarantee of a
visible game frame. The previous behavior remains selectable.

## v0.0.7 changes

On the handheld v0.0.6 aborted (exit 134) when enabling linked read
with 896 bytes programmed in a range apparently already submitted via
the direct linked path. The backend rejected an unsupported GX opcode.
Duplicate or partial-stream replay is the leading explanation, not yet
confirmed on hardware. A valid address/distance does not prove the
bytes are new.

The guard marks each latest 32-byte CPU gather write in MEM1 as recorded
or submitted, with a content fingerprint. It replays only recorded data
whose fingerprint still matches, skips a verified already-submitted
prefix, and rejects unknown, changed, or non-prefix duplicate ranges.
Tracking uses roughly 6 MiB lazily allocated in the runtime. MEM2 or
other untracked ranges are conservatively rejected. This is not a
complete RAM-write provenance model; equal-content overwrites outside
the gather path are not distinguishable by fingerprint. The old modes
remain selectable via no-link-replay.flag and legacy-fifo.flag.

The expanded synthetic probe tests stale submitted suffix, mixed
submitted/new data across wrap and rejection after RAM mutation.
All tests use invented data; game-specific assets are not included.

## v0.0.8 changes

Reference: v0.0.7 commit 2791b246c6298fb87449660c68832b8fb00e8475.
The user confirmed gameplay, audio and movement on the handheld, with
a clean exit. The log showed 50,002,464 linked bytes recovered, 896
duplicate bytes skipped, zero rejected ranges, and 220,577 draws.
Heavy intervals measured 13–15 FPS (43.1 ms guest, 20.8 ms GX and
21.3 ms GL per frame in one interval); light screens reached 59.9 FPS.
A 30-shader compile burst took 5.629 seconds.

Default performance changes:
- Read static CP configuration without draining the worker; still
  synchronize status and read/write progress. Only read/link routing
  changes drain or replay. Keep validated burst provenance, but reuse
  fingerprints rather than calculating them twice.
- Use the **local** Starlet programs.list and binary shader cache to
  prebuild known missing shaders before gameplay. Startup workers stop
  after preparation (90-second planning budget, plus finishing an
  in-flight compile). Unknown shaders still compile synchronously:
  no intentional skipping of draws. If shared EGL is unavailable,
  fall back to synchronous first-use. Existing cache is preserved.
- Sample XFB fingerprints every 300 fields, no routine forced swaps,
  and capture every 1800 fields. Keep actual framebuffer resolution,
  shading quality, texture semantics, all FIFO ordering safeguards,
  GLES renderer, controls and audio unchanged.
- Report avoided CP drains, configuration reads, replay rehashes,
  and per-interval shader binary cache hits/misses/rejections/stores.
- Extend the diagnostic to 240 seconds after startup (600-second
  external watchdog) so there is time for a gameplay measurement.
  START+SELECT still exits early.

The baseline-perf flag selects v0.0.7 performance behavior, including
old CP synchronization, duplicate fingerprint rehashing,
no startup preparation, and frequent captures/fingerprints. Both
modes use the same 240-second gameplay window for A/B. The new synthetic
test checks CP configuration is side-effect free but status still
synchronizes, and startup builder shutdown. CI does not measure real
Mali performance or promise 30 FPS.

## v0.0.9 changes

The v0.0.8 handheld run remained near 14–16 FPS in heavy scenes
(35.8–45.7 ms guest CPU and ~21 ms each GX/GL per frame).
59 known shader programs were cached at boot; 21 newly encountered
shaders caused a 4.466-second stall later. The data does not establish
a meaningful FPS improvement. The runtime and GL command load need
separate measurement from internal pixel fill.

- Tune compiled C/C++ runtime and libraries for Cortex-A35 with
  -mtune=cortex-a35; do not change the target ISA or guest translation.
- Keep full EFB resolution by default. Optional half-efb.flag selects
  Starlet's existing half-size internal EFB in fast shading, preserving
  native coordinate/copy sizes and the 640x480 output. This can reduce
  image quality or affect EFB readbacks and is strictly a comparison.
- Record CPU/GPU governors, current/minimum/maximum clocks and thermal
  sensors in logs/hardware.log at start, every 5 seconds and on exit.
- Optional stock-performance.flag selects only system-advertised
  performance governors for writable CPU/GPU paths and restores their
  previous values on normal exit or handled signals. No sudo, no
  frequency limit changes, no thermal overrides. A hard power loss or
  SIGKILL cannot execute cleanup. Monitor temperature; opt-in only.
- Optional profile-gameplay.flag samples the guest after 90 seconds
  (override with integer seconds in profile-start.txt), with the
  existing bounded sampler. Let the time-limited run end for the report.

CI builds the tuned ARM64 binaries, runs existing synthetic tests and
checks the half EFB synthetic XFB path. It does not establish a
performance gain on the actual R36S.

## Install / retest

Extract the ARM64 artifact into the existing ports directory. Keep your own
`Resident Evil Zero Disc1.iso`, saves and cache in `pocket-native-gc`.
Replace launcher and binaries. Remove `headless.flag`, `profile.flag` and
other comparison flags for the first v0.0.9 default run. Launch from Ports,
allow the 240-second diagnostic to finish, then send `logs/runtime.log`.
The captures are stored locally in a new subdirectory of `logs/captures`.
A 600-second external watchdog covers stalls before retraces.

Comparison modes: create one empty flag in the port directory, remove it
before the next comparison.

| Flag | Mode |
| --- | --- |
| half-efb.flag | Optional lower internal EFB resolution, same output resolution. |
| stock-performance.flag | Opt-in stock governor comparison; restored on exit. |
| profile-gameplay.flag | Collect a guest profile starting at 90 seconds. |
| baseline-perf.flag | Restore v0.0.7 synchronization, startup and diagnostic cadence for A/B. |
| no-shader-prebuild.flag | Skip startup shader preparation only. |
| capture.flag | Capture every 600 fields rather than 1800. |
| no-link-replay.flag | Compare v0.0.5-style split-only recovery. |
| legacy-fifo.flag | Disable split FIFO recovery for a v0.0.4-style comparison. |
| fifo-probe.flag | Synthetic FIFO test without guest boot. |
| force-present.flag | Force a presentation every 2 fields instead of every 60. |
| xfb-ram.flag | Synchronous YUYV display-copy readback and RAM presentation (GX inline, force every 2 fields). |
| gx-inline.flag | GX decoding on the guest thread. |
| gl-inline.flag | GLES calls on the GX owner rather than GL submission thread. Both inline flags enable single-thread graphics. |
| gx-eager.flag | Submit GX gather bursts earlier using upstream's eager FIFO mode. |
| copy-sync.flag | Use upstream's synchronous texture copies. |
| sync-live.flag | Compare live EFB reads rather than token snapshots. |
| profile.flag | Sample guest execution from 5 seconds. |
| async-shaders.flag | Compare background shader compilation. |
| windowed.flag | Compare non-fullscreen SDL behavior. |
| display-probe.flag | SDL/GLES clear/readback without guest boot. |
| xfb-probe.flag | Synthetic XFB copy, RAM mutation and forced presentation without guest boot. |
| headless.flag | Previous CPU/runtime diagnostic. |

START+SELECT still requests a clean exit. Keep game files local.

## Validation

CI builds ARM64, runs upstream CTest, a synthetic FIFO test and a synthetic SDL/GLES test under
Xvfb/Mesa: initial clear/readback, GPU EFB-to-RAM copy, duplicate presentation
suppression, forced upload after a RAM change and pixel readback. No disc is
required in CI. Actual Wayland, LibMali/Panfrost, audio, controls, guest
progression and performance must be tested separately on the handheld.
No GPU system libraries are bundled.

Local ISO inventory: `python tools/inspect_iso.py "Resident Evil Zero Disc1.iso"`.


## v0.0.10 — Performance Control Center

Generic in-game GLES overlay, no changes to guest assets/code or FIFO recovery.
SELECT+L1 (keyboard F1) opens/closes; D-pad selects/changes, A changes, B closes.
SELECT+R1 (F2) toggles FPS HUD; START+SELECT still exits. Controller input is
captured while the panel is visible, but guest execution continues (no true pause).
The overlay uses its own GLES shader and restores render state. When closed and
HUD off, no overlay geometries are rendered.

* Frameskip OFF/1/2/AUTO: experimental, live at GX display-copy boundaries.
  1/2 omit one/two whole passes after a drawn pass, rather than dropping already
  rendered swaps. Like upstream draw-rate, texture copies and EFB peeks can be
  stale. GX commands, BP/token handling, FIFO routing and guest logic continue.
  Use OFF if geometry, video, menus or audio regress. AUTO selects 0/1 with
  hysteresis from guest display-copy FPS (<27, >40); no promise of speedup.
  FPS HUD distinguishes guest display copies/s and actually drawn copies/s.
* FPS and VSync live; driver may reject swap interval (logged).
* EFB scale, system/stock performance governor and timed guest profile apply at
  the next launch. No overclock. Sensor readings sampled every five seconds;
  zero means unavailable on systems without the RK3326 sysfs paths.
* Settings automatically save in performance.cfg, independently of saves and
  shader cache. Legacy half-efb.flag, stock-performance.flag and
  profile-gameplay.flag are honored before the first menu save; after that the
  menu config takes precedence for those three. Delete performance.cfg and
  half-efb.flag for factory graphics settings (100%). Other diagnostic flags
  and headless.flag remain available. A forced legacy --draw-rate disables the
  live generic frameskip to avoid mixing policies.
* Profile retains the 240-second timed run; let it finish for sampler output.
* CI checks menu draw/readback and input/cadence using synthetic Mesa/Xvfb
  (no copyrighted game data). This is not a real R36S GPU/gameplay test.

Suggested R36S test: delete half-efb.flag if present, preserve cache, launch
without performance.cfg for default 100%; compare OFF, 1, 2 and AUTO at the same
location for 20–30 seconds each. Return runtime.log and hardware.log; report
actual game speed, visible flicker/texture corruption and audio/input response.

## v0.0.10a — Unlimited Play
Normal graphics gameplay no longer receives `--seconds 240` and no longer
runs under the external 600-second watchdog. Exit manually with START+SELECT;
saves, cache, menu and hardware monitoring are unchanged. Explicit timed
profiling (PROFILE ON NEXT in the menu or the legacy profile flags) still
uses 240 seconds plus the 600-second watchdog to produce a report.
Disable PROFILE and reopen the port to go back to unlimited gameplay.
The headless and synthetic diagnostic probes remain bounded or self-terminating
as before. Normal gameplay no longer automatically recovers from a hard hang.
Launcher-only change, unchanged compiled runtime source; CI covers normal
launch and opt-in diagnostic timer using a mocked executable (no game files).

## v0.0.11-dev4 — Stability & EFB Readback

The dev3 opt-in asynchronous EFB poke caused a black screen after the menu
on the handheld; synchronous writes worked. The asynchronous path has been
removed, and the launcher ignores the obsolete async-efb-poke.flag.
All GX/CP routing, EFB read/write, token snapshot and DMA barriers remain.

In the stable dev3 comparison (~40 seconds), EFB reads accounted for 66.98%
of measured GX drain time, CP routing changes 32.42%. This includes preceding
queued work, not only the pixel transfer. No FIFO saturation was recorded.
The new default performs an exact one-pixel D24 read for the first live main
EFB depth query in each write generation, using the same pack shader and
synchronous GL execution. Repeating that pixel reuses its valid value; a
different query promotes to the old full-depth cache. Existing write counters
invalidate both caches. No stale snapshot, guessed depth, resolution reduction,
or frameskip is introduced. Color, strip and token snapshot paths are unchanged.
Multiple distinct depth reads per generation may cost one additional readback;
benefit on real Mali hardware remains unmeasured.

For an isolated A/B comparison, create full-depth-readback.flag in the port
root to restore whole-EFB depth reads only. Remove it for the adaptive default.
Unlike baseline-perf.flag, it does not change unrelated optimizations.
The EFB readback log now reports point/full reads, cache hits, live main EFB
color reads and elapsed renderer-side milliseconds (including queued GL work).
GX reason still includes the guest-side barrier time.

CI exercises fake GLES transfer sizes/cache invalidation, a synthetic real
Mesa point/full depth-value parity test at full and half scale, the existing
FIFO/XFB/menu probes, and stale-flag launcher handling. No guest data is used.
Keep performance.cfg with half=0, frameskip=0 and profile=0; preserve saves and
cache. Device validation and a manual START+SELECT exit remain necessary.
The normal launch remains unlimited; independent recovery from a hard hang
is not implemented. No CP barriers have been weakened in this version.

## v0.0.11-dev5 — GX/GL Pipeline

On the R36S, dev4 ran at about 14.5 FPS in the final sustained gameplay
samples, with full EFB resolution and frameskip off. It made 1,745 exact
one-pixel depth reads, zero whole-frame promotions and no point cache hits.
The point path therefore worked, but the guest still waited about 26.75 ms
per EFB read in the last 40-second window. These waits were 64.92% of measured
GX drain time; CP routing barriers accounted for 34.36%. This does not
identify a pure GPU execution time. CPU/GPU clocks remained 1416/600 MHz.

The new default hands a populated direct-rendering segment to the existing
GL submission thread once it holds at least 64 draw records. The original
order, owned draw/state data, framebuffer formats, cache and synchronous
EFB read/write/CP barriers remain; no explicit glFlush, GPU fence, speculative
read, frame skip, or resolution change is introduced. The recording thread
can decode subsequent draws while GL issues the prior segment. This does
not run on a GL-inline path or while an opt-in skipped frame is recorded.
More segments could reduce batching or increase driver overhead, so a gain
on Mali is not guaranteed. The isolated late-gl-segments.flag restores
dev4's original segment policy without changing the depth path or other
settings. No flag is needed for the new default.

EFB stages now reports (cumulative interval deltas in milliseconds):
- prepare: the recording thread's pre-peek flush/prepare, including cache hits;
- queue: time from synchronous GL submission to the start of its task,
  including waiting for room in the submission queue;
- settle: earlier deferred clears/tile copies in the read task;
- pack: depth packing GL calls, including their CPU-side driver time;
- pixels: synchronous read_efb_pixels (glReadPixels at full resolution;
  also includes expansion at half scale);
- finish: remaining task work / completion notification / caller overhead.
These are wall-clock measurements, not GPU timer-query results. Read stages
exclude strip and token snapshot reads. Counters for the new stages are
atomic and use the same synchronous task completion as the original path.
GX CP route additionally attributes the existing drain waits by read-off,
link-off, link-on or other; no CP barrier has been bypassed or relaxed.

CI shares the existing fake GLES object library and exercises early
segment submission, draw count/order, disabled early submission during
frame skipping, synchronous depth stage accounting, and the prior synthetic
Mesa point/full parity probes at full and half scale. The mock launcher
checks that the new comparison flag is isolated and the old unsafe flag
remains retired. The handheld run must still measure actual performance;
keep the same scene, frameskip=0, half=0, vsync=0 and profile=0.


## v0.0.11-dev6 — Native Performance Optimization

The dev5 handheld run did not improve gameplay FPS (~14.3–14.5). It
reduced part of point readback wall time but increased segments, guest,
GX and GL CPU time. The separate Remake package's logs show fewer draw
calls and no live EFB reads in the reported intervals; its game workload
and game-specific native routines differ. The public gekko-recomp
reference fbe643b is 38 commits behind our pin (Starlet 83 behind).
No external game-specific code, addresses, shader lists, or assets were
copied. No evidence supports replacing this runtime with the older one.

Dev6 returns to the original segment policy by default; the dev5
64-record policy is an isolated comparison via early-gl-segments.flag.
All FIFO routing, CP/PE barriers, synchronous EFB writes, full resolution,
cache invalidation, and frame pacing remain unchanged.

At full resolution, a single live depth point tries a synchronous
ES 3.1 compute shader loading the same D24 texel and using the original
roundEven(depth * 16777215) conversion. The four-byte SSBO is mapped with
a buffer-update barrier; it cannot skip the preceding GPU work.
The first 16 points compare against the legacy packed RGBA8 result and
return that reference. The first method alternates, excluding two
warmup pairs. Compute is selected only if the exact results match and
its seven first-read timings total at least 10% less than the seven
legacy timings. This is a heuristic, not a controlled GPU benchmark.
Once selected, compare every 120th point; on an error or mismatch,
permanently return to the proven legacy point method for this run.
An actual GPU/driver hang cannot be repaired by an in-process fallback.
Whole-buffer, snapshot, color and strip paths are unchanged; half-scale
mode stays on the old point method. legacy-depth-point.flag disables
the new test, without changing resolution or segmentation. No flag needed
for ordinary operation.

D24 compute log: mode=0 off, 1 qualification, 2 compute selected,
3 legacy selected. Attempts/matches/failures and compute wall time are
interval deltas; first-read comparison times are cumulative for the
qualification. EFB stages remain wall times, not GPU-only times.

For CPU diagnosis, after 30 seconds and two consecutive five-second
slow draw-heavy windows (5–23 FPS, >=200 logical draws/frame; not during
D24 qualification), collect a bounded guest-thread sampler at 100 Hz
for ~10 seconds (max 2048 slots), then freeze it on that thread.
Report hotspot addresses/host symbols to runtime.log and write
cpu-hotspots.txt in the current capture folder. These are statistical
wall samples; the dump includes CPU deltas for further analysis.
The reporting interval may incur a hitch; exclude it from comparisons.
The automatic sample runs only once, does not stop gameplay, and is
disabled in explicit profiling or baseline mode. no-auto-cpu-profile.flag
disables it independently. No game-specific function is replaced.

CI checks synthetic point/full equality and 16 comparison pairs on
Mesa GLES, including writes and distinct coordinates, retains the older
FIFO/renderer/menu/XFB probes, and verifies launcher flags and unlimited
play. CI is not Mali/R36S validation. Use identical scenes and settings
(half=0, frameskip=0, vsync=0, profile=0); play at least 90 seconds and
exit normally. Send runtime.log and, if present, cpu-hotspots.txt.

## v0.0.11-dev7 — CPU & Command Processor Optimization

The comparable dev6 handheld samples measured 17.12 fresh frames/s versus
14.22 for dev5 (+20.3%), at native 640x480 and frameskip=0. Profiling of the
dev6 binary identified synchronous EFB reads and CP writes as major host
wait sites. CP link-off must still drain pending graphics commands before
the guest can safely reuse RAM. The dev7 experiment does **not** remove
that barrier, change command ordering, or enable asynchronous EFB pokes.

- Separate GX worker wait notifications for queue capacity and completed
  work; queue-drain waiters no longer need to wake at every intermediate
  command completion. A bounded pool recycles consumed FIFO buffers
  (up to eight buffers of 4–16 KiB capacity). All original predicates,
  execution order, memory lifetimes and completion publication remain.
- Specialize the integer GQR paired-single load/store runtime helpers
  for U8/U16/S8/S16, retaining per-lane access, scaling, saturation,
  NaN handling and original fallbacks for float, reserved types and
  MMIO/gather. No generated guest code or shader cache format changes.
- Retain dev6 adaptive D24 point readbacks, native EFB, original GL segment
  policy, normal unlimited gameplay and existing profiler. New GX worker
  counters expose completion notifications, premature wakeups and buffer
  reuse. The startup log reports which helper/worker paths are selected.

No flag is required. Optional **legacy-gx-worker.flag** (old worker) and
**legacy-psq.flag** (old PSQ helper) in the port root isolate each comparison.
Remove them for the default. No frameskip or half-resolution is required.
The CI runs synthetic PSQ parity tests (73,748 checks), GX FIFO/synchronization
tests including a held queue and ordered tasks in both worker modes, and
the existing display and launcher checks. Actual R36S performance and
compatibility remain to be measured in the same gameplay scene.

## v0.0.11-dev8 — GX Draw Submission Optimization

Dev7 logs (native 640x480, no frameskip) confirmed 36,787 avoided GX worker
notifications (zero premature drain wakes), but the last heavy scene
still measured 14.4–14.8 FPS with about 640–653 GX draws, 554–565 GL draw
calls and 462–463 matrix uniform blocks per frame. Comparable intervals
with 350–400 draws, four texture copies and one live peek averaged
16.83 FPS in dev6 (15 intervals) and 18.01 FPS in dev7 (10 intervals).
The heavier final scene was not present in the dev6 sample, so it is
not evidence of a regression by itself.

Dev8 retains the dev6 D24 path, dev7 worker and PSQ optimizations and
the original synchronization/segmentation policy. Starlet now:
- Interns identical immutable matrix/shared/post uniform data within
  the same segment. A bounded two-way 256-set cache indexes candidates
  using sampled fingerprints; a full byte comparison, size, declared
  range and segment generation must match before reuse. No cross-segment
  offsets, shader changes, or GPU state approximations.
- Extends original adjacent record coalescing to equal immutable state
  snapshots (same raster snapshot, texture plan, TEV values, expansion).
  Program, topology, index adjacency, geometry, texture/sampler bindings,
  uniform blocks and latches must match just as before. No reordering;
  no new merges for two-pass constant alpha.
- Avoids zero-sized ordinary vertex/index buffer uploads in resident-only
  segments, but preserves all dynamic split geometry and uniform uploads.
- Logs GX submit counts for exact uniform reuse, payload saved,
  equivalent adjacent merges, skipped empty uploads, host GL buffer
  upload time and draw-stage elapsed time. These are host-side timings,
  not GPU timestamp queries.

The new path is enabled normally, with `legacy-draw-submit.flag` as an
optional isolated dev7 renderer comparison. The baseline-performance
mode also disables it. No flag is needed for normal use. Existing
saves, game files, shaders and translated-code cache are untouched.
Synthetic tests cover sampled-fingerprint collisions, exact range checks,
segment reset, vector reallocations, A/B/A matrix bytes and actual UBO
upload reduction, resident geometry and original synchronization probes.
Actual performance and visual correctness on the R36S still need a
same-scene handheld run. No resolution decrease or new frameskip.
