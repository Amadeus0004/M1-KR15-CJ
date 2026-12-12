package bg.tu.dag.traffic;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;

public final class TrafficInput {
    public final byte[] text;
    public final int[] blockBegin;
    public final int[] blockEnd;
    public final long totalRecords;

    private TrafficInput(byte[] text, int[] blockBegin, int[] blockEnd, long totalRecords) {
        this.text = text;
        this.blockBegin = blockBegin;
        this.blockEnd = blockEnd;
        this.totalRecords = totalRecords;
    }

    public int blocks() {
        return blockBegin.length;
    }

    public static TrafficInput load(String path, int blocks) {
        byte[] t;
        try {
            t = Files.readAllBytes(Path.of(path));
        } catch (IOException e) {
            throw new UncheckedIOException("cannot open traffic file " + path, e);
        }
        int pos = 0;
        while (pos < t.length && t[pos] != '\n') {
            pos++;
        }
        if (pos >= t.length) {
            throw new IllegalArgumentException("traffic file has no data lines");
        }
        pos++;
        int[] starts = new int[1 << 16];
        int lines = 0;
        while (pos < t.length) {
            int next = pos;
            while (next < t.length && t[next] != '\n') {
                next++;
            }
            if (next > pos && !(next == pos + 1 && t[pos] == '\r')) {
                if (lines == starts.length) {
                    starts = java.util.Arrays.copyOf(starts, lines * 2);
                }
                starts[lines++] = pos;
            }
            pos = next + 1;
        }
        int[] begin = new int[blocks];
        int[] end = new int[blocks];
        for (int b = 0; b < blocks; b++) {
            long from = (long) lines * b / blocks;
            long to = (long) lines * (b + 1) / blocks;
            begin[b] = from < lines ? starts[(int) from] : t.length;
            end[b] = to < lines ? starts[(int) to] : t.length;
        }
        return new TrafficInput(t, begin, end, lines);
    }
}
