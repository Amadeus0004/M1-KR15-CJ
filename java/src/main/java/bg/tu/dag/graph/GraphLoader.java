package bg.tu.dag.graph;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

public final class GraphLoader {
    private GraphLoader() {
    }

    public static Graph load(String path) {
        List<String> lines;
        try {
            lines = Files.readAllLines(Path.of(path), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new GraphError("cannot open graph file " + path);
        }
        if (lines.isEmpty()) {
            throw new GraphError("empty graph file " + path);
        }
        String header = lines.get(0).replace("﻿", "").trim();
        if (!Arrays.equals(split(header, ','), new String[] {"id", "name", "weight", "deps"})) {
            throw new GraphError("unexpected header, expected id,name,weight,deps");
        }
        List<Node> rows = new ArrayList<>();
        for (int i = 1; i < lines.size(); i++) {
            String line = lines.get(i).trim();
            if (line.isEmpty()) {
                continue;
            }
            int lineNo = i + 1;
            String[] f = split(line, ',');
            if (f.length != 4) {
                throw new GraphError("line " + lineNo + ": expected 4 fields");
            }
            int id = (int) parse(f[0], lineNo, "id");
            long weight = parse(f[2], lineNo, "weight");
            if (weight <= 0) {
                throw new GraphError("line " + lineNo + ": weight must be positive");
            }
            int[] deps = new int[0];
            if (!f[3].isEmpty()) {
                String[] parts = split(f[3], ';');
                deps = new int[parts.length];
                for (int k = 0; k < parts.length; k++) {
                    deps[k] = (int) parse(parts[k], lineNo, "dependency");
                }
            }
            rows.add(new Node(id, f[1], weight, deps));
        }
        int n = rows.size();
        if (n == 0) {
            throw new GraphError("graph has no nodes");
        }
        Node[] nodes = new Node[n];
        for (Node node : rows) {
            if (node.id() < 0 || node.id() >= n) {
                throw new GraphError("node id " + node.id() + " outside 0.." + (n - 1));
            }
            if (nodes[node.id()] != null) {
                throw new GraphError("duplicate node id " + node.id());
            }
            int[] deps = node.deps().clone();
            Arrays.sort(deps);
            nodes[node.id()] = new Node(node.id(), node.name(), node.weight(), deps);
        }
        for (Node node : nodes) {
            int[] deps = node.deps();
            for (int k = 0; k < deps.length; k++) {
                if (k > 0 && deps[k] == deps[k - 1]) {
                    throw new GraphError("node " + node.id() + " lists a dependency twice");
                }
                if (deps[k] == node.id()) {
                    throw new GraphError("node " + node.id() + " depends on itself");
                }
                if (deps[k] < 0 || deps[k] >= n) {
                    throw new GraphError("node " + node.id() + " depends on missing node " + deps[k]);
                }
            }
        }
        return build(path, nodes);
    }

    private static Graph build(String path, Node[] nodes) {
        int n = nodes.length;
        List<List<Integer>> succ = new ArrayList<>();
        for (int i = 0; i < n; i++) {
            succ.add(new ArrayList<>());
        }
        for (Node node : nodes) {
            for (int d : node.deps()) {
                succ.get(d).add(node.id());
            }
        }
        int[][] successors = new int[n][];
        for (int i = 0; i < n; i++) {
            successors[i] = succ.get(i).stream().mapToInt(Integer::intValue).toArray();
        }
        int[] indegree = new int[n];
        for (Node node : nodes) {
            indegree[node.id()] = node.deps().length;
        }
        int[] ready = new int[n];
        int tail = 0;
        for (int i = 0; i < n; i++) {
            if (indegree[i] == 0) {
                ready[tail++] = i;
            }
        }
        int head = 0;
        while (head < tail) {
            int u = ready[head++];
            for (int v : successors[u]) {
                if (--indegree[v] == 0) {
                    ready[tail++] = v;
                }
            }
        }
        if (tail != n) {
            List<Integer> cycle = findCycle(nodes, successors);
            StringBuilder text = new StringBuilder();
            for (int i = 0; i < cycle.size(); i++) {
                text.append(i > 0 ? " -> " : "").append(nodes[cycle.get(i)].name()).append('(').append(cycle.get(i)).append(')');
            }
            throw new GraphError("graph contains a cycle: " + text);
        }
        int sinkCount = 0;
        for (int i = 0; i < n; i++) {
            if (successors[i].length == 0) {
                sinkCount++;
            }
        }
        int[] sinks = new int[sinkCount];
        for (int i = 0, k = 0; i < n; i++) {
            if (successors[i].length == 0) {
                sinks[k++] = i;
            }
        }
        return new Graph(path, nodes, successors, ready, sinks);
    }

    private static List<Integer> findCycle(Node[] nodes, int[][] successors) {
        int n = nodes.length;
        int[] color = new int[n];
        int[] parent = new int[n];
        Arrays.fill(parent, -1);
        for (int start = 0; start < n; start++) {
            if (color[start] != 0) {
                continue;
            }
            List<Integer> cycle = visit(start, successors, color, parent);
            if (cycle != null) {
                return cycle;
            }
        }
        return List.of();
    }

    private static List<Integer> visit(int u, int[][] successors, int[] color, int[] parent) {
        color[u] = 1;
        for (int v : successors[u]) {
            if (color[v] == 1) {
                List<Integer> cycle = new ArrayList<>();
                cycle.add(v);
                for (int x = u; x != v; x = parent[x]) {
                    cycle.add(x);
                }
                cycle.add(v);
                Collections.reverse(cycle);
                return cycle;
            }
            if (color[v] == 0) {
                parent[v] = u;
                List<Integer> found = visit(v, successors, color, parent);
                if (found != null) {
                    return found;
                }
            }
        }
        color[u] = 2;
        return null;
    }

    private static String[] split(String text, char sep) {
        List<String> parts = new ArrayList<>();
        int start = 0;
        for (int i = 0; i <= text.length(); i++) {
            if (i == text.length() || text.charAt(i) == sep) {
                parts.add(text.substring(start, i).trim());
                start = i + 1;
            }
        }
        return parts.toArray(new String[0]);
    }

    private static long parse(String text, int lineNo, String what) {
        try {
            return Long.parseLong(text);
        } catch (NumberFormatException e) {
            throw new GraphError("line " + lineNo + ": invalid " + what + " '" + text + "'");
        }
    }
}
