#!/usr/bin/env python3
"""Opt-in ordered EFB writes; preserve read, DMA and CP barriers."""
from pathlib import Path
import sys
p = Path(sys.argv[1]) / "runtime/src/gx.cpp"
s = p.read_text()
def replace(old, new):
    global s
    if s.count(old) != 1:
        raise SystemExit("GX dev3 source mismatch: " + old)
    s = s.replace(old, new)
replace("WaitProfile reason_profile[5];", "WaitProfile reason_profile[8];")
replace('"replay", "gx_call"}', '"replay", "gx_call", "efb_read", "efb_write", "dma"}')
replace("i < 5; ++i", "i < 8; ++i")
replace("DrainReason reason(4);", "DrainReason reason(worker->drain_reason ? worker->drain_reason : 4);")
replace("gx_call([&] { value = backend->peek_snapshot_wait(s, depth, x, y); });", "{ DrainReason reason(5); gx_call([&] { value = backend->peek_snapshot_wait(s, depth, x, y); }); }")
replace("gx_call([&] { value = backend->peek(depth, x, y); });", "{ DrainReason reason(5); gx_call([&] { value = backend->peek(depth, x, y); }); }")
replace("if (backend) gx_call([&] { backend->poke(a & 0x00400000u, (a >> 2) & 0x3FF, (a >> 12) & 0x3FF, v); });", """if (!backend) return;
        DrainReason reason(6);
        auto poke = [a, v] { backend->poke(a & 0x00400000u, (a >> 2) & 0x3FF, (a >> 12) & 0x3FF, v); };
        static const bool async_poke = std::getenv("PNGC_ASYNC_EFB_POKE") != nullptr && !std::getenv("PNGC_BASELINE_PERF");
        if (async_poke && worker && !worker->on_worker()) gx_post(poke);
        else gx_call(poke);""")
replace("gx_call([physical, size, write] { backend->before_dma(physical, size, write); });", "{ DrainReason reason(7); gx_call([physical, size, write] { backend->before_dma(physical, size, write); }); }")
p.write_text(s)
