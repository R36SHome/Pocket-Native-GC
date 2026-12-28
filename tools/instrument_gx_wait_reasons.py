#!/usr/bin/env python3
"""Instrument GX wait callers without changing synchronization semantics."""
from pathlib import Path
import sys

path = Path(sys.argv[1]) / "runtime/src/gx.cpp"
s = path.read_text()

def replace(old, new, count=1):
    global s
    if s.count(old) != count:
        raise SystemExit(f"GX profiler source mismatch: {old!r}: {s.count(old)} != {count}")
    s = s.replace(old, new)

replace("    WaitProfile queue_profile, drain_profile;", """    WaitProfile queue_profile, drain_profile;
    WaitProfile reason_profile[5];
    unsigned drain_reason = 0;""")
replace("        queue_profile = {}; drain_profile = {}; profile_last = now;", """        static const char* names[] = {"other", "cp_read", "cp_control", "replay", "gx_call"};
        for (unsigned i = 0; i < 5; ++i) {
            const auto& p = reason_profile[i];
            log("GX reason: %s calls=%llu blocked=%llu ms=%.3f max_ms=%.3f\\n",
                names[i], (unsigned long long)p.calls, (unsigned long long)p.blocked,
                p.ns / 1e6, p.max_ns / 1e6);
            reason_profile[i] = {};
        }
        queue_profile = {}; drain_profile = {}; profile_last = now;""")
replace("        ++p.calls;", """        ++p.calls;
        auto* reason = what[0] == 'f' ? nullptr : &reason_profile[drain_reason];
        if (reason) ++reason->calls;""")
replace("        p.max_ns = std::max(p.max_ns, elapsed);", """        p.max_ns = std::max(p.max_ns, elapsed);
        if (reason) {
            ++reason->blocked;
            reason->ns += elapsed;
            reason->max_ns = std::max(reason->max_ns, elapsed);
        }""")
replace("Worker* worker = nullptr;", """Worker* worker = nullptr;
// Scoped label on the guest thread; all existing waits remain intact.
struct DrainReason {
    Worker* w;
    unsigned previous;
    explicit DrainReason(unsigned reason) : w(worker), previous(w ? w->drain_reason : 0) {
        if (w) w->drain_reason = reason;
    }
    ~DrainReason() { if (w) w->drain_reason = previous; }
};""")
replace("        gx_drain();\n        if (o == 0x00)", "        { DrainReason reason(1); gx_drain(); }\n        if (o == 0x00)")
replace("if (!perf_mode || ((regs[o / 2] ^ v) & (kReadEnable | kGpLink))) gx_drain();", "if (!perf_mode || ((regs[o / 2] ^ v) & (kReadEnable | kGpLink))) { DrainReason reason(2); gx_drain(); }")
replace("    if (duplicate_prefix) {\n        if (worker", "    if (duplicate_prefix) {\n        DrainReason reason(3);\n        if (worker")
replace("    gx_post(task);\n    worker->drain();", "    DrainReason reason(4);\n    gx_post(task);\n    worker->drain();")
path.write_text(s)
print("GX wait caller instrumentation applied")
