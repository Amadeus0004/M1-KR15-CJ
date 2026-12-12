#include "network_work.hpp"

#include <fstream>
#include <map>
#include <sstream>
#include <stdexcept>

namespace dag {

namespace {

const std::map<std::string, OpKind> kBlockOps = {
    {"READ", OpKind::Read}, {"PREPROC", OpKind::Preproc}, {"PROTO", OpKind::Proto}, {"VOL", OpKind::Vol},
    {"GTPU", OpKind::Gtpu}, {"SESSION", OpKind::Session}, {"FLOW", OpKind::Flow}};

const std::map<std::string, OpKind> kGlobalOps = {
    {"PROTO_ALL", OpKind::ProtoAll}, {"VOL_ALL", OpKind::VolAll}, {"GTPU_ALL", OpKind::GtpuAll},
    {"SESSION_ALL", OpKind::SessionAll}, {"FLOW_ALL", OpKind::FlowAll}, {"TOPUE", OpKind::TopUe},
    {"TOPCOMM", OpKind::TopComm}, {"TOPCELL", OpKind::TopCell}, {"WINDOW_STATS", OpKind::WindowStats},
    {"PEAKS", OpKind::Peaks}, {"ANOMALY", OpKind::Anomaly}, {"FINAL", OpKind::Final}};

const char* kProtoNames[] = {"TCP", "UDP", "ICMP", "OTHER"};
const char* kSliceNames[] = {"eMBB", "URLLC", "mMTC"};

std::string ipText(uint64_t ip) {
    std::ostringstream out;
    out << ((ip >> 24) & 255) << '.' << ((ip >> 16) & 255) << '.' << ((ip >> 8) & 255) << '.' << (ip & 255);
    return out.str();
}

}

OpRef parseOpName(const std::string& name) {
    auto global = kGlobalOps.find(name);
    if (global != kGlobalOps.end()) return {global->second, -1};
    size_t sep = name.rfind('_');
    if (sep != std::string::npos) {
        auto op = kBlockOps.find(name.substr(0, sep));
        std::string digits = name.substr(sep + 1);
        if (op != kBlockOps.end() && !digits.empty() && digits.find_first_not_of("0123456789") == std::string::npos)
            return {op->second, std::stoi(digits) - 1};
    }
    throw std::runtime_error("unknown network operation '" + name + "'");
}

int countBlocks(const Graph& g) {
    int blocks = 0;
    for (const Node& n : g.nodes) {
        OpRef op = parseOpName(n.name);
        if (op.kind == OpKind::Read) blocks = std::max(blocks, op.block + 1);
    }
    return blocks;
}

NetworkWorkload::NetworkWorkload(const Graph& graph, const TrafficInput& input, const TrafficConfig& config)
    : graph_(graph), input_(input), config_(config) {
    int n = graph.size();
    int blocks = static_cast<int>(input.blockBegin.size());
    readNode_.assign(blocks, -1);
    preprocNode_.assign(blocks, -1);
    gtpuNode_.assign(blocks, -1);
    sessionNode_.assign(blocks, -1);
    for (const Node& node : graph.nodes) {
        OpRef op = parseOpName(node.name);
        if (op.block >= blocks) throw std::runtime_error("operation " + node.name + " refers to a missing input block");
        if (op.kind == OpKind::Read) readNode_[op.block] = node.id;
        if (op.kind == OpKind::Preproc) preprocNode_[op.block] = node.id;
        if (op.kind == OpKind::Gtpu) gtpuNode_[op.block] = node.id;
        if (op.kind == OpKind::Session) sessionNode_[op.block] = node.id;
        ops_.push_back(op);
    }
    std::vector<std::vector<bool>> reach(n, std::vector<bool>(n, false));
    for (int u : graph.topoOrder)
        for (int d : graph.nodes[u].deps) {
            reach[u][d] = true;
            for (int x = 0; x < n; ++x)
                if (reach[d][x]) reach[u][x] = true;
        }
    for (const Node& node : graph.nodes) {
        const OpRef& op = ops_[node.id];
        switch (op.kind) {
            case OpKind::Preproc: requireAncestor(node.id, readNode_[op.block], reach); break;
            case OpKind::Proto:
            case OpKind::Vol:
            case OpKind::Gtpu: requireAncestor(node.id, preprocNode_[op.block], reach); break;
            case OpKind::Session:
                requireAncestor(node.id, preprocNode_[op.block], reach);
                requireAncestor(node.id, gtpuNode_[op.block], reach);
                break;
            case OpKind::Flow:
                requireAncestor(node.id, preprocNode_[op.block], reach);
                requireAncestor(node.id, sessionNode_[op.block], reach);
                break;
            case OpKind::TopUe: requireAncestor(node.id, uniqueNode(OpKind::GtpuAll), reach); break;
            case OpKind::TopComm: requireAncestor(node.id, uniqueNode(OpKind::FlowAll), reach); break;
            case OpKind::TopCell:
            case OpKind::WindowStats: requireAncestor(node.id, uniqueNode(OpKind::VolAll), reach); break;
            case OpKind::Peaks: requireAncestor(node.id, uniqueNode(OpKind::WindowStats), reach); break;
            case OpKind::Anomaly:
                requireAncestor(node.id, uniqueNode(OpKind::Peaks), reach);
                requireAncestor(node.id, uniqueNode(OpKind::SessionAll), reach);
                break;
            default: break;
        }
    }
    outputs_.resize(n);
}

void NetworkWorkload::requireAncestor(int node, int ancestor, std::vector<std::vector<bool>>& reach) const {
    if (ancestor < 0 || !reach[node][ancestor])
        throw std::runtime_error("operation " + graph_.nodes[node].name + " needs a missing dependency");
}

int NetworkWorkload::uniqueNode(OpKind kind) const {
    int found = -1;
    for (size_t i = 0; i < ops_.size(); ++i)
        if (ops_[i].kind == kind) {
            if (found >= 0) throw std::runtime_error("operation appears twice: " + graph_.nodes[i].name);
            found = static_cast<int>(i);
        }
    return found;
}

void NetworkWorkload::reset() {
    for (auto& o : outputs_) o.reset();
}

template <class T>
std::vector<const T*> NetworkWorkload::dependencyOutputs(int node) const {
    std::vector<const T*> parts;
    for (int d : graph_.nodes[node].deps) parts.push_back(&outputOf<T>(d));
    return parts;
}

uint64_t NetworkWorkload::execute(int node, const std::vector<ResultSlot>& results) {
    const OpRef& op = ops_[node];
    int b = op.block;
    switch (op.kind) {
        case OpKind::Read: {
            auto out = std::make_unique<Records>();
            uint64_t h = parseBlock(input_, b, *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::Preproc: {
            auto out = std::make_unique<Records>();
            uint64_t h = preprocess(outputOf<Records>(readNode_[b]), *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::Proto: {
            auto out = std::make_unique<ProtoStats>();
            uint64_t h = protocolStats(outputOf<Records>(preprocNode_[b]), *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::Vol: {
            auto out = std::make_unique<VolumeStats>();
            uint64_t h = volumeStats(outputOf<Records>(preprocNode_[b]), config_, *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::Gtpu: {
            auto out = std::make_unique<GtpuStats>();
            uint64_t h = gtpuStats(outputOf<Records>(preprocNode_[b]), *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::Session: {
            auto out = std::make_unique<SessionStats>();
            uint64_t h = sessionStats(outputOf<Records>(preprocNode_[b]), outputOf<GtpuStats>(gtpuNode_[b]), config_, *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::Flow: {
            auto out = std::make_unique<FlowStats>();
            uint64_t h = flowStats(outputOf<Records>(preprocNode_[b]), outputOf<SessionStats>(sessionNode_[b]), *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::ProtoAll: {
            auto out = std::make_unique<ProtoStats>();
            uint64_t h = mergeProto(dependencyOutputs<ProtoStats>(node), *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::VolAll: {
            auto out = std::make_unique<VolumeStats>();
            uint64_t h = mergeVolume(dependencyOutputs<VolumeStats>(node), *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::GtpuAll: {
            auto out = std::make_unique<GtpuStats>();
            uint64_t h = mergeGtpu(dependencyOutputs<GtpuStats>(node), *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::SessionAll: {
            auto out = std::make_unique<SessionStats>();
            uint64_t h = mergeSessions(dependencyOutputs<SessionStats>(node), *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::FlowAll: {
            auto out = std::make_unique<FlowStats>();
            uint64_t h = mergeFlows(dependencyOutputs<FlowStats>(node), *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::TopUe: {
            auto out = std::make_unique<Ranking>();
            uint64_t h = topUes(outputOf<GtpuStats>(uniqueNode(OpKind::GtpuAll)), config_, *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::TopComm: {
            auto out = std::make_unique<Ranking>();
            uint64_t h = topCommunications(outputOf<FlowStats>(uniqueNode(OpKind::FlowAll)), config_, *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::TopCell: {
            auto out = std::make_unique<Ranking>();
            uint64_t h = topCells(outputOf<VolumeStats>(uniqueNode(OpKind::VolAll)), config_, *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::WindowStats: {
            auto out = std::make_unique<WindowStats>();
            uint64_t h = windowStats(outputOf<VolumeStats>(uniqueNode(OpKind::VolAll)), *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::Peaks: {
            auto out = std::make_unique<PeakList>();
            uint64_t h = detectPeaks(outputOf<WindowStats>(uniqueNode(OpKind::WindowStats)), config_, *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::Anomaly: {
            auto out = std::make_unique<AnomalyReport>();
            uint64_t h = detectAnomalies(outputOf<PeakList>(uniqueNode(OpKind::Peaks)),
                                         outputOf<SessionStats>(uniqueNode(OpKind::SessionAll)), config_, *out);
            outputs_[node] = std::move(out);
            return h;
        }
        case OpKind::Final:
            return foldDependencies(graph_.nodes[node], results);
    }
    return 0;
}

void NetworkWorkload::writeReport(const std::string& path) const {
    std::ostringstream out;
    int64_t valid = 0, dropped = 0;
    for (int b : preprocNode_) {
        const Records& r = outputOf<Records>(b);
        valid += static_cast<int64_t>(r.count());
        dropped += r.dropped;
    }
    out << "records_valid " << valid << "\nrecords_dropped " << dropped << "\n";
    const ProtoStats& proto = outputOf<ProtoStats>(uniqueNode(OpKind::ProtoAll));
    for (int i = 0; i < kProtocols; ++i)
        out << "protocol " << kProtoNames[i] << " packets " << proto.packets[i] << " bytes " << proto.bytes[i] << "\n";
    const VolumeStats& vol = outputOf<VolumeStats>(uniqueNode(OpKind::VolAll));
    int64_t ul = 0, dl = 0;
    for (int s = 0; s < kSlices; ++s) {
        out << "slice " << kSliceNames[s] << " ul_bytes " << vol.sliceDir[s * 2] << " dl_bytes " << vol.sliceDir[s * 2 + 1] << "\n";
        ul += vol.sliceDir[s * 2];
        dl += vol.sliceDir[s * 2 + 1];
    }
    out << "ul_dl_ratio_permille " << (dl ? ul * 1000 / dl : 0) << "\n";
    const Ranking& cells = outputOf<Ranking>(uniqueNode(OpKind::TopCell));
    out << "active_cells " << cells.population << "\n";
    for (size_t i = 0; i < cells.entries.size(); ++i)
        out << "top_cell " << i + 1 << " cell " << cells.entries[i].keyA << " ul_bytes " << cells.entries[i].values[0]
            << " dl_bytes " << cells.entries[i].values[1] << " total_bytes " << cells.entries[i].values[2] << "\n";
    const GtpuStats& gtpu = outputOf<GtpuStats>(uniqueNode(OpKind::GtpuAll));
    out << "gtpu_tunnels " << gtpu.perTeid.size() << "\ngtpu_teid_mismatches " << gtpu.mismatches << "\n";
    const Ranking& ues = outputOf<Ranking>(uniqueNode(OpKind::TopUe));
    out << "active_ues " << ues.population << "\n";
    for (size_t i = 0; i < ues.entries.size(); ++i)
        out << "top_ue " << i + 1 << " ue " << ues.entries[i].keyA << " packets " << ues.entries[i].values[0]
            << " bytes " << ues.entries[i].values[1] << "\n";
    const Ranking& comm = outputOf<Ranking>(uniqueNode(OpKind::TopComm));
    out << "flows " << comm.population << "\n";
    for (size_t i = 0; i < comm.entries.size(); ++i) {
        const RankedEntry& e = comm.entries[i];
        out << "top_flow " << i + 1 << " " << ipText(e.keyA >> 32) << ":" << ((e.keyB >> 24) & 0xFFFF) << " -> "
            << ipText(e.keyA & 0xFFFFFFFFULL) << ":" << ((e.keyB >> 8) & 0xFFFF) << " " << kProtoNames[e.keyB & 255]
            << " packets " << e.values[0] << " bytes " << e.values[1] << " sessions " << e.values[2] << "\n";
    }
    const SessionStats& sessions = outputOf<SessionStats>(uniqueNode(OpKind::SessionAll));
    int64_t totalSessions = 0;
    sessions.perUe.forEach([&](uint64_t, uint64_t, const int64_t* v) { totalSessions += v[0]; });
    out << "sessions " << totalSessions << "\n";
    const WindowStats& windows = outputOf<WindowStats>(uniqueNode(OpKind::WindowStats));
    out << "window_groups " << windows.groups.size() << "\n";
    const PeakList& peaks = outputOf<PeakList>(uniqueNode(OpKind::Peaks));
    out << "peaks " << peaks.peaks.size() << "\n";
    for (size_t i = 0; i < peaks.peaks.size() && i < 10; ++i)
        out << "peak " << i + 1 << " cell " << (peaks.peaks[i].group >> 8) << " slice " << kSliceNames[peaks.peaks[i].group & 255]
            << " window " << peaks.peaks[i].window << " bytes " << peaks.peaks[i].bytes << "\n";
    const AnomalyReport& anomaly = outputOf<AnomalyReport>(uniqueNode(OpKind::Anomaly));
    out << "sessions_per_ue_mean " << anomaly.meanSessions << " mad " << anomaly.madSessions << "\n";
    out << "anomalous_ues " << anomaly.anomalousUes.size() << "\n";
    for (size_t i = 0; i < anomaly.anomalousUes.size() && i < 10; ++i)
        out << "anomalous_ue " << anomaly.anomalousUes[i].first << " sessions " << anomaly.anomalousUes[i].second << "\n";
    out << "flagged_cells " << anomaly.flaggedCells.size() << "\n";
    for (const auto& c : anomaly.flaggedCells) out << "flagged_cell " << c.first << " peaks " << c.second << "\n";
    std::ofstream file(path, std::ios::binary);  // "\n" on every OS, so C++ and Java reports compare byte-for-byte
    file << out.str();
}

}
