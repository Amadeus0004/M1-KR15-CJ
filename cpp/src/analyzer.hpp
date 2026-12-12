#pragma once
#include <string>
#include <vector>

#include "graph.hpp"

namespace dag {

struct GraphMetrics {
    int nodes = 0;
    int edges = 0;
    int maxInDegree = 0;
    int maxOutDegree = 0;
    int64_t totalWork = 0;
    int64_t criticalPathLength = 0;
    std::vector<int> criticalPath;
    std::vector<int> levelOf;
    std::vector<int> levelWidth;
    std::vector<int64_t> levelWork;
    std::vector<int64_t> bottomLevel;
    int maxWidth = 0;
    double averageParallelism = 0;
};

GraphMetrics analyzeGraph(const Graph& g);
std::string metricsToJson(const Graph& g, const GraphMetrics& m, const std::vector<int>& threadCounts);

}
