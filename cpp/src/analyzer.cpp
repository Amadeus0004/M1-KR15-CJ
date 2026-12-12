#include "analyzer.hpp"

#include <algorithm>
#include <sstream>

namespace dag {

GraphMetrics analyzeGraph(const Graph& g) {
    GraphMetrics m;
    int n = g.size();
    m.nodes = n;
    std::vector<int64_t> finish(n, 0);
    std::vector<int> best(n, -1);
    m.levelOf.assign(n, 0);
    for (int u : g.topoOrder) {
        const Node& node = g.nodes[u];
        m.edges += static_cast<int>(node.deps.size());
        m.maxInDegree = std::max<int>(m.maxInDegree, static_cast<int>(node.deps.size()));
        m.maxOutDegree = std::max<int>(m.maxOutDegree, static_cast<int>(g.successors[u].size()));
        m.totalWork += node.weight;
        int64_t start = 0;
        int level = 0;
        for (int d : node.deps) {
            if (finish[d] > start || (finish[d] == start && best[u] >= 0 && d < best[u])) {
                start = finish[d];
                best[u] = d;
            }
            level = std::max(level, m.levelOf[d] + 1);
        }
        finish[u] = start + node.weight;
        m.levelOf[u] = level;
    }
    int end = 0;
    for (int i = 0; i < n; ++i)
        if (finish[i] > finish[end]) end = i;
    m.criticalPathLength = finish[end];
    for (int x = end; x >= 0; x = best[x]) m.criticalPath.push_back(x);
    std::reverse(m.criticalPath.begin(), m.criticalPath.end());
    int levels = *std::max_element(m.levelOf.begin(), m.levelOf.end()) + 1;
    m.levelWidth.assign(levels, 0);
    m.levelWork.assign(levels, 0);
    for (int i = 0; i < n; ++i) {
        m.levelWidth[m.levelOf[i]]++;
        m.levelWork[m.levelOf[i]] += g.nodes[i].weight;
    }
    m.maxWidth = *std::max_element(m.levelWidth.begin(), m.levelWidth.end());
    m.bottomLevel.assign(n, 0);
    for (auto it = g.topoOrder.rbegin(); it != g.topoOrder.rend(); ++it) {
        int64_t below = 0;
        for (int s : g.successors[*it]) below = std::max(below, m.bottomLevel[s]);
        m.bottomLevel[*it] = g.nodes[*it].weight + below;
    }
    m.averageParallelism = static_cast<double>(m.totalWork) / static_cast<double>(m.criticalPathLength);
    return m;
}

std::string metricsToJson(const Graph& g, const GraphMetrics& m, const std::vector<int>& threadCounts) {
    std::ostringstream out;
    out << "{\n  \"graph\": \"" << g.path << "\",\n";
    out << "  \"nodes\": " << m.nodes << ",\n  \"edges\": " << m.edges << ",\n";
    out << "  \"max_in_degree\": " << m.maxInDegree << ",\n  \"max_out_degree\": " << m.maxOutDegree << ",\n";
    out << "  \"T1\": " << m.totalWork << ",\n  \"Tinf\": " << m.criticalPathLength << ",\n";
    out << "  \"average_parallelism\": " << m.averageParallelism << ",\n  \"max_width\": " << m.maxWidth << ",\n";
    out << "  \"critical_path\": [";
    for (size_t i = 0; i < m.criticalPath.size(); ++i) out << (i ? ", " : "") << "\"" << g.nodes[m.criticalPath[i]].name << "\"";
    out << "],\n  \"level_width\": [";
    for (size_t i = 0; i < m.levelWidth.size(); ++i) out << (i ? ", " : "") << m.levelWidth[i];
    out << "],\n  \"level_work\": [";
    for (size_t i = 0; i < m.levelWork.size(); ++i) out << (i ? ", " : "") << m.levelWork[i];
    out << "],\n  \"bound_by_threads\": {";
    for (size_t i = 0; i < threadCounts.size(); ++i) {
        double p = threadCounts[i];
        double bound = std::max(static_cast<double>(m.totalWork) / p, static_cast<double>(m.criticalPathLength));
        out << (i ? ", " : "") << "\"" << threadCounts[i] << "\": {\"Tp_lower\": " << bound
            << ", \"speedup_upper\": " << static_cast<double>(m.totalWork) / bound << "}";
    }
    out << "}\n}\n";
    return out.str();
}

}
