package bg.tu.dag.traffic;

import bg.tu.dag.work.Hashing;

public final class OpenMap {
    public interface EntryVisitor {
        void visit(long a, long b, long[] values, int offset);
    }

    private final int valueCount;
    private long[] ka;
    private long[] kb;
    private long[] values;
    private boolean[] used;
    private int mask;
    private int count;

    public OpenMap(int valueCount, int initialCapacity) {
        this.valueCount = valueCount;
        allocate(initialCapacity);
    }

    public int upsert(long a, long b) {
        if ((long) (count + 1) * 2 > used.length) {
            grow();
        }
        int i = slotOf(a, b);
        while (used[i]) {
            if (ka[i] == a && kb[i] == b) {
                return i * valueCount;
            }
            i = (i + 1) & mask;
        }
        used[i] = true;
        ka[i] = a;
        kb[i] = b;
        count++;
        return i * valueCount;
    }

    public int find(long a, long b) {
        int i = slotOf(a, b);
        while (used[i]) {
            if (ka[i] == a && kb[i] == b) {
                return i * valueCount;
            }
            i = (i + 1) & mask;
        }
        return -1;
    }

    public long[] values() {
        return values;
    }

    public void forEach(EntryVisitor visitor) {
        for (int i = 0; i < used.length; i++) {
            if (used[i]) {
                visitor.visit(ka[i], kb[i], values, i * valueCount);
            }
        }
    }

    public void addAll(OpenMap other) {
        other.forEach((a, b, v, off) -> {
            int t = upsert(a, b);
            for (int j = 0; j < valueCount; j++) {
                values[t + j] += v[off + j];
            }
        });
    }

    public long orderIndependentHash() {
        long sum = 0;
        for (int i = 0; i < used.length; i++) {
            if (!used[i]) {
                continue;
            }
            Hashing h = new Hashing().add(ka[i]).add(kb[i]);
            int off = i * valueCount;
            for (int j = 0; j < valueCount; j++) {
                h.add(values[off + j]);
            }
            sum += h.value();
        }
        return new Hashing().add(count).add(sum).value();
    }

    public int size() {
        return count;
    }

    private int slotOf(long a, long b) {
        return (int) (Hashing.mix64(a ^ Hashing.mix64(b)) & mask);
    }

    private void allocate(int capacity) {
        int c = 16;
        while (c < capacity) {
            c <<= 1;
        }
        ka = new long[c];
        kb = new long[c];
        values = new long[c * valueCount];
        used = new boolean[c];
        mask = c - 1;
        count = 0;
    }

    private void grow() {
        long[] oa = ka;
        long[] ob = kb;
        long[] ov = values;
        boolean[] ou = used;
        allocate(ou.length * 2);
        for (int i = 0; i < ou.length; i++) {
            if (!ou[i]) {
                continue;
            }
            int t = upsert(oa[i], ob[i]);
            System.arraycopy(ov, i * valueCount, values, t, valueCount);
        }
    }
}
