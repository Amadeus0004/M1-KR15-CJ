package bg.tu.dag.traffic;

import bg.tu.dag.traffic.Outputs.AnomalyReport;
import bg.tu.dag.traffic.Outputs.FlowStats;
import bg.tu.dag.traffic.Outputs.GtpuStats;
import bg.tu.dag.traffic.Outputs.Peak;
import bg.tu.dag.traffic.Outputs.PeakList;
import bg.tu.dag.traffic.Outputs.ProtoStats;
import bg.tu.dag.traffic.Outputs.RankedEntry;
import bg.tu.dag.traffic.Outputs.Ranking;
import bg.tu.dag.traffic.Outputs.Records;
import bg.tu.dag.traffic.Outputs.SessionStats;
import bg.tu.dag.traffic.Outputs.VolumeStats;
import bg.tu.dag.traffic.Outputs.WindowGroup;
import bg.tu.dag.traffic.Outputs.WindowStats;
import bg.tu.dag.work.Hashing;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public final class TrafficOps {
    private TrafficOps() {
    }

    private static final class Cursor {
        final byte[] t;
        int p;

        Cursor(byte[] t, int p) {
            this.t = t;
            this.p = p;
        }

        int at() {
            return p < t.length ? t[p] : 0;
        }

        long readInt() {
            boolean negative = false;
            if (at() == '-') {
                negative = true;
                p++;
            }
            long v = 0;
            int c = at();
            while (c >= '0' && c <= '9') {
                v = v * 10 + (c - '0');
                p++;
                c = at();
            }
            return negative ? -v : v;
        }

        void skipField() {
            int c = at();
            while (c != ',' && c != '\n' && c != '\r' && c != 0) {
                p++;
                c = at();
            }
        }

        void separator() {
            if (at() == ',') {
                p++;
            }
        }

        long readIp() {
            long ip = 0;
            for (int part = 0; part < 4; part++) {
                ip = ((ip << 8) | (readInt() & 255)) & 0xFFFFFFFFL;
                if (at() == '.') {
                    p++;
                }
            }
            return ip;
        }

        boolean token(int s, String word) {
            if (p - s != word.length()) {
                return false;
            }
            for (int i = 0; i < word.length(); i++) {
                if (t[s + i] != word.charAt(i)) {
                    return false;
                }
            }
            return true;
        }

        int readSlice() {
            int s = p;
            skipField();
            if (token(s, "eMBB")) {
                return 0;
            }
            if (token(s, "URLLC")) {
                return 1;
            }
            if (token(s, "mMTC")) {
                return 2;
            }
            return -1;
        }

        int readProto() {
            int s = p;
            skipField();
            if (token(s, "TCP")) {
                return 0;
            }
            if (token(s, "UDP")) {
                return 1;
            }
            if (token(s, "ICMP")) {
                return 2;
            }
            return 3;
        }

        int readDirection() {
            int s = p;
            skipField();
            return token(s, "DL") ? 1 : 0;
        }
    }

    public static long parseBlock(TrafficInput input, int block, Records out) {
        Cursor c = new Cursor(input.text, input.blockBegin[block]);
        int end = input.blockEnd[block];
        out.ensure((end - c.p) / 70 + 16);
        long sumTs = 0;
        long sumSize = 0;
        long sumSip = 0;
        long sumDport = 0;
        long sumTeid = 0;
        while (c.p < end) {
            int ch = c.at();
            if (ch == '\n' || ch == '\r') {
                c.p++;
                continue;
            }
            long ts = c.readInt();
            c.separator();
            int ue = (int) c.readInt();
            c.separator();
            int cell = (int) c.readInt();
            c.separator();
            int slice = c.readSlice();
            c.separator();
            int qci = (int) c.readInt();
            c.separator();
            long teid = c.readInt();
            c.separator();
            long sip = c.readIp();
            c.separator();
            long dip = c.readIp();
            c.separator();
            int sport = (int) c.readInt();
            c.separator();
            int dport = (int) c.readInt();
            c.separator();
            int proto = c.readProto();
            c.separator();
            int dir = c.readDirection();
            c.separator();
            int size = (int) c.readInt();
            c.skipField();
            out.ensure(out.count + 1);
            int k = out.count++;
            out.ts[k] = ts;
            out.ue[k] = ue;
            out.cell[k] = cell;
            out.slice[k] = slice;
            out.qci[k] = qci;
            out.teid[k] = teid;
            out.sip[k] = sip;
            out.dip[k] = dip;
            out.sport[k] = sport;
            out.dport[k] = dport;
            out.proto[k] = proto;
            out.dir[k] = dir;
            out.size[k] = size;
            sumTs += ts;
            sumSize += size;
            sumSip += sip;
            sumDport += dport;
            sumTeid += teid;
        }
        return new Hashing().add(out.count).add(sumTs).add(sumSize).add(sumSip).add(sumDport).add(sumTeid).value();
    }

    public static long preprocess(Records in, Records out) {
        out.ensure(in.count);
        long sumSize = 0;
        long sumUe = 0;
        for (int i = 0; i < in.count; i++) {
            boolean valid = in.slice[i] >= 0 && in.cell[i] >= 0 && in.cell[i] < Outputs.MAX_CELLS && in.size[i] > 0
                    && in.size[i] <= 65535 && in.sport[i] >= 0 && in.sport[i] <= 65535 && in.dport[i] >= 0
                    && in.dport[i] <= 65535 && in.ue[i] >= 0;
            if (!valid) {
                out.dropped++;
                continue;
            }
            out.append(in, i);
            sumSize += in.size[i];
            sumUe += in.ue[i];
        }
        return new Hashing().add(out.count).add(out.dropped).add(sumSize).add(sumUe).value();
    }

    public static long hashProto(ProtoStats p) {
        Hashing h = new Hashing();
        for (int i = 0; i < Outputs.PROTOCOLS; i++) {
            h.add(p.packets[i]).add(p.bytes[i]);
        }
        return h.value();
    }

    public static long protocolStats(Records r, ProtoStats out) {
        for (int i = 0; i < r.count; i++) {
            out.packets[r.proto[i]] += 1;
            out.bytes[r.proto[i]] += r.size[i];
        }
        return hashProto(out);
    }

    public static long hashVolume(VolumeStats v) {
        Hashing h = new Hashing();
        for (long x : v.sliceDir) {
            h.add(x);
        }
        for (long x : v.cellDir) {
            h.add(x);
        }
        h.add(v.windows.orderIndependentHash());
        return h.value();
    }

    public static long volumeStats(Records r, TrafficConfig cfg, VolumeStats out) {
        for (int i = 0; i < r.count; i++) {
            long size = r.size[i];
            out.sliceDir[r.slice[i] * 2 + r.dir[i]] += size;
            out.cellDir[r.cell[i] * 2 + r.dir[i]] += size;
            long group = ((long) r.cell[i] << 8) | r.slice[i];
            int slot = out.windows.upsert(group, r.ts[i] / cfg.windowMs);
            out.windows.values()[slot] += size;
        }
        return hashVolume(out);
    }

    public static long hashGtpu(GtpuStats g) {
        return new Hashing().add(g.mismatches).add(g.perTeid.orderIndependentHash()).add(g.perUe.orderIndependentHash()).value();
    }

    public static long gtpuStats(Records r, GtpuStats out) {
        out.resolvedUe = new int[r.count];
        for (int i = 0; i < r.count; i++) {
            long resolved = r.teid[i] >> 8;
            if (resolved != r.ue[i]) {
                out.mismatches++;
            }
            int t = out.perTeid.upsert(r.teid[i], 0);
            out.perTeid.values()[t] += 1;
            out.perTeid.values()[t + 1] += r.size[i];
            int u = out.perUe.upsert(resolved, 0);
            out.perUe.values()[u] += 1;
            out.perUe.values()[u + 1] += r.size[i];
            out.resolvedUe[i] = (int) resolved;
        }
        return hashGtpu(out);
    }

    public static long hashSessionTotals(SessionStats s) {
        return new Hashing().add(s.perUe.size()).add(s.perUe.orderIndependentHash()).value();
    }

    public static long sessionStats(Records r, GtpuStats g, TrafficConfig cfg, SessionStats out) {
        OpenMap state = new OpenMap(2, 4096);
        out.sessionOf = new int[r.count];
        for (int i = 0; i < r.count; i++) {
            long ue = g.resolvedUe[i];
            long ts = r.ts[i];
            int st = state.upsert(ue, 0);
            long[] sv = state.values();
            int idx;
            if (sv[st + 1] == 0 || ts - sv[st] > cfg.sessionGapMs) {
                idx = out.newSession((int) ue, ts);
                sv[st + 1] = idx + 1L;
            } else {
                idx = (int) (sv[st + 1] - 1);
            }
            sv[st] = ts;
            out.sessionEnd[idx] = ts;
            out.sessionBytes[idx] += r.size[i];
            out.sessionPackets[idx] += 1;
            out.sessionOf[i] = idx;
        }
        Hashing sequence = new Hashing();
        for (int s = 0; s < out.sessionCount; s++) {
            int u = out.perUe.upsert(out.sessionUe[s], 0);
            out.perUe.values()[u] += 1;
            out.perUe.values()[u + 1] += out.sessionBytes[s];
            sequence.add(out.sessionUe[s]).add(out.sessionStart[s]).add(out.sessionEnd[s]).add(out.sessionBytes[s]);
        }
        return new Hashing().add(hashSessionTotals(out)).add(sequence.value()).value();
    }

    public static long flowStats(Records r, SessionStats s, FlowStats out) {
        OpenMap flows = out.flows;
        for (int i = 0; i < r.count; i++) {
            long a = (r.sip[i] << 32) | r.dip[i];
            long b = ((long) r.sport[i] << 24) | ((long) r.dport[i] << 8) | r.proto[i];
            int f = flows.upsert(a, b);
            long[] v = flows.values();
            v[f] += 1;
            v[f + 1] += r.size[i];
            long session = s.sessionOf[i] + 1L;
            if (v[f + 3] != session) {
                v[f + 2] += 1;
                v[f + 3] = session;
            }
        }
        return flows.orderIndependentHash();
    }

    public static long mergeProto(List<ProtoStats> parts, ProtoStats out) {
        for (ProtoStats p : parts) {
            for (int i = 0; i < Outputs.PROTOCOLS; i++) {
                out.packets[i] += p.packets[i];
                out.bytes[i] += p.bytes[i];
            }
        }
        return hashProto(out);
    }

    public static long mergeVolume(List<VolumeStats> parts, VolumeStats out) {
        for (VolumeStats p : parts) {
            for (int i = 0; i < out.sliceDir.length; i++) {
                out.sliceDir[i] += p.sliceDir[i];
            }
            for (int i = 0; i < out.cellDir.length; i++) {
                out.cellDir[i] += p.cellDir[i];
            }
            out.windows.addAll(p.windows);
        }
        return hashVolume(out);
    }

    public static long mergeGtpu(List<GtpuStats> parts, GtpuStats out) {
        for (GtpuStats p : parts) {
            out.mismatches += p.mismatches;
            out.perTeid.addAll(p.perTeid);
            out.perUe.addAll(p.perUe);
        }
        return hashGtpu(out);
    }

    public static long mergeSessions(List<SessionStats> parts, SessionStats out) {
        for (SessionStats p : parts) {
            out.perUe.addAll(p.perUe);
        }
        return hashSessionTotals(out);
    }

    public static long mergeFlows(List<FlowStats> parts, FlowStats out) {
        for (FlowStats p : parts) {
            out.flows.addAll(p.flows);
        }
        return out.flows.orderIndependentHash();
    }

    private static boolean better(RankedEntry x, RankedEntry y, int sortValue) {
        if (x.values[sortValue] != y.values[sortValue]) {
            return x.values[sortValue] > y.values[sortValue];
        }
        if (x.keyA != y.keyA) {
            return Long.compareUnsigned(x.keyA, y.keyA) < 0;
        }
        return Long.compareUnsigned(x.keyB, y.keyB) < 0;
    }

    private static void offerTop(List<RankedEntry> top, RankedEntry candidate, int limit, int sortValue) {
        if (top.size() == limit && !better(candidate, top.get(top.size() - 1), sortValue)) {
            return;
        }
        int pos = top.size();
        while (pos > 0 && better(candidate, top.get(pos - 1), sortValue)) {
            pos--;
        }
        top.add(pos, candidate);
        if (top.size() > limit) {
            top.remove(top.size() - 1);
        }
    }

    private static long hashRanking(Ranking r) {
        Hashing h = new Hashing().add(r.population).add(r.entries.size());
        for (RankedEntry e : r.entries) {
            h.add(e.keyA).add(e.keyB);
            for (long v : e.values) {
                h.add(v);
            }
        }
        return h.value();
    }

    public static long topUes(GtpuStats g, TrafficConfig cfg, Ranking out) {
        out.population = g.perUe.size();
        g.perUe.forEach((a, b, v, off) -> offerTop(out.entries, new RankedEntry(a, 0, new long[] {v[off], v[off + 1]}), cfg.topN, 1));
        return hashRanking(out);
    }

    public static long topCommunications(FlowStats f, TrafficConfig cfg, Ranking out) {
        out.population = f.flows.size();
        f.flows.forEach((a, b, v, off) -> offerTop(out.entries,
                new RankedEntry(a, b, new long[] {v[off], v[off + 1], v[off + 2]}), cfg.topN, 1));
        return hashRanking(out);
    }

    public static long topCells(VolumeStats v, TrafficConfig cfg, Ranking out) {
        for (int c = 0; c < Outputs.MAX_CELLS; c++) {
            long ul = v.cellDir[c * 2];
            long dl = v.cellDir[c * 2 + 1];
            if (ul + dl == 0) {
                continue;
            }
            out.population++;
            offerTop(out.entries, new RankedEntry(c, 0, new long[] {ul, dl, ul + dl}), cfg.topCells, 2);
        }
        return hashRanking(out);
    }

    public static long windowStats(VolumeStats v, WindowStats out) {
        int n = v.windows.size();
        long[][] items = new long[n][];
        int[] k = {0};
        v.windows.forEach((a, b, x, off) -> items[k[0]++] = new long[] {a, b, x[off]});
        Arrays.sort(items, (x, y) -> x[0] != y[0] ? Long.compareUnsigned(x[0], y[0]) : Long.compare(x[1], y[1]));
        Hashing h = new Hashing();
        int i = 0;
        while (i < n) {
            int start = i;
            long group = items[i][0];
            while (i < n && items[i][0] == group) {
                i++;
            }
            WindowGroup g = new WindowGroup();
            g.group = group;
            g.count = i - start;
            g.windows = new long[i - start];
            g.bytes = new long[i - start];
            for (int j = start; j < i; j++) {
                g.windows[j - start] = items[j][1];
                g.bytes[j - start] = items[j][2];
                g.sum += items[j][2];
            }
            g.mean = g.sum / g.count;
            long deviation = 0;
            for (long b : g.bytes) {
                deviation += b > g.mean ? b - g.mean : g.mean - b;
            }
            g.mad = deviation / g.count;
            h.add(g.group).add(g.count).add(g.sum).add(g.mean).add(g.mad);
            out.groups.add(g);
        }
        return h.value();
    }

    public static long detectPeaks(WindowStats w, TrafficConfig cfg, PeakList out) {
        Hashing h = new Hashing();
        for (WindowGroup g : w.groups) {
            long threshold = g.mean + cfg.peakK * g.mad;
            for (int j = 0; j < g.windows.length; j++) {
                if (g.bytes[j] > threshold) {
                    out.peaks.add(new Peak(g.group, g.windows[j], g.bytes[j]));
                    h.add(g.group).add(g.windows[j]).add(g.bytes[j]);
                }
            }
        }
        return new Hashing().add(out.peaks.size()).add(h.value()).value();
    }

    public static long detectAnomalies(PeakList p, SessionStats s, TrafficConfig cfg, AnomalyReport out) {
        List<long[]> perUe = new ArrayList<>(s.perUe.size());
        s.perUe.forEach((a, b, v, off) -> perUe.add(new long[] {a, v[off]}));
        perUe.sort((x, y) -> x[0] != y[0] ? Long.compare(x[0], y[0]) : Long.compare(x[1], y[1]));
        long sum = 0;
        for (long[] e : perUe) {
            sum += e[1];
        }
        long n = perUe.size();
        out.meanSessions = n > 0 ? sum / n : 0;
        long deviation = 0;
        for (long[] e : perUe) {
            deviation += e[1] > out.meanSessions ? e[1] - out.meanSessions : out.meanSessions - e[1];
        }
        out.madSessions = n > 0 ? deviation / n : 0;
        long threshold = out.meanSessions + cfg.anomalyK * out.madSessions;
        for (long[] e : perUe) {
            if (e[1] > threshold) {
                out.anomalousUes.add(e);
            }
        }
        long[] peaksPerCell = new long[Outputs.MAX_CELLS];
        for (Peak peak : p.peaks) {
            peaksPerCell[(int) (peak.group() >>> 8)] += 1;
        }
        for (int c = 0; c < Outputs.MAX_CELLS; c++) {
            if (peaksPerCell[c] >= cfg.flaggedCellPeaks) {
                out.flaggedCells.add(new long[] {c, peaksPerCell[c]});
            }
        }
        Hashing h = new Hashing().add(out.meanSessions).add(out.madSessions).add(out.anomalousUes.size());
        for (long[] e : out.anomalousUes) {
            h.add(e[0]).add(e[1]);
        }
        h.add(out.flaggedCells.size());
        for (long[] e : out.flaggedCells) {
            h.add(e[0]).add(e[1]);
        }
        return h.value();
    }
}
