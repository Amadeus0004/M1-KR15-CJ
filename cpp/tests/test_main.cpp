#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <regex>
#include <sstream>
#include <string>

#include "analyzer.hpp"
#include "executor.hpp"
#include "network_work.hpp"

using namespace dag;

namespace {

int failures = 0;
int checks = 0;

void check(bool condition, const std::string& message) {
    ++checks;
    if (!condition) {
        ++failures;
        std::cerr << "FAIL: " << message << "\n";
    }
}

std::string root() { return DAG_SOURCE_DIR; }

std::string readFile(const std::string& path) {
    std::ifstream in(path);
    std::stringstream s;
    s << in.rdbuf();
    return s.str();
}

uint64_t runChecksum(const Graph& g, Workload& w, const std::string& executor, int threads) {
    RunOptions options;
    options.threads = threads;
    options.joinDepend = executor == "omp-join";
    RunState state;
    state.prepare(g.size());
    w.reset();
    if (executor == "seq") runSequential(g, w, options, state);
    else runOpenMp(g, w, options, state);
    return finalChecksum(g, state.results);
}

void testAnalyzer() {
    std::string expected = readFile(root() + "/data/graphs/test/expected.json");
    std::regex entry("\"(\\w+)\": \\{\\s*\"t1\": (\\d+),\\s*\"tinf\": (\\d+)");
    for (auto it = std::sregex_iterator(expected.begin(), expected.end(), entry); it != std::sregex_iterator(); ++it) {
        std::string name = (*it)[1];
        Graph g = loadGraph(root() + "/data/graphs/test/" + name + ".csv");
        GraphMetrics m = analyzeGraph(g);
        check(m.totalWork == std::stoll((*it)[2]), name + " T1");
        check(m.criticalPathLength == std::stoll((*it)[3]), name + " Tinf");
    }
    Graph diamond = loadGraph(root() + "/data/graphs/test/diamond.csv");
    GraphMetrics m = analyzeGraph(diamond);
    check(m.criticalPath == std::vector<int>({0, 1, 3}), "diamond critical path");
    check(m.levelWidth == std::vector<int>({1, 2, 1}), "diamond level widths");
    Graph independent = loadGraph(root() + "/data/graphs/test/independent.csv");
    check(analyzeGraph(independent).maxWidth == 8, "independent width");
}

void testInvalidGraphs() {
    for (std::string name : {"invalid_cycle", "invalid_self", "invalid_missing", "invalid_duplicate", "invalid_weight"}) {
        bool thrown = false;
        std::string message;
        try {
            loadGraph(root() + "/data/graphs/test/" + name + ".csv");
        } catch (const GraphError& e) {
            thrown = true;
            message = e.what();
        }
        check(thrown, name + " rejected");
        if (name == "invalid_cycle") check(message.find("cycle") != std::string::npos, "cycle message lists nodes: " + message);
    }
}

void testAbstractEquivalence() {
    std::vector<std::string> graphs = {"test/chain", "test/diamond", "test/independent", "test/tree", "test/layers",
                                       "test/fanin", "abstract_A", "abstract_B"};
    for (const std::string& name : graphs) {
        Graph g = loadGraph(root() + "/data/graphs/" + name + ".csv");
        AbstractWorkload w(g, 2000);
        uint64_t reference = runChecksum(g, w, "seq", 1);
        for (std::string executor : {"omp", "omp-join"})
            for (int threads : {1, 2, 4, 8})
                for (int rep = 0; rep < 10; ++rep)
                    check(runChecksum(g, w, executor, threads) == reference, name + " " + executor + " threads " + std::to_string(threads));
    }
}

void testKnownChecksum() {
    Graph g = loadGraph(root() + "/data/graphs/test/diamond.csv");
    AbstractWorkload w(g, 1000);
    std::ostringstream hex;
    hex << std::hex << runChecksum(g, w, "seq", 1);
    std::string expected = readFile(root() + "/data/graphs/test/diamond_k1000.checksum");
    expected.erase(expected.find_last_not_of(" \r\n") + 1);
    check(hex.str() == expected, "diamond checksum with K=1000 matches shared reference " + hex.str());
}

void testTrafficOperations() {
    std::string path = (std::filesystem::temp_directory_path() / "dag_test_traffic.csv").string();
    std::ofstream f(path);
    f << "timestamp,ue_id,cell_id,slice,qci5,teid,src_ip,dst_ip,src_port,dst_port,proto,direction,size_bytes\n"
      << "100,1,0,eMBB,9,261,10.0.0.1,93.0.0.1,40000,443,TCP,UL,100\n"
      << "200,1,0,eMBB,9,261,93.0.0.1,10.0.0.1,443,40000,TCP,DL,1000\n"
      << "5000,1,0,eMBB,9,261,10.0.0.1,93.0.0.1,40000,443,TCP,UL,50\n"
      << "300,2,1,URLLC,82,518,10.0.0.2,93.0.0.2,40001,8801,UDP,UL,60\n"
      << "400,2,1,UNKNOWN,82,518,10.0.0.2,93.0.0.2,40001,8801,UDP,UL,60\n"
      << "1500,3,1,mMTC,79,775,10.0.0.3,93.0.0.3,40002,5683,UDP,UL,0\n"
      << "1600,3,1,mMTC,79,9999,10.0.0.3,93.0.0.3,40002,5683,ICMP,UL,30\n";
    f.close();
    TrafficInput input = loadTrafficInput(path, 1);
    TrafficConfig cfg;
    Records raw, clean;
    parseBlock(input, 0, raw);
    check(raw.count() == 7, "parsed 7 records");
    preprocess(raw, clean);
    check(clean.count() == 5 && clean.dropped == 2, "two invalid records dropped");
    ProtoStats proto;
    protocolStats(clean, proto);
    check(proto.bytes[0] == 1150 && proto.packets[1] == 1 && proto.bytes[2] == 30, "protocol totals");
    VolumeStats vol;
    volumeStats(clean, cfg, vol);
    check(vol.sliceDir[0] == 150 && vol.sliceDir[1] == 1000 && vol.sliceDir[2] == 60 && vol.sliceDir[4] == 30, "slice totals");
    check(vol.windows.size() == 4, "four cell-slice windows");
    GtpuStats gtpu;
    gtpuStats(clean, gtpu);
    check(gtpu.mismatches == 1 && gtpu.perUe.size() == 3, "teid mismatch and resolved ues");
    SessionStats sessions;
    sessionStats(clean, gtpu, cfg, sessions);
    check(sessions.sessionUe.size() == 4, "ue 1 split into two sessions");
    FlowStats flows;
    flowStats(clean, sessions, flows);
    check(flows.flows.size() == 4, "four distinct flows");
    const int64_t* up = flows.flows.find((uint64_t{0x0A000001} << 32) | 0x5D000001, (uint64_t{40000} << 24) | (443 << 8) | 0);
    check(up && up[0] == 2 && up[1] == 150 && up[2] == 2, "uplink flow spans two sessions");
    Ranking top;
    TrafficConfig small = cfg;
    small.topN = 2;
    topUes(gtpu, small, top);
    check(top.entries.size() == 2 && top.entries[0].keyA == 1 && top.entries[0].values[1] == 1150, "top ue");
}

}

int main() {
    testAnalyzer();
    testInvalidGraphs();
    testAbstractEquivalence();
    testKnownChecksum();
    testTrafficOperations();
    std::cout << checks - failures << "/" << checks << " checks passed\n";
    return failures == 0 ? 0 : 1;
}
