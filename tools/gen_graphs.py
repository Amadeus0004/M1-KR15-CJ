import argparse
import json
import os
import random

HEADER = "id,name,weight,deps\n"


def write_graph(path, nodes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="\n") as f:
        f.write(HEADER)
        for i, (name, weight, deps) in enumerate(nodes):
            f.write(f"{i},{name},{weight},{';'.join(str(d) for d in sorted(deps))}\n")


def metrics(nodes):
    finish = []
    for name, w, deps in nodes:
        finish.append(w + max((finish[d] for d in deps), default=0))
    return sum(n[1] for n in nodes), max(finish)


def abstract_wide(rng, layers=6, width=12):
    nodes = [("SRC", 2, [])]
    prev = [0]
    for layer in range(1, layers + 1):
        cur = []
        for k in range(width):
            deps = rng.sample(prev, min(len(prev), rng.randint(1, 3)))
            nodes.append((f"L{layer}_N{k}", rng.randint(3, 8), deps))
            cur.append(len(nodes) - 1)
        used = {d for i in cur for d in nodes[i][2]}
        for p in prev:
            if p not in used:
                nodes[rng.choice(cur)][2].append(p)
        prev = cur
    nodes.append(("SINK", 2, list(prev)))
    return nodes


def abstract_long(rng, chains=3, length=24):
    nodes = [("SRC", 2, [])]
    ids = [[None] * length for _ in range(chains)]
    for j in range(length):
        for c in range(chains):
            if j == 0:
                deps = [0]
            else:
                deps = [ids[c][j - 1]]
                if rng.random() < 0.3:
                    other = rng.choice([x for x in range(chains) if x != c])
                    deps.append(ids[other][j - 1])
            nodes.append((f"C{c}_S{j}", rng.randint(3, 8), deps))
            ids[c][j] = len(nodes) - 1
    nodes.append(("SINK", 2, [ids[c][-1] for c in range(chains)]))
    return nodes


def match_work(rng, nodes, target):
    total, _ = metrics(nodes)
    inner = list(range(1, len(nodes) - 1))
    while total != target:
        i = rng.choice(inner)
        name, w, deps = nodes[i]
        if total < target and w < 12:
            nodes[i] = (name, w + 1, deps)
            total += 1
        elif total > target and w > 2:
            nodes[i] = (name, w - 1, deps)
            total -= 1
    return nodes


NET_DEFAULT = {
    "READ": 900, "PREPROC": 150, "PROTO": 60, "VOL": 220, "GTPU": 260, "SESSION": 300, "FLOW": 520,
    "PROTO_ALL": 1, "VOL_ALL": 20, "GTPU_ALL": 40, "SESSION_ALL": 20, "FLOW_ALL": 90,
    "TOPUE": 4, "TOPCOMM": 8, "TOPCELL": 1, "WINDOW_STATS": 6, "PEAKS": 2, "ANOMALY": 4, "FINAL": 1,
}

PER_BLOCK = ["READ", "PREPROC", "PROTO", "VOL", "GTPU", "SESSION", "FLOW"]


def network_graph(blocks, weights):
    nodes = []
    index = {}

    def add(name, deps):
        base = name.rsplit("_", 1)[0] if name.split("_")[-1].isdigit() else name
        w = weights.get(name)
        if w is None:
            w = NET_DEFAULT[base] / blocks if base in PER_BLOCK else NET_DEFAULT[base]
        nodes.append((name, max(1, int(round(w))), [index[d] for d in deps]))
        index[name] = len(nodes) - 1

    for i in range(1, blocks + 1):
        add(f"READ_{i}", [])
    for i in range(1, blocks + 1):
        add(f"PREPROC_{i}", [f"READ_{i}"])
    for i in range(1, blocks + 1):
        add(f"PROTO_{i}", [f"PREPROC_{i}"])
        add(f"VOL_{i}", [f"PREPROC_{i}"])
        add(f"GTPU_{i}", [f"PREPROC_{i}"])
    for i in range(1, blocks + 1):
        add(f"SESSION_{i}", [f"GTPU_{i}"])
    for i in range(1, blocks + 1):
        add(f"FLOW_{i}", [f"SESSION_{i}"])
    for op in ["PROTO", "VOL", "GTPU", "SESSION", "FLOW"]:
        add(f"{op}_ALL", [f"{op}_{i}" for i in range(1, blocks + 1)])
    add("TOPUE", ["GTPU_ALL"])
    add("TOPCOMM", ["FLOW_ALL"])
    add("TOPCELL", ["VOL_ALL"])
    add("WINDOW_STATS", ["VOL_ALL"])
    add("PEAKS", ["WINDOW_STATS"])
    add("ANOMALY", ["PEAKS", "SESSION_ALL"])
    add("FINAL", ["PROTO_ALL", "TOPUE", "TOPCOMM", "TOPCELL", "ANOMALY"])
    return nodes


def test_graphs(out):
    tests = {
        "chain": [("T0", 3, []), ("T1", 2, [0]), ("T2", 4, [1]), ("T3", 1, [2]), ("T4", 5, [3])],
        "diamond": [("A", 2, []), ("B", 5, [0]), ("C", 3, [0]), ("D", 1, [1, 2])],
        "independent": [(f"I{k}", k + 1, []) for k in range(8)],
        "tree": [(f"Leaf{k}", 2, []) for k in range(8)]
                + [(f"M{k}", 1, [2 * k, 2 * k + 1]) for k in range(4)]
                + [("N0", 1, [8, 9]), ("N1", 1, [10, 11]), ("Root", 3, [12, 13])],
        "layers": [("S", 1, [])] + [(f"A{k}", 2, [0]) for k in range(4)]
                  + [(f"B{k}", 3, [1 + k, 1 + (k + 1) % 4]) for k in range(4)]
                  + [("E", 1, [5, 6, 7, 8])],
        "fanin": [(f"P{k}", 1, []) for k in range(11)] + [("J", 2, list(range(11)))],
    }
    expected = {}
    for name, nodes in tests.items():
        write_graph(f"{out}/test/{name}.csv", nodes)
        t1, tinf = metrics(nodes)
        expected[name] = {"t1": t1, "tinf": tinf}
    with open(f"{out}/test/expected.json", "w") as f:
        json.dump(expected, f, indent=2, sort_keys=True)
    invalid = {
        "invalid_cycle": "id,name,weight,deps\n0,A,1,2\n1,B,1,0\n2,C,1,1\n",
        "invalid_self": "id,name,weight,deps\n0,A,1,\n1,B,1,1\n",
        "invalid_missing": "id,name,weight,deps\n0,A,1,\n1,B,1,7\n",
        "invalid_duplicate": "id,name,weight,deps\n0,A,1,\n0,B,1,\n",
        "invalid_weight": "id,name,weight,deps\n0,A,0,\n1,B,1,0\n",
    }
    for name, text in invalid.items():
        with open(f"{out}/test/{name}.csv", "w", newline="\n") as f:
            f.write(text)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="data/graphs")
    p.add_argument("--seed", type=int, default=15)
    p.add_argument("--net-weights", default="config/network_weights.json")
    a = p.parse_args()
    rng = random.Random(a.seed)
    wide = abstract_wide(rng)
    long_ = match_work(rng, abstract_long(rng), metrics(wide)[0])
    write_graph(f"{a.out}/abstract_A.csv", wide)
    write_graph(f"{a.out}/abstract_B.csv", long_)
    weights = {}
    if os.path.exists(a.net_weights):
        with open(a.net_weights) as f:
            weights = json.load(f)
    net_a = network_graph(8, weights.get("network_A", {}))
    net_b = network_graph(2, weights.get("network_B", {}))
    write_graph(f"{a.out}/network_A.csv", net_a)
    write_graph(f"{a.out}/network_B.csv", net_b)
    test_graphs(a.out)
    for k in [1, 2, 4, 8, 16]:
        write_graph(f"{a.out}/blocks/network_blocks_{k}.csv", network_graph(k, {}))
    for name, nodes in [("abstract_A", wide), ("abstract_B", long_), ("network_A", net_a), ("network_B", net_b)]:
        t1, tinf = metrics(nodes)
        print(f"{name}: nodes={len(nodes)} T1={t1} Tinf={tinf} T1/Tinf={t1 / tinf:.2f}")


if __name__ == "__main__":
    main()
