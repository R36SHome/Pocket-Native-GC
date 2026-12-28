# Pocket Native GC v0.0.3 — Black Screen Fix

Experimental GameCube runtime compatibility diagnostic for R36S / ArcherOS.
Not a playable port; no game files are distributed. Upstream:
[gekko-recomp](https://github.com/Producdevity/gekko-recomp) and Starlet
(GPL-3.0), pinned by upstream.lock and its submodules.

## v0.0.3 diagnosis

The previous device run reported Mali-G31 GLES 3.2, a 1x1 SDL drawable,
one GX draw skipped waiting for a shader, then no new GX display copies
despite ~60 VI fields/s. It exited normally after the configured 120 s.
These are distinct symptoms: fixing the drawable and first-use shaders is
not proof that the guest will submit new frames.

- Request the actual display dimensions from DISPLAY_WIDTH/HEIGHT or SDL desktop mode.
- Pump Wayland configure events, retry an explicit borderless window if necessary,
  and reject invalid drawable extents before boot or presentation.
- Show a brief green GLES clear/readback probe before boot.
- Link missing shaders synchronously by default using Starlet's existing
  background_programs switch. Keep the binary shader cache and programs.list.
- Record drawable, GX copies/draws, valid and black XFB fields, presentation
  requests, completed SDL swaps, invalid extents, captures and CPU time per second.
- Capture the first actual swaps and later requested frames when a new swap occurs.
  Identical XFB presentations are deliberately deduplicated upstream.
- Keep original headless mode, SDL audio, cache, saves and START+SELECT exit.
  The graphical test still stops intentionally after 120 s of guest retraces;
  an external 300 s watchdog covers stalls before retraces.

## Install / retest

Run the ARM64 workflow and extract its artifact into the existing ports directory.
Keep your local `Resident Evil Zero Disc1.iso`, saves and cache in
`pocket-native-gc`. Replace the launcher and binaries, remove any
`headless.flag` for the default graphics test, and launch from Ports.

Send `pocket-native-gc/logs/runtime.log` after the run. Captures, if any, are
under a new subdirectory in `logs/captures`. They stay local.
Optional empty files in the port directory (remove to restore defaults):

- `display-probe.flag`: test only SDL/GLES output without booting the disc.
- `profile.flag`: sample the guest beginning at 5 s for stalled-frame diagnosis.
- `async-shaders.flag`: compare the previous background compilation behavior.
- `windowed.flag`: compare non-fullscreen SDL behavior.
- `headless.flag`: use the previous CPU/runtime diagnostic.

## Validation

CI builds ARM64, runs upstream CTest, and runs a synthetic display probe under
Xvfb/Mesa without a disc. This checks generic SDL/GLES initialization only.
The handheld's Wayland, LibMali/Panfrost, actual audio and controllers, guest
graphics progression, cache reuse and clean return to the launcher need
separate on-device validation. No GPU system libraries are bundled.

Local ISO inventory: `python tools/inspect_iso.py "Resident Evil Zero Disc1.iso"`.
