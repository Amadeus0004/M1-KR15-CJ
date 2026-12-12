package bg.tu.dag.exec;

import bg.tu.dag.graph.Graph;
import bg.tu.dag.work.Workload;

public interface GraphExecutor extends AutoCloseable {
    void run(Graph g, Workload w, RunState state) throws Exception;

    @Override
    default void close() {
    }
}
