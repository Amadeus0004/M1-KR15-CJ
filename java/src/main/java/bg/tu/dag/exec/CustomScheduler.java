package bg.tu.dag.exec;

import bg.tu.dag.graph.Graph;
import bg.tu.dag.work.Workload;
import java.util.Comparator;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.PriorityBlockingQueue;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

public final class CustomScheduler implements GraphExecutor {
    private static final int POISON = -1;

    private final int threads;
    private final long[] priority;
    private final int failNode;
    private final RunState.FailurePolicy policy;
    private final BlockingQueue<Integer> ready;
    private final Thread[] workers;
    private volatile Job job;

    private record Job(Graph graph, Workload workload, RunState state, AtomicInteger[] remaining, CountDownLatch done,
                       AtomicReference<Throwable> error) {
    }

    public CustomScheduler(int threads, long[] priority, int failNode, RunState.FailurePolicy policy) {
        this.threads = threads;
        this.priority = priority;
        this.failNode = failNode;
        this.policy = policy;
        if (priority == null) {
            ready = new LinkedBlockingQueue<>();
        } else {
            Comparator<Integer> byBottomLevel = (a, b) -> {
                if (a == POISON || b == POISON) {
                    return Integer.compare(a == POISON ? 1 : 0, b == POISON ? 1 : 0);
                }
                int c = Long.compare(priority[b], priority[a]);
                return c != 0 ? c : Integer.compare(a, b);
            };
            ready = new PriorityBlockingQueue<>(64, byBottomLevel);
        }
        workers = new Thread[threads];
        for (int i = 0; i < threads; i++) {
            int workerId = i;
            workers[i] = new Thread(() -> workerLoop(workerId), "dag-scheduler-" + i);
            workers[i].setDaemon(true);
            workers[i].start();
        }
    }

    private void workerLoop(int workerId) {
        while (true) {
            int id;
            try {
                id = ready.take();
            } catch (InterruptedException e) {
                return;
            }
            if (id == POISON) {
                return;
            }
            Job j = job;
            try {
                RunState.runNode(j.graph(), j.workload(), failNode, policy, j.state(), id, workerId);
            } catch (Throwable t) {
                j.error().compareAndSet(null, t);
            }
            for (int s : j.graph().successors(id)) {
                if (j.remaining()[s].decrementAndGet() == 0) {
                    ready.add(s);
                }
            }
            j.done().countDown();
        }
    }

    @Override
    public void run(Graph g, Workload w, RunState state) throws Exception {
        int n = g.size();
        AtomicInteger[] remaining = new AtomicInteger[n];
        for (int i = 0; i < n; i++) {
            remaining[i] = new AtomicInteger(g.node(i).deps().length);
        }
        Job j = new Job(g, w, state, remaining, new CountDownLatch(n), new AtomicReference<>());
        job = j;
        state.originNs = System.nanoTime();
        for (int i = 0; i < n; i++) {
            if (g.node(i).deps().length == 0) {
                ready.add(i);
            }
        }
        j.done().await();
        if (j.error().get() != null) {
            throw new IllegalStateException("task failed", j.error().get());
        }
    }

    public int threads() {
        return threads;
    }

    @Override
    public void close() {
        for (int i = 0; i < workers.length; i++) {
            ready.add(POISON);
        }
        for (Thread t : workers) {
            try {
                t.join(5000);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        }
    }
}
