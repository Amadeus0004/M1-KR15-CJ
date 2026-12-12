#pragma once
#include <array>
#include <cstdint>
#include <string>
#include <vector>

#include "open_map.hpp"

namespace dag {

constexpr int kSlices = 3;
constexpr int kProtocols = 4;
constexpr int kMaxCells = 256;

struct TrafficConfig {
    int64_t windowMs = 1000;
    int64_t sessionGapMs = 2000;
    int64_t peakK = 3;
    int64_t anomalyK = 4;
    int64_t flaggedCellPeaks = 3;
    int topN = 10;
    int topCells = 5;
};

struct TrafficInput {
    std::string text;
    std::vector<size_t> blockBegin;
    std::vector<size_t> blockEnd;
    int64_t totalRecords = 0;
};

TrafficInput loadTrafficInput(const std::string& path, int blocks);

struct OpOutput {
    virtual ~OpOutput() = default;
};

struct Records : OpOutput {
    std::vector<int64_t> ts, teid;
    std::vector<int32_t> ue, cell, slice, qci, sport, dport, proto, dir, size;
    std::vector<uint32_t> sip, dip;
    int64_t dropped = 0;
    size_t count() const { return ts.size(); }
    void reserve(size_t n);
};

struct ProtoStats : OpOutput {
    std::array<int64_t, kProtocols> packets{};
    std::array<int64_t, kProtocols> bytes{};
};

struct VolumeStats : OpOutput {
    std::array<int64_t, kSlices * 2> sliceDir{};
    std::array<int64_t, kMaxCells * 2> cellDir{};
    OpenMap windows{1, 4096};
};

struct GtpuStats : OpOutput {
    OpenMap perTeid{3, 4096};
    OpenMap perUe{2, 4096};
    std::vector<int32_t> resolvedUe;
    int64_t mismatches = 0;
};

struct SessionStats : OpOutput {
    std::vector<int32_t> sessionOf;
    std::vector<int32_t> sessionUe;
    std::vector<int64_t> sessionStart, sessionEnd, sessionBytes, sessionPackets;
    OpenMap perUe{2, 4096};
};

struct FlowStats : OpOutput {
    OpenMap flows{4, 1 << 15};
};

struct RankedEntry {
    uint64_t keyA = 0;
    uint64_t keyB = 0;
    std::vector<int64_t> values;
};

struct Ranking : OpOutput {
    std::vector<RankedEntry> entries;
    int64_t population = 0;
};

struct WindowGroup {
    uint64_t group = 0;
    int64_t count = 0, sum = 0, mean = 0, mad = 0;
    std::vector<std::pair<int64_t, int64_t>> windows;
};

struct WindowStats : OpOutput {
    std::vector<WindowGroup> groups;
};

struct Peak {
    uint64_t group = 0;
    int64_t window = 0;
    int64_t bytes = 0;
};

struct PeakList : OpOutput {
    std::vector<Peak> peaks;
};

struct AnomalyReport : OpOutput {
    int64_t meanSessions = 0, madSessions = 0;
    std::vector<std::pair<int64_t, int64_t>> anomalousUes;
    std::vector<std::pair<int64_t, int64_t>> flaggedCells;
};

uint64_t parseBlock(const TrafficInput& input, int block, Records& out);
uint64_t preprocess(const Records& in, Records& out);
uint64_t protocolStats(const Records& r, ProtoStats& out);
uint64_t volumeStats(const Records& r, const TrafficConfig& cfg, VolumeStats& out);
uint64_t gtpuStats(const Records& r, GtpuStats& out);
uint64_t sessionStats(const Records& r, const GtpuStats& g, const TrafficConfig& cfg, SessionStats& out);
uint64_t flowStats(const Records& r, const SessionStats& s, FlowStats& out);

uint64_t mergeProto(const std::vector<const ProtoStats*>& parts, ProtoStats& out);
uint64_t mergeVolume(const std::vector<const VolumeStats*>& parts, VolumeStats& out);
uint64_t mergeGtpu(const std::vector<const GtpuStats*>& parts, GtpuStats& out);
uint64_t mergeSessions(const std::vector<const SessionStats*>& parts, SessionStats& out);
uint64_t mergeFlows(const std::vector<const FlowStats*>& parts, FlowStats& out);

uint64_t topUes(const GtpuStats& g, const TrafficConfig& cfg, Ranking& out);
uint64_t topCommunications(const FlowStats& f, const TrafficConfig& cfg, Ranking& out);
uint64_t topCells(const VolumeStats& v, const TrafficConfig& cfg, Ranking& out);
uint64_t windowStats(const VolumeStats& v, WindowStats& out);
uint64_t detectPeaks(const WindowStats& w, const TrafficConfig& cfg, PeakList& out);
uint64_t detectAnomalies(const PeakList& p, const SessionStats& s, const TrafficConfig& cfg, AnomalyReport& out);

uint64_t hashProto(const ProtoStats& p);
uint64_t hashVolume(const VolumeStats& v);
uint64_t hashGtpu(const GtpuStats& g);
uint64_t hashSessionTotals(const SessionStats& s);

}
