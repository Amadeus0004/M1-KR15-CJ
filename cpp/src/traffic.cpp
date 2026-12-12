#include "traffic.hpp"

#include <algorithm>
#include <fstream>
#include <sstream>
#include <stdexcept>

namespace dag {

namespace {

int64_t readInt(const char*& p) {
    bool negative = false;
    if (*p == '-') {
        negative = true;
        ++p;
    }
    int64_t v = 0;
    while (*p >= '0' && *p <= '9') v = v * 10 + (*p++ - '0');
    return negative ? -v : v;
}

void skipField(const char*& p) {
    while (*p != ',' && *p != '\n' && *p != '\r' && *p != '\0') ++p;
}

void expectSeparator(const char*& p) {
    if (*p == ',') ++p;
}

uint32_t readIp(const char*& p) {
    uint32_t ip = 0;
    for (int part = 0; part < 4; ++part) {
        ip = (ip << 8) | static_cast<uint32_t>(readInt(p) & 255);
        if (*p == '.') ++p;
    }
    return ip;
}

int32_t readSlice(const char*& p) {
    const char* s = p;
    skipField(p);
    size_t len = static_cast<size_t>(p - s);
    if (len == 4 && s[0] == 'e' && s[1] == 'M' && s[2] == 'B' && s[3] == 'B') return 0;
    if (len == 5 && s[0] == 'U' && s[1] == 'R' && s[2] == 'L' && s[3] == 'L' && s[4] == 'C') return 1;
    if (len == 4 && s[0] == 'm' && s[1] == 'M' && s[2] == 'T' && s[3] == 'C') return 2;
    return -1;
}

int32_t readProto(const char*& p) {
    const char* s = p;
    skipField(p);
    size_t len = static_cast<size_t>(p - s);
    if (len == 3 && s[0] == 'T' && s[1] == 'C' && s[2] == 'P') return 0;
    if (len == 3 && s[0] == 'U' && s[1] == 'D' && s[2] == 'P') return 1;
    if (len == 4 && s[0] == 'I' && s[1] == 'C' && s[2] == 'M' && s[3] == 'P') return 2;
    return 3;
}

int32_t readDirection(const char*& p) {
    const char* s = p;
    skipField(p);
    return (p - s == 2 && s[0] == 'D' && s[1] == 'L') ? 1 : 0;
}

void appendRecord(Records& out, const Records& in, size_t i) {
    out.ts.push_back(in.ts[i]);
    out.ue.push_back(in.ue[i]);
    out.cell.push_back(in.cell[i]);
    out.slice.push_back(in.slice[i]);
    out.qci.push_back(in.qci[i]);
    out.teid.push_back(in.teid[i]);
    out.sip.push_back(in.sip[i]);
    out.dip.push_back(in.dip[i]);
    out.sport.push_back(in.sport[i]);
    out.dport.push_back(in.dport[i]);
    out.proto.push_back(in.proto[i]);
    out.dir.push_back(in.dir[i]);
    out.size.push_back(in.size[i]);
}

bool better(const RankedEntry& x, const RankedEntry& y, int sortValue) {
    if (x.values[sortValue] != y.values[sortValue]) return x.values[sortValue] > y.values[sortValue];
    if (x.keyA != y.keyA) return x.keyA < y.keyA;
    return x.keyB < y.keyB;
}

void offerTop(std::vector<RankedEntry>& top, RankedEntry&& candidate, int limit, int sortValue) {
    if (static_cast<int>(top.size()) == limit && !better(candidate, top.back(), sortValue)) return;
    size_t pos = top.size();
    while (pos > 0 && better(candidate, top[pos - 1], sortValue)) --pos;
    top.insert(top.begin() + static_cast<long>(pos), std::move(candidate));
    if (static_cast<int>(top.size()) > limit) top.pop_back();
}

uint64_t hashRanking(const Ranking& r) {
    Hasher h;
    h.add(static_cast<uint64_t>(r.population)).add(r.entries.size());
    for (const RankedEntry& e : r.entries) {
        h.add(e.keyA).add(e.keyB);
        for (int64_t v : e.values) h.add(static_cast<uint64_t>(v));
    }
    return h.value();
}

}

void Records::reserve(size_t n) {
    ts.reserve(n);
    teid.reserve(n);
    ue.reserve(n);
    cell.reserve(n);
    slice.reserve(n);
    qci.reserve(n);
    sport.reserve(n);
    dport.reserve(n);
    proto.reserve(n);
    dir.reserve(n);
    size.reserve(n);
    sip.reserve(n);
    dip.reserve(n);
}

TrafficInput loadTrafficInput(const std::string& path, int blocks) {
    std::ifstream in(path, std::ios::binary);
    if (!in) throw std::runtime_error("cannot open traffic file " + path);
    std::ostringstream buffer;
    buffer << in.rdbuf();
    TrafficInput input;
    input.text = buffer.str();
    const std::string& t = input.text;
    size_t pos = t.find('\n');
    if (pos == std::string::npos) throw std::runtime_error("traffic file has no data lines");
    std::vector<size_t> starts;
    ++pos;
    while (pos < t.size()) {
        size_t next = t.find('\n', pos);
        if (next == std::string::npos) next = t.size();
        if (next > pos && !(next == pos + 1 && t[pos] == '\r')) starts.push_back(pos);
        pos = next + 1;
    }
    int64_t lines = static_cast<int64_t>(starts.size());
    input.totalRecords = lines;
    for (int b = 0; b < blocks; ++b) {
        int64_t from = lines * b / blocks;
        int64_t to = lines * (b + 1) / blocks;
        input.blockBegin.push_back(from < lines ? starts[from] : t.size());
        input.blockEnd.push_back(to < lines ? starts[to] : t.size());
    }
    return input;
}

uint64_t parseBlock(const TrafficInput& input, int block, Records& out) {
    const char* p = input.text.data() + input.blockBegin[block];
    const char* end = input.text.data() + input.blockEnd[block];
    out.reserve(static_cast<size_t>(end - p) / 70 + 16);
    int64_t sumTs = 0, sumSize = 0, sumSip = 0, sumDport = 0, sumTeid = 0;
    while (p < end) {
        if (*p == '\n' || *p == '\r') {
            ++p;
            continue;
        }
        int64_t ts = readInt(p); expectSeparator(p);
        int32_t ue = static_cast<int32_t>(readInt(p)); expectSeparator(p);
        int32_t cell = static_cast<int32_t>(readInt(p)); expectSeparator(p);
        int32_t slice = readSlice(p); expectSeparator(p);
        int32_t qci = static_cast<int32_t>(readInt(p)); expectSeparator(p);
        int64_t teid = readInt(p); expectSeparator(p);
        uint32_t sip = readIp(p); expectSeparator(p);
        uint32_t dip = readIp(p); expectSeparator(p);
        int32_t sport = static_cast<int32_t>(readInt(p)); expectSeparator(p);
        int32_t dport = static_cast<int32_t>(readInt(p)); expectSeparator(p);
        int32_t proto = readProto(p); expectSeparator(p);
        int32_t dir = readDirection(p); expectSeparator(p);
        int32_t size = static_cast<int32_t>(readInt(p));
        skipField(p);
        out.ts.push_back(ts);
        out.ue.push_back(ue);
        out.cell.push_back(cell);
        out.slice.push_back(slice);
        out.qci.push_back(qci);
        out.teid.push_back(teid);
        out.sip.push_back(sip);
        out.dip.push_back(dip);
        out.sport.push_back(sport);
        out.dport.push_back(dport);
        out.proto.push_back(proto);
        out.dir.push_back(dir);
        out.size.push_back(size);
        sumTs += ts;
        sumSize += size;
        sumSip += sip;
        sumDport += dport;
        sumTeid += teid;
    }
    return Hasher().add(out.count()).add(static_cast<uint64_t>(sumTs)).add(static_cast<uint64_t>(sumSize))
        .add(static_cast<uint64_t>(sumSip)).add(static_cast<uint64_t>(sumDport)).add(static_cast<uint64_t>(sumTeid)).value();
}

uint64_t preprocess(const Records& in, Records& out) {
    out.reserve(in.count());
    int64_t sumSize = 0, sumUe = 0;
    for (size_t i = 0; i < in.count(); ++i) {
        bool valid = in.slice[i] >= 0 && in.cell[i] >= 0 && in.cell[i] < kMaxCells && in.size[i] > 0 &&
                     in.size[i] <= 65535 && in.sport[i] >= 0 && in.sport[i] <= 65535 && in.dport[i] >= 0 &&
                     in.dport[i] <= 65535 && in.ue[i] >= 0;
        if (!valid) {
            ++out.dropped;
            continue;
        }
        appendRecord(out, in, i);
        sumSize += in.size[i];
        sumUe += in.ue[i];
    }
    return Hasher().add(out.count()).add(static_cast<uint64_t>(out.dropped)).add(static_cast<uint64_t>(sumSize))
        .add(static_cast<uint64_t>(sumUe)).value();
}

uint64_t hashProto(const ProtoStats& p) {
    Hasher h;
    for (int i = 0; i < kProtocols; ++i) h.add(static_cast<uint64_t>(p.packets[i])).add(static_cast<uint64_t>(p.bytes[i]));
    return h.value();
}

uint64_t protocolStats(const Records& r, ProtoStats& out) {
    for (size_t i = 0; i < r.count(); ++i) {
        out.packets[r.proto[i]] += 1;
        out.bytes[r.proto[i]] += r.size[i];
    }
    return hashProto(out);
}

uint64_t hashVolume(const VolumeStats& v) {
    Hasher h;
    for (int64_t x : v.sliceDir) h.add(static_cast<uint64_t>(x));
    for (int64_t x : v.cellDir) h.add(static_cast<uint64_t>(x));
    h.add(v.windows.orderIndependentHash());
    return h.value();
}

uint64_t volumeStats(const Records& r, const TrafficConfig& cfg, VolumeStats& out) {
    for (size_t i = 0; i < r.count(); ++i) {
        int64_t size = r.size[i];
        out.sliceDir[r.slice[i] * 2 + r.dir[i]] += size;
        out.cellDir[r.cell[i] * 2 + r.dir[i]] += size;
        uint64_t group = (static_cast<uint64_t>(r.cell[i]) << 8) | static_cast<uint64_t>(r.slice[i]);
        out.windows.upsert(group, static_cast<uint64_t>(r.ts[i] / cfg.windowMs))[0] += size;
    }
    return hashVolume(out);
}

uint64_t hashGtpu(const GtpuStats& g) {
    return Hasher().add(static_cast<uint64_t>(g.mismatches)).add(g.perTeid.orderIndependentHash())
        .add(g.perUe.orderIndependentHash()).value();
}

uint64_t gtpuStats(const Records& r, GtpuStats& out) {
    out.resolvedUe.reserve(r.count());
    for (size_t i = 0; i < r.count(); ++i) {
        int64_t resolved = r.teid[i] >> 8;
        if (resolved != r.ue[i]) ++out.mismatches;
        int64_t* t = out.perTeid.upsert(static_cast<uint64_t>(r.teid[i]), 0);
        t[0] += 1;
        t[1] += r.size[i];
        int64_t* u = out.perUe.upsert(static_cast<uint64_t>(resolved), 0);
        u[0] += 1;
        u[1] += r.size[i];
        out.resolvedUe.push_back(static_cast<int32_t>(resolved));
    }
    return hashGtpu(out);
}

uint64_t hashSessionTotals(const SessionStats& s) {
    return Hasher().add(s.perUe.size()).add(s.perUe.orderIndependentHash()).value();
}

uint64_t sessionStats(const Records& r, const GtpuStats& g, const TrafficConfig& cfg, SessionStats& out) {
    OpenMap state(2, 4096);
    out.sessionOf.reserve(r.count());
    for (size_t i = 0; i < r.count(); ++i) {
        int64_t ue = g.resolvedUe[i];
        int64_t ts = r.ts[i];
        int64_t* st = state.upsert(static_cast<uint64_t>(ue), 0);
        int64_t idx;
        if (st[1] == 0 || ts - st[0] > cfg.sessionGapMs) {
            idx = static_cast<int64_t>(out.sessionUe.size());
            out.sessionUe.push_back(static_cast<int32_t>(ue));
            out.sessionStart.push_back(ts);
            out.sessionEnd.push_back(ts);
            out.sessionBytes.push_back(0);
            out.sessionPackets.push_back(0);
            st[1] = idx + 1;
        } else {
            idx = st[1] - 1;
        }
        st[0] = ts;
        out.sessionEnd[idx] = ts;
        out.sessionBytes[idx] += r.size[i];
        out.sessionPackets[idx] += 1;
        out.sessionOf.push_back(static_cast<int32_t>(idx));
    }
    Hasher sequence;
    for (size_t s = 0; s < out.sessionUe.size(); ++s) {
        int64_t* u = out.perUe.upsert(static_cast<uint64_t>(out.sessionUe[s]), 0);
        u[0] += 1;
        u[1] += out.sessionBytes[s];
        sequence.add(static_cast<uint64_t>(out.sessionUe[s])).add(static_cast<uint64_t>(out.sessionStart[s]))
            .add(static_cast<uint64_t>(out.sessionEnd[s])).add(static_cast<uint64_t>(out.sessionBytes[s]));
    }
    return Hasher().add(hashSessionTotals(out)).add(sequence.value()).value();
}

uint64_t flowStats(const Records& r, const SessionStats& s, FlowStats& out) {
    for (size_t i = 0; i < r.count(); ++i) {
        uint64_t a = (static_cast<uint64_t>(r.sip[i]) << 32) | r.dip[i];
        uint64_t b = (static_cast<uint64_t>(r.sport[i]) << 24) | (static_cast<uint64_t>(r.dport[i]) << 8) |
                     static_cast<uint64_t>(r.proto[i]);
        int64_t* f = out.flows.upsert(a, b);
        f[0] += 1;
        f[1] += r.size[i];
        int64_t session = static_cast<int64_t>(s.sessionOf[i]) + 1;
        if (f[3] != session) {
            f[2] += 1;
            f[3] = session;
        }
    }
    return out.flows.orderIndependentHash();
}

uint64_t mergeProto(const std::vector<const ProtoStats*>& parts, ProtoStats& out) {
    for (const ProtoStats* p : parts)
        for (int i = 0; i < kProtocols; ++i) {
            out.packets[i] += p->packets[i];
            out.bytes[i] += p->bytes[i];
        }
    return hashProto(out);
}

uint64_t mergeVolume(const std::vector<const VolumeStats*>& parts, VolumeStats& out) {
    for (const VolumeStats* p : parts) {
        for (size_t i = 0; i < out.sliceDir.size(); ++i) out.sliceDir[i] += p->sliceDir[i];
        for (size_t i = 0; i < out.cellDir.size(); ++i) out.cellDir[i] += p->cellDir[i];
        out.windows.addAll(p->windows);
    }
    return hashVolume(out);
}

uint64_t mergeGtpu(const std::vector<const GtpuStats*>& parts, GtpuStats& out) {
    for (const GtpuStats* p : parts) {
        out.mismatches += p->mismatches;
        out.perTeid.addAll(p->perTeid);
        out.perUe.addAll(p->perUe);
    }
    return hashGtpu(out);
}

uint64_t mergeSessions(const std::vector<const SessionStats*>& parts, SessionStats& out) {
    for (const SessionStats* p : parts) out.perUe.addAll(p->perUe);
    return hashSessionTotals(out);
}

uint64_t mergeFlows(const std::vector<const FlowStats*>& parts, FlowStats& out) {
    for (const FlowStats* p : parts) out.flows.addAll(p->flows);
    return out.flows.orderIndependentHash();
}

uint64_t topUes(const GtpuStats& g, const TrafficConfig& cfg, Ranking& out) {
    out.population = static_cast<int64_t>(g.perUe.size());
    g.perUe.forEach([&](uint64_t a, uint64_t, const int64_t* v) {
        offerTop(out.entries, RankedEntry{a, 0, {v[0], v[1]}}, cfg.topN, 1);
    });
    return hashRanking(out);
}

uint64_t topCommunications(const FlowStats& f, const TrafficConfig& cfg, Ranking& out) {
    out.population = static_cast<int64_t>(f.flows.size());
    f.flows.forEach([&](uint64_t a, uint64_t b, const int64_t* v) {
        offerTop(out.entries, RankedEntry{a, b, {v[0], v[1], v[2]}}, cfg.topN, 1);
    });
    return hashRanking(out);
}

uint64_t topCells(const VolumeStats& v, const TrafficConfig& cfg, Ranking& out) {
    for (int c = 0; c < kMaxCells; ++c) {
        int64_t ul = v.cellDir[c * 2], dl = v.cellDir[c * 2 + 1];
        if (ul + dl == 0) continue;
        ++out.population;
        offerTop(out.entries, RankedEntry{static_cast<uint64_t>(c), 0, {ul, dl, ul + dl}}, cfg.topCells, 2);
    }
    return hashRanking(out);
}

uint64_t windowStats(const VolumeStats& v, WindowStats& out) {
    struct Item {
        uint64_t group;
        int64_t window;
        int64_t bytes;
    };
    std::vector<Item> items;
    items.reserve(v.windows.size());
    v.windows.forEach([&](uint64_t a, uint64_t b, const int64_t* x) { items.push_back({a, static_cast<int64_t>(b), x[0]}); });
    std::sort(items.begin(), items.end(), [](const Item& x, const Item& y) {
        return x.group != y.group ? x.group < y.group : x.window < y.window;
    });
    Hasher h;
    size_t i = 0;
    while (i < items.size()) {
        WindowGroup g;
        g.group = items[i].group;
        while (i < items.size() && items[i].group == g.group) {
            g.windows.emplace_back(items[i].window, items[i].bytes);
            g.sum += items[i].bytes;
            ++i;
        }
        g.count = static_cast<int64_t>(g.windows.size());
        g.mean = g.sum / g.count;
        int64_t deviation = 0;
        for (const auto& w : g.windows) deviation += w.second > g.mean ? w.second - g.mean : g.mean - w.second;
        g.mad = deviation / g.count;
        h.add(g.group).add(static_cast<uint64_t>(g.count)).add(static_cast<uint64_t>(g.sum))
            .add(static_cast<uint64_t>(g.mean)).add(static_cast<uint64_t>(g.mad));
        out.groups.push_back(std::move(g));
    }
    return h.value();
}

uint64_t detectPeaks(const WindowStats& w, const TrafficConfig& cfg, PeakList& out) {
    Hasher h;
    for (const WindowGroup& g : w.groups) {
        int64_t threshold = g.mean + cfg.peakK * g.mad;
        for (const auto& win : g.windows)
            if (win.second > threshold) {
                out.peaks.push_back({g.group, win.first, win.second});
                h.add(g.group).add(static_cast<uint64_t>(win.first)).add(static_cast<uint64_t>(win.second));
            }
    }
    return Hasher().add(out.peaks.size()).add(h.value()).value();
}

uint64_t detectAnomalies(const PeakList& p, const SessionStats& s, const TrafficConfig& cfg, AnomalyReport& out) {
    std::vector<std::pair<int64_t, int64_t>> perUe;
    perUe.reserve(s.perUe.size());
    s.perUe.forEach([&](uint64_t a, uint64_t, const int64_t* v) { perUe.emplace_back(static_cast<int64_t>(a), v[0]); });
    std::sort(perUe.begin(), perUe.end());
    int64_t sum = 0;
    for (const auto& e : perUe) sum += e.second;
    int64_t n = static_cast<int64_t>(perUe.size());
    out.meanSessions = n ? sum / n : 0;
    int64_t deviation = 0;
    for (const auto& e : perUe) deviation += e.second > out.meanSessions ? e.second - out.meanSessions : out.meanSessions - e.second;
    out.madSessions = n ? deviation / n : 0;
    int64_t threshold = out.meanSessions + cfg.anomalyK * out.madSessions;
    for (const auto& e : perUe)
        if (e.second > threshold) out.anomalousUes.push_back(e);
    std::array<int64_t, kMaxCells> peaksPerCell{};
    for (const Peak& peak : p.peaks) peaksPerCell[peak.group >> 8] += 1;
    for (int c = 0; c < kMaxCells; ++c)
        if (peaksPerCell[c] >= cfg.flaggedCellPeaks) out.flaggedCells.emplace_back(c, peaksPerCell[c]);
    Hasher h;
    h.add(static_cast<uint64_t>(out.meanSessions)).add(static_cast<uint64_t>(out.madSessions)).add(out.anomalousUes.size());
    for (const auto& e : out.anomalousUes) h.add(static_cast<uint64_t>(e.first)).add(static_cast<uint64_t>(e.second));
    h.add(out.flaggedCells.size());
    for (const auto& e : out.flaggedCells) h.add(static_cast<uint64_t>(e.first)).add(static_cast<uint64_t>(e.second));
    return h.value();
}

}
