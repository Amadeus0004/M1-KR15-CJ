import argparse
import json
import os
import platform
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

CPP = os.path.join("cpp", "build", "graph_exec" + (".exe" if os.name == "nt" else ""))
JAR = "java/target/graph-exec.jar"
JAVA = ["java", "-Xms3g", "-Xmx3g", "-jar", JAR]
GRAPHS = {"abstract_A": "abstract", "abstract_B": "abstract", "network_A": "network", "network_B": "network"}
RAW = "results/raw"


def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()


def first_line(cmd, match=""):
    p = subprocess.run(cmd, capture_output=True, text=True, input="")
    return next((l.strip() for l in (p.stdout + p.stderr).splitlines() if match in l and "Picked up" not in l), "")


def metadata():
    cxx = os.environ.get("CXX", "g++")
    if os.name == "nt":
        ps = lambda q: sh(f'powershell -NoProfile -Command "{q}"')
        cpu = ps("(Get-CimInstance Win32_Processor).Name")
        physical = ps("(Get-CimInstance Win32_Processor | Measure-Object NumberOfCores -Sum).Sum")
        memory = ps("'{0:N1}Gi' -f ((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB)")
    else:
        cpu = sh("lscpu | grep 'Model name' | sed 's/.*: *//'")
        physical = sh("lscpu -p=core | grep -v '#' | sort -u | wc -l")
        memory = sh("free -h | awk '/Mem:/{print $2}'")
    return {
        "date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cpu": cpu or platform.processor(),
        "logical_cpus": os.cpu_count(),
        "physical_cores": physical,
        "os": platform.platform(),
        "memory": memory,
        "gcc": first_line([cxx, "--version"]),
        "openmp": first_line([cxx, "-fopenmp", "-dM", "-E", "-x", "c++", "-"], "_OPENMP"),
        "cxx_flags": "-O2 -fopenmp (CMake Release)",
        "java": first_line(["java", "-version"]),
        "jvm_flags": "-Xms3g -Xmx3g",
        "python": platform.python_version(),
    }


def run(cmd, log):
    t0 = time.time()
    env = dict(os.environ)
    if "--priority" in cmd:
        env["OMP_MAX_TASK_PRIORITY"] = "1000000"
    p = subprocess.run(cmd, capture_output=True, text=True, env=env)
    line = " ".join(cmd)
    log.write(f"$ {line}\n{p.stdout}{p.stderr}\n")
    log.flush()
    if p.returncode not in (0, 4):
        print("FAILED:", line, p.stderr, file=sys.stderr)
        sys.exit(p.returncode)
    print(f"[{time.time() - t0:6.1f}s] {p.stdout.strip().splitlines()[-1] if p.stdout.strip() else line}")


def cpp(graph, mode, executor, threads, out, repeats, warmup, extra=None):
    return [CPP, "--graph", graph, "--mode", mode, "--executor", executor, "--threads", str(threads),
            "--repeats", str(repeats), "--warmup", str(warmup), "--out", out] + (extra or [])


def java(graph, mode, executor, threads, out, repeats, warmup, extra=None):
    return JAVA + ["--graph", graph, "--mode", mode, "--executor", executor, "--threads", str(threads),
                   "--repeats", str(repeats), "--warmup", str(warmup), "--out", out] + (extra or [])


def main_experiment(a, log):
    out = f"{RAW}/main.csv"
    for name, mode in GRAPHS.items():
        g = f"data/graphs/{name}.csv"
        run(cpp(g, mode, "seq", 1, out, a.repeats, a.warmup), log)
        run(java(g, mode, "seq", 1, out, a.repeats, a.warmup), log)
        for p in a.threads:
            run(cpp(g, mode, "omp", p, out, a.repeats, a.warmup), log)
            run(java(g, mode, "future", p, out, a.repeats, a.warmup), log)


def scheduler_experiment(a, log):
    out = f"{RAW}/schedulers.csv"
    r, w = a.short_repeats, a.short_warmup
    for name in ["abstract_A", "abstract_B", "network_A", "network_B"]:
        mode = GRAPHS[name]
        g = f"data/graphs/{name}.csv"
        for p in a.threads:
            run(cpp(g, mode, "omp-join", p, out, r, w), log)
            run(cpp(g, mode, "omp", p, out, r, w, ["--priority"]), log)
            for ex in ["future-fj", "custom-fifo", "custom-priority"]:
                run(java(g, mode, ex, p, out, r, w), log)
            run(java(g, mode, "future-blocking", p, out, r, w, ["--timeout-ms", "60000"]), log)


def usable_threads(a):
    return max([t for t in a.threads if t <= (os.cpu_count() or 1)] or a.threads)


def blocks_experiment(a, log):
    out = f"{RAW}/blocks.csv"
    p = usable_threads(a)
    for k in [1, 2, 4, 8, 16]:
        g = f"data/graphs/blocks/network_blocks_{k}.csv"
        run(cpp(g, "network", "seq", 1, out, a.short_repeats, a.short_warmup, ["--label", f"blocks={k}"]), log)
        run(cpp(g, "network", "omp", p, out, a.short_repeats, a.short_warmup, ["--label", f"blocks={k}"]), log)
        run(java(g, "network", "seq", 1, out, a.short_repeats, a.short_warmup, ["--label", f"blocks={k}"]), log)
        run(java(g, "network", "future", p, out, a.short_repeats, a.short_warmup, ["--label", f"blocks={k}"]), log)


def granularity_experiment(a, log):
    out = f"{RAW}/granularity.csv"
    p = usable_threads(a)
    base = {}
    with open("config/work.properties") as f:
        for line in f:
            if "=" in line:
                key, value = line.strip().split("=", 1)
                base[key] = value
    k0 = int(base["iterations_per_unit"])
    os.makedirs("results/tmp", exist_ok=True)
    for factor in [0.0001, 0.001, 0.01, 0.1, 1.0]:
        k = max(1, int(k0 * factor))
        cfg = f"results/tmp/work_k{k}.properties"
        with open(cfg, "w") as f:
            for key, value in base.items():
                f.write(f"{key}={k if key == 'iterations_per_unit' else value}\n")
        for name in ["abstract_A", "abstract_B"]:
            g = f"data/graphs/{name}.csv"
            extra = ["--config", cfg, "--label", f"k={k}"]
            run(cpp(g, "abstract", "seq", 1, out, a.short_repeats, a.short_warmup, extra), log)
            run(cpp(g, "abstract", "omp", p, out, a.short_repeats, a.short_warmup, extra), log)
            run(java(g, "abstract", "seq", 1, out, a.short_repeats, a.short_warmup + 5, extra), log)
            run(java(g, "abstract", "future", p, out, a.short_repeats, a.short_warmup + 5, extra), log)


def failure_experiment(a, log):
    out = f"{RAW}/failure.csv"
    g = "data/graphs/abstract_A.csv"
    for policy in ["fail-fast", "continue"]:
        extra = ["--fail-node", "13", "--fail-policy", policy, "--label", policy,
                 "--timeline", f"{RAW}/failure_timeline_cpp_{policy}.csv"]
        run(cpp(g, "abstract", "omp", 2, out, 1, 0, extra), log)
        extra[-1] = f"{RAW}/failure_timeline_java_{policy}.csv"
        run(java(g, "abstract", "custom-fifo", 2, out, 1, 0, extra), log)


def timelines_and_reports(a, log):
    p = usable_threads(a)
    for name, mode in GRAPHS.items():
        g = f"data/graphs/{name}.csv"
        extra_c = ["--timeline", f"{RAW}/timeline_cpp_{name}.csv", "--analyze", f"results/tables/metrics_{name}.json"]
        extra_j = ["--timeline", f"{RAW}/timeline_java_{name}.csv"]
        if mode == "network":
            extra_c += ["--report", f"{RAW}/report_cpp_{name}.txt"]
            extra_j += ["--report", f"{RAW}/report_java_{name}.txt"]
        run(cpp(g, mode, "omp", p, "results/tmp/timeline_runs.csv", 1, 2, extra_c), log)
        run(java(g, mode, "future", p, "results/tmp/timeline_runs.csv", 1, 3, extra_j), log)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--threads", default="")
    ap.add_argument("--repeats", type=int, default=10)
    ap.add_argument("--warmup", type=int, default=3)
    ap.add_argument("--short-repeats", type=int, default=5)
    ap.add_argument("--short-warmup", type=int, default=2)
    ap.add_argument("--only", default="main,schedulers,blocks,granularity,failure,timelines")
    a = ap.parse_args()
    if a.threads:
        a.threads = [int(x) for x in a.threads.split(",")]
    else:
        n = os.cpu_count() or 1
        a.threads = sorted({1, n} | {2 ** i for i in range(1, 8) if 2 ** i <= n})
    os.makedirs(RAW, exist_ok=True)
    os.makedirs("results/tables", exist_ok=True)
    os.makedirs("results/tmp", exist_ok=True)
    meta = metadata()
    meta["threads"] = a.threads
    meta["repeats"] = a.repeats
    meta["warmup"] = a.warmup
    if "main" in a.only.split(",") or not os.path.exists(f"{RAW}/metadata.json"):
        with open(f"{RAW}/metadata.json", "w") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
    steps = {"main": main_experiment, "schedulers": scheduler_experiment, "blocks": blocks_experiment,
             "granularity": granularity_experiment, "failure": failure_experiment, "timelines": timelines_and_reports}
    with open(f"{RAW}/run_log.txt", "a") as log:
        for step in a.only.split(","):
            print(f"== {step}")
            for old in ([f"{RAW}/{step}.csv"] if step in ("main", "schedulers", "blocks", "granularity", "failure") else []):
                if os.path.exists(old):
                    os.remove(old)
            steps[step](a, log)
    if os.path.exists(f"{RAW}/report_cpp_network_A.txt"):
        subprocess.run([sys.executable, "scripts/compare_reports.py"], check=True)


if __name__ == "__main__":
    main()
