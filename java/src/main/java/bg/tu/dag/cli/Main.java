package bg.tu.dag.cli;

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
import bg.tu.dag.graph.Node;
import bg.tu.dag.traffic.TrafficConfig;
import bg.tu.dag.traffic.TrafficInput;
import bg.tu.dag.work.AbstractWorkload;
import bg.tu.dag.work.NetworkWorkload;
import bg.tu.dag.work.Workload;
import java.io.IOException;
import java.io.PrintWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.TimeoutException;

public final class Main {
    private static final List<String> EXECUTORS = List.of("seq", "future", "future-fj", "future-blocking", "custom-fifo",
            "custom-priority");

    private String graphPath;
    private String mode = "abstract";
    private String input = "data/traffic/traffic_5g.csv";
    private String config = "config/work.properties";
    private String executor = "future";
    private String out;
    private String timeline;
    private String report;
    private String profile;
    private String label = "";
    private int threads = 1;
    private int repeats = 10;
    private int warmup = 3;
    private int failNode = -1;
    private String failPolicy = "fail-fast";
    private long timeoutMs = 0;
    private long windowMs = -1;

    public static void main(String[] args) {
        Locale.setDefault(Locale.ROOT);
        try {
            int code = new Main().run(args);
            System.exit(code);
        } catch (GraphError e) {
            System.err.println("graph error: " + e.getMessage());
            System.exit(3);
        } catch (Exception e) {
            System.err.println("error: " + e);
            System.exit(1);
        }
    }

    private void parse(String[] args) {
        for (int i = 0; i < args.length; i++) {
            String a = args[i];
            if (a.equals("--help") || a.equals("-h")) {
                usage();
                System.exit(0);
            }
            if (i + 1 >= args.length) {
                throw new IllegalArgumentException("missing value for " + a);
            }
            String v = args[++i];
            switch (a) {
                case "--graph" -> graphPath = v;
                case "--mode" -> mode = v;
                case "--input" -> input = v;
                case "--config" -> config = v;
                case "--executor" -> executor = v;
                case "--threads" -> threads = Integer.parseInt(v);
                case "--repeats" -> repeats = Integer.parseInt(v);
                case "--warmup" -> warmup = Integer.parseInt(v);
                case "--out" -> out = v;
                case "--timeline" -> timeline = v;
                case "--report" -> report = v;
                case "--profile" -> profile = v;
                case "--label" -> label = v;
                case "--window" -> windowMs = Long.parseLong(v);
                case "--fail-node" -> failNode = Integer.parseInt(v);
                case "--fail-policy" -> failPolicy = v;
                case "--timeout-ms" -> timeoutMs = Long.parseLong(v);
                default -> throw new IllegalArgumentException("unknown option " + a);
            }
        }
        if (graphPath == null) {
            throw new IllegalArgumentException("--graph is required");
        }
        if (threads < 1) {
            throw new IllegalArgumentException("--threads must be at least 1");
        }
        if (!EXECUTORS.contains(executor)) {
            throw new IllegalArgumentException("unknown executor " + executor);
        }
    }

    private static void usage() {
        System.out.println("java -jar graph-exec.jar --graph FILE [--mode abstract|network] "
                + "[--executor seq|future|future-fj|future-blocking|custom-fifo|custom-priority] [--threads P] "
                + "[--repeats R] [--warmup W] [--input TRAFFIC.csv] [--config FILE] [--window MS] [--out RESULTS.csv] "
                + "[--timeline FILE] [--report FILE] [--profile FILE] [--fail-node ID] [--fail-policy fail-fast|continue] "
                + "[--timeout-ms MS] [--label TEXT]");
    }

    private static Map<String, String> readProperties(String path) throws IOException {
        Map<String, String> props = new HashMap<>();
        if (!Files.exists(Path.of(path))) {
            throw new IOException("cannot open config " + path + " (run from the project folder or pass --config)");
        }
        for (String line : Files.readAllLines(Path.of(path), StandardCharsets.UTF_8)) {
            int eq = line.indexOf('=');
            if (eq >= 0) {
                props.put(line.substring(0, eq).trim(), line.substring(eq + 1).trim());
            }
        }
        return props;
    }

    private static long prop(Map<String, String> p, String key, long fallback) {
        String v = p.get(key);
        return v == null ? fallback : Long.parseLong(v);
    }

    private GraphExecutor createExecutor(GraphAnalyzer.Metrics metrics) {
        RunState.FailurePolicy policy = failPolicy.equals("continue") ? RunState.FailurePolicy.CONTINUE_INDEPENDENT
                : RunState.FailurePolicy.FAIL_FAST;
        return switch (executor) {
            case "seq" -> new SequentialExecutor(failNode, policy);
            case "future" -> new FutureExecutor(WorkerPools.fixed(threads), FutureExecutor.Style.ASYNC, failNode, policy, timeoutMs);
            case "future-fj" -> new FutureExecutor(WorkerPools.forkJoin(threads), FutureExecutor.Style.ASYNC, failNode, policy, timeoutMs);
            case "future-blocking" -> new FutureExecutor(WorkerPools.fixed(threads), FutureExecutor.Style.BLOCKING, failNode, policy,
                    timeoutMs);
            case "custom-fifo" -> new CustomScheduler(threads, null, failNode, policy);
            case "custom-priority" -> new CustomScheduler(threads, metrics.bottomLevel(), failNode, policy);
            default -> throw new IllegalArgumentException(executor);
        };
    }

    private int run(String[] args) throws Exception {
        parse(args);
        Graph graph = GraphLoader.load(graphPath);
        GraphAnalyzer.Metrics metrics = GraphAnalyzer.analyze(graph);
        Map<String, String> props = readProperties(config);
        Workload workload;
        if (mode.equals("abstract")) {
            workload = new AbstractWorkload(graph, prop(props, "iterations_per_unit", 400000));
        } else if (mode.equals("network")) {
            TrafficConfig cfg = new TrafficConfig();
            cfg.windowMs = windowMs > 0 ? windowMs : prop(props, "window_ms", 1000);
            cfg.sessionGapMs = prop(props, "session_gap_ms", 2000);
            cfg.peakK = prop(props, "peak_k", 3);
            cfg.anomalyK = prop(props, "anomaly_k", 4);
            cfg.flaggedCellPeaks = prop(props, "flagged_cell_peaks", 3);
            cfg.topN = (int) prop(props, "top_n", 10);
            cfg.topCells = (int) prop(props, "top_cells", 5);
            TrafficInput traffic = TrafficInput.load(input, NetworkWorkload.countBlocks(graph));
            workload = new NetworkWorkload(graph, traffic, cfg);
        } else {
            throw new IllegalArgumentException("unknown mode " + mode);
        }
        RunState reference = new RunState();
        reference.prepare(graph.size());
        workload.reset();
        new SequentialExecutor().run(graph, workload, reference);
        long expected = Workload.finalChecksum(graph, reference.results);
        if (profile != null) {
            try (PrintWriter p = new PrintWriter(Files.newBufferedWriter(Path.of(profile), StandardCharsets.UTF_8))) {
                p.println("node,name,weight,time_ns");
                for (int i = 0; i < graph.size(); i++) {
                    Node n = graph.node(i);
                    p.println(i + "," + n.name() + "," + n.weight() + "," + (reference.endNs[i] - reference.startNs[i]));
                }
            }
        }
        PrintWriter csv = null;
        if (out != null) {
            Path outPath = Path.of(out);
            boolean header = !Files.exists(outPath) || Files.size(outPath) == 0;
            csv = new PrintWriter(Files.newBufferedWriter(outPath, StandardCharsets.UTF_8, StandardOpenOption.CREATE,
                    StandardOpenOption.APPEND));
            if (header) {
                csv.println("lang,mode,graph,executor,threads,priority,rep,warmup,time_ns,checksum,reference,correct,failed,cancelled,label");
            }
        }
        RunState state = new RunState();
        List<Double> measured = new ArrayList<>();
        int exitCode = 0;
        try (GraphExecutor exec = createExecutor(metrics)) {
            for (int rep = 0; rep < warmup + repeats; rep++) {
                state.prepare(graph.size());
                workload.reset();
                long t0 = System.nanoTime();
                try {
                    exec.run(graph, workload, state);
                } catch (TimeoutException e) {
                    System.err.println("timeout after " + timeoutMs + " ms: tasks are blocked waiting for each other");
                    if (csv != null) {
                        csv.println(String.join(",", "java", mode, graph.baseName(), executor, String.valueOf(threads),
                                executor.equals("custom-priority") ? "1" : "0", String.valueOf(rep), rep < warmup ? "1" : "0",
                                "-1", "timeout", hex(expected), "0", "0", "0", label));
                    }
                    exitCode = 4;
                    break;
                }
                long ns = System.nanoTime() - t0;
                long checksum = Workload.finalChecksum(graph, state.results);
                boolean correct = checksum == expected;
                boolean isWarmup = rep < warmup;
                if (!isWarmup) {
                    measured.add(ns / 1e6);
                }
                if (csv != null) {
                    csv.println(String.join(",", "java", mode, graph.baseName(), executor, String.valueOf(threads),
                            executor.equals("custom-priority") ? "1" : "0", String.valueOf(rep), isWarmup ? "1" : "0",
                            String.valueOf(ns), hex(checksum), hex(expected), correct ? "1" : "0",
                            String.valueOf(state.count(RunState.FAILED)), String.valueOf(state.count(RunState.CANCELLED)), label));
                }
                if (!correct && failNode < 0) {
                    System.err.println("checksum mismatch in repetition " + rep);
                    exitCode = 2;
                    break;
                }
            }
        } finally {
            if (csv != null) {
                csv.close();
            }
        }
        if (exitCode == 4) {
            System.exit(4);
        }
        if (timeline != null && exitCode == 0) {
            try (PrintWriter p = new PrintWriter(Files.newBufferedWriter(Path.of(timeline), StandardCharsets.UTF_8))) {
                p.println("lang,graph,executor,threads,node,name,thread,start_ns,end_ns,status");
                for (int i = 0; i < graph.size(); i++) {
                    p.println("java," + graph.baseName() + "," + executor + "," + threads + "," + i + "," + graph.node(i).name() + ","
                            + state.thread[i] + "," + state.startNs[i] + "," + state.endNs[i] + "," + state.status[i]);
                }
            }
        }
        if (report != null && failNode < 0 && exitCode == 0) {
            workload.writeReport(report);
            Files.writeString(Path.of(report), "checksum " + hex(expected) + "\n", StandardCharsets.UTF_8, StandardOpenOption.APPEND);
        }
        Collections.sort(measured);
        double median = measured.isEmpty() ? 0 : measured.get(measured.size() / 2);
        System.out.printf("java %s %s %s threads=%d median_ms=%.3f checksum=%s T1=%d Tinf=%d%n", mode, graph.baseName(), executor,
                threads, median, hex(expected), metrics.totalWork(), metrics.criticalPathLength());
        return exitCode;
    }

    private static String hex(long v) {
        return String.format("%016x", v);
    }
}
