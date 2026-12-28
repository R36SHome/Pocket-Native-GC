#!/usr/bin/env python3
"""Keep synchronous GX barriers; avoid premature wakes and recycle consumed FIFO
storage. Optimize legal integer paired-single helpers with the same memory accessors."""
from pathlib import Path
import shutil
import sys
root=Path(sys.argv[1])
def edit(path, changes):
    p=root/path
    s=p.read_text()
    for old,new in changes:
        if s.count(old)!=1: raise SystemExit(f"dev7 source mismatch in {path}: {old!r}")
        s=s.replace(old,new)
    p.write_text(s)

edit("runtime/src/gx.cpp", [
    ("#include <algorithm>\n", "#include <algorithm>\n#include <array>\n"),
    ("struct Worker {", """// Baseline/legacy mode keeps the original shared notification and allocation path.
const bool optimized_worker = !std::getenv("PNGC_BASELINE_PERF") && !std::getenv("PNGC_LEGACY_GX_WORKER");
struct Worker {"""),
    ("    std::condition_variable work, progress;", """    std::condition_variable work, progress, drained;
    // Protected by mutex. No change to the predicates or guest-visible FIFO.
    unsigned space_waiters = 0, drain_waiters = 0;
    std::array<std::vector<std::uint8_t>, 8> spare_bytes;
    unsigned spare_count = 0;
    std::uint64_t worker_items = 0, drain_wakes = 0, premature_wakes = 0;
    std::uint64_t drain_signals = 0, space_signals = 0, avoided_signals = 0;
    std::uint64_t recycled = 0, reused = 0, reuse_misses = 0;"""),
    ("""                {
                    std::lock_guard<std::mutex> lock(mutex);
                    queued -= item.bytes.size();
                    busy = false;
                }
                progress.notify_all();""", """                bool notify_space = false, notify_drain = false;
                {
                    std::lock_guard<std::mutex> lock(mutex);
                    const auto consumed = item.bytes.size();
                    queued -= consumed;
                    busy = false;
                    ++worker_items;
                    if (optimized_worker) {
                        // feed/task and progress publication have completed; only now
                        // may the guest reuse this owned byte vector. Bound pool memory.
                        if (consumed && spare_count < spare_bytes.size() &&
                            item.bytes.capacity() >= kFeedThreshold &&
                            item.bytes.capacity() <= 16 * 1024) {
                            item.bytes.clear();
                            spare_bytes[spare_count++].swap(item.bytes);
                            ++recycled;
                        }
                        // Space and drain predicates are different. An intermediate
                        // item cannot satisfy a drain; do not wake its waiter yet.
                        notify_space = consumed && space_waiters;
                        notify_drain = items.empty() && drain_waiters;
                        if (notify_space) ++space_signals;
                        if (notify_drain) ++drain_signals;
                        if (!notify_space && !notify_drain) ++avoided_signals;
                    }
                }
                if (!optimized_worker || notify_space) progress.notify_all();
                if (optimized_worker && notify_drain) drained.notify_all();"""),
    ("        queue_profile = {}; drain_profile = {}; profile_last = now;", """        log("GX worker: mode=%s items=%llu drain_wakes=%llu premature_wakes=%llu drain_signals=%llu space_signals=%llu avoided_signals=%llu recycled=%llu reused=%llu reuse_misses=%llu\\n",
            optimized_worker ? "targeted" : "legacy", (unsigned long long)worker_items,
            (unsigned long long)drain_wakes, (unsigned long long)premature_wakes,
            (unsigned long long)drain_signals, (unsigned long long)space_signals,
            (unsigned long long)avoided_signals, (unsigned long long)recycled,
            (unsigned long long)reused, (unsigned long long)reuse_misses);
        worker_items = drain_wakes = premature_wakes = drain_signals = space_signals = avoided_signals = 0;
        recycled = reused = reuse_misses = 0;
        queue_profile = {}; drain_profile = {}; profile_last = now;"""),
    ("        progress.wait(lock, ready);", """        const bool space = what[0] == 'f';
        auto& waiters = space ? space_waiters : drain_waiters;
        auto& cv = optimized_worker && !space ? drained : progress;
        ++waiters;
        // Test the identical predicate under the identical mutex. Count actual
        // wakes, including spurious ones, without spinning or skipping a wait.
        while (!ready()) {
            cv.wait(lock);
            if (!space) {
                ++drain_wakes;
                if (!ready()) ++premature_wakes;
            }
        }
        --waiters;"""),
    ("""    void post(Item item, std::size_t limit) {
        std::unique_lock<std::mutex> lock(mutex);
        wait(lock, "full graphics queue", [&] { return !queued || queued + item.bytes.size() <= limit; });
        queued += item.bytes.size();
        items.push_back(std::move(item));
        work.notify_one();
    }""", """    void post(Item item, std::size_t limit, std::vector<std::uint8_t>* replacement = nullptr) {
        std::unique_lock<std::mutex> lock(mutex);
        wait(lock, "full graphics queue", [&] { return !queued || queued + item.bytes.size() <= limit; });
        if (optimized_worker && replacement) {
            if (spare_count) {
                replacement->swap(spare_bytes[--spare_count]);
                ++reused;
            } else ++reuse_misses;
        }
        queued += item.bytes.size();
        items.push_back(std::move(item));
        work.notify_one();
    }"""),
    ("        pending.reserve(kFeedThreshold + GC_GATHER_BATCH);\n        worker->post(std::move(item), cp.queue_limit());", """        if (optimized_worker) {
            worker->post(std::move(item), cp.queue_limit(), &pending);
            pending.reserve(kFeedThreshold + GC_GATHER_BATCH);
        } else {
            pending.reserve(kFeedThreshold + GC_GATHER_BATCH);
            worker->post(std::move(item), cp.queue_limit());
        }"""),
])
# Import the original ABI names. Existing cached generated code still calls the
# same symbols, so this optimization needs no rebuilt translation/cache.
shutil.copyfile(Path(__file__).with_name("dev7_psq_fast.hpp"),root/"backend/psq_fast.hpp")
edit("backend/loader.cpp", [
    ('#include "gcrt/sampler.hpp"', '#include "gcrt/sampler.hpp"\n#include "psq_fast.hpp"'),
    ("    gc_psq_l(c, gc_mem, ea, w, i, &r.ps0, &r.ps1);", """    static const bool fast = !std::getenv("PNGC_BASELINE_PERF") && !std::getenv("PNGC_LEGACY_PSQ");
    if (fast) pngc_psq::load(c, gc_mem, ea, w, i, &r.ps0, &r.ps1);
    else gc_psq_l(c, gc_mem, ea, w, i, &r.ps0, &r.ps1);"""),
    ("    gc_psq_st(c, gc_mem, ea, w, i, ps0, ps1);", """    static const bool fast = !std::getenv("PNGC_BASELINE_PERF") && !std::getenv("PNGC_LEGACY_PSQ");
    if (fast) pngc_psq::store(c, gc_mem, ea, w, i, ps0, ps1);
    else gc_psq_st(c, gc_mem, ea, w, i, ps0, ps1);"""),
])
edit("frontend/src/frontend.cpp", [
    ('    log("D24 point: %s\\n", limits.auto_depth_compute ? "auto exact/timed compute vs legacy" : "legacy");',
     '''    log("D24 point: %s\\n", limits.auto_depth_compute ? "auto exact/timed compute vs legacy" : "legacy");
    log("Dev7: GX worker=%s; integer PSQ=%s\\n",
        baseline_perf || std::getenv("PNGC_LEGACY_GX_WORKER") ? "legacy" : "targeted notifications/reuse",
        baseline_perf || std::getenv("PNGC_LEGACY_PSQ") ? "legacy" : "specialized legal integer GQR");'''),
])
# Existing gx_sync_run tests FIFO wrap, full queue, token/snapshot ordering.
# Extend it to ensure multiple tasks plus a true CP link-off wait remain ordered.
edit("tests/gx_sync_run.cpp", [
    ('    check(stopped > 0x8000 && stopped <= 0x10000, "the guest waits when its FIFO is full");',
     '''    check(stopped > 0x8000 && stopped <= 0x10000, "the guest waits when its FIFO is full");
    gcrt::gx_drain();
    // Hold a multi-item burst chain, then release it from a separate thread.
    // The CP link-off barrier must still wait for the actual decoded bytes and
    // every FIFO-ordered task, regardless of which wake implementation is used.
    const auto fed_before = fake.fed.load();
    fake.hold = true;
    constexpr unsigned words = 2048;
    for (unsigned i = 0; i < words; ++i) gcrt::write32(0xCC008000u, 0u);
    std::atomic<unsigned> tasks{0};
    std::atomic<bool> ordered{true};
    for (unsigned i = 0; i < 12; ++i) gcrt::gx_post([&, i] {
        if (fake.fed.load() != fed_before + words * 4 || tasks.fetch_add(1) != i) ordered = false;
    });
    check(tasks.load() == 0, "pending GX tasks remain blocked");
    std::thread release([&] {
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
        fake.hold = false;
    });
    gcrt::write16(0xCC000002u, 0x01);
    release.join();
    check(fake.fed.load() == fed_before + words * 4 && tasks.load() == 12 && ordered.load(),
          "CP link-off drains all preceding FIFO bytes and tasks in exact order");
    gcrt::gx_drain();
    std::printf("GX worker dev7: PASS (ordered chain, CP link-off, queue space)\\n");'''),
])
print("dev7: targeted GX worker notifications, bounded FIFO buffer pool, integer PSQ specialization")
