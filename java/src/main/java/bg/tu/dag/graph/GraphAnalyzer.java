package bg.tu.dag.graph;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

public final class GraphAnalyzer {
    private GraphAnalyzer() {
    }

    public record Metrics(int nodes, int edges, int maxInDegree, int maxOutDegree, long totalWork,
                          long criticalPathLength, List<Integer> criticalPath, int[] levelOf, int[] levelWidth,
                          long[] levelWork, long[] bottomLevel, int maxWidth, double averageParallelism) {
    }

    public static Metrics analyze(Graph g) {
        int n = g.size();
        long[] finish = new long[n];
        int[] best = new int[n];
        int[] levelOf = new int[n];
        int edges = 0;
        int maxIn = 0;
        int maxOut = 0;
        long total = 0;
        for (int u : g.topoOrder()) {
            Node node = g.node(u);
            best[u] = -1;
            edges += node.deps().length;
            maxIn = Math.max(maxIn, node.deps().length);
            maxOut = Math.max(maxOut, g.successors(u).length);
            total += node.weight();
            long start = 0;
            int level = 0;
            for (int d : node.deps()) {
                if (finish[d] > start) {
                    start = finish[d];
                    best[u] = d;
                }
                level = Math.max(level, levelOf[d] + 1);
            }
            finish[u] = start + node.weight();
            levelOf[u] = level;
        }
        int end = 0;
        for (int i = 0; i < n; i++) {
            if (finish[i] > finish[end]) {
                end = i;
            }
        }
        List<Integer> path = new ArrayList<>();
        for (int x = end; x >= 0; x = best[x]) {
            path.add(x);
        }
        Collections.reverse(path);
        int levels = 0;
        for (int l : levelOf) {
            levels = Math.max(levels, l + 1);
        }
        int[] width = new int[levels];
        long[] work = new long[levels];
        for (int i = 0; i < n; i++) {
            width[levelOf[i]]++;
            work[levelOf[i]] += g.node(i).weight();
        }
        int maxWidth = 0;
        for (int w : width) {
            maxWidth = Math.max(maxWidth, w);
        }
        long[] bottom = new long[n];
        int[] topo = g.topoOrder();
        for (int k = topo.length - 1; k >= 0; k--) {
            int u = topo[k];
            long below = 0;
            for (int s : g.successors(u)) {
                below = Math.max(below, bottom[s]);
            }
            bottom[u] = g.node(u).weight() + below;
        }
        return new Metrics(n, edges, maxIn, maxOut, total, finish[end], path, levelOf, width, work, bottom, maxWidth,
                (double) total / finish[end]);
    }
}
