package bg.tu.dag;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import bg.tu.dag.exec.CustomScheduler;
import bg.tu.dag.exec.FutureExecutor;
import bg.tu.dag.exec.GraphExecutor;
import bg.tu.dag.exec.RunState;
import bg.tu.dag.exec.SequentialExecutor;
import bg.tu.dag.exec.WorkerPools;
import bg.tu.dag.graph.Graph;
import bg.tu.dag.graph.GraphAnalyzer;
import bg.tu.dag.graph.GraphError;
import bg.tu.dag.graph.GraphLoader;
import bg.tu.dag.work.AbstractWorkload;
import bg.tu.dag.work.Workload;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.junit.jupiter.api.Test;

class GraphExecutionTest {
    static final String ROOT = "../data/graphs/";

    static long checksum(Graph g, Workload w, GraphExecutor e) throws Exception {
        RunState s = new RunState();
        s.prepare(g.size());
        w.reset();
        e.run(g, w, s);
        return Workload.finalChecksum(g, s.results);
    }

    @Test
    void analyzerMatchesExpectedMetrics() throws Exception {
        String json = Files.readString(Path.of(ROOT + "test/expected.json"));
        Matcher m = Pattern.compile("\"(\\w+)\": \\{\\s*\"t1\": (\\d+),\\s*\"tinf\": (\\d+)").matcher(json);
        int count = 0;
        while (m.find()) {
            GraphAnalyzer.Metrics metrics = GraphAnalyzer.analyze(GraphLoader.load(ROOT + "test/" + m.group(1) + ".csv"));
            assertEquals(Long.parseLong(m.group(2)), metrics.totalWork(), m.group(1));
            assertEquals(Long.parseLong(m.group(3)), metrics.criticalPathLength(), m.group(1));
            count++;
        }
        assertTrue(count >= 5);
        GraphAnalyzer.Metrics diamond = GraphAnalyzer.analyze(GraphLoader.load(ROOT + "test/diamond.csv"));
        assertEquals(List.of(0, 1, 3), diamond.criticalPath());
        assertEquals(8, GraphAnalyzer.analyze(GraphLoader.load(ROOT + "test/independent.csv")).maxWidth());
    }

    @Test
    void invalidGraphsAreRejected() {
        for (String name : List.of("invalid_cycle", "invalid_self", "invalid_missing", "invalid_duplicate", "invalid_weight")) {
            GraphError e = assertThrows(GraphError.class, () -> GraphLoader.load(ROOT + "test/" + name + ".csv"), name);
            if (name.equals("invalid_cycle")) {
                assertTrue(e.getMessage().contains("cycle"), e.getMessage());
            }
        }
    }

    @Test
    void sharedChecksumMatchesCpp() throws Exception {
        Graph g = GraphLoader.load(ROOT + "test/diamond.csv");
        String expected = Files.readString(Path.of(ROOT + "test/diamond_k1000.checksum")).trim();
        assertEquals(expected, Long.toHexString(checksum(g, new AbstractWorkload(g, 1000), new SequentialExecutor())));
    }

    @Test
    void allExecutorsProduceTheSequentialResult() throws Exception {
        for (String name : List.of("test/chain", "test/diamond", "test/independent", "test/tree", "test/layers", "test/fanin",
                "abstract_A", "abstract_B")) {
            Graph g = GraphLoader.load(ROOT + name + ".csv");
            Workload w = new AbstractWorkload(g, 2000);
            long reference = checksum(g, w, new SequentialExecutor());
            long[] bottom = GraphAnalyzer.analyze(g).bottomLevel();
            for (int threads : new int[] {1, 2, 4, 8}) {
                List<GraphExecutor> executors = List.of(
                        new FutureExecutor(WorkerPools.fixed(threads), FutureExecutor.Style.ASYNC, -1, RunState.FailurePolicy.FAIL_FAST, 0),
                        new FutureExecutor(WorkerPools.forkJoin(threads), FutureExecutor.Style.ASYNC, -1, RunState.FailurePolicy.FAIL_FAST, 0),
                        new FutureExecutor(WorkerPools.fixed(threads), FutureExecutor.Style.BLOCKING, -1, RunState.FailurePolicy.FAIL_FAST, 0),
                        new CustomScheduler(threads, null, -1, RunState.FailurePolicy.FAIL_FAST),
                        new CustomScheduler(threads, bottom, -1, RunState.FailurePolicy.FAIL_FAST));
                for (GraphExecutor e : executors) {
                    try (e) {
                        for (int rep = 0; rep < 10; rep++) {
                            assertEquals(reference, checksum(g, w, e), name + " " + e.getClass().getSimpleName() + " " + threads);
                        }
                    }
                }
            }
        }
    }

    @Test
    void failureCancelsOnlyDependentTasks() throws Exception {
        Graph g = GraphLoader.load(ROOT + "test/layers.csv");
        Workload w = new AbstractWorkload(g, 100);
        for (GraphExecutor e : List.of(new SequentialExecutor(1, RunState.FailurePolicy.CONTINUE_INDEPENDENT),
                new CustomScheduler(4, null, 1, RunState.FailurePolicy.CONTINUE_INDEPENDENT),
                new FutureExecutor(WorkerPools.fixed(4), FutureExecutor.Style.ASYNC, 1, RunState.FailurePolicy.CONTINUE_INDEPENDENT, 0))) {
            try (e) {
                RunState s = new RunState();
                s.prepare(g.size());
                e.run(g, w, s);
                assertEquals(RunState.FAILED, s.status[1]);
                assertEquals(RunState.CANCELLED, s.status[5]);
                assertEquals(RunState.CANCELLED, s.status[8]);
                assertEquals(RunState.DONE, s.status[2]);
                assertEquals(RunState.DONE, s.status[6]);
                assertEquals(RunState.CANCELLED, s.status[9]);
                assertNotNull(s.results);
            }
        }
    }
}
