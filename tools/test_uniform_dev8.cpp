#include "dev8_uniform_cache.hpp"
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdio>
#include <random>
#include <vector>

int main() {
    pngc_dev8::UniformCache cache;
    std::vector<std::uint8_t> arena;
    std::uint64_t segment = 1;
    unsigned hit = 0, miss = 0;
    auto use = [&](const auto& data, std::size_t declared) {
        const auto result = cache.intern(segment, arena, data.data(), data.size(), declared, [&] {
            arena.resize((arena.size() + 15) & ~std::size_t{15});
            const auto offset = static_cast<std::uint32_t>(arena.size());
            arena.insert(arena.end(), data.begin(), data.end());
            return offset;
        });
        assert(result.first % 16 == 0);
        assert(result.first + data.size() <= arena.size());
        assert(!std::memcmp(arena.data() + result.first, data.data(), data.size()));
        if (result.second) ++hit; else ++miss;
        return result;
    };
    std::array<std::uint8_t, 160> a{}, b{};
    // Identical sampled keys; only the full memcmp distinguishes these two.
    b[47] = 0xff;
    const auto aa = use(a, 1536); assert(!aa.second);
    const auto bb = use(b, 1536); assert(!bb.second && bb.first != aa.first);
    assert(use(a, 1536) == std::make_pair(aa.first, true));
    assert(use(b, 1536) == std::make_pair(bb.first, true));
    assert(!use(a, 1024).second); // different declared range
    assert(!use(std::array<std::uint8_t, 32>{}, 1536).second); // different payload length
    ++segment; arena.clear();
    assert(!use(a, 1536).second); // same offsets but not the same generation
    assert(use(a, 1536).second);
    std::mt19937 rng(0x8c0ffee);
    std::array<std::array<std::uint8_t, 160>, 97> values{};
    for (auto& data : values) {
        for (unsigned i = 0; i < 20; ++i) data[rng() % data.size()] = static_cast<std::uint8_t>(rng());
    }
    for (unsigned i = 0; i < 30000; ++i) {
        if (i % 257 == 0) { ++segment; arena.clear(); }
        use(values[rng() % values.size()], (rng() & 1) ? 1024 : 1536);
    }
    assert(hit > 1000 && miss > 1000);
    std::printf("Dev8 uniform cache: PASS (%u exact hits, %u inserts; collisions, ranges, segment reset, reallocations)\n",hit,miss);
}
