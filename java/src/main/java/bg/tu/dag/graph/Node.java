package bg.tu.dag.graph;

public record Node(int id, String name, long weight, int[] deps) {
}
