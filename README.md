# Pocket Native GC v0.0.1

Experimental headless Resident Evil Zero diagnostic for R36S / ArcherOS. Not a playable port.

Upstream: https://github.com/Producdevity/gekko-recomp (GPL-3.0), including Starlet. Pinned in upstream.lock. No game files are distributed.

Run the ARM64 workflow and extract its artifact into the ports directory. Place your own `Resident Evil Zero Disc1.iso` inside `pocket-native-gc`. Launch the diagnostic and collect `pocket-native-gc/logs/runtime.log`. Ubuntu ARM64 build compatibility with ArcherOS must be checked on hardware.

Local ISO inventory: `python tools/inspect_iso.py "Resident Evil Zero Disc1.iso"`.
