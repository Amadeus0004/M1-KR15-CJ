package bg.tu.dag.graph;

public final class Graph {
    private final String path;
    private final Node[] nodes;
    private final int[][] successors;
    private final int[] topoOrder;
    private final int[] sinks;

    Graph(String path, Node[] nodes, int[][] successors, int[] topoOrder, int[] sinks) {
        this.path = path;
        this.nodes = nodes;
        this.successors = successors;
        this.topoOrder = topoOrder;
        this.sinks = sinks;
    }

    public String path() {
        return path;
    }

    public String baseName() {
        String name = path.replace('\\', '/');
        name = name.substring(name.lastIndexOf('/') + 1);
        int dot = name.lastIndexOf('.');
        return dot < 0 ? name : name.substring(0, dot);
    }

    public int size() {
        return nodes.length;
    }

    public Node node(int id) {
        return nodes[id];
    }

    public int[] successors(int id) {
        return successors[id];
    }

    public int[] topoOrder() {
        return topoOrder;
    }

    public int[] sinks() {
        return sinks;
    }
}
