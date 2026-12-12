#pragma once
#include <cstdint>
#include <stdexcept>
#include <string>
#include <vector>

namespace dag {

struct Node {
    int id = 0;
    std::string name;
    int64_t weight = 0;
    std::vector<int> deps;
};

struct Graph {
    std::string path;
    std::vector<Node> nodes;
    std::vector<std::vector<int>> successors;
    std::vector<int> topoOrder;
    std::vector<int> sinks;
    int size() const { return static_cast<int>(nodes.size()); }
};

class GraphError : public std::runtime_error {
public:
    explicit GraphError(const std::string& message) : std::runtime_error(message) {}
};

Graph loadGraph(const std::string& path);

}
