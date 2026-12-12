#pragma once
#include <cstddef>
#include <cstdint>
#include <vector>

#include "hashing.hpp"

namespace dag {

class OpenMap {
public:
    explicit OpenMap(int valueCount, size_t initialCapacity = 1024) : valueCount_(valueCount) { allocate(initialCapacity); }

    int64_t* upsert(uint64_t a, uint64_t b) {
        if ((count_ + 1) * 2 > capacity()) grow();
        size_t i = slotOf(a, b);
        while (used_[i]) {
            if (ka_[i] == a && kb_[i] == b) return &values_[i * valueCount_];
            i = (i + 1) & mask_;
        }
        used_[i] = 1;
        ka_[i] = a;
        kb_[i] = b;
        ++count_;
        return &values_[i * valueCount_];
    }

    const int64_t* find(uint64_t a, uint64_t b) const {
        size_t i = slotOf(a, b);
        while (used_[i]) {
            if (ka_[i] == a && kb_[i] == b) return &values_[i * valueCount_];
            i = (i + 1) & mask_;
        }
        return nullptr;
    }

    template <class F>
    void forEach(F f) const {
        for (size_t i = 0; i < used_.size(); ++i)
            if (used_[i]) f(ka_[i], kb_[i], &values_[i * valueCount_]);
    }

    void addAll(const OpenMap& other) {
        other.forEach([&](uint64_t a, uint64_t b, const int64_t* v) {
            int64_t* t = upsert(a, b);
            for (int j = 0; j < valueCount_; ++j) t[j] += v[j];
        });
    }

    uint64_t orderIndependentHash() const {
        uint64_t sum = 0;
        forEach([&](uint64_t a, uint64_t b, const int64_t* v) {
            Hasher h;
            h.add(a).add(b);
            for (int j = 0; j < valueCount_; ++j) h.add(static_cast<uint64_t>(v[j]));
            sum += h.value();
        });
        return Hasher().add(count_).add(sum).value();
    }

    size_t size() const { return count_; }
    int valueCount() const { return valueCount_; }

private:
    size_t capacity() const { return used_.size(); }
    size_t slotOf(uint64_t a, uint64_t b) const { return static_cast<size_t>(mix64(a ^ mix64(b))) & mask_; }

    void allocate(size_t capacity) {
        size_t c = 16;
        while (c < capacity) c <<= 1;
        ka_.assign(c, 0);
        kb_.assign(c, 0);
        values_.assign(c * valueCount_, 0);
        used_.assign(c, 0);
        mask_ = c - 1;
        count_ = 0;
    }

    void grow() {
        std::vector<uint64_t> oa, ob;
        std::vector<int64_t> ov;
        std::vector<uint8_t> ou;
        oa.swap(ka_);
        ob.swap(kb_);
        ov.swap(values_);
        ou.swap(used_);
        allocate(ou.size() * 2);
        for (size_t i = 0; i < ou.size(); ++i) {
            if (!ou[i]) continue;
            int64_t* t = upsert(oa[i], ob[i]);
            for (int j = 0; j < valueCount_; ++j) t[j] = ov[i * valueCount_ + j];
        }
    }

    int valueCount_;
    std::vector<uint64_t> ka_, kb_;
    std::vector<int64_t> values_;
    std::vector<uint8_t> used_;
    size_t mask_ = 0;
    size_t count_ = 0;
};

}
