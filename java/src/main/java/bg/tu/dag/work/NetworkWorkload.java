package bg.tu.dag.work;

import bg.tu.dag.graph.Graph;
import bg.tu.dag.graph.Node;
import bg.tu.dag.traffic.Outputs;
import bg.tu.dag.traffic.Outputs.AnomalyReport;
import bg.tu.dag.traffic.Outputs.FlowStats;
import bg.tu.dag.traffic.Outputs.GtpuStats;
import bg.tu.dag.traffic.Outputs.PeakList;
import bg.tu.dag.traffic.Outputs.ProtoStats;
import bg.tu.dag.traffic.Outputs.RankedEntry;
import bg.tu.dag.traffic.Outputs.Ranking;
import bg.tu.dag.traffic.Outputs.Records;
import bg.tu.dag.traffic.Outputs.SessionStats;
import bg.tu.dag.traffic.Outputs.VolumeStats;
import bg.tu.dag.traffic.Outputs.WindowStats;
import bg.tu.dag.traffic.TrafficConfig;
import bg.tu.dag.traffic.TrafficInput;
import bg.tu.dag.traffic.TrafficOps;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;

public final class NetworkWorkload implements Workload {
    public enum OpKind {
        READ, PREPROC, PROTO, VOL, GTPU, SESSION, FLOW,
        PROTO_ALL, VOL_ALL, GTPU_ALL, SESSION_ALL, FLOW_ALL,
        TOPUE, TOPCOMM, TOPCELL, WINDOW_STATS, PEAKS, ANOMALY, FINAL
    }

    public record OpRef(OpKind kind, int block) {
    }

    private static final Map<String, OpKind> BLOCK_OPS = Map.of("READ", OpKind.READ, "PREPROC", OpKind.PREPROC,
            "PROTO", OpKind.PROTO, "VOL", OpKind.VOL, "GTPU", OpKind.GTPU, "SESSION", OpKind.SESSION, "FLOW", OpKind.FLOW);
    private static final String[] PROTO_NAMES = {"TCP", "UDP", "ICMP", "OTHER"};
    private static final String[] SLICE_NAMES = {"eMBB", "URLLC", "mMTC"};

    private final Graph graph;
    private final TrafficInput input;
    private final TrafficConfig config;
    private final OpRef[] ops;
    private final int[] readNode;
    private final int[] preprocNode;
    private final int[] gtpuNode;
    private final int[] sessionNode;
    private final Object[] outputs;

    public static OpRef parseOpName(String name) {
        for (OpKind kind : OpKind.values()) {
            if (kind.ordinal() >= OpKind.PROTO_ALL.ordinal() && kind.name().equals(name)) {
                return new OpRef(kind, -1);
            }
        }
        int sep = name.lastIndexOf('_');
        if (sep >= 0) {
            OpKind kind = BLOCK_OPS.get(name.substring(0, sep));
            String digits = name.substring(sep + 1);
            if (kind != null && !digits.isEmpty() && digits.chars().allMatch(Character::isDigit)) {
                return new OpRef(kind, Integer.parseInt(digits) - 1);
            }
        }
        throw new IllegalArgumentException("unknown network operation '" + name + "'");
    }

    public static int countBlocks(Graph g) {
        int blocks = 0;
        for (int i = 0; i < g.size(); i++) {
            OpRef op = parseOpName(g.node(i).name());
            if (op.kind() == OpKind.READ) {
                blocks = Math.max(blocks, op.block() + 1);
            }
        }
        return blocks;
    }

    public NetworkWorkload(Graph graph, TrafficInput input, TrafficConfig config) {
        this.graph = graph;
        this.input = input;
        this.config = config;
        int n = graph.size();
        int blocks = input.blocks();
        ops = new OpRef[n];
        readNode = filled(blocks);
        preprocNode = filled(blocks);
        gtpuNode = filled(blocks);
        sessionNode = filled(blocks);
        for (int i = 0; i < n; i++) {
            OpRef op = parseOpName(graph.node(i).name());
            if (op.block() >= blocks) {
                throw new IllegalArgumentException("operation " + graph.node(i).name() + " refers to a missing input block");
            }
            switch (op.kind()) {
                case READ -> readNode[op.block()] = i;
                case PREPROC -> preprocNode[op.block()] = i;
                case GTPU -> gtpuNode[op.block()] = i;
                case SESSION -> sessionNode[op.block()] = i;
                default -> {
                }
            }
            ops[i] = op;
        }
        boolean[][] reach = new boolean[n][n];
        for (int u : graph.topoOrder()) {
            for (int d : graph.node(u).deps()) {
                reach[u][d] = true;
                for (int x = 0; x < n; x++) {
                    if (reach[d][x]) {
                        reach[u][x] = true;
                    }
                }
            }
        }
        for (int i = 0; i < n; i++) {
            OpRef op = ops[i];
            switch (op.kind()) {
                case PREPROC -> requireAncestor(i, readNode[op.block()], reach);
                case PROTO, VOL, GTPU -> requireAncestor(i, preprocNode[op.block()], reach);
                case SESSION -> {
                    requireAncestor(i, preprocNode[op.block()], reach);
                    requireAncestor(i, gtpuNode[op.block()], reach);
                }
                case FLOW -> {
                    requireAncestor(i, preprocNode[op.block()], reach);
                    requireAncestor(i, sessionNode[op.block()], reach);
                }
                case TOPUE -> requireAncestor(i, uniqueNode(OpKind.GTPU_ALL), reach);
                case TOPCOMM -> requireAncestor(i, uniqueNode(OpKind.FLOW_ALL), reach);
                case TOPCELL, WINDOW_STATS -> requireAncestor(i, uniqueNode(OpKind.VOL_ALL), reach);
                case PEAKS -> requireAncestor(i, uniqueNode(OpKind.WINDOW_STATS), reach);
                case ANOMALY -> {
                    requireAncestor(i, uniqueNode(OpKind.PEAKS), reach);
                    requireAncestor(i, uniqueNode(OpKind.SESSION_ALL), reach);
                }
                default -> {
                }
            }
        }
        outputs = new Object[n];
    }

    private static int[] filled(int n) {
        int[] a = new int[n];
        Arrays.fill(a, -1);
        return a;
    }

    private void requireAncestor(int node, int ancestor, boolean[][] reach) {
        if (ancestor < 0 || !reach[node][ancestor]) {
            throw new IllegalArgumentException("operation " + graph.node(node).name() + " needs a missing dependency");
        }
    }

    private int uniqueNode(OpKind kind) {
        int found = -1;
        for (int i = 0; i < ops.length; i++) {
            if (ops[i].kind() == kind) {
                if (found >= 0) {
                    throw new IllegalArgumentException("operation appears twice: " + graph.node(i).name());
                }
                found = i;
            }
        }
        return found;
    }

    @SuppressWarnings("unchecked")
    private <T> T out(int node) {
        return (T) outputs[node];
    }

    private <T> List<T> dependencyOutputs(int node) {
        List<T> parts = new ArrayList<>();
        for (int d : graph.node(node).deps()) {
            parts.add(out(d));
        }
        return parts;
    }

    @Override
    public void reset() {
        Arrays.fill(outputs, null);
    }

    @Override
    public long execute(int node, long[] results) {
        OpRef op = ops[node];
        int b = op.block();
        switch (op.kind()) {
            case READ -> {
                Records o = new Records(0);
                long h = TrafficOps.parseBlock(input, b, o);
                outputs[node] = o;
                return h;
            }
            case PREPROC -> {
                Records o = new Records(0);
                long h = TrafficOps.preprocess(out(readNode[b]), o);
                outputs[node] = o;
                return h;
            }
            case PROTO -> {
                ProtoStats o = new ProtoStats();
                long h = TrafficOps.protocolStats(out(preprocNode[b]), o);
                outputs[node] = o;
                return h;
            }
            case VOL -> {
                VolumeStats o = new VolumeStats();
                long h = TrafficOps.volumeStats(out(preprocNode[b]), config, o);
                outputs[node] = o;
                return h;
            }
            case GTPU -> {
                GtpuStats o = new GtpuStats();
                long h = TrafficOps.gtpuStats(out(preprocNode[b]), o);
                outputs[node] = o;
                return h;
            }
            case SESSION -> {
                SessionStats o = new SessionStats();
                long h = TrafficOps.sessionStats(out(preprocNode[b]), out(gtpuNode[b]), config, o);
                outputs[node] = o;
                return h;
            }
            case FLOW -> {
                FlowStats o = new FlowStats();
                long h = TrafficOps.flowStats(out(preprocNode[b]), out(sessionNode[b]), o);
                outputs[node] = o;
                return h;
            }
            case PROTO_ALL -> {
                ProtoStats o = new ProtoStats();
                long h = TrafficOps.mergeProto(dependencyOutputs(node), o);
                outputs[node] = o;
                return h;
            }
            case VOL_ALL -> {
                VolumeStats o = new VolumeStats();
                long h = TrafficOps.mergeVolume(dependencyOutputs(node), o);
                outputs[node] = o;
                return h;
            }
            case GTPU_ALL -> {
                GtpuStats o = new GtpuStats();
                long h = TrafficOps.mergeGtpu(dependencyOutputs(node), o);
                outputs[node] = o;
                return h;
            }
            case SESSION_ALL -> {
                SessionStats o = new SessionStats();
                long h = TrafficOps.mergeSessions(dependencyOutputs(node), o);
                outputs[node] = o;
                return h;
            }
            case FLOW_ALL -> {
                FlowStats o = new FlowStats();
                long h = TrafficOps.mergeFlows(dependencyOutputs(node), o);
                outputs[node] = o;
                return h;
            }
            case TOPUE -> {
                Ranking o = new Ranking();
                long h = TrafficOps.topUes(out(uniqueNode(OpKind.GTPU_ALL)), config, o);
                outputs[node] = o;
                return h;
            }
            case TOPCOMM -> {
                Ranking o = new Ranking();
                long h = TrafficOps.topCommunications(out(uniqueNode(OpKind.FLOW_ALL)), config, o);
                outputs[node] = o;
                return h;
            }
            case TOPCELL -> {
                Ranking o = new Ranking();
                long h = TrafficOps.topCells(out(uniqueNode(OpKind.VOL_ALL)), config, o);
                outputs[node] = o;
                return h;
            }
            case WINDOW_STATS -> {
                WindowStats o = new WindowStats();
                long h = TrafficOps.windowStats(out(uniqueNode(OpKind.VOL_ALL)), o);
                outputs[node] = o;
                return h;
            }
            case PEAKS -> {
                PeakList o = new PeakList();
                long h = TrafficOps.detectPeaks(out(uniqueNode(OpKind.WINDOW_STATS)), config, o);
                outputs[node] = o;
                return h;
            }
            case ANOMALY -> {
                AnomalyReport o = new AnomalyReport();
                long h = TrafficOps.detectAnomalies(out(uniqueNode(OpKind.PEAKS)), out(uniqueNode(OpKind.SESSION_ALL)), config, o);
                outputs[node] = o;
                return h;
            }
            case FINAL -> {
                return Workload.foldDependencies(graph.node(node), results);
            }
            default -> throw new IllegalStateException();
        }
    }

    private static String ipText(long ip) {
        return ((ip >>> 24) & 255) + "." + ((ip >>> 16) & 255) + "." + ((ip >>> 8) & 255) + "." + (ip & 255);
    }

    @Override
    public void writeReport(String path) {
        StringBuilder out = new StringBuilder();
        long valid = 0;
        long dropped = 0;
        for (int b : preprocNode) {
            Records r = out(b);
            valid += r.count;
            dropped += r.dropped;
        }
        out.append("records_valid ").append(valid).append("\nrecords_dropped ").append(dropped).append('\n');
        ProtoStats proto = out(uniqueNode(OpKind.PROTO_ALL));
        for (int i = 0; i < Outputs.PROTOCOLS; i++) {
            out.append("protocol ").append(PROTO_NAMES[i]).append(" packets ").append(proto.packets[i]).append(" bytes ")
                    .append(proto.bytes[i]).append('\n');
        }
        VolumeStats vol = out(uniqueNode(OpKind.VOL_ALL));
        long ul = 0;
        long dl = 0;
        for (int s = 0; s < Outputs.SLICES; s++) {
            out.append("slice ").append(SLICE_NAMES[s]).append(" ul_bytes ").append(vol.sliceDir[s * 2]).append(" dl_bytes ")
                    .append(vol.sliceDir[s * 2 + 1]).append('\n');
            ul += vol.sliceDir[s * 2];
            dl += vol.sliceDir[s * 2 + 1];
        }
        out.append("ul_dl_ratio_permille ").append(dl != 0 ? ul * 1000 / dl : 0).append('\n');
        Ranking cells = out(uniqueNode(OpKind.TOPCELL));
        out.append("active_cells ").append(cells.population).append('\n');
        for (int i = 0; i < cells.entries.size(); i++) {
            RankedEntry e = cells.entries.get(i);
            out.append("top_cell ").append(i + 1).append(" cell ").append(e.keyA).append(" ul_bytes ").append(e.values[0])
                    .append(" dl_bytes ").append(e.values[1]).append(" total_bytes ").append(e.values[2]).append('\n');
        }
        GtpuStats gtpu = out(uniqueNode(OpKind.GTPU_ALL));
        out.append("gtpu_tunnels ").append(gtpu.perTeid.size()).append("\ngtpu_teid_mismatches ").append(gtpu.mismatches).append('\n');
        Ranking ues = out(uniqueNode(OpKind.TOPUE));
        out.append("active_ues ").append(ues.population).append('\n');
        for (int i = 0; i < ues.entries.size(); i++) {
            RankedEntry e = ues.entries.get(i);
            out.append("top_ue ").append(i + 1).append(" ue ").append(e.keyA).append(" packets ").append(e.values[0])
                    .append(" bytes ").append(e.values[1]).append('\n');
        }
        Ranking comm = out(uniqueNode(OpKind.TOPCOMM));
        out.append("flows ").append(comm.population).append('\n');
        for (int i = 0; i < comm.entries.size(); i++) {
            RankedEntry e = comm.entries.get(i);
            out.append("top_flow ").append(i + 1).append(' ').append(ipText(e.keyA >>> 32)).append(':')
                    .append((e.keyB >>> 24) & 0xFFFF).append(" -> ").append(ipText(e.keyA & 0xFFFFFFFFL)).append(':')
                    .append((e.keyB >>> 8) & 0xFFFF).append(' ').append(PROTO_NAMES[(int) (e.keyB & 255)])
                    .append(" packets ").append(e.values[0]).append(" bytes ").append(e.values[1]).append(" sessions ")
                    .append(e.values[2]).append('\n');
        }
        SessionStats sessions = out(uniqueNode(OpKind.SESSION_ALL));
        long[] total = {0};
        sessions.perUe.forEach((a, b, v, off) -> total[0] += v[off]);
        out.append("sessions ").append(total[0]).append('\n');
        WindowStats windows = out(uniqueNode(OpKind.WINDOW_STATS));
        out.append("window_groups ").append(windows.groups.size()).append('\n');
        PeakList peaks = out(uniqueNode(OpKind.PEAKS));
        out.append("peaks ").append(peaks.peaks.size()).append('\n');
        for (int i = 0; i < peaks.peaks.size() && i < 10; i++) {
            Outputs.Peak p = peaks.peaks.get(i);
            out.append("peak ").append(i + 1).append(" cell ").append(p.group() >>> 8).append(" slice ")
                    .append(SLICE_NAMES[(int) (p.group() & 255)]).append(" window ").append(p.window()).append(" bytes ")
                    .append(p.bytes()).append('\n');
        }
        AnomalyReport anomaly = out(uniqueNode(OpKind.ANOMALY));
        out.append("sessions_per_ue_mean ").append(anomaly.meanSessions).append(" mad ").append(anomaly.madSessions).append('\n');
        out.append("anomalous_ues ").append(anomaly.anomalousUes.size()).append('\n');
        for (int i = 0; i < anomaly.anomalousUes.size() && i < 10; i++) {
            long[] e = anomaly.anomalousUes.get(i);
            out.append("anomalous_ue ").append(e[0]).append(" sessions ").append(e[1]).append('\n');
        }
        out.append("flagged_cells ").append(anomaly.flaggedCells.size()).append('\n');
        for (long[] c : anomaly.flaggedCells) {
            out.append("flagged_cell ").append(c[0]).append(" peaks ").append(c[1]).append('\n');
        }
        try {
            Files.writeString(Path.of(path), out.toString(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    public Node node(int id) {
        return graph.node(id);
    }
}
