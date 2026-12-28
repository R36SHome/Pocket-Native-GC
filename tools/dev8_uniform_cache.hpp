#pragma once
#include <array>
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <utility>

// An offset cache for immutable data within a single submission segment.
// A sampled fingerprint is ONLY an index: reuse requires a full byte comparison,
// a matching size/declared range, and a matching segment generation.
namespace pngc_dev8 {
class UniformCache {
    struct Entry {
        std::uint64_t segment = 0, fingerprint = 0;
        std::size_t bytes = 0, declared = 0;
        std::uint32_t offset = 0;
    };
    // Two MRU ways per set; bounded, no allocations, offsets survive vector moves.
    std::array<std::array<Entry, 2>, 256> entries_{};
    static std::uint64_t sample(const std::uint8_t* p, std::size_t bytes, std::size_t declared) {
        std::uint64_t h = (bytes + 1) * 0x9e3779b97f4a7c15ull ^ declared;
        if (bytes < 8) {
            for (std::size_t i = 0; i < bytes; ++i) h = (h ^ p[i]) * 0x100000001b3ull;
            return h;
        }
        for (std::size_t i : {std::size_t{0}, std::min(std::size_t{8}, bytes - 8), (bytes - 8) / 2, bytes - 8}) {
            std::uint64_t value;
            std::memcpy(&value, p + i, sizeof value);
            h = (h ^ value) * 0x9e3779b97f4a7c15ull;
            h ^= h >> 29;
        }
        return h;
    }
public:
    template<class Arena, class Append>
    std::pair<std::uint32_t, bool> intern(std::uint64_t segment, const Arena& arena,
                                         const void* data, std::size_t bytes, std::size_t declared, Append append) {
        const auto hash = sample(static_cast<const std::uint8_t*>(data), bytes, declared);
        auto& ways = entries_[hash & (entries_.size() - 1)];
        for (std::size_t i = 0; i < ways.size(); ++i) {
            const auto& e = ways[i];
            if (e.segment == segment && e.fingerprint == hash && e.bytes == bytes && e.declared == declared &&
                e.offset <= arena.size() && bytes <= arena.size() - e.offset &&
                !std::memcmp(arena.data() + e.offset, data, bytes)) {
                const auto offset = e.offset;
                if (i) std::swap(ways[0], ways[i]);
                return {offset, true};
            }
        }
        const auto offset = append();
        ways[1] = ways[0];
        ways[0] = {segment, hash, bytes, declared, offset};
        return {offset, false};
    }
};
} // namespace pngc_dev8
