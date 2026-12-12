package bg.tu.dag.work;

public final class Hashing {
    public static final long SEED = 0x84222325cbf29ce4L;
    public static final long GOLDEN = 0x9E3779B97F4A7C15L;

    private long h = SEED;

    public static long mix64(long z) {
        z = (z ^ (z >>> 30)) * 0xbf58476d1ce4e5b9L;
        z = (z ^ (z >>> 27)) * 0x94d049bb133111ebL;
        return z ^ (z >>> 31);
    }

    public static long combine(long h, long v) {
        return mix64(h ^ (v + GOLDEN + (h << 6) + (h >>> 2)));
    }

    public Hashing add(long v) {
        h = combine(h, v);
        return this;
    }

    public long value() {
        return h;
    }
}
