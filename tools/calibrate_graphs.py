import argparse
import csv
import json
import os
import statistics
import subprocess
import sys


def profile(binary, graph, runs, traffic):
    samples = {}
    for r in range(runs):
        out = f"results/tmp/profile_{os.path.basename(graph)}_{r}.csv"
        subprocess.run([binary, "--graph", graph, "--mode", "network", "--executor", "seq", "--repeats", "0",
                        "--warmup", "0", "--input", traffic, "--profile", out], check=True, stdout=subprocess.DEVNULL)
        with open(out) as f:
            for row in csv.DictReader(f):
                samples.setdefault(row["name"], []).append(int(row["time_ns"]))
    return {name: statistics.median(v) for name, v in samples.items()}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--binary", default=os.path.join("cpp", "build", "graph_exec" + (".exe" if os.name == "nt" else "")))
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--unit-us", type=float, default=100.0)
    p.add_argument("--traffic", default="data/traffic/traffic_5g.csv")
    p.add_argument("--out", default="config/network_weights.json")
    a = p.parse_args()
    os.makedirs("results/tmp", exist_ok=True)
    weights = {"unit_microseconds": a.unit_us}
    for key in ["network_A", "network_B"]:
        times = profile(a.binary, f"data/graphs/{key}.csv", a.runs, a.traffic)
        weights[key] = {name: max(1, int(round(ns / 1000.0 / a.unit_us))) for name, ns in times.items()}
        print(key, "T1 =", sum(weights[key].values()), "units")
    with open(a.out, "w") as f:
        json.dump(weights, f, indent=2, sort_keys=True)
    subprocess.run([sys.executable, "tools/gen_graphs.py", "--net-weights", a.out], check=True)


if __name__ == "__main__":
    main()
