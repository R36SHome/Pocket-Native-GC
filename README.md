# Pocket Native GC v0.0.4 — GX Frame Recovery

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

## Install / retest

Extract the ARM64 artifact into the existing ports directory. Keep your own
`Resident Evil Zero Disc1.iso`, saves and cache in `pocket-native-gc`.
Replace launcher and binaries. Remove `headless.flag`, `profile.flag` and
other comparison flags for the first v0.0.4 default run. Launch from Ports,
allow the 120-second diagnostic to finish, then send `logs/runtime.log`.
The captures are stored locally in a new subdirectory of `logs/captures`.
A 300-second external watchdog covers stalls before retraces.

Comparison modes: create one empty flag in the port directory, remove it
before the next comparison.

| Flag | Mode |
| --- | --- |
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

CI builds ARM64, runs upstream CTest and a synthetic SDL/GLES test under
Xvfb/Mesa: initial clear/readback, GPU EFB-to-RAM copy, duplicate presentation
suppression, forced upload after a RAM change and pixel readback. No disc is
required in CI. Actual Wayland, LibMali/Panfrost, audio, controls, guest
progression and performance must be tested separately on the handheld.
No GPU system libraries are bundled.

Local ISO inventory: `python tools/inspect_iso.py "Resident Evil Zero Disc1.iso"`.
