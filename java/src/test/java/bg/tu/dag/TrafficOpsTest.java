package bg.tu.dag;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import bg.tu.dag.traffic.OpenMap;
import bg.tu.dag.traffic.Outputs;
import bg.tu.dag.traffic.TrafficConfig;
import bg.tu.dag.traffic.TrafficInput;
import bg.tu.dag.traffic.TrafficOps;
import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;

class TrafficOpsTest {
    @Test
    void operationsOnHandCheckedRecords() throws Exception {
        Path path = Files.createTempFile("dag_traffic", ".csv");
        Files.writeString(path, "timestamp,ue_id,cell_id,slice,qci5,teid,src_ip,dst_ip,src_port,dst_port,proto,direction,size_bytes\n"
                + "100,1,0,eMBB,9,261,10.0.0.1,93.0.0.1,40000,443,TCP,UL,100\n"
                + "200,1,0,eMBB,9,261,93.0.0.1,10.0.0.1,443,40000,TCP,DL,1000\n"
                + "5000,1,0,eMBB,9,261,10.0.0.1,93.0.0.1,40000,443,TCP,UL,50\n"
                + "300,2,1,URLLC,82,518,10.0.0.2,93.0.0.2,40001,8801,UDP,UL,60\n"
                + "400,2,1,UNKNOWN,82,518,10.0.0.2,93.0.0.2,40001,8801,UDP,UL,60\n"
                + "1500,3,1,mMTC,79,775,10.0.0.3,93.0.0.3,40002,5683,UDP,UL,0\n"
                + "1600,3,1,mMTC,79,9999,10.0.0.3,93.0.0.3,40002,5683,ICMP,UL,30\n");
        TrafficInput input = TrafficInput.load(path.toString(), 1);
        TrafficConfig cfg = new TrafficConfig();
        Outputs.Records raw = new Outputs.Records(0);
        TrafficOps.parseBlock(input, 0, raw);
        assertEquals(7, raw.count);
        Outputs.Records clean = new Outputs.Records(0);
        TrafficOps.preprocess(raw, clean);
        assertEquals(5, clean.count);
        assertEquals(2, clean.dropped);
        Outputs.ProtoStats proto = new Outputs.ProtoStats();
        TrafficOps.protocolStats(clean, proto);
        assertEquals(1150, proto.bytes[0]);
        assertEquals(1, proto.packets[1]);
        assertEquals(30, proto.bytes[2]);
        Outputs.VolumeStats vol = new Outputs.VolumeStats();
        TrafficOps.volumeStats(clean, cfg, vol);
        assertEquals(150, vol.sliceDir[0]);
        assertEquals(1000, vol.sliceDir[1]);
        assertEquals(4, vol.windows.size());
        Outputs.GtpuStats gtpu = new Outputs.GtpuStats();
        TrafficOps.gtpuStats(clean, gtpu);
        assertEquals(1, gtpu.mismatches);
        assertEquals(3, gtpu.perUe.size());
        Outputs.SessionStats sessions = new Outputs.SessionStats();
        TrafficOps.sessionStats(clean, gtpu, cfg, sessions);
        assertEquals(4, sessions.sessionCount);
        Outputs.FlowStats flows = new Outputs.FlowStats();
        TrafficOps.flowStats(clean, sessions, flows);
        assertEquals(4, flows.flows.size());
        int slot = flows.flows.find((0x0A000001L << 32) | 0x5D000001L, (40000L << 24) | (443L << 8));
        assertTrue(slot >= 0);
        assertEquals(2, flows.flows.values()[slot]);
        assertEquals(150, flows.flows.values()[slot + 1]);
        assertEquals(2, flows.flows.values()[slot + 2]);
        TrafficConfig small = new TrafficConfig();
        small.topN = 2;
        Outputs.Ranking top = new Outputs.Ranking();
        TrafficOps.topUes(gtpu, small, top);
        assertEquals(2, top.entries.size());
        assertEquals(1, top.entries.get(0).keyA);
        assertEquals(1150, top.entries.get(0).values[1]);
    }

    @Test
    void openMapGrowsAndKeepsSums() {
        OpenMap map = new OpenMap(1, 16);
        for (int i = 0; i < 10000; i++) {
            int s = map.upsert(i % 777, i % 3);
            map.values()[s] += i;
        }
        long total = 0;
        long[] sum = {0};
        map.forEach((a, b, v, off) -> sum[0] += v[off]);
        for (int i = 0; i < 10000; i++) {
            total += i;
        }
        assertEquals(total, sum[0]);
        assertEquals(777, map.size());
    }
}
