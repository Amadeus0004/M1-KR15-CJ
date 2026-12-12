package bg.tu.dag.work;

import bg.tu.dag.graph.Graph;
import bg.tu.dag.graph.Node;

public final class AbstractWorkload implements Workload {
    private final Graph graph;
    private final long iterationsPerUnit;

    public AbstractWorkload(Graph graph, long iterationsPerUnit) {
        this.graph = graph;
        this.iterationsPerUnit = iterationsPerUnit;
    }

    public static long taskWork(long id, long dependencyHash, long iterations) {
        long state = (id * Hashing.GOLDEN) ^ dependencyHash;
        for (long i = 0; i < iterations; i++) {
            state = state * 6364136223846793005L + 1442695040888963407L;
            state ^= state >>> 29;
        }
        return state;
    }

    @Override
    public void reset() {
    }

    @Override
    public long execute(int node, long[] results) {
        Node n = graph.node(node);
        return taskWork(n.id(), Workload.foldDependencies(n, results), n.weight() * iterationsPerUnit);
    }
}
