#include "executor.hpp"

#include <omp.h>

#include <chrono>

namespace dag {

namespace {

int64_t nowNs() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

void runNode(const Graph& g, Workload& w, const RunOptions& options, RunState& state, int id, int threadId) {
    if (options.failNode >= 0) {
        if (options.policy == FailurePolicy::FailFast && state.aborted.load(std::memory_order_acquire)) {
            state.status[id] = NodeStatus::Cancelled;
            return;
        }
        if (options.policy == FailurePolicy::ContinueIndependent)
            for (int d : g.nodes[id].deps)
                if (state.status[d] != NodeStatus::Done) {
                    state.status[id] = NodeStatus::Cancelled;
                    return;
                }
        if (id == options.failNode) {
            state.status[id] = NodeStatus::Failed;
            state.aborted.store(true, std::memory_order_release);
            return;
        }
    }
    state.startNs[id] = nowNs() - state.originNs;
    state.results[id].value = w.execute(id, state.results);
    state.endNs[id] = nowNs() - state.originNs;
    state.thread[id] = threadId;
    state.status[id] = NodeStatus::Done;
}

constexpr int kJoinFanIn = 4;

struct JoinPlan {
    std::vector<std::vector<char*>> inputs;
    std::vector<std::vector<std::pair<std::vector<char*>, char*>>> joins;
};

JoinPlan planJoins(const Graph& g, std::vector<char>& tokens, std::vector<char>& joinTokens) {
    JoinPlan plan;
    int n = g.size();
    size_t needed = 0;
    for (const Node& node : g.nodes) {
        size_t k = node.deps.size();
        while (k > kJoinFanIn) {
            size_t groups = (k + kJoinFanIn - 1) / kJoinFanIn;
            needed += groups;
            k = groups;
        }
    }
    joinTokens.assign(needed + 1, 0);
    size_t next = 0;
    plan.inputs.resize(n);
    plan.joins.resize(n);
    for (const Node& node : g.nodes) {
        std::vector<char*> current;
        for (int d : node.deps) current.push_back(&tokens[d]);
        while (current.size() > kJoinFanIn) {
            std::vector<char*> reduced;
            for (size_t i = 0; i < current.size(); i += kJoinFanIn) {
                std::vector<char*> group(current.begin() + static_cast<long>(i),
                                         current.begin() + static_cast<long>(std::min(current.size(), i + kJoinFanIn)));
                char* out = &joinTokens[next++];
                plan.joins[node.id].emplace_back(group, out);
                reduced.push_back(out);
            }
            current.swap(reduced);
        }
        plan.inputs[node.id] = current;
    }
    return plan;
}

void spawnJoin(const std::vector<char*>& in, char* out) {
    char* a = in.size() > 0 ? in[0] : out;
    char* b = in.size() > 1 ? in[1] : a;
    char* c = in.size() > 2 ? in[2] : a;
    char* d = in.size() > 3 ? in[3] : a;
#pragma omp task depend(in: *a, *b, *c, *d) depend(out: *out)
    {
    }
}

template <class Body>
void spawnWithFixedDeps(const std::vector<char*>& in, char* self, int priority, Body body) {
    switch (in.size()) {
        case 0: {
#pragma omp task depend(out: *self) priority(priority) firstprivate(body)
            body();
            break;
        }
        case 1: {
            char* a = in[0];
#pragma omp task depend(in: *a) depend(out: *self) priority(priority) firstprivate(body)
            body();
            break;
        }
        case 2: {
            char *a = in[0], *b = in[1];
#pragma omp task depend(in: *a, *b) depend(out: *self) priority(priority) firstprivate(body)
            body();
            break;
        }
        case 3: {
            char *a = in[0], *b = in[1], *c = in[2];
#pragma omp task depend(in: *a, *b, *c) depend(out: *self) priority(priority) firstprivate(body)
            body();
            break;
        }
        default: {
            char *a = in[0], *b = in[1], *c = in[2], *d = in[3];
#pragma omp task depend(in: *a, *b, *c, *d) depend(out: *self) priority(priority) firstprivate(body)
            body();
            break;
        }
    }
}

}

void RunState::prepare(int n) {
    results.assign(n, ResultSlot{});
    status.assign(n, NodeStatus::Pending);
    startNs.assign(n, 0);
    endNs.assign(n, 0);
    thread.assign(n, 0);
    aborted.store(false);
}

bool dependIteratorAvailable() {
#ifdef DAG_HAVE_DEPEND_ITERATOR
    return true;
#else
    return false;
#endif
}

void runSequential(const Graph& g, Workload& w, const RunOptions& options, RunState& state) {
    state.originNs = nowNs();
    for (int id : g.topoOrder) runNode(g, w, options, state, id, 0);
}

void runOpenMp(const Graph& g, Workload& w, const RunOptions& options, RunState& state) {
    int n = g.size();
    std::vector<char> tokens(n, 0);
    std::vector<char> joinTokens;
    bool useJoin = options.joinDepend || !dependIteratorAvailable();
    JoinPlan plan;
    if (useJoin) plan = planJoins(g, tokens, joinTokens);
    std::vector<std::vector<char*>> depTokens(n);
    for (const Node& node : g.nodes)
        for (int d : node.deps) depTokens[node.id].push_back(&tokens[d]);
    state.originNs = nowNs();
#pragma omp parallel num_threads(options.threads)
#pragma omp single
    {
        for (int id : g.topoOrder) {
            int priority = options.usePriority ? static_cast<int>(options.priorities[id]) : 0;
            char* self = &tokens[id];
            auto body = [&g, &w, &options, &state, id]() { runNode(g, w, options, state, id, omp_get_thread_num()); };
            if (useJoin) {
                for (const auto& join : plan.joins[id]) spawnJoin(join.first, join.second);
                spawnWithFixedDeps(plan.inputs[id], self, priority, body);
            } else {
#ifdef DAG_HAVE_DEPEND_ITERATOR
                char** deps = depTokens[id].data();
                int count = static_cast<int>(depTokens[id].size());
#pragma omp task depend(iterator(j = 0 : count), in: *deps[j]) depend(out: *self) priority(priority) firstprivate(body)
                body();
#endif
            }
        }
    }
}

}
