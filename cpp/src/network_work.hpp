#pragma once
#include <memory>
#include <string>
#include <vector>

#include "traffic.hpp"
#include "workload.hpp"

namespace dag {

enum class OpKind {
    Read, Preproc, Proto, Vol, Gtpu, Session, Flow,
    ProtoAll, VolAll, GtpuAll, SessionAll, FlowAll,
    TopUe, TopComm, TopCell, WindowStats, Peaks, Anomaly, Final
};

struct OpRef {
    OpKind kind = OpKind::Final;
    int block = -1;
};

OpRef parseOpName(const std::string& name);
int countBlocks(const Graph& g);

class NetworkWorkload : public Workload {
public:
    NetworkWorkload(const Graph& graph, const TrafficInput& input, const TrafficConfig& config);
    void reset() override;
    uint64_t execute(int node, const std::vector<ResultSlot>& results) override;
    void writeReport(const std::string& path) const override;

private:
    template <class T>
    const T& outputOf(int node) const { return static_cast<const T&>(*outputs_[node]); }
    template <class T>
    std::vector<const T*> dependencyOutputs(int node) const;
    int uniqueNode(OpKind kind) const;
    void requireAncestor(int node, int ancestor, std::vector<std::vector<bool>>& reach) const;

    const Graph& graph_;
    const TrafficInput& input_;
    TrafficConfig config_;
    std::vector<OpRef> ops_;
    std::vector<int> readNode_, preprocNode_, gtpuNode_, sessionNode_;
    std::vector<std::unique_ptr<OpOutput>> outputs_;
};

}
