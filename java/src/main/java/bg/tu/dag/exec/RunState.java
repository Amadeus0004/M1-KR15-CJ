package bg.tu.dag.exec;

import bg.tu.dag.graph.Graph;
import bg.tu.dag.work.Workload;
import java.util.Arrays;
import java.util.concurrent.atomic.AtomicBoolean;

public final class RunState {
    public static final byte PENDING = 0;
    public static final byte DONE = 1;
    public static final byte FAILED = 2;
    public static final byte CANCELLED = 3;

    public enum FailurePolicy { FAIL_FAST, CONTINUE_INDEPENDENT }

    public long[] results = new long[0];
    public byte[] status = new byte[0];
    public long[] startNs = new long[0];
    public long[] endNs = new long[0];
    public int[] thread = new int[0];
    public final AtomicBoolean aborted = new AtomicBoolean();
    public long originNs;

    public void prepare(int n) {
        results = new long[n];
        status = new byte[n];
        startNs = new long[n];
        endNs = new long[n];
        thread = new int[n];
        aborted.set(false);
    }

    public int count(byte s) {
        int c = 0;
        for (byte b : status) {
            if (b == s) {
                c++;
            }
        }
        return c;
    }

    public static void runNode(Graph g, Workload w, int failNode, FailurePolicy policy, RunState state, int id, int threadId) {
        if (failNode >= 0) {
            if (policy == FailurePolicy.FAIL_FAST && state.aborted.get()) {
                state.status[id] = CANCELLED;
                return;
            }
            if (policy == FailurePolicy.CONTINUE_INDEPENDENT) {
                for (int d : g.node(id).deps()) {
                    if (state.status[d] != DONE) {
                        state.status[id] = CANCELLED;
                        return;
                    }
                }
            }
            if (id == failNode) {
                state.status[id] = FAILED;
                state.aborted.set(true);
                return;
            }
        }
        state.startNs[id] = System.nanoTime() - state.originNs;
        state.results[id] = w.execute(id, state.results);
        state.endNs[id] = System.nanoTime() - state.originNs;
        state.thread[id] = threadId;
        state.status[id] = DONE;
    }

    public String statusSummary() {
        return Arrays.toString(status);
    }
}
