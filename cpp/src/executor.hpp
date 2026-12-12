#pragma once
#include <atomic>
#include <cstdint>
#include <string>
#include <vector>

#include "graph.hpp"
#include "workload.hpp"

namespace dag {

enum class FailurePolicy { FailFast, ContinueIndependent };
enum class NodeStatus : uint8_t { Pending = 0, Done = 1, Failed = 2, Cancelled = 3 };

struct RunOptions {
    int threads = 1;
    bool joinDepend = false;
    bool usePriority = false;
    int failNode = -1;
    FailurePolicy policy = FailurePolicy::FailFast;
    std::vector<int64_t> priorities;
};

struct RunState {
    std::vector<ResultSlot> results;
    std::vector<NodeStatus> status;
    std::vector<int64_t> startNs, endNs;
    std::vector<int> thread;
    std::atomic<bool> aborted{false};
    int64_t originNs = 0;
    void prepare(int n);
};

void runSequential(const Graph& g, Workload& w, const RunOptions& options, RunState& state);
void runOpenMp(const Graph& g, Workload& w, const RunOptions& options, RunState& state);
bool dependIteratorAvailable();

}
