import argparse
import os
import numpy as np

SLICES = np.array(["eMBB", "URLLC", "mMTC"])
QCI = np.array([9, 82, 79])
PROTOS = np.array(["TCP", "UDP", "ICMP", "OTHER"])
DIRS = np.array(["UL", "DL"])


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--records", type=int, default=4000000)
    p.add_argument("--ues", type=int, default=40000)
    p.add_argument("--cells", type=int, default=48)
    p.add_argument("--duration-ms", type=int, default=600000)
    p.add_argument("--servers", type=int, default=600)
    p.add_argument("--seed", type=int, default=20261103)
    p.add_argument("--invalid-ratio", type=float, default=0.003)
    p.add_argument("--out", default="data/traffic/traffic_5g.csv")
    return p.parse_args()


def ip_str(v):
    v = v.astype(np.int64)
    return np.char.add(np.char.add(np.char.add(np.char.add(np.char.add(np.char.add(
        (v >> 24 & 255).astype(str), "."), (v >> 16 & 255).astype(str)), "."),
        (v >> 8 & 255).astype(str)), "."), (v & 255).astype(str))


def build_ues(rng, a):
    ue_slice = rng.choice(3, size=a.ues, p=[0.5, 0.15, 0.35])
    activity = rng.pareto(1.3, size=a.ues) + 0.05
    activity[ue_slice == 2] *= 0.08
    activity[ue_slice == 1] *= 0.6
    home_cell = rng.integers(0, a.cells, size=a.ues)
    flows_per_ue = rng.integers(1, 7, size=a.ues)
    return ue_slice, activity / activity.sum(), home_cell, flows_per_ue


def cell_intensity(rng, a):
    phase = rng.uniform(0, 2 * np.pi, size=a.cells)
    base = rng.uniform(0.6, 1.4, size=a.cells)
    bursts = []
    for c in range(a.cells):
        for _ in range(rng.integers(1, 4)):
            start = rng.integers(0, a.duration_ms - 20000)
            bursts.append((c, start, start + rng.integers(3000, 15000)))
    return phase, base, bursts


def sample_times(rng, a, cells, phase, base, bursts):
    n = len(cells)
    t = rng.integers(0, a.duration_ms, size=n)
    lam = base[cells] * (1.0 + 0.6 * np.sin(2 * np.pi * 3 * t / a.duration_ms + phase[cells]))
    boost = np.ones(n)
    for c, s, e in bursts:
        boost[(cells == c) & (t >= s) & (t < e)] = 4.0
    lam = lam * boost
    keep = rng.uniform(0, base.max() * 1.6 * 4.0, size=n) < lam
    return t, keep


def main():
    a = parse_args()
    rng = np.random.default_rng(a.seed)
    ue_slice, ue_p, home_cell, flows_per_ue = build_ues(rng, a)
    phase, base, bursts = cell_intensity(rng, a)
    server_p = 1.0 / np.arange(1, a.servers + 1) ** 1.1
    server_p /= server_p.sum()
    server_ip = (93 << 24) + rng.choice(1 << 24, size=a.servers, replace=False)
    parts_ue, parts_cell, parts_t = [], [], []
    accepted = 0
    while accepted < a.records:
        chunk = a.records
        ue_c = rng.choice(a.ues, size=chunk, p=ue_p)
        move = rng.uniform(size=chunk) < 0.1
        cell_c = np.where(move, (home_cell[ue_c] + rng.integers(-2, 3, size=chunk)) % a.cells, home_cell[ue_c])
        t_c, keep = sample_times(rng, a, cell_c, phase, base, bursts)
        parts_ue.append(ue_c[keep])
        parts_cell.append(cell_c[keep])
        parts_t.append(t_c[keep])
        accepted += int(keep.sum())
    ue = np.concatenate(parts_ue)[:a.records]
    cell = np.concatenate(parts_cell)[:a.records]
    t = np.concatenate(parts_t)[:a.records]
    order = np.argsort(t, kind="stable")
    ue, cell, t = ue[order], cell[order], t[order]
    n = a.records
    sl = ue_slice[ue]
    flow_slot = rng.integers(0, 1 << 30, size=n) % flows_per_ue[ue]
    flow_seed = ue.astype(np.int64) * 7 + flow_slot
    srv = np.searchsorted(np.cumsum(server_p), (flow_seed * 2654435761 % 1000003) / 1000003.0)
    srv = np.minimum(srv, a.servers - 1)
    server_port = np.select([sl == 0, sl == 1, sl == 2], [np.where(flow_seed % 5 == 0, 80, 443), 8801, 5683])
    eph = 32768 + (flow_seed * 40503 % 28000)
    proto = np.select([sl == 0, sl == 1, sl == 2], [np.where(flow_seed % 3 == 0, 1, 0), 1, 1])
    special = rng.uniform(size=n)
    proto = np.where(special < 0.005, 2, np.where(special < 0.008, 3, proto))
    dl_prob = np.select([sl == 0, sl == 1, sl == 2], [0.8, 0.5, 0.15])
    direction = (rng.uniform(size=n) < dl_prob).astype(int)
    size = np.select(
        [(sl == 0) & (direction == 1), sl == 0, sl == 1, sl == 2],
        [rng.integers(800, 1501, size=n), rng.integers(60, 201, size=n),
         rng.integers(40, 301, size=n), rng.integers(20, 121, size=n)])
    ue_ip = (10 << 24) + ue.astype(np.int64)
    sip = np.where(direction == 0, ue_ip, server_ip[srv])
    dip = np.where(direction == 0, server_ip[srv], ue_ip)
    sport = np.where(direction == 0, eph, server_port)
    dport = np.where(direction == 0, server_port, eph)
    bearer = 5 + sl
    teid = ue.astype(np.int64) * 256 + bearer
    bad_teid = rng.uniform(size=n) < 0.002
    teid = np.where(bad_teid, teid + 256 * rng.integers(1, 50, size=n), teid)
    inv = rng.uniform(size=n) < a.invalid_ratio
    kind = rng.integers(0, 3, size=n)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    header = "timestamp,ue_id,cell_id,slice,qci5,teid,src_ip,dst_ip,src_port,dst_port,proto,direction,size_bytes\n"
    chunk = 200000
    with open(a.out, "w", newline="\n") as f:
        f.write(header)
        for s in range(0, n, chunk):
            e = min(n, s + chunk)
            slice_txt = SLICES[sl[s:e]].astype(object)
            size_txt = size[s:e].astype(str).astype(object)
            dport_txt = dport[s:e].astype(str).astype(object)
            iv, kd = inv[s:e], kind[s:e]
            size_txt[iv & (kd == 0)] = "0"
            dport_txt[iv & (kd == 1)] = "70000"
            slice_txt[iv & (kd == 2)] = "UNKNOWN"
            cols = [t[s:e].astype(str), ue[s:e].astype(str), cell[s:e].astype(str), slice_txt.astype(str),
                    QCI[sl[s:e]].astype(str), teid[s:e].astype(str), ip_str(sip[s:e]), ip_str(dip[s:e]),
                    sport[s:e].astype(str), dport_txt.astype(str), PROTOS[proto[s:e]], DIRS[direction[s:e]],
                    size_txt.astype(str)]
            f.write("\n".join(",".join(row) for row in zip(*cols)))
            f.write("\n")
    print(f"{a.out}: {n} records, {a.ues} UEs, {a.cells} cells, seed {a.seed}")


if __name__ == "__main__":
    main()
