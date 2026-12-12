#include <omp.h>

#include <algorithm>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <memory>
#include <sstream>
#include <thread>

#include "analyzer.hpp"
#include "executor.hpp"
#include "hashing.hpp"
#include "network_work.hpp"

using namespace dag;

namespace {

struct Cli {
    std::string graph;
    std::string mode = "abstract";
    std::string input = "data/traffic/traffic_5g.csv";
    std::string config = "config/work.properties";
    std::string executor = "omp";
    std::string out;
    std::string timeline;
    std::string report;
    std::string analyze;
    std::string profile;
    std::string label;
    int threads = 1;
    int repeats = 10;
    int warmup = 3;
    int failNode = -1;
    std::string failPolicy = "fail-fast";
    bool priority = false;
    bool calibrateK = false;
    int64_t windowMs = -1;
};

std::map<std::string, std::string> readProperties(const std::string& path) {
    std::map<std::string, std::string> props;
    std::ifstream in(path);
    if (!in) throw std::runtime_error("cannot open config " + path + " (run from the project folder or pass --config)");
    std::string line;
    while (std::getline(in, line)) {
        size_t eq = line.find('=');
        if (eq == std::string::npos) continue;
        auto trim = [](std::string s) {
            s.erase(0, s.find_first_not_of(" \t\r"));
            s.erase(s.find_last_not_of(" \t\r") + 1);
            return s;
        };
        props[trim(line.substr(0, eq))] = trim(line.substr(eq + 1));
    }
    return props;
}

int64_t propertyOr(const std::map<std::string, std::string>& p, const std::string& key, int64_t fallback) {
    auto it = p.find(key);
    return it == p.end() ? fallback : std::stoll(it->second);
}

void usage() {
    std::cout << "graph_exec --graph FILE [--mode abstract|network] [--executor seq|omp|omp-join] [--threads P]\n"
                 "           [--repeats R] [--warmup W] [--input TRAFFIC.csv] [--config FILE] [--window MS]\n"
                 "           [--out RESULTS.csv] [--timeline FILE] [--report FILE] [--analyze FILE] [--profile FILE]\n"
                 "           [--priority] [--fail-node ID] [--fail-policy fail-fast|continue] [--label TEXT]\n"
                 "graph_exec --calibrate-k\n";
}

Cli parseCli(int argc, char** argv) {
    Cli c;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto next = [&]() -> std::string {
            if (i + 1 >= argc) throw std::runtime_error("missing value for " + a);
            return argv[++i];
        };
        if (a == "--graph") c.graph = next();
        else if (a == "--mode") c.mode = next();
        else if (a == "--input") c.input = next();
        else if (a == "--config") c.config = next();
        else if (a == "--executor") c.executor = next();
        else if (a == "--threads") c.threads = std::stoi(next());
        else if (a == "--repeats") c.repeats = std::stoi(next());
        else if (a == "--warmup") c.warmup = std::stoi(next());
        else if (a == "--out") c.out = next();
        else if (a == "--timeline") c.timeline = next();
        else if (a == "--report") c.report = next();
        else if (a == "--analyze") c.analyze = next();
        else if (a == "--profile") c.profile = next();
        else if (a == "--label") c.label = next();
        else if (a == "--window") c.windowMs = std::stoll(next());
        else if (a == "--priority") c.priority = true;
        else if (a == "--fail-node") c.failNode = std::stoi(next());
        else if (a == "--fail-policy") c.failPolicy = next();
        else if (a == "--calibrate-k") c.calibrateK = true;
        else if (a == "--help" || a == "-h") {
            usage();
            std::exit(0);
        } else throw std::runtime_error("unknown option " + a);
    }
    if (c.graph.empty() && !c.calibrateK) throw std::runtime_error("--graph is required");
    if (c.threads < 1) throw std::runtime_error("--threads must be at least 1");
    if (c.executor != "seq" && c.executor != "omp" && c.executor != "omp-join") throw std::runtime_error("unknown executor " + c.executor);
    return c;
}

std::string hex(uint64_t v) {
    std::ostringstream s;
    s << std::hex << std::setw(16) << std::setfill('0') << v;
    return s.str();
}

std::string fileName(const std::string& path) {
    size_t slash = path.find_last_of("/\\");
    std::string base = slash == std::string::npos ? path : path.substr(slash + 1);
    size_t dot = base.rfind('.');
    return dot == std::string::npos ? base : base.substr(0, dot);
}

void calibrateK() {
    uint64_t iterations = 1 << 22;
    abstractTaskWork(1, 2, iterations);
    auto t0 = std::chrono::steady_clock::now();
    uint64_t r = abstractTaskWork(1, 2, iterations * 4);
    auto t1 = std::chrono::steady_clock::now();
    double ns = std::chrono::duration<double, std::nano>(t1 - t0).count();
    std::cout << "iterations_per_ms " << static_cast<uint64_t>(iterations * 4 / (ns / 1e6)) << " check " << (r & 1) << "\n";
}

void writeTimeline(const std::string& path, const Graph& g, const RunState& s, const Cli& c) {
    std::ofstream out(path);
    out << "lang,graph,executor,threads,node,name,thread,start_ns,end_ns,status\n";
    for (const Node& n : g.nodes)
        out << "cpp," << fileName(g.path) << "," << c.executor << "," << c.threads << "," << n.id << "," << n.name << ","
            << s.thread[n.id] << "," << s.startNs[n.id] << "," << s.endNs[n.id] << "," << static_cast<int>(s.status[n.id]) << "\n";
}

}

int main(int argc, char** argv) {
    try {
        Cli cli = parseCli(argc, argv);
        if (cli.calibrateK) {
            calibrateK();
            return 0;
        }
        Graph graph = loadGraph(cli.graph);
        GraphMetrics metrics = analyzeGraph(graph);
        if (!cli.analyze.empty()) {
            std::ofstream(cli.analyze) << metricsToJson(graph, metrics, {1, 2, 4, 8, 16});
        }
        auto props = readProperties(cli.config);
        std::unique_ptr<Workload> workload;
        TrafficInput input;
        TrafficConfig tcfg;
        tcfg.windowMs = cli.windowMs > 0 ? cli.windowMs : propertyOr(props, "window_ms", 1000);
        tcfg.sessionGapMs = propertyOr(props, "session_gap_ms", 2000);
        tcfg.peakK = propertyOr(props, "peak_k", 3);
        tcfg.anomalyK = propertyOr(props, "anomaly_k", 4);
        tcfg.flaggedCellPeaks = propertyOr(props, "flagged_cell_peaks", 3);
        tcfg.topN = static_cast<int>(propertyOr(props, "top_n", 10));
        tcfg.topCells = static_cast<int>(propertyOr(props, "top_cells", 5));
        if (cli.mode == "abstract") {
            workload = std::make_unique<AbstractWorkload>(graph, static_cast<uint64_t>(propertyOr(props, "iterations_per_unit", 400000)));
        } else if (cli.mode == "network") {
            input = loadTrafficInput(cli.input, countBlocks(graph));
            workload = std::make_unique<NetworkWorkload>(graph, input, tcfg);
        } else {
            throw std::runtime_error("unknown mode " + cli.mode);
        }
        RunOptions options;
        options.threads = cli.threads;
        options.joinDepend = cli.executor == "omp-join";
        options.usePriority = cli.priority;
        options.priorities = metrics.bottomLevel;
        options.failNode = cli.failNode;
        options.policy = cli.failPolicy == "continue" ? FailurePolicy::ContinueIndependent : FailurePolicy::FailFast;
        RunState reference;
        reference.prepare(graph.size());
        workload->reset();
        RunOptions plain;
        runSequential(graph, *workload, plain, reference);
        uint64_t expected = finalChecksum(graph, reference.results);
        if (!cli.profile.empty()) {
            std::ofstream prof(cli.profile);
            prof << "node,name,weight,time_ns\n";
            for (const Node& n : graph.nodes)
                prof << n.id << "," << n.name << "," << n.weight << "," << (reference.endNs[n.id] - reference.startNs[n.id]) << "\n";
        }
        std::ofstream out;
        bool header = false;
        if (!cli.out.empty()) {
            std::ifstream probe(cli.out);
            header = !probe.good() || probe.peek() == std::ifstream::traits_type::eof();
            out.open(cli.out, std::ios::app);
            if (header)
                out << "lang,mode,graph,executor,threads,priority,rep,warmup,time_ns,checksum,reference,correct,failed,cancelled,label\n";
        }
        RunState state;
        int total = cli.warmup + cli.repeats;
        std::vector<double> measured;
        for (int rep = 0; rep < total; ++rep) {
            state.prepare(graph.size());
            workload->reset();
            auto t0 = std::chrono::steady_clock::now();
            if (cli.executor == "seq") runSequential(graph, *workload, options, state);
            else runOpenMp(graph, *workload, options, state);
            auto t1 = std::chrono::steady_clock::now();
            int64_t ns = std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count();
            uint64_t checksum = finalChecksum(graph, state.results);
            int failed = 0, cancelled = 0;
            for (NodeStatus s : state.status) {
                failed += s == NodeStatus::Failed;
                cancelled += s == NodeStatus::Cancelled;
            }
            bool correct = checksum == expected;
            bool isWarmup = rep < cli.warmup;
            if (!isWarmup) measured.push_back(ns / 1e6);
            if (out.is_open())
                out << "cpp," << cli.mode << "," << fileName(graph.path) << "," << cli.executor << "," << cli.threads << ","
                    << (cli.priority ? 1 : 0) << "," << rep << "," << (isWarmup ? 1 : 0) << "," << ns << "," << hex(checksum) << ","
                    << hex(expected) << "," << (correct ? 1 : 0) << "," << failed << "," << cancelled << "," << cli.label << "\n";
            if (!correct && cli.failNode < 0) {
                std::cerr << "checksum mismatch in repetition " << rep << "\n";
                return 2;
            }
        }
        if (!cli.timeline.empty()) writeTimeline(cli.timeline, graph, state, cli);
        if (!cli.report.empty() && cli.failNode < 0) {
            workload->writeReport(cli.report);
            std::ofstream(cli.report, std::ios::app | std::ios::binary) << "checksum " << hex(expected) << "\n";
        }
        std::sort(measured.begin(), measured.end());
        double median = measured.empty() ? 0 : measured[measured.size() / 2];
        std::cout << "cpp " << cli.mode << " " << fileName(graph.path) << " " << cli.executor << " threads=" << cli.threads
                  << " median_ms=" << median << " checksum=" << hex(expected) << " T1=" << metrics.totalWork
                  << " Tinf=" << metrics.criticalPathLength << "\n";
        return 0;
    } catch (const GraphError& e) {
        std::cerr << "graph error: " << e.what() << "\n";
        return 3;
    } catch (const std::exception& e) {
        std::cerr << "error: " << e.what() << "\n";
        return 1;
    }
}
