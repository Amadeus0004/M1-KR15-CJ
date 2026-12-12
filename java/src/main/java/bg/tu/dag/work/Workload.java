package bg.tu.dag.work;

import bg.tu.dag.graph.Graph;
import bg.tu.dag.graph.Node;

public interface Workload {
    void reset();

    long execute(int node, long[] results);

    default void writeReport(String path) {
    }

    static long foldDependencies(Node node, long[] results) {
        Hashing h = new Hashing();
        for (int d : node.deps()) {
            h.add(results[d]);
        }
        return h.value();
    }

    static long finalChecksum(Graph g, long[] results) {
        Hashing h = new Hashing();
        for (int s : g.sinks()) {
            h.add(results[s]);
        }
        return h.value();
    }
}
