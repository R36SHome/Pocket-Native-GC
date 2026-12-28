#!/usr/bin/env python3
"""Lossless per-segment uniform interning, exact adjacent record coalescing,
resident-only empty upload avoidance, and GL submission stage counters."""
from pathlib import Path
import shutil
import sys
root = Path(sys.argv[1])
star = root / "third_party/starlet"

def edit(path, changes):
    s = path.read_text()
    for old, new in changes:
        if s.count(old) != 1:
            raise SystemExit(f"dev8 source mismatch: {path}: {old!r}")
        s = s.replace(old, new)
    path.write_text(s)

shutil.copyfile(Path(__file__).with_name("dev8_uniform_cache.hpp"), star / "src/gx/gles/pngc_uniform_cache.hpp")
edit(star / "include/starlet/gx/gles/direct.hpp", [
    ("    bool vertex_fog = false;\n", """    bool vertex_fog = false;
    // Opt-in from the handheld frontend. No new shader variants or draw ordering.
    bool optimize_submission = false;
"""),
    ("    std::uint64_t uniform_blocks = 0, shared_blocks = 0, uniform_bytes = 0;", """    std::uint64_t uniform_blocks = 0, shared_blocks = 0, uniform_bytes = 0;
    std::uint64_t dev8_uniform_reuses = 0, dev8_uniform_payload_saved = 0;
    std::uint64_t dev8_equivalent_merges = 0, dev8_empty_uploads_skipped = 0;
    std::uint64_t dev8_upload_ns = 0, dev8_draw_ns = 0;"""),
])
edit(star / "src/gx/gles/direct.cpp", [
    ('#include "gl_util.hpp"', '#include "gl_util.hpp"\n#include "pngc_uniform_cache.hpp"'),
    ("    GlesDirectStats stats;\n", """    GlesDirectStats stats;
    pngc_dev8::UniformCache uniform_cache;
    std::atomic<std::uint64_t> dev8_empty_uploads{0}, dev8_upload_ns{0}, dev8_draw_ns{0};
"""),
    ("""    // Position (unless the CPU transforms the batch), normal when read, then each texgen's rows. latches name the rows.""",
     """    // Intern only bytes already immutable in this segment. The cache stores
    // offsets, not pointers, and compares the full payload after a sampled lookup.
    std::uint32_t intern_uniform(const void* data, std::size_t bytes, std::size_t declared, std::uint64_t& allocated) {
        if (!limits.optimize_submission) {
            ++allocated;
            return append_block(data, bytes, declared);
        }
        const auto result = uniform_cache.intern(segment, uniforms, data, bytes, declared,
            [&] { return append_block(data, bytes, declared); });
        if (result.second) {
            ++stats.dev8_uniform_reuses;
            stats.dev8_uniform_payload_saved += bytes;
        } else ++allocated;
        return result.first;
    }
    // Position (unless the CPU transforms the batch), normal when read, then each texgen's rows. latches name the rows."""),
    ("""        const auto offset = append_block(draw_rows.data(), bytes, transform_matrix_bytes);
        last_matrices = {true, segment, draw_row_count, offset};
        ++stats.uniform_blocks;""",
     """        const auto offset = intern_uniform(draw_rows.data(), bytes, transform_matrix_bytes, stats.uniform_blocks);
        last_matrices = {true, segment, draw_row_count, offset};"""),
    ("""            offset = append_block(built, transform_shared_bytes, transform_shared_bytes);
            ++stats.shared_blocks;""",
     """            offset = intern_uniform(built, transform_shared_bytes, transform_shared_bytes, stats.shared_blocks);"""),
    ("""            offset = append_block(shared_block.post.data(), transform_post_bytes, transform_post_bytes);
            ++stats.shared_blocks;""",
     """            offset = intern_uniform(shared_block.post.data(), transform_post_bytes, transform_post_bytes, stats.shared_blocks);"""),
    ("""    // Instances the previous record when only the position and normal matrix differ.""",
     """    // Different snapshot indices can still refer to the very same immutable
    // raster/texture plan and TEV values. Do not use fuzzy float comparisons or
    // merge two-pass constant-alpha work. No reordering or cross-segment merging.
    bool mergeable_state(std::uint32_t a, std::uint32_t b) const {
        if (a == b) return true;
        if (!limits.optimize_submission) return false;
        const auto& x = states[a]; const auto& y = states[b];
        return x.expanded == y.expanded && x.raster == y.raster &&
               x.textures == y.textures && x.tev == y.tev &&
               raster_states[x.raster].raster.alpha_factors != 2;
    }
    // Instances the previous record when only the position and normal matrix differ."""),
    ("""                    if (last.resident && !last.instances && last.program == &p && last.state == last_state.index && last.blocks == blocks &&
                        last.latches == latches && last.textures == last_textures.textures && last.samplers == last_textures.samplers &&
                        follows(last) && raster_states[states[last.state].raster].raster.alpha_factors != 2) {
                        last.count += count;""",
     """                    if (last.resident && !last.instances && last.program == &p && last.blocks == blocks &&
                        last.latches == latches && last.textures == last_textures.textures && last.samplers == last_textures.samplers &&
                        follows(last) && raster_states[states[last.state].raster].raster.alpha_factors != 2 &&
                        mergeable_state(last.state, last_state.index)) {
                        if (last.state != last_state.index) ++stats.dev8_equivalent_merges;
                        last.count += count;"""),
    ("""            if (!last.resident && last.program == &p && last.state == state && last.blocks == blocks &&
                last.run == run_index && last.textures == bound && last.samplers == samplers_used &&
                last.latches == latches && last.first + last.count == first) {
                last.count += count;""",
     """            if (!last.resident && last.program == &p && last.blocks == blocks &&
                last.run == run_index && last.textures == bound && last.samplers == samplers_used &&
                last.latches == latches && last.first + last.count == first && mergeable_state(last.state, state)) {
                if (last.state != state) ++stats.dev8_equivalent_merges;
                last.count += count;"""),
    ("""        std::optional<sync_stats::Task> phase(std::in_place, "seg: buffer data");
        if (!seg.dynamic_vertices.empty()) {""",
     """        std::optional<sync_stats::Task> phase(std::in_place, "seg: buffer data");
        const auto dev8_upload_start = std::chrono::steady_clock::now();
        const bool resident_only = limits.optimize_submission &&
            std::all_of(records.begin(), records.end(), [](const Record& r) { return r.resident; });
        if (!seg.dynamic_vertices.empty()) {"""),
    ("""        glBindBuffer(GL_ARRAY_BUFFER, vbo);
        glBufferData(GL_ARRAY_BUFFER, static_cast<GLsizeiptr>(seg.vertices.size()), seg.vertices.data(), GL_STREAM_DRAW);
        glBindVertexArray(vao);
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, ibo);
        glBufferData(GL_ELEMENT_ARRAY_BUFFER, static_cast<GLsizeiptr>(seg.indices.size() * 4), seg.indices.data(), GL_STREAM_DRAW);""",
     """        // A resident-only segment never reads the ordinary dynamic VBO/IBO.
        // Avoid pointless zero-sized driver allocations; still bind the normal
        // VAO and always upload any dynamic split columns and the uniform buffer.
        if (!resident_only || !seg.vertices.empty()) {
            glBindBuffer(GL_ARRAY_BUFFER, vbo);
            glBufferData(GL_ARRAY_BUFFER, static_cast<GLsizeiptr>(seg.vertices.size()), seg.vertices.data(), GL_STREAM_DRAW);
        } else dev8_empty_uploads.fetch_add(1, std::memory_order_relaxed);
        glBindVertexArray(vao);
        if (!resident_only || !seg.indices.empty()) {
            glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, ibo);
            glBufferData(GL_ELEMENT_ARRAY_BUFFER, static_cast<GLsizeiptr>(seg.indices.size() * 4), seg.indices.data(), GL_STREAM_DRAW);
        } else dev8_empty_uploads.fetch_add(1, std::memory_order_relaxed);"""),
    ("""        phase.emplace("seg: draws");
        const bool depth""",
     """        phase.emplace("seg: draws");
        const auto dev8_draw_start = std::chrono::steady_clock::now();
        dev8_upload_ns.fetch_add(std::chrono::duration_cast<std::chrono::nanoseconds>(
            dev8_draw_start - dev8_upload_start).count(), std::memory_order_relaxed);
        const bool depth"""),
    ("""        gl_check("direct GX segment");
        ++stats.segments;""",
     """        gl_check("direct GX segment");
        dev8_draw_ns.fetch_add(std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::steady_clock::now() - dev8_draw_start).count(), std::memory_order_relaxed);
        ++stats.segments;"""),
    ("""    result.unready_draws = impl_->unready_draws.load();""",
     """    result.unready_draws = impl_->unready_draws.load();
    result.dev8_empty_uploads_skipped = impl_->dev8_empty_uploads.load(std::memory_order_relaxed);
    result.dev8_upload_ns = impl_->dev8_upload_ns.load(std::memory_order_relaxed);
    result.dev8_draw_ns = impl_->dev8_draw_ns.load(std::memory_order_relaxed);"""),
])
edit(root / "frontend/src/frontend.cpp", [
    ("// Synthetic GPU depth test: compare real packed values with the original",
     """bool dev8_submission_enabled() {
    return !std::getenv("PNGC_BASELINE_PERF") && !std::getenv("PNGC_LEGACY_DRAW_SUBMIT");
}
void log_dev8_submission(bool enabled) {
    log("Dev8: GX draw submission=%s\\n", enabled ? "exact uniform reuse, adjacent state merge, resident upload skip" : "legacy");
}
// Synthetic GPU depth test: compare real packed values with the original"""),
    ("""void adaptive_depth_probe() {
    sg::GlesLimits limits;""", """void adaptive_depth_probe() {
    sg::GlesLimits limits;
    limits.direct.optimize_submission = dev8_submission_enabled();"""),
    ("""void xfb_probe(int w, int h) {
    sg::GlesLimits limits;""", """void xfb_probe(int w, int h) {
    sg::GlesLimits limits;
    limits.direct.optimize_submission = dev8_submission_enabled();"""),
    ("""    if (std::getenv("PNGC_DISPLAY_PROBE")) {
        if (std::getenv("PNGC_MENU_PROBE")) {""", """    if (std::getenv("PNGC_DISPLAY_PROBE")) {
        log_dev8_submission(dev8_submission_enabled());
        if (std::getenv("PNGC_MENU_PROBE")) {"""),
    ("""            sg::GlesLimits probe_limits;
            probe_limits.direct.program_cache = cache;""", """            sg::GlesLimits probe_limits;
            probe_limits.direct.optimize_submission = dev8_submission_enabled();
            probe_limits.direct.program_cache = cache;"""),
    ("""    log("GL pipeline: early_segment_records=%zu (0=original segmentation)\\n", limits.early_segment_records);""",
     """    limits.direct.optimize_submission = dev8_submission_enabled();
    log_dev8_submission(limits.direct.optimize_submission);
    log("GL pipeline: early_segment_records=%zu (0=original segmentation)\\n", limits.early_segment_records);"""),
    ("""            log("Shaders cache: hits=%llu misses=%llu stored=%llu rejected=%llu store_failures=%llu\\n",""",
     """            log("GX submit: uniform_reuses=%llu payload_saved_kb=%.1f equivalent_merges=%llu empty_uploads_skipped=%llu upload_ms=%.3f draw_ms=%.3f (host GL thread)\\n",
                (unsigned long long)(d.dev8_uniform_reuses - o.dev8_uniform_reuses),
                (d.dev8_uniform_payload_saved - o.dev8_uniform_payload_saved) / 1024.0,
                (unsigned long long)(d.dev8_equivalent_merges - o.dev8_equivalent_merges),
                (unsigned long long)(d.dev8_empty_uploads_skipped - o.dev8_empty_uploads_skipped),
                (d.dev8_upload_ns - o.dev8_upload_ns) / 1e6, (d.dev8_draw_ns - o.dev8_draw_ns) / 1e6);
            log("Shaders cache: hits=%llu misses=%llu stored=%llu rejected=%llu store_failures=%llu\\n","""),
])
# Fake GLES integration: check A/B/A byte identity, actual upload savings and
# segment reset. Repeat a full resident/changed geometry test with dev8 on.
edit(star / "tests/gx/gles/renderer_tests.cpp", [
    ("void direct_uniform_blocks() {", """void dev8_uniform_reuse() {
    fake::uniform_alignment = 16;
    const auto run = [](bool optimized) {
        fake::uniform_bindings.clear();
        GlesLimits limits; limits.direct.optimize_submission = optimized;
        GlesRenderer renderer(limits); Fixture f; lit_two_matrices(f);
        const auto draw = [&] { renderer.draw_direct(f.decoder.state(), f.command(), f.memory); };
        for (float x : {1.0f, 2.0f, 1.0f}) { f.f(3, x); draw(); }
        renderer.wait_until_idle();
        const auto first = renderer.stats().direct;
        check(first.draws == 3 && first.submissions == 3, "dev8 keeps different contiguous matrix draws");
        const auto at = fake::uniform_bindings.at(2).first;
        TransformUniforms full; direct_transform_uniforms(f.decoder.state(), full);
        check(same_lanes(at, 0, full.position[0]), "dev8 A/B/A restores the exact original matrix row");
        check(first.uniform_blocks == (optimized ? 2u : 3u), "dev8 nonadjacent equal matrix reuses one block");
        check(first.dev8_uniform_reuses == (optimized ? 1u : 0u), "dev8 reuse counter");
        draw(); renderer.wait_until_idle();
        check(renderer.stats().direct.uniform_blocks == first.uniform_blocks + 1, "dev8 offsets do not survive segment reset");
        return first.uniform_bytes;
    };
    const auto baseline = run(false);
    check(run(true) < baseline, "dev8 lowers actual uniform buffer upload size");
    fake::uniform_alignment = 0;
}
void direct_uniform_blocks() {"""),
    ("void direct_geometry_cache() {", "void direct_geometry_cache(bool dev8 = false) {"),
    ("""    draw.vertices = {fifo.data(), fifo.size()};
    GlesRenderer renderer;
    // Without a source, as for a port's own vertices, the payload is cached once its content repeats.""",
     """    draw.vertices = {fifo.data(), fifo.size()};
    GlesLimits limits; limits.direct.optimize_submission = dev8;
    GlesRenderer renderer(limits);
    // Without a source, as for a port's own vertices, the payload is cached once its content repeats."""),
    ("""    check(s.vertex_bytes == streamed, "cached geometry draws from resident buffers without streaming");""",
     """    check(s.vertex_bytes == streamed, "cached geometry draws from resident buffers without streaming");
    if (dev8) check(s.dev8_empty_uploads_skipped >= 2, "dev8 skips empty VBO/IBO updates for resident geometry");"""),
    ("        direct_geometry_cache();", "        direct_geometry_cache();\n        direct_geometry_cache(true);"),
    ("        direct_uniform_blocks();", "        direct_uniform_blocks();\n        dev8_uniform_reuse();"),
])
print("dev8: exact uniform interning, adjacent compatible state merging, resident upload avoidance, submission timings")
