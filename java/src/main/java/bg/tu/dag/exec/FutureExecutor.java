package bg.tu.dag.exec;

import bg.tu.dag.graph.Graph;
import bg.tu.dag.work.Workload;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.TimeUnit;

public final class FutureExecutor implements GraphExecutor {
    public enum Style { ASYNC, BLOCKING }

    private final ExecutorService pool;
    private final Style style;
    private final int failNode;
    private final RunState.FailurePolicy policy;
    private final long timeoutMs;

    public FutureExecutor(ExecutorService pool, Style style, int failNode, RunState.FailurePolicy policy, long timeoutMs) {
        this.pool = pool;
        this.style = style;
        this.failNode = failNode;
        this.policy = policy;
        this.timeoutMs = timeoutMs;
    }

    @Override
    public void run(Graph g, Workload w, RunState state) throws Exception {
        int n = g.size();
        @SuppressWarnings("unchecked")
        CompletableFuture<Void>[] futures = new CompletableFuture[n];
        state.originNs = System.nanoTime();
        for (int id : g.topoOrder()) {
            int[] deps = g.node(id).deps();
            Runnable body = () -> RunState.runNode(g, w, failNode, policy, state, id, WorkerPools.currentWorker());
            if (style == Style.BLOCKING) {
                CompletableFuture<?>[] waitFor = new CompletableFuture<?>[deps.length];
                for (int k = 0; k < deps.length; k++) {
                    waitFor[k] = futures[deps[k]];
                }
                futures[id] = CompletableFuture.runAsync(() -> {
                    for (CompletableFuture<?> f : waitFor) {
                        f.join();
                    }
                    body.run();
                }, pool);
            } else if (deps.length == 0) {
                futures[id] = CompletableFuture.runAsync(body, pool);
            } else if (deps.length == 1) {
                futures[id] = futures[deps[0]].thenRunAsync(body, pool);
            } else {
                CompletableFuture<?>[] waitFor = new CompletableFuture<?>[deps.length];
                for (int k = 0; k < deps.length; k++) {
                    waitFor[k] = futures[deps[k]];
                }
                futures[id] = CompletableFuture.allOf(waitFor).thenRunAsync(body, pool);
            }
        }
        CompletableFuture<?>[] sinks = new CompletableFuture<?>[g.sinks().length];
        for (int k = 0; k < sinks.length; k++) {
            sinks[k] = futures[g.sinks()[k]];
        }
        CompletableFuture<Void> all = CompletableFuture.allOf(sinks);
        if (timeoutMs > 0) {
            all.get(timeoutMs, TimeUnit.MILLISECONDS);
        } else {
            all.join();
        }
    }

    @Override
    public void close() {
        pool.shutdown();
        try {
            if (!pool.awaitTermination(10, TimeUnit.SECONDS)) {
                pool.shutdownNow();
            }
        } catch (InterruptedException e) {
            pool.shutdownNow();
            Thread.currentThread().interrupt();
        }
    }
}
