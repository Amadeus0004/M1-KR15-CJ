#include "hashing.hpp"
#include "workload.hpp"

namespace dag {

uint64_t foldDependencies(const Node& node, const std::vector<ResultSlot>& results) {
    Hasher h;
    for (int d : node.deps) h.add(results[d].value);
    return h.value();
}

uint64_t finalChecksum(const Graph& g, const std::vector<ResultSlot>& results) {
    Hasher h;
    for (int s : g.sinks) h.add(results[s].value);
    return h.value();
}

uint64_t abstractTaskWork(uint64_t id, uint64_t dependencyHash, uint64_t iterations) {
    uint64_t state = (id * kGolden) ^ dependencyHash;
    for (uint64_t i = 0; i < iterations; ++i) {
        state = state * 6364136223846793005ULL + 1442695040888963407ULL;
        state ^= state >> 29;
    }
    return state;
}

AbstractWorkload::AbstractWorkload(const Graph& graph, uint64_t iterationsPerUnit)
    : graph_(graph), iterationsPerUnit_(iterationsPerUnit) {}

uint64_t AbstractWorkload::execute(int node, const std::vector<ResultSlot>& results) {
    const Node& n = graph_.nodes[node];
    return abstractTaskWork(static_cast<uint64_t>(n.id), foldDependencies(n, results),
                            static_cast<uint64_t>(n.weight) * iterationsPerUnit_);
}

}
