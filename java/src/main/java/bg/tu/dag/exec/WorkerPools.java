package bg.tu.dag.exec;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ForkJoinPool;
import java.util.concurrent.ForkJoinWorkerThread;
import java.util.concurrent.ThreadFactory;
import java.util.concurrent.atomic.AtomicInteger;

public final class WorkerPools {
    private static final ThreadLocal<Integer> WORKER_ID = ThreadLocal.withInitial(() -> -1);

    private WorkerPools() {
    }

    public static int currentWorker() {
        Thread t = Thread.currentThread();
        if (t instanceof ForkJoinWorkerThread fj) {
            return fj.getPoolIndex();
        }
        return WORKER_ID.get();
    }

    public static ThreadFactory namedFactory(String prefix) {
        AtomicInteger next = new AtomicInteger();
        return r -> {
            int id = next.getAndIncrement();
            Thread t = new Thread(() -> {
                WORKER_ID.set(id);
                r.run();
            }, prefix + "-" + id);
            t.setDaemon(true);
            return t;
        };
    }

    public static ExecutorService fixed(int threads) {
        ExecutorService pool = Executors.newFixedThreadPool(threads, namedFactory("dag-worker"));
        for (int i = 0; i < threads; i++) {
            pool.submit(() -> {
            });
        }
        return pool;
    }

    public static ExecutorService forkJoin(int threads) {
        return new ForkJoinPool(threads);
    }
}
