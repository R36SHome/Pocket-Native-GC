#!/usr/bin/env python3
"""Exact adaptive live-depth readback; preserve all GX ordering barriers."""
from pathlib import Path
import sys

root = Path(sys.argv[1])

def edit(path, changes):
    p = root / path
    s = p.read_text()
    for old, new in changes:
        if s.count(old) != 1:
            raise SystemExit(f"GX dev4 source mismatch in {path}: {old!r}")
        s = s.replace(old, new)
    p.write_text(s)

# Keep dev3 attribution, without its asynchronous EFB write experiment.
edit("runtime/src/gx.cpp", [
    ("WaitProfile reason_profile[5];", "WaitProfile reason_profile[8];"),
    ('"replay", "gx_call"}', '"replay", "gx_call", "efb_read", "efb_write", "dma"}'),
    ("i < 5; ++i", "i < 8; ++i"),
    ("DrainReason reason(4);", "DrainReason reason(worker->drain_reason ? worker->drain_reason : 4);"),
    ("gx_call([&] { value = backend->peek_snapshot_wait(s, depth, x, y); });",
     "{ DrainReason reason(5); gx_call([&] { value = backend->peek_snapshot_wait(s, depth, x, y); }); }"),
    ("gx_call([&] { value = backend->peek(depth, x, y); });",
     "{ DrainReason reason(5); gx_call([&] { value = backend->peek(depth, x, y); }); }"),
    ("if (backend) gx_call([&] { backend->poke(a & 0x00400000u, (a >> 2) & 0x3FF, (a >> 12) & 0x3FF, v); });",
     "if (backend) { DrainReason reason(6); gx_call([&] { backend->poke(a & 0x00400000u, (a >> 2) & 0x3FF, (a >> 12) & 0x3FF, v); }); }"),
    ("gx_call([physical, size, write] { backend->before_dma(physical, size, write); });",
     "{ DrainReason reason(7); gx_call([physical, size, write] { backend->before_dma(physical, size, write); }); }"),
])

edit("third_party/starlet/include/starlet/gx/gles/renderer.hpp", [
    ("    bool xfb_ram = false;", """    bool xfb_ram = false;
    // First live depth query reads one exact pixel. A second distinct query
    // in the same write generation promotes to the existing full cache.
    bool adaptive_depth_peek = false;"""),
    ("    std::uint64_t invalidations = 0;", """    // Main EFB only; strip and token snapshots retain their existing paths.
    std::uint64_t depth_point_reads = 0, depth_point_hits = 0, depth_full_reads = 0, depth_full_hits = 0, color_reads = 0;
    std::uint64_t depth_point_ns = 0, depth_full_ns = 0, color_read_ns = 0;
    std::uint64_t invalidations = 0;"""),
])

edit("third_party/starlet/src/gx/gles/renderer.cpp", [
    ("    std::vector<std::uint8_t> live_depth;", """    std::vector<std::uint8_t> live_depth;
    // Same write-generation invalidation as the original full depth cache.
    std::uint64_t live_point_writes = ~std::uint64_t{0};
    int live_point_x = -1, live_point_y = -1;
    std::uint32_t live_point_value = 0;"""),
    ("    if (g.live_depth_writes != g.efb_writes) {", """    if (g.live_depth_writes != g.efb_writes) {
        if (g.limits.adaptive_depth_peek && g.live_point_writes != g.efb_writes) {
            std::array<std::uint8_t, 4> pixel{};
            const auto since = std::chrono::steady_clock::now();
            sync_stats::Context ctx("live-depth-point-peek");
            // read_depth already packs an arbitrary rectangle using exact
            // texelFetch and the same D24 quantization as the whole EFB.
            // All pending draws, clears and GL work still complete in order.
            g.execute([&] {
                try { g.read_depth(x, g.efb_height - 1 - y, 1, 1, pixel.data(), -1); }
                catch (...) { g.failed = true; throw; }
            }, true);
            g.live_point_x = x;
            g.live_point_y = y;
            g.live_point_value = packed_depth(pixel.data());
            g.live_point_writes = g.efb_writes;
            ++g.stats.depth_point_reads;
            g.stats.depth_point_ns += std::chrono::duration_cast<std::chrono::nanoseconds>(
                std::chrono::steady_clock::now() - since).count();
            return g.live_point_value;
        }
        if (g.limits.adaptive_depth_peek && g.live_point_writes == g.efb_writes &&
            g.live_point_x == x && g.live_point_y == y) {
            ++g.stats.depth_point_hits;
            return g.live_point_value;
        }
        const auto since = std::chrono::steady_clock::now();"""),
    ("        g.live_depth_writes = g.efb_writes;\n    }", """        g.live_depth_writes = g.efb_writes;
        ++g.stats.depth_full_reads;
        g.stats.depth_full_ns += std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::steady_clock::now() - since).count();
    } else {
        ++g.stats.depth_full_hits;
    }"""),
    ('    sync_stats::Context ctx("live-color-peek");', '''    const auto since = std::chrono::steady_clock::now();
    sync_stats::Context ctx("live-color-peek");'''),
    ('    return argb(pixel.data());\n}\nstd::uint32_t GlesRenderer::Impl::peek_strip', '''    ++g.stats.color_reads;
    g.stats.color_read_ns += std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now() - since).count();
    return argb(pixel.data());
}
std::uint32_t GlesRenderer::Impl::peek_strip'''),
])

edit("third_party/starlet/tests/gx/gles/renderer_tests.cpp", [
    ("void asynchronous_depth_readback() {", """void adaptive_depth_peeks() {
    GlesLimits limits; limits.adaptive_depth_peek = true;
    GlesRenderer renderer(limits); Fixture f; const auto command=f.command();
    renderer.draw_direct(f.decoder.state(),command,f.memory);
    auto reads=fake::read_pixels;
    const auto first=renderer.peek_depth(10,10);
    check(fake::read_pixels==reads+1 && fake::pack_required==4 &&
          fake::last_ivec3[0]==10 && fake::last_ivec3[1]==445,
          "adaptive first depth peek packs exactly the requested pixel");
    check(renderer.peek_depth(10,10)==first && fake::read_pixels==reads+1,
          "same generation and pixel share the exact read");
    renderer.peek_depth(20,30);
    check(fake::read_pixels==reads+2 && fake::pack_required==640u*456u*4u,
          "a distinct pixel promotes to the full depth cache");
    renderer.peek_depth(600,400);
    check(fake::read_pixels==reads+2, "later depth peeks use the full cache");
    renderer.draw_direct(f.decoder.state(),command,f.memory);
    renderer.peek_depth(10,10);
    check(fake::read_pixels==reads+3 && fake::pack_required==4,
          "draw invalidates both depth caches");
    EfbClear clear; clear.rectangle={0,0,640,456}; clear.depth_write=true;
    renderer.clear_efb(clear);
    renderer.peek_depth(10,10);
    check(fake::read_pixels==reads+4 && fake::pack_required==4,
          "clear invalidates the point cache");
    const auto stats=renderer.stats();
    check(stats.depth_point_reads==3 && stats.depth_point_hits==1 &&
          stats.depth_full_reads==1 && stats.depth_full_hits==1,
          "adaptive depth profiler distinguishes paths");
}
void asynchronous_depth_readback() {"""),
    ("live_depth_peeks_share_a_readback(); strip_row_peeks();",
     "live_depth_peeks_share_a_readback(); adaptive_depth_peeks(); strip_row_peeks();"),
])

edit("frontend/src/frontend.cpp", [
    ('    const unsigned diagnostic_period = baseline_perf ? 60 : 300;', '''    limits.adaptive_depth_peek = !baseline_perf && !std::getenv("PNGC_FULL_DEPTH_READBACK");
    log("EFB depth readback: %s\\n", limits.adaptive_depth_peek ? "adaptive exact point/full" : "full (comparison)");
    const unsigned diagnostic_period = baseline_perf ? 60 : 300;'''),
    ('            const auto& o = stats.gles.direct;', '''            const auto& o = stats.gles.direct;
            const auto& prev = stats.gles;
            log("EFB readback: point=%llu point_hits=%llu point_ms=%.3f full=%llu full_hits=%llu full_ms=%.3f color=%llu color_ms=%.3f\\n",
                (unsigned long long)(r.depth_point_reads - prev.depth_point_reads),
                (unsigned long long)(r.depth_point_hits - prev.depth_point_hits),
                (r.depth_point_ns - prev.depth_point_ns) / 1e6,
                (unsigned long long)(r.depth_full_reads - prev.depth_full_reads),
                (unsigned long long)(r.depth_full_hits - prev.depth_full_hits),
                (r.depth_full_ns - prev.depth_full_ns) / 1e6,
                (unsigned long long)(r.color_reads - prev.color_reads),
                (r.color_read_ns - prev.color_read_ns) / 1e6);'''),
    ("// Synthetic YUYV fixture, independent of any disc or guest.", """// Synthetic GPU depth test: compare real packed values with the original
// full-buffer path, including after writes, without any guest or disc.
void adaptive_depth_probe() {
    sg::GlesLimits limits;
    limits.adaptive_depth_peek = true;
    if (std::getenv("PNGC_HALF_EFB")) {
        limits.render_divisor = 2;
        limits.direct.shading = sg::DirectShading::fast;
    }
    sg::GlesRenderer probe(limits);
    probe.clear({{0, 0, 0}});
    auto compare = [&](int x, int y) {
        const auto point = probe.peek_depth(x, y);
        if (probe.peek_depth(x, y) != point) fatal("Depth point cache differs");
        probe.peek_depth(x == 0 ? 1 : 0, y);
        if (probe.peek_depth(x, y) != point) fatal("Depth point/full mismatch");
        return point;
    };
    const auto before = compare(13, 17);
    sg::EfbClear clear;
    clear.efb = limits.efb;
    clear.rectangle = {0, 0, 640, 456};
    clear.depth_write = true;
    clear.depth = 0x345678;
    probe.clear_efb(clear);
    const auto after = compare(639, 455);
    if (before == after || after > 0xffffff) fatal("Depth write did not invalidate readback");
    // Nonuniform depth proves the point samples the correct guest coordinate.
    clear.rectangle = {8, 8, 16, 16};
    clear.depth = 0x654321;
    probe.clear_efb(clear);
    const auto inside = compare(13, 442);
    if (inside == after || probe.peek_depth(639, 455) != after)
        fatal("Depth point/region coordinate mismatch");
    const auto stats = probe.stats();
    if (stats.depth_point_reads != 3 || stats.depth_point_hits != 3 ||
        stats.depth_full_reads != 3 || stats.depth_full_hits != 4)
        fatal("Depth readback counters differ");
    log("EFB adaptive depth probe: PASS (point/full parity, write invalidation, divisor=%d)\\n", limits.render_divisor);
}

// Synthetic YUYV fixture, independent of any disc or guest."""),
    ('        if (std::getenv("PNGC_XFB_PROBE")) xfb_probe(width, height);', '''        if (std::getenv("PNGC_XFB_PROBE")) {
            adaptive_depth_probe();
            xfb_probe(width, height);
        }'''),
])

print("GX dev4: synchronous EFB writes, exact adaptive depth readback and profiling applied")
