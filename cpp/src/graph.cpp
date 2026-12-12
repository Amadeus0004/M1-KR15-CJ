#include "graph.hpp"

#include <algorithm>
#include <fstream>
#include <functional>
#include <sstream>

namespace dag {

namespace {

std::string trim(const std::string& s) {
    size_t b = s.find_first_not_of(" \t\r\n");
    if (b == std::string::npos) return "";
    size_t e = s.find_last_not_of(" \t\r\n");
    return s.substr(b, e - b + 1);
}

std::vector<std::string> splitFields(const std::string& line, char sep) {
    std::vector<std::string> out;
    std::string cur;
    std::istringstream in(line);
    while (std::getline(in, cur, sep)) out.push_back(trim(cur));
    if (!line.empty() && line.back() == sep) out.emplace_back();
    return out;
}

int64_t parseInteger(const std::string& text, int lineNo, const std::string& what) {
    try {
        size_t used = 0;
        long long v = std::stoll(text, &used);
        if (used != text.size()) throw std::invalid_argument(text);
        return v;
    } catch (const std::exception&) {
        throw GraphError("line " + std::to_string(lineNo) + ": invalid " + what + " '" + text + "'");
    }
}

std::vector<int> findCycle(const Graph& g) {
    int n = g.size();
    std::vector<int> color(n, 0), parent(n, -1);
    std::vector<int> cycle;
    std::function<bool(int)> visit = [&](int u) {
        color[u] = 1;
        for (int v : g.successors[u]) {
            if (color[v] == 1) {
                cycle.push_back(v);
                for (int x = u; x != v; x = parent[x]) cycle.push_back(x);
                cycle.push_back(v);
                std::reverse(cycle.begin(), cycle.end());
                return true;
            }
            if (color[v] == 0) {
                parent[v] = u;
                if (visit(v)) return true;
            }
        }
        color[u] = 2;
        return false;
    };
    for (int u = 0; u < n; ++u)
        if (color[u] == 0 && visit(u)) break;
    return cycle;
}

void buildStructure(Graph& g) {
    int n = g.size();
    g.successors.assign(n, {});
    for (const Node& node : g.nodes)
        for (int d : node.deps) g.successors[d].push_back(node.id);
    std::vector<int> indegree(n, 0);
    for (const Node& node : g.nodes) indegree[node.id] = static_cast<int>(node.deps.size());
    std::vector<int> ready;
    for (int i = 0; i < n; ++i)
        if (indegree[i] == 0) ready.push_back(i);
    size_t head = 0;
    while (head < ready.size()) {
        int u = ready[head++];
        g.topoOrder.push_back(u);
        for (int v : g.successors[u])
            if (--indegree[v] == 0) ready.push_back(v);
    }
    if (static_cast<int>(g.topoOrder.size()) != n) {
        std::vector<int> cycle = findCycle(g);
        std::string text;
        for (size_t i = 0; i < cycle.size(); ++i) text += (i ? " -> " : "") + g.nodes[cycle[i]].name + "(" + std::to_string(cycle[i]) + ")";
        throw GraphError("graph contains a cycle: " + text);
    }
    for (int i = 0; i < n; ++i)
        if (g.successors[i].empty()) g.sinks.push_back(i);
}

}

Graph loadGraph(const std::string& path) {
    std::ifstream in(path);
    if (!in) throw GraphError("cannot open graph file " + path);
    Graph g;
    g.path = path;
    std::string line;
    if (!std::getline(in, line)) throw GraphError("empty graph file " + path);
    if (!line.empty() && static_cast<unsigned char>(line[0]) == 0xEF) line = line.substr(3);
    std::vector<std::string> header = splitFields(trim(line), ',');
    if (header != std::vector<std::string>{"id", "name", "weight", "deps"})
        throw GraphError("unexpected header, expected id,name,weight,deps");
    std::vector<Node> rows;
    int lineNo = 1;
    while (std::getline(in, line)) {
        ++lineNo;
        line = trim(line);
        if (line.empty()) continue;
        std::vector<std::string> f = splitFields(line, ',');
        if (f.size() != 4) throw GraphError("line " + std::to_string(lineNo) + ": expected 4 fields");
        Node node;
        node.id = static_cast<int>(parseInteger(f[0], lineNo, "id"));
        node.name = f[1];
        node.weight = parseInteger(f[2], lineNo, "weight");
        if (node.weight <= 0) throw GraphError("line " + std::to_string(lineNo) + ": weight must be positive");
        if (!f[3].empty())
            for (const std::string& d : splitFields(f[3], ';'))
                node.deps.push_back(static_cast<int>(parseInteger(d, lineNo, "dependency")));
        rows.push_back(node);
    }
    int n = static_cast<int>(rows.size());
    if (n == 0) throw GraphError("graph has no nodes");
    g.nodes.assign(n, Node{});
    std::vector<bool> seen(n, false);
    for (const Node& node : rows) {
        if (node.id < 0 || node.id >= n) throw GraphError("node id " + std::to_string(node.id) + " outside 0.." + std::to_string(n - 1));
        if (seen[node.id]) throw GraphError("duplicate node id " + std::to_string(node.id));
        seen[node.id] = true;
        g.nodes[node.id] = node;
    }
    for (Node& node : g.nodes) {
        std::sort(node.deps.begin(), node.deps.end());
        if (std::adjacent_find(node.deps.begin(), node.deps.end()) != node.deps.end())
            throw GraphError("node " + std::to_string(node.id) + " lists a dependency twice");
        for (int d : node.deps) {
            if (d == node.id) throw GraphError("node " + std::to_string(node.id) + " depends on itself");
            if (d < 0 || d >= n) throw GraphError("node " + std::to_string(node.id) + " depends on missing node " + std::to_string(d));
        }
    }
    buildStructure(g);
    return g;
}

}
