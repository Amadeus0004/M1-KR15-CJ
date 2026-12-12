package bg.tu.dag.traffic;

public final class TrafficConfig {
    public long windowMs = 1000;
    public long sessionGapMs = 2000;
    public long peakK = 3;
    public long anomalyK = 4;
    public long flaggedCellPeaks = 3;
    public int topN = 10;
    public int topCells = 5;
}
