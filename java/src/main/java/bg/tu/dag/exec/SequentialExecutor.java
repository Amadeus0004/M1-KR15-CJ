package bg.tu.dag.exec;

import bg.tu.dag.graph.Graph;
import bg.tu.dag.work.Workload;

public final class SequentialExecutor implements GraphExecutor {
    private final int failNode;
    private final RunState.FailurePolicy policy;

    public SequentialExecutor() {
        this(-1, RunState.FailurePolicy.FAIL_FAST);
    }

    public SequentialExecutor(int failNode, RunState.FailurePolicy policy) {
        this.failNode = failNode;
        this.policy = policy;
    }

    @Override
    public void run(Graph g, Workload w, RunState state) {
        state.originNs = System.nanoTime();
        for (int id : g.topoOrder()) {
            RunState.runNode(g, w, failNode, policy, state, id, 0);
        }
    }
}
