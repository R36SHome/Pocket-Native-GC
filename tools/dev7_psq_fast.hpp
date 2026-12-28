#pragma once

// Generic, integer GQR fast path. Keep the established memory accessors:
// no fused stores, changed byte ordering, skipped MMIO or guest-specific code.
#include "gcrt/recomp.h"
#include <limits>

namespace pngc_psq {

template<class T> inline double load_lane(uint8_t* m, uint32_t ea, float factor) {
    const uint32_t raw = sizeof(T) == 1 ? gc_ld8(m, ea) : gc_ld16(m, ea);
    // Original gqr_load converts to float and multiplies in float.
    return static_cast<double>(static_cast<float>(static_cast<T>(raw)) * factor);
}

template<class T> inline void load_integer(uint8_t* m, uint32_t ea, uint32_t w, uint32_t gqr,
                                              double* ps0, double* ps1) {
    const float factor = gqr_pow2_(-gqr_exponent_(gqr >> 24));
    *ps0 = load_lane<T>(m, ea, factor);
    *ps1 = w ? 1.0 : load_lane<T>(m, ea + sizeof(T), factor);
}

template<class T> inline void store_lane(uint8_t* m, uint32_t ea, float factor, double value) {
    const float f = static_cast<float>(value);
    int32_t integer = 0;
    if (f == f) { // original NaN rule: zero before scaling
        const float scaled = f * factor;
        constexpr float low = static_cast<float>(std::numeric_limits<T>::min());
        constexpr float high = static_cast<float>(std::numeric_limits<T>::max());
        const float clamped = scaled < low ? low : scaled > high ? high : scaled;
        integer = static_cast<int32_t>(clamped);
    }
    // Same individual guest stores as the reference, including write tracking.
    if constexpr (sizeof(T) == 1) gc_st8(m, ea, static_cast<uint32_t>(integer));
    else gc_st16(m, ea, static_cast<uint32_t>(integer));
}

template<class T> inline void store_integer(uint8_t* m, uint32_t ea, uint32_t w, uint32_t gqr,
                                               double ps0, double ps1) {
    const float factor = gqr_scale_(gqr >> 8);
    store_lane<T>(m, ea, factor, ps0);
    if (!w) store_lane<T>(m, ea + sizeof(T), factor, ps1);
}

// Preserve the established path for float/reserved GQRs and every MMIO case,
// including second-lane address rollover. No new memory assumptions.
inline bool ordinary_pair(uint32_t ea, uint32_t w, uint32_t type) {
    const uint32_t size = (type == 4 || type == 6) ? 1u : 2u;
    return !gc_is_io(ea) && (w || !gc_is_io(ea + size));
}

inline void load(gc_ctx* c, uint8_t* m, uint32_t ea, uint32_t w, uint32_t i,
                 double* ps0, double* ps1) {
    const uint32_t gqr = c->gqr[i], type = gqr_load_type(gqr);
    if (type < 4 || !ordinary_pair(ea, w, type)) {
        gc_psq_l(c, m, ea, w, i, ps0, ps1);
        return;
    }
    switch (type) {
    case 4: load_integer<uint8_t>(m, ea, w, gqr, ps0, ps1); break;
    case 5: load_integer<uint16_t>(m, ea, w, gqr, ps0, ps1); break;
    case 6: load_integer<int8_t>(m, ea, w, gqr, ps0, ps1); break;
    case 7: load_integer<int16_t>(m, ea, w, gqr, ps0, ps1); break;
    }
}

inline void store(gc_ctx* c, uint8_t* m, uint32_t ea, uint32_t w, uint32_t i,
                  double ps0, double ps1) {
    const uint32_t gqr = c->gqr[i], type = gqr_store_type(gqr);
    if (type < 4 || !ordinary_pair(ea, w, type)) {
        gc_psq_st(c, m, ea, w, i, ps0, ps1);
        return;
    }
    switch (type) {
    case 4: store_integer<uint8_t>(m, ea, w, gqr, ps0, ps1); break;
    case 5: store_integer<uint16_t>(m, ea, w, gqr, ps0, ps1); break;
    case 6: store_integer<int8_t>(m, ea, w, gqr, ps0, ps1); break;
    case 7: store_integer<int16_t>(m, ea, w, gqr, ps0, ps1); break;
    }
}

} // namespace pngc_psq
