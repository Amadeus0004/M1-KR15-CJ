#pragma once
#include <cstdint>
#include <string>
#include <vector>

#include "graph.hpp"

namespace dag {

struct alignas(64) ResultSlot {
    uint64_t value = 0;
};

class Workload {
public:
    virtual ~Workload() = default;
    virtual void reset() = 0;
    virtual uint64_t execute(int node, const std::vector<ResultSlot>& results) = 0;
    virtual void writeReport(const std::string&) const {}
};

uint64_t foldDependencies(const Node& node, const std::vector<ResultSlot>& results);
uint64_t finalChecksum(const Graph& g, const std::vector<ResultSlot>& results);

class AbstractWorkload : public Workload {
public:
    AbstractWorkload(const Graph& graph, uint64_t iterationsPerUnit);
    void reset() override {}
    uint64_t execute(int node, const std::vector<ResultSlot>& results) override;

private:
    const Graph& graph_;
    uint64_t iterationsPerUnit_;
};

uint64_t abstractTaskWork(uint64_t id, uint64_t dependencyHash, uint64_t iterations);

}
