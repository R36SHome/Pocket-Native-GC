#!/usr/bin/env python3
"""Submit bounded draw segments earlier; measure real CPU/GX/GL wait stages."""
from pathlib import Path
import sys

root = Path(sys.argv[1])

def edit(path, changes):
    p = root / path
    s = p.read_text()
    for old, new in changes:
        if s.count(old) != 1:
            raise SystemExit(f"GX dev5 source mismatch in {path}: {old!r}")
        s = s.replace(old, new)
    p.write_text(s)

# Keep the existing, fully ordered segment-flush implementation. Only trigger
# it sooner when the decoder has accumulated enough actual draw records.
edit("third_party/starlet/include/starlet/gx/gles/direct.hpp", [
    ("    void flush();", """    void flush();
    // No GPU fence: hands a sufficiently populated segment to the existing GL queue.
    bool flush_if_records(std::size_t limit);"""),
])
edit("third_party/starlet/src/gx/gles/direct.cpp", [
    ("void GlesDirect::flush() { impl_->flush(); }", """void GlesDirect::flush() { impl_->flush(); }
bool GlesDirect::flush_if_records(std::size_t limit) {
    if (!limit || impl_->records.size() < limit) return false;
    impl_->flush();
    return true;
}"""),
])
edit("third_party/starlet/include/starlet/gx/gles/renderer.hpp", [
    ("    bool adaptive_depth_peek = false;", """    bool adaptive_depth_peek = false;
    // 0 keeps upstream segmentation; otherwise submit when this many draw
    // records accumulate. Only on a separate GL thread, never when skipping.
    std::size_t early_segment_records = 0;"""),
    ("    std::uint64_t depth_point_ns = 0, depth_full_ns = 0, color_read_ns = 0;", """    std::uint64_t depth_point_ns = 0, depth_full_ns = 0, color_read_ns = 0;
    std::uint64_t early_segments = 0, depth_stage_calls = 0;
    std::uint64_t depth_prepare_ns = 0, depth_queue_ns = 0, depth_settle_ns = 0;
    std::uint64_t depth_pack_ns = 0, depth_pixels_ns = 0, depth_finish_ns = 0;"""),
])
edit("third_party/starlet/src/gx/gles/renderer.cpp", [
    ("    GlesStats stats;", """    GlesStats stats;
    using PipelineClock = std::chrono::steady_clock;
    static std::uint64_t pipeline_elapsed(PipelineClock::time_point start) {
        return std::chrono::duration_cast<std::chrono::nanoseconds>(PipelineClock::now() - start).count();
    }
    // Per-call data written on the GL thread and consumed only after the
    // existing synchronous execute completes. No timing changes to ordering.
    struct DepthStages {
        std::uint64_t queue = 0, settle = 0, pack = 0, pixels = 0;
    };
    struct PipelineProfile {
        std::atomic<std::uint64_t> early{0}, calls{0}, prepare{0}, queue{0}, settle{0}, pack{0}, pixels{0}, finish{0};
    } pipeline;
    void record_depth_stages(const DepthStages& stage, std::uint64_t elapsed) {
        pipeline.calls.fetch_add(1, std::memory_order_relaxed);
        pipeline.queue.fetch_add(stage.queue, std::memory_order_relaxed);
        pipeline.settle.fetch_add(stage.settle, std::memory_order_relaxed);
        pipeline.pack.fetch_add(stage.pack, std::memory_order_relaxed);
        pipeline.pixels.fetch_add(stage.pixels, std::memory_order_relaxed);
        const auto measured = stage.queue + stage.settle + stage.pack + stage.pixels;
        pipeline.finish.fetch_add(elapsed > measured ? elapsed - measured : 0, std::memory_order_relaxed);
    }"""),
    ("    void execute(std::function<void()> op, bool wait, bool keeps_clears = false) {\n        auto& q = submission;\n        if (!keeps_clears) op = [this, inner = std::move(op)] { render_tile_copies(); settle_clear(); inner(); };", """    void execute(std::function<void()> op, bool wait, bool keeps_clears = false, DepthStages* stages = nullptr) {
        auto& q = submission;
        if (stages) {
            // Stage pointers must never outlive a synchronous caller.
            if (!wait || keeps_clears) throw std::logic_error("invalid depth stage measurement");
            const auto posted = PipelineClock::now();
            op = [this, inner = std::move(op), stages, posted] {
                stages->queue = pipeline_elapsed(posted);
                const auto start = PipelineClock::now();
                render_tile_copies(); settle_clear();
                stages->settle = pipeline_elapsed(start);
                inner();
            };
        } else if (!keeps_clears) op = [this, inner = std::move(op)] { render_tile_copies(); settle_clear(); inner(); };"""),
    ("    void read_depth(int x, int y, int width, int height, std::uint8_t* pixels, int snapshot);",
     "    void read_depth(int x, int y, int width, int height, std::uint8_t* pixels, int snapshot, DepthStages* stages = nullptr);"),
    ("void GlesRenderer::Impl::read_depth(int x, int y, int width, int height, std::uint8_t* pixels, int snapshot_index) {",
     "void GlesRenderer::Impl::read_depth(int x, int y, int width, int height, std::uint8_t* pixels, int snapshot_index, DepthStages* stages) {"),
    ("    } else {\n        copy_surface();\n        const int left = x / divisor, bottom = y / divisor;\n        pack_efb(copy_framebuffer, left, bottom, (x + width - 1) / divisor - left + 1, (y + height - 1) / divisor - bottom + 1);\n        x -= left * divisor; y -= bottom * divisor;\n    }", """    } else {
        const auto start = stages ? PipelineClock::now() : PipelineClock::time_point{};
        copy_surface();
        const int left = x / divisor, bottom = y / divisor;
        pack_efb(copy_framebuffer, left, bottom, (x + width - 1) / divisor - left + 1, (y + height - 1) / divisor - bottom + 1);
        x -= left * divisor; y -= bottom * divisor;
        if (stages) stages->pack = pipeline_elapsed(start);
    }"""),
    ("    read_efb_pixels(x,y,width,height,pixels);\n    render_pass.bind(GL_READ_FRAMEBUFFER, framebuffer);", """    const auto read_start = stages ? PipelineClock::now() : PipelineClock::time_point{};
    read_efb_pixels(x,y,width,height,pixels);
    if (stages) stages->pixels = pipeline_elapsed(read_start);
    render_pass.bind(GL_READ_FRAMEBUFFER, framebuffer);"""),
    ("    g.direct->draw(state, command, memory, cmpr);", """    g.direct->draw(state, command, memory, cmpr);
    // Earlier immutable segments allow the GL worker to issue draws while
    // GX continues decoding, without a new GL flush/fence or skipping draws.
    if (g.submission.running && !g.skipping && g.limits.early_segment_records) {
        try {
            if (g.direct->flush_if_records(g.limits.early_segment_records))
                g.pipeline.early.fetch_add(1, std::memory_order_relaxed);
        } catch (...) { g.failed = true; throw; }
    }"""),
    ("    g.require_ready();\n    if (y>=g.efb_height) return g.peek_strip(x, y, false);\n    if (const auto* pixel = g.peek_snapshot(x, y, false)) return packed_depth(pixel);\n    ++g.stats.live_peeks;",
     """    const auto prepare_start = Impl::PipelineClock::now();
    g.require_ready();
    const auto prepare_elapsed = Impl::pipeline_elapsed(prepare_start);
    if (y>=g.efb_height) return g.peek_strip(x, y, false);
    if (const auto* pixel = g.peek_snapshot(x, y, false)) return packed_depth(pixel);
    g.pipeline.prepare.fetch_add(prepare_elapsed, std::memory_order_relaxed);
    ++g.stats.live_peeks;"""),
    ('            sync_stats::Context ctx("live-depth-point-peek");', '''            Impl::DepthStages stage;
            sync_stats::Context ctx("live-depth-point-peek");'''),
    ("                try { g.read_depth(x, g.efb_height - 1 - y, 1, 1, pixel.data(), -1); }\n                catch (...) { g.failed = true; throw; }\n            }, true);",
     """                try { g.read_depth(x, g.efb_height - 1 - y, 1, 1, pixel.data(), -1, &stage); }
                catch (...) { g.failed = true; throw; }
            }, true, false, &stage);
            g.record_depth_stages(stage, Impl::pipeline_elapsed(since));"""),
    ('        sync_stats::Context ctx("live-depth-peek");\n        g.execute([&] {\n            try { g.read_depth(0,0,g.efb_width,g.efb_height,g.live_depth.data(),-1); } catch (...) {g.failed=true;throw;}\n        }, true);',
     '''        Impl::DepthStages stage;
        sync_stats::Context ctx("live-depth-peek");
        g.execute([&] {
            try { g.read_depth(0,0,g.efb_width,g.efb_height,g.live_depth.data(),-1,&stage); } catch (...) {g.failed=true;throw;}
        }, true, false, &stage);
        g.record_depth_stages(stage, Impl::pipeline_elapsed(since));'''),
    ("    auto result = impl_->stats;", """    auto result = impl_->stats;
    const auto& p = impl_->pipeline;
    result.early_segments = p.early.load(std::memory_order_relaxed);
    result.depth_stage_calls = p.calls.load(std::memory_order_relaxed);
    result.depth_prepare_ns = p.prepare.load(std::memory_order_relaxed);
    result.depth_queue_ns = p.queue.load(std::memory_order_relaxed);
    result.depth_settle_ns = p.settle.load(std::memory_order_relaxed);
    result.depth_pack_ns = p.pack.load(std::memory_order_relaxed);
    result.depth_pixels_ns = p.pixels.load(std::memory_order_relaxed);
    result.depth_finish_ns = p.finish.load(std::memory_order_relaxed);"""),
])

# CP barriers stay exactly where they were. Attribute waits to the specific
# transition so the next audit has evidence rather than speculative removal.
edit("runtime/src/gx.cpp", [
    ("    WaitProfile reason_profile[8];\n    unsigned drain_reason = 0;",
     """    WaitProfile reason_profile[8];
    WaitProfile route_profile[4];
    unsigned drain_reason = 0, drain_route = 3;"""),
    ("        queue_profile = {}; drain_profile = {}; profile_last = now;", """        static const char* routes[] = {"read_off", "link_off", "link_on", "other"};
        for (unsigned i = 0; i < 4; ++i) {
            const auto& p = route_profile[i];
            log("GX CP route: %s calls=%llu blocked=%llu ms=%.3f max_ms=%.3f\\n",
                routes[i], (unsigned long long)p.calls, (unsigned long long)p.blocked,
                p.ns / 1e6, p.max_ns / 1e6);
            route_profile[i] = {};
        }
        queue_profile = {}; drain_profile = {}; profile_last = now;"""),
    ("        if (reason) ++reason->calls;\n        if (ready()) return;",
     """        if (reason) ++reason->calls;
        auto* route = reason && drain_reason == 2 ? &route_profile[drain_route] : nullptr;
        if (route) ++route->calls;
        if (ready()) return;"""),
    ("        note_stall(what, elapsed);", """        if (route) {
            ++route->blocked;
            route->ns += elapsed;
            route->max_ns = std::max(route->max_ns, elapsed);
        }
        note_stall(what, elapsed);"""),
    ("    unsigned previous;\n    explicit DrainReason(unsigned reason) : w(worker), previous(w ? w->drain_reason : 0) {\n        if (w) w->drain_reason = reason;\n    }\n    ~DrainReason() { if (w) w->drain_reason = previous; }",
     """    unsigned previous, previous_route;
    explicit DrainReason(unsigned reason, unsigned route = 3) : w(worker),
        previous(w ? w->drain_reason : 0), previous_route(w ? w->drain_route : 3) {
        if (w) { w->drain_reason = reason; w->drain_route = route; }
    }
    ~DrainReason() { if (w) { w->drain_reason = previous; w->drain_route = previous_route; } }"""),
    ("                if (!perf_mode || ((regs[o / 2] ^ v) & (kReadEnable | kGpLink))) { DrainReason reason(2); gx_drain(); }",
     """                if (!perf_mode || ((regs[o / 2] ^ v) & (kReadEnable | kGpLink))) {
                    const unsigned route = !(v & kReadEnable) ? 0 :
                        (regs[o / 2] & kGpLink) && !(v & kGpLink) ? 1 :
                        !(regs[o / 2] & kGpLink) && (v & kGpLink) ? 2 : 3;
                    DrainReason reason(2, route);
                    gx_drain();
                }"""),
])

edit("frontend/src/frontend.cpp", [
    ('    limits.adaptive_depth_peek = !baseline_perf && !std::getenv("PNGC_FULL_DEPTH_READBACK");',
     '''    limits.adaptive_depth_peek = !baseline_perf && !std::getenv("PNGC_FULL_DEPTH_READBACK");
    limits.early_segment_records = !baseline_perf && !std::getenv("PNGC_LATE_GL_SEGMENTS") &&
        !std::getenv("GCRT_GL_INLINE") ? 64 : 0;
    log("GL pipeline: early_segment_records=%zu (0=original segmentation)\\n", limits.early_segment_records);'''),
    ('            const auto& prev = stats.gles;', '''            const auto& prev = stats.gles;
            log("EFB stages: calls=%llu prepare_ms=%.3f queue_ms=%.3f settle_ms=%.3f pack_ms=%.3f pixels_ms=%.3f finish_ms=%.3f early_segments=%llu\\n",
                (unsigned long long)(r.depth_stage_calls - prev.depth_stage_calls),
                (r.depth_prepare_ns - prev.depth_prepare_ns) / 1e6,
                (r.depth_queue_ns - prev.depth_queue_ns) / 1e6,
                (r.depth_settle_ns - prev.depth_settle_ns) / 1e6,
                (r.depth_pack_ns - prev.depth_pack_ns) / 1e6,
                (r.depth_pixels_ns - prev.depth_pixels_ns) / 1e6,
                (r.depth_finish_ns - prev.depth_finish_ns) / 1e6,
                (unsigned long long)(r.early_segments - prev.early_segments));'''),
])

edit("third_party/starlet/tests/gx/gles/renderer_tests.cpp", [
    ("// The fake context is shared, so the test holds the swap meanwhile.", """void early_segment_submission() {
    GlesLimits limits; limits.direct.shading = DirectShading::fast;
    limits.early_segment_records = 1;
    limits.adaptive_depth_peek = true;
    GlesRenderer renderer(limits); Fixture f; const auto command = f.command();
    const auto before = fake::draws;
    renderer.start_submission([] {}, [] {}, [] {});
    for (unsigned i = 0; i < 3; ++i) {
        f.f(3, 10.0f * i);
        renderer.draw_direct(f.decoder.state(), command, f.memory);
    }
    // No explicit wait/flush between draws. The depth read itself still
    // observes every prior draw, on the existing GL submission thread.
    renderer.peek_depth(10, 10);
    renderer.skip_frame();
    renderer.draw_direct(f.decoder.state(), command, f.memory);
    renderer.end_frame();
    renderer.stop_submission();
    const auto s = renderer.stats();
    check(s.early_segments == 3, "each bounded segment submitted early, never during frame skip");
    check(s.direct.draws == 4 && s.direct.submissions == 3 && fake::draws_at_read >= before + 3,
          "early segments keep draw order and all visible draws reach the depth barrier");
    check(s.depth_stage_calls == 1 && s.depth_point_reads == 1, "live depth records one pipeline sample");
    check(s.depth_queue_ns + s.depth_settle_ns + s.depth_pack_ns + s.depth_pixels_ns + s.depth_finish_ns <= s.depth_point_ns,
          "stage durations fit inside the synchronous depth read");
}
// The fake context is shared, so the test holds the swap meanwhile."""),
    ("direct_submission_thread(); presentation_thread();", "direct_submission_thread(); early_segment_submission(); presentation_thread();"),
])

print("GX dev5: bounded early GL segments, EFB stage timing, CP transition attribution")
