#!/usr/bin/env python3
"""Dev6: recover original batching, try exact D24 compute only if verified and faster,
and collect a short, bounded CPU hotspot sample on sustained slow gameplay."""
from pathlib import Path
import sys

root = Path(sys.argv[1])

def edit(path, changes):
    p = root / path
    s = p.read_text()
    for old, new in changes:
        if s.count(old) != 1:
            raise SystemExit(f"dev6 source mismatch in {path}: {old!r}")
        s = s.replace(old, new)
    p.write_text(s)

edit("third_party/starlet/include/starlet/gx/gles/renderer.hpp", [
    ("    std::size_t early_segment_records = 0;", """    std::size_t early_segment_records = 0;
    // Auto-select a synchronous 4-byte D24 compute read only after exact
    // comparisons and first-read timing. Disabled by default for other hosts.
    bool auto_depth_compute = false;"""),
    ("    std::uint64_t depth_prepare_ns = 0, depth_queue_ns = 0, depth_settle_ns = 0;", """    std::uint64_t depth_compute_attempts = 0, depth_compute_matches = 0, depth_compute_failures = 0;
    std::uint64_t depth_compute_ns = 0, depth_compute_first_ns = 0, depth_legacy_first_ns = 0;
    unsigned depth_compute_mode = 0; // 0 off, 1 trial, 2 compute, 3 legacy
    std::uint64_t depth_prepare_ns = 0, depth_queue_ns = 0, depth_settle_ns = 0;"""),
])
edit("third_party/starlet/src/gx/gles/renderer.cpp", [
    ("        std::uint64_t queue = 0, settle = 0, pack = 0, pixels = 0;", "        std::uint64_t queue = 0, settle = 0, pack = 0, pixels = 0, compute = 0;"),
    ("    } pipeline;\n    void record_depth_stages", """    } pipeline;
    // Written by the GL thread, read by diagnostics on the owner thread.
    struct PointComputeProfile {
        std::atomic<std::uint64_t> attempts{0}, matches{0}, failures{0}, ns{0}, first_ns{0}, legacy_first_ns{0};
        std::atomic<unsigned> mode{0};
    } point_compute;
    GLuint point_compute_program = 0, point_compute_buffer = 0;
    GLint point_compute_position = -1;
    unsigned point_trial = 0, point_fast = 0;
    std::uint64_t point_first_ns = 0, point_legacy_ns = 0;
    void record_depth_stages"""),
    ("const auto measured = stage.queue + stage.settle + stage.pack + stage.pixels;", "const auto measured = stage.queue + stage.settle + stage.pack + stage.pixels + stage.compute;"),
    ("        if (store_program) glDeleteProgram(store_program);", """        if (store_program) glDeleteProgram(store_program);
        if (point_compute_program) glDeleteProgram(point_compute_program);
        if (point_compute_buffer) glDeleteBuffers(1, &point_compute_buffer);"""),
    ("    void read_depth(int x, int y, int width, int height, std::uint8_t* pixels, int snapshot, DepthStages* stages = nullptr);", """    void read_depth(int x, int y, int width, int height, std::uint8_t* pixels, int snapshot, DepthStages* stages = nullptr);
    bool compute_depth_point(int x, int y, std::uint32_t& value);
    void read_depth_point(int x, int y, std::uint8_t* pixels, DepthStages& stages);"""),
    ("#if defined(STARLET_GX_TRACE)\nGlesRenderer::GlesRenderer(GlesLimits limits)", """// Called only inside the existing ordered, synchronous GL operation.
bool GlesRenderer::Impl::compute_depth_point(int x, int y, std::uint32_t& value) {
    // A prior rendering error must not be hidden by the experimental path.
    gl_check("before D24 point compute");
    bool ok = false;
    try {
        if (!point_compute_program) {
            const std::string source = R"GLSL(#version 310 es
precision highp float; precision highp int;
layout(local_size_x=1,local_size_y=1,local_size_z=1) in;
uniform highp sampler2D uDepth;
uniform ivec2 uPosition;
layout(std430,binding=0) writeonly buffer Result { highp uint z; };
void main() { z = uint(roundEven(texelFetch(uDepth,uPosition,0).r*16777215.0)); }
)GLSL";
            point_compute_program = link_shaders({{GL_COMPUTE_SHADER, source}});
            glUseProgram(point_compute_program);
            glUniform1i(glGetUniformLocation(point_compute_program, "uDepth"), 0);
            point_compute_position = glGetUniformLocation(point_compute_program, "uPosition");
            if (point_compute_position < 0) throw std::runtime_error("point compute uniform missing");
            glGenBuffers(1, &point_compute_buffer);
            if (!point_compute_buffer) throw std::runtime_error("point compute buffer missing");
            glBindBuffer(GL_SHADER_STORAGE_BUFFER, point_compute_buffer);
            glBufferData(GL_SHADER_STORAGE_BUFFER, sizeof(std::uint32_t), nullptr, GL_STREAM_READ);
            gl_check("D24 point compute initialization");
        }
        // No sampling from an active render target; end the render pass first.
        render_pass.bind(GL_FRAMEBUFFER, 0);
        render_pass.end();
        glUseProgram(point_compute_program);
        glUniform2i(point_compute_position, x, y);
        glActiveTexture(GL_TEXTURE0); glBindSampler(0, 0); glBindTexture(GL_TEXTURE_2D, depth);
        glBindBufferBase(GL_SHADER_STORAGE_BUFFER, 0, point_compute_buffer);
        glDispatchCompute(1, 1, 1);
        glMemoryBarrier(GL_BUFFER_UPDATE_BARRIER_BIT);
        gl_check("D24 point compute dispatch");
        glBindBuffer(GL_COPY_READ_BUFFER, point_compute_buffer);
        const void* mapped = glMapBufferRange(GL_COPY_READ_BUFFER, 0, sizeof(value), GL_MAP_READ_BIT);
        if (mapped) {
            std::memcpy(&value, mapped, sizeof(value));
            ok = glUnmapBuffer(GL_COPY_READ_BUFFER) == GL_TRUE && value <= 0xffffffu;
        }
        gl_check("D24 point compute map");
    } catch (const std::exception& e) {
        std::fprintf(stderr, "starlet: point compute unavailable: %s\\n", e.what());
        ok = false;
    }
    glBindBufferBase(GL_SHADER_STORAGE_BUFFER, 0, 0);
    glBindBuffer(GL_COPY_READ_BUFFER, 0);
    glBindTexture(GL_TEXTURE_2D, 0);
    render_pass.bind(GL_FRAMEBUFFER, framebuffer);
    // Drain only errors from the speculative operation; context loss is fatal.
    for (unsigned i = 0; i < 16; ++i) {
        const auto error = glGetError();
        if (error == GL_NO_ERROR) break;
        if (error == GL_CONTEXT_LOST) throw std::runtime_error("D24 point compute context lost");
        ok = false;
    }
    return ok;
}

void GlesRenderer::Impl::read_depth_point(int x, int y, std::uint8_t* pixels, DepthStages& stages) {
    auto& p = point_compute;
    const auto mode = p.mode.load(std::memory_order_relaxed);
    if (!limits.auto_depth_compute || divisor != 1 || mode == 3) {
        read_depth(x, y, 1, 1, pixels, -1, &stages);
        return;
    }
    if (mode == 0) p.mode.store(1, std::memory_order_relaxed);
    constexpr unsigned trials = 16;
    const bool trial = point_trial < trials;
    const bool verify = trial || (++point_fast % 120 == 0);
    const bool compute_first = !trial || point_trial % 2 == 0;
    std::array<std::uint8_t,4> reference{};
    bool got_reference = false;
    std::uint64_t legacy_ns = 0;
    const auto legacy = [&] {
        const auto start = PipelineClock::now();
        read_depth(x,y,1,1,reference.data(),-1,&stages);
        legacy_ns = pipeline_elapsed(start);
        got_reference = true;
    };
    if (!compute_first) legacy();
    std::uint32_t z = 0;
    const auto start = PipelineClock::now();
    const bool ok = compute_depth_point(x,y,z);
    const auto compute_ns = pipeline_elapsed(start);
    stages.compute = compute_ns;
    p.attempts.fetch_add(1, std::memory_order_relaxed);
    p.ns.fetch_add(compute_ns, std::memory_order_relaxed);
    if ((verify || !ok) && !got_reference) legacy();
    const std::uint32_t ref = (std::uint32_t(reference[0]) << 16) |
                              (std::uint32_t(reference[1]) << 8) | reference[2];
    if (!ok || (verify && z != ref)) {
        p.failures.fetch_add(1, std::memory_order_relaxed);
        p.mode.store(3, std::memory_order_relaxed);
        std::fprintf(stderr, "starlet: D24 point compute fallback (%s)\\n", ok ? "exact value mismatch" : "driver error");
        std::memcpy(pixels, reference.data(), 4);
        return;
    }
    if (verify) p.matches.fetch_add(1, std::memory_order_relaxed);
    if (trial) {
        // The second method sees a settled GPU and cannot be timed fairly.
        // Alternate first methods, exclude the first two pairs (shader warmup).
        if (point_trial >= 2) {
            if (compute_first) point_first_ns += compute_ns;
            else point_legacy_ns += legacy_ns;
        }
        if (++point_trial == trials) {
            p.first_ns.store(point_first_ns, std::memory_order_relaxed);
            p.legacy_first_ns.store(point_legacy_ns, std::memory_order_relaxed);
            const bool faster = point_legacy_ns && point_first_ns * 100 < point_legacy_ns * 90;
            p.mode.store(faster ? 2 : 3, std::memory_order_relaxed);
            std::fprintf(stderr, "starlet: D24 point auto: %s (7 first reads each, compute %.3f ms, legacy %.3f ms, exact pairs %u)\\n",
                         faster ? "compute" : "legacy", point_first_ns / 7e6, point_legacy_ns / 7e6, trials);
        }
        // The comparison path is authoritative during qualification.
        std::memcpy(pixels, reference.data(), 4);
        return;
    }
    pixels[0] = std::uint8_t(z >> 16);
    pixels[1] = std::uint8_t(z >> 8);
    pixels[2] = std::uint8_t(z);
    pixels[3] = 255;
}

#if defined(STARLET_GX_TRACE)
GlesRenderer::GlesRenderer(GlesLimits limits)"""),
    ("try { g.read_depth(x, g.efb_height - 1 - y, 1, 1, pixel.data(), -1, &stage); }", "try { g.read_depth_point(x, g.efb_height - 1 - y, pixel.data(), stage); }"),
    ("    result.early_segments = p.early.load(std::memory_order_relaxed);", """    result.early_segments = p.early.load(std::memory_order_relaxed);
    const auto& pc = impl_->point_compute;
    result.depth_compute_attempts = pc.attempts.load(std::memory_order_relaxed);
    result.depth_compute_matches = pc.matches.load(std::memory_order_relaxed);
    result.depth_compute_failures = pc.failures.load(std::memory_order_relaxed);
    result.depth_compute_ns = pc.ns.load(std::memory_order_relaxed);
    result.depth_compute_first_ns = pc.first_ns.load(std::memory_order_relaxed);
    result.depth_legacy_first_ns = pc.legacy_first_ns.load(std::memory_order_relaxed);
    result.depth_compute_mode = pc.mode.load(std::memory_order_relaxed);"""),
])
edit("runtime/include/gcrt/sampler.hpp", [
    ("void sampler_start(unsigned hz);", """void sampler_start(unsigned hz);
// One-shot bounded sampling of the calling guest thread. Freeze only from
// that same thread before reading results; does not restart the sampler.
void sampler_start_bounded(unsigned hz, unsigned capacity);
void sampler_freeze_guest();"""),
])
edit("runtime/src/sampler.cpp", [
    ("Sample* samples = nullptr;", "Sample* samples = nullptr;\nstd::size_t sample_capacity = kSlots;"),
    ("    std::size_t n = taken.fetch_add(1);\n    if (n >= kSlots) return;", """    if (!running.load(std::memory_order_relaxed)) return;
    std::size_t n = taken.fetch_add(1);
    if (n >= sample_capacity) return;"""),
    ("void sampler_start_thread(pthread_t thread, unsigned hz) {\n    if (running) return;\n    samples = new Sample[kSlots];", """static void start_sampler(pthread_t thread, unsigned hz, std::size_t capacity) {
    if (running || samples) return;
    sample_capacity = capacity;
    samples = new Sample[sample_capacity];"""),
    ("            pthread_kill(guest, SIGPROF);", "            if (running.load(std::memory_order_relaxed)) pthread_kill(guest, SIGPROF);"),
    ("void sampler_report(unsigned top) {", """void sampler_start_thread(pthread_t thread, unsigned hz) { start_sampler(thread, hz, kSlots); }
void sampler_start_bounded(unsigned hz, unsigned capacity) {
    start_sampler(pthread_self(), std::max(1u, hz), std::clamp<std::size_t>(capacity, 1, kSlots));
}
void sampler_freeze_guest() {
    // Any already-pending SIGPROF sees running=false. The handler and report
    // execute on this same thread, so a report cannot observe a partial sample.
    if (samples && pthread_equal(pthread_self(), guest)) running.store(false, std::memory_order_relaxed);
}

void sampler_report(unsigned top) {"""),

])

p = root / "runtime/src/sampler.cpp"
s = p.read_text()
if s.count("std::min(taken.load(), kSlots)") != 2:
    raise SystemExit("dev6 sampler capacity source mismatch")
p.write_text(s.replace("std::min(taken.load(), kSlots)", "std::min(taken.load(), sample_capacity)"))

edit("frontend/src/frontend.cpp", [
    ("    limits.early_segment_records = !baseline_perf && !std::getenv(\"PNGC_LATE_GL_SEGMENTS\") &&\n        !std::getenv(\"GCRT_GL_INLINE\") ? 64 : 0;", """    limits.early_segment_records = !baseline_perf && std::getenv("PNGC_EARLY_GL_SEGMENTS") &&
        !std::getenv("PNGC_LATE_GL_SEGMENTS") && !std::getenv("GCRT_GL_INLINE") ? 64 : 0;
    limits.auto_depth_compute = limits.adaptive_depth_peek && limits.render_divisor == 1 &&
        !std::getenv("PNGC_LEGACY_DEPTH_POINT");
    log("D24 point: %s\\n", limits.auto_depth_compute ? "auto exact/timed compute vs legacy" : "legacy");"""),
    ("    static bool sampling = false;", """    static bool sampling = false;
    static unsigned slow_windows = 0;
    static std::uint64_t auto_profile_start = 0;
    static bool auto_profile_done = false;
    const bool auto_profile = !profile && !baseline_perf && !std::getenv("PNGC_NO_AUTO_CPU_PROFILE");"""),
    ("            const auto& prev = stats.gles;", """            const auto& prev = stats.gles;
            // No game-specific addresses, no timer/forced exit. Sample only after
            // two sustained slow, draw-heavy intervals, not the startup/menu.
            if (auto_profile && !auto_profile_done && now - stats.start >= 30000000000ull) {
                if (auto_profile_start) {
                    if (now - auto_profile_start >= 10000000000ull) {
                        sampler_freeze_guest();
                        log("CPU hotspot sample: finished (100 Hz wall samples; report interval includes diagnostic overhead)\\n");
                        sampler_report(20);
                        if (!capture.empty()) sampler_dump(capture + "/cpu-hotspots.txt");
                        auto_profile_done = true;
                    }
                } else {
                    const bool slow = frames / secs >= 5.0 && frames / secs < 23.0 &&
                        frames && (s.draws - stats.gles_draws) / frames >= 200 &&
                        r.depth_compute_mode != 1;
                    slow_windows = slow ? slow_windows + 1 : 0;
                    if (slow_windows >= 2) {
                        try {
                            sampler_start_bounded(100, 2048);
                            auto_profile_start = now;
                            log("CPU hotspot sample: started (10 s, 100 Hz; gameplay remains unlimited)\\n");
                        } catch (const std::exception& e) {
                            log("CPU hotspot sample unavailable: %s\\n", e.what());
                            auto_profile_done = true;
                        }
                    }
                }
            }
            stats.gles_draws = s.draws;
            log("D24 compute: mode=%u attempts=%llu exact=%llu failures=%llu ms=%.3f first_compute_ms=%.3f first_legacy_ms=%.3f\\n",
                r.depth_compute_mode, (unsigned long long)(r.depth_compute_attempts - prev.depth_compute_attempts),
                (unsigned long long)(r.depth_compute_matches - prev.depth_compute_matches),
                (unsigned long long)(r.depth_compute_failures - prev.depth_compute_failures),
                (r.depth_compute_ns - prev.depth_compute_ns) / 1e6,
                r.depth_compute_first_ns / 1e6, r.depth_legacy_first_ns / 1e6);"""),
    # Add at the end of the aggregate so existing positional initialization
    # need not change except to preserve the previous draw count.
    ("        unsigned captures = 0;\n    };\n    static Stats stats;", """        unsigned captures = 0;
        std::uint64_t gles_draws = 0;
    };
    static Stats stats;"""),
    ("stats.start, stats.captures};", "stats.start, stats.captures, stats.gles_draws};"),
    ("    limits.adaptive_depth_peek = true;\n    if (std::getenv(\"PNGC_HALF_EFB\"))", """    limits.adaptive_depth_peek = true;
    limits.auto_depth_compute = true;
    if (std::getenv("PNGC_HALF_EFB"))"""),
    ('    log("EFB adaptive depth probe: PASS (point/full parity, write invalidation, divisor=%d)\\n", limits.render_divisor);', '''    log("EFB adaptive depth probe: PASS (point/full parity, write invalidation, divisor=%d)\\n", limits.render_divisor);
    // Vary full 24-bit values and coordinates across distinct EFB writes.
    // Real GLES (llvmpipe in CI); not the fake GL unit-test context.
    if (limits.render_divisor == 1) {
        for (unsigned i = 0; i < 18; ++i) {
            clear.depth = (i * 0x102031u + 0x12345u) & 0xffffffu;
            probe.clear_efb(clear);
            compare(int((i * 37) % 640), int((i * 29) % 456));
        }
        const auto measured = probe.stats();
        if (measured.depth_compute_matches != 16)
            fatal("D24 compute parity qualification not completed");
        if (measured.depth_compute_failures || measured.depth_compute_attempts < 16 ||
            (measured.depth_compute_mode != 2 && measured.depth_compute_mode != 3))
            fatal("D24 compute qualification failed");
        log("D24 compute probe: PASS (exact point/full parity, auto timing selection)\\n");
    }'''),
])
print("dev6: legacy segments by default, validated D24 compute, bounded automatic CPU samples")
