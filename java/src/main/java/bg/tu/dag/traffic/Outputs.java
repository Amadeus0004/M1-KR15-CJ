package bg.tu.dag.traffic;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public final class Outputs {
    public static final int SLICES = 3;
    public static final int PROTOCOLS = 4;
    public static final int MAX_CELLS = 256;

    private Outputs() {
    }

    public static final class Records {
        public long[] ts;
        public long[] teid;
        public int[] ue;
        public int[] cell;
        public int[] slice;
        public int[] qci;
        public int[] sport;
        public int[] dport;
        public int[] proto;
        public int[] dir;
        public int[] size;
        public long[] sip;
        public long[] dip;
        public int count;
        public long dropped;

        public Records(int capacity) {
            int c = Math.max(16, capacity);
            ts = new long[c];
            teid = new long[c];
            ue = new int[c];
            cell = new int[c];
            slice = new int[c];
            qci = new int[c];
            sport = new int[c];
            dport = new int[c];
            proto = new int[c];
            dir = new int[c];
            size = new int[c];
            sip = new long[c];
            dip = new long[c];
        }

        public void ensure(int needed) {
            if (needed <= ts.length) {
                return;
            }
            int c = Math.max(needed, ts.length * 2);
            ts = Arrays.copyOf(ts, c);
            teid = Arrays.copyOf(teid, c);
            ue = Arrays.copyOf(ue, c);
            cell = Arrays.copyOf(cell, c);
            slice = Arrays.copyOf(slice, c);
            qci = Arrays.copyOf(qci, c);
            sport = Arrays.copyOf(sport, c);
            dport = Arrays.copyOf(dport, c);
            proto = Arrays.copyOf(proto, c);
            dir = Arrays.copyOf(dir, c);
            size = Arrays.copyOf(size, c);
            sip = Arrays.copyOf(sip, c);
            dip = Arrays.copyOf(dip, c);
        }

        public void append(Records in, int i) {
            ensure(count + 1);
            int k = count++;
            ts[k] = in.ts[i];
            teid[k] = in.teid[i];
            ue[k] = in.ue[i];
            cell[k] = in.cell[i];
            slice[k] = in.slice[i];
            qci[k] = in.qci[i];
            sport[k] = in.sport[i];
            dport[k] = in.dport[i];
            proto[k] = in.proto[i];
            dir[k] = in.dir[i];
            size[k] = in.size[i];
            sip[k] = in.sip[i];
            dip[k] = in.dip[i];
        }
    }

    public static final class ProtoStats {
        public final long[] packets = new long[PROTOCOLS];
        public final long[] bytes = new long[PROTOCOLS];
    }

    public static final class VolumeStats {
        public final long[] sliceDir = new long[SLICES * 2];
        public final long[] cellDir = new long[MAX_CELLS * 2];
        public final OpenMap windows = new OpenMap(1, 4096);
    }

    public static final class GtpuStats {
        public final OpenMap perTeid = new OpenMap(2, 4096);
        public final OpenMap perUe = new OpenMap(2, 4096);
        public int[] resolvedUe = new int[0];
        public long mismatches;
    }

    public static final class SessionStats {
        public int[] sessionOf = new int[0];
        public int sessionCount;
        public int[] sessionUe = new int[16];
        public long[] sessionStart = new long[16];
        public long[] sessionEnd = new long[16];
        public long[] sessionBytes = new long[16];
        public long[] sessionPackets = new long[16];
        public final OpenMap perUe = new OpenMap(2, 4096);

        public int newSession(int ue, long ts) {
            if (sessionCount == sessionUe.length) {
                int c = sessionCount * 2;
                sessionUe = Arrays.copyOf(sessionUe, c);
                sessionStart = Arrays.copyOf(sessionStart, c);
                sessionEnd = Arrays.copyOf(sessionEnd, c);
                sessionBytes = Arrays.copyOf(sessionBytes, c);
                sessionPackets = Arrays.copyOf(sessionPackets, c);
            }
            int idx = sessionCount++;
            sessionUe[idx] = ue;
            sessionStart[idx] = ts;
            sessionEnd[idx] = ts;
            return idx;
        }
    }

    public static final class FlowStats {
        public final OpenMap flows = new OpenMap(4, 1 << 15);
    }

    public static final class RankedEntry {
        public final long keyA;
        public final long keyB;
        public final long[] values;

        public RankedEntry(long keyA, long keyB, long[] values) {
            this.keyA = keyA;
            this.keyB = keyB;
            this.values = values;
        }
    }

    public static final class Ranking {
        public final List<RankedEntry> entries = new ArrayList<>();
        public long population;
    }

    public static final class WindowGroup {
        public long group;
        public long count;
        public long sum;
        public long mean;
        public long mad;
        public long[] windows;
        public long[] bytes;
    }

    public static final class WindowStats {
        public final List<WindowGroup> groups = new ArrayList<>();
    }

    public record Peak(long group, long window, long bytes) {
    }

    public static final class PeakList {
        public final List<Peak> peaks = new ArrayList<>();
    }

    public static final class AnomalyReport {
        public long meanSessions;
        public long madSessions;
        public final List<long[]> anomalousUes = new ArrayList<>();
        public final List<long[]> flaggedCells = new ArrayList<>();
    }
}
