#pragma once
#include <cstdint>

namespace dag {

constexpr uint64_t kHashSeed = 0x84222325cbf29ce4ULL;
constexpr uint64_t kGolden = 0x9E3779B97F4A7C15ULL;

inline uint64_t mix64(uint64_t z) {
    z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
    z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
    return z ^ (z >> 31);
}

inline uint64_t combine(uint64_t h, uint64_t v) {
    return mix64(h ^ (v + kGolden + (h << 6) + (h >> 2)));
}

struct Hasher {
    uint64_t h = kHashSeed;
    Hasher& add(uint64_t v) {
        h = combine(h, v);
        return *this;
    }
    uint64_t value() const { return h; }
};

}
