import argparse
import csv
import glob
import json
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time
import webbrowser
from collections import defaultdict
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import plot

EXE = ".exe" if os.name == "nt" else ""  # MSYS2/MinGW builds produce .exe on Windows
CPP = os.path.join("cpp", "build", "graph_exec" + EXE)
CPP_TESTS = os.path.join("cpp", "build", "graph_tests" + EXE)
JAR = os.path.join("java", "target", "graph-exec.jar")
TRAFFIC = os.path.join("data", "traffic", "traffic_5g.csv")
GUI_RUNS = os.path.join("results", "gui")
STATIC = os.path.join(ROOT, "scripts", "gui_static")

CPP_VARIANTS = {
    "omp": ("omp", [], "OpenMP depend(iterator)"),
    "omp-join": ("omp-join", [], "OpenMP join-задачи"),
    "omp-priority": ("omp", ["--priority"], "OpenMP + priority"),
}
JAVA_VARIANTS = {
    "future": ("future", [], "CompletableFuture + FixedThreadPool"),
    "future-fj": ("future-fj", [], "CompletableFuture + ForkJoinPool"),
    "future-blocking": ("future-blocking", ["--timeout-ms", "60000"], "CompletableFuture с блокиращ join()"),
    "custom-fifo": ("custom-fifo", [], "собствен планировчик FIFO"),
    "custom-priority": ("custom-priority", [], "собствен планировчик с приоритет"),
}
VARIANT_TITLES = {("cpp", "seq", "0"): "C++ последователно", ("java", "seq", "0"): "Java последователно",
                  ("cpp", "omp", "0"): CPP_VARIANTS["omp"][2], ("cpp", "omp-join", "0"): CPP_VARIANTS["omp-join"][2],
                  ("cpp", "omp", "1"): CPP_VARIANTS["omp-priority"][2]}
for key, (ex, _, title) in JAVA_VARIANTS.items():
    VARIANT_TITLES[("java", ex, "1" if ex == "custom-priority" else "0")] = title
LINE_STYLES = ["-", "--", "-.", ":"]


class Job:
    def __init__(self):
        self.lock = threading.Lock()
        self.log = []
        self.running = False
        self.kind = ""
        self.title = ""
        self.run_id = None
        self.result = None
        self.process = None
        self.stop_requested = False
        self.started = 0.0
        self.step = ""

    def write(self, line):
        with self.lock:
            self.log.append(line.rstrip("\n"))
            if len(self.log) > 4000:
                self.log = self.log[-3000:]

    def snapshot(self, since):
        with self.lock:
            return {"running": self.running, "kind": self.kind, "title": self.title, "run_id": self.run_id,
                    "result": self.result, "step": self.step, "elapsed": round(time.time() - self.started, 1) if self.started else 0,
                    "log": self.log[since:], "log_size": len(self.log)}


JOB = Job()


class Stopped(Exception):
    pass


def tool_status():
    return {
        "cpp": os.path.exists(CPP), "cpp_tests": os.path.exists(CPP_TESTS), "jar": os.path.exists(JAR),
        "traffic": os.path.exists(TRAFFIC), "maven": shutil.which("mvn") is not None,
        "cmake": shutil.which("cmake") is not None, "dot": shutil.which("dot") is not None,
        "java": shutil.which("java") is not None, "cores": os.cpu_count() or 1,
    }


def list_graphs():
    graphs = []
    for path in sorted(glob.glob("data/graphs/*.csv")) + sorted(glob.glob("data/graphs/blocks/*.csv")) + sorted(
            glob.glob("data/graphs/test/*.csv")):
        name = os.path.splitext(os.path.basename(path))[0]
        if name.startswith("invalid"):
            continue
        mode = "network" if name.startswith("network") else "abstract"
        with open(path) as f:
            nodes = sum(1 for _ in f) - 1
        graphs.append({"path": path.replace("\\", "/"), "name": name, "mode": mode, "nodes": nodes,
                       "group": "тестов" if "/test/" in path.replace("\\", "/") else ("брой блокове" if "/blocks/" in path.replace("\\", "/") else "основен")})
    return graphs


def run_command(cmd, env_extra=None, allowed=(0,)):
    if JOB.stop_requested:
        raise Stopped()
    env = dict(os.environ)
    env.setdefault("PYTHONUTF8", "1")  # plot.py writes Cyrillic tables; Windows default is cp1252
    if env_extra:
        env.update(env_extra)
    JOB.write("$ " + " ".join(cmd))
    # Windows: "mvn" is mvn.cmd, which Popen only finds by full path
    proc = subprocess.Popen([shutil.which(cmd[0]) or cmd[0]] + cmd[1:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, cwd=ROOT,
                            bufsize=1, encoding="utf-8", errors="replace")
    JOB.process = proc
    output = []
    for line in proc.stdout:
        if "Picked up JAVA_TOOL_OPTIONS" in line or "Picked up _JAVA_OPTIONS" in line:
            continue
        output.append(line)
        JOB.write(line)
    proc.wait()
    JOB.process = None
    if JOB.stop_requested:
        raise Stopped()
    if proc.returncode not in allowed:
        raise RuntimeError(f"командата завърши с код {proc.returncode}")
    return proc.returncode, "".join(output)


def start_job(kind, title, target, *args):
    with JOB.lock:
        if JOB.running:
            return False
        JOB.running = True
        JOB.kind = kind
        JOB.title = title
        JOB.log = []
        JOB.result = None
        JOB.run_id = None
        JOB.stop_requested = False
        JOB.started = time.time()
        JOB.step = ""

    def body():
        try:
            JOB.result = target(*args)
            JOB.write("Готово.")
        except Stopped:
            JOB.result = {"status": "stopped"}
            JOB.write("Спряно от потребителя.")
        except Exception as e:
            JOB.result = {"status": "error", "message": str(e)}
            JOB.write(f"ГРЕШКА: {e}")
        finally:
            with JOB.lock:
                JOB.running = False
                JOB.step = ""

    threading.Thread(target=body, daemon=True).start()
    return True


def stop_job():
    JOB.stop_requested = True
    proc = JOB.process
    if proc and proc.poll() is None:
        try:
            # Windows Popen rejects SIGINT (ValueError); terminate() works on both
            proc.send_signal(signal.SIGINT) if os.name != "nt" else proc.terminate()
            time.sleep(0.5)
            if proc.poll() is None:
                proc.kill()
        except OSError:
            pass


def java_cmd(mode):
    return ["java", "-Xms2g" if mode == "network" else "-Xms512m", "-Xmx3g", "-jar", JAR]


def experiment_job(p):
    graph = p["graph"]
    name = os.path.splitext(os.path.basename(graph))[0]
    mode = "network" if name.startswith("network") else "abstract"
    threads = sorted({int(t) for t in p["threads"]})
    repeats = int(p.get("repeats", 10))
    warmup = int(p.get("warmup", 3))
    cpp_variants = [v for v in p.get("cpp", []) if v in CPP_VARIANTS]
    java_variants = [v for v in p.get("java", []) if v in JAVA_VARIANTS]
    if mode == "network" and not os.path.exists(TRAFFIC):
        raise RuntimeError("липсва файлът с трафика: натисни „Генерирай трафик“")
    if cpp_variants and not os.path.exists(CPP):
        raise RuntimeError("C++ програмата не е изградена: натисни „Изгради проекта“")
    if java_variants and not os.path.exists(JAR):
        raise RuntimeError("Java програмата не е изградена: натисни „Изгради проекта“")
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + name
    out_dir = os.path.join(GUI_RUNS, run_id)
    os.makedirs(out_dir, exist_ok=True)
    JOB.run_id = run_id
    raw = os.path.join(out_dir, "raw.csv")
    settings = {"graph": graph, "name": name, "mode": mode, "threads": threads, "repeats": repeats, "warmup": warmup,
                "cpp": cpp_variants, "java": java_variants, "started": datetime.now().isoformat(timespec="seconds"),
                "cores": os.cpu_count()}
    with open(os.path.join(out_dir, "settings.json"), "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)
    total = (1 + len(cpp_variants) * len(threads) if cpp_variants else 0) + (
        1 + len(java_variants) * len(threads) if java_variants else 0)
    done = 0
    timeline_p = max([t for t in threads if t <= (os.cpu_count() or 1)] or threads)
    common = ["--graph", graph, "--mode", mode, "--repeats", str(repeats), "--warmup", str(warmup), "--out", raw]
    if cpp_variants:
        JOB.step = f"C++ последователно ({done + 1}/{total})"
        run_command([CPP] + common + ["--executor", "seq", "--analyze", os.path.join(out_dir, "metrics.json")] +
                    (["--report", os.path.join(out_dir, "report_cpp.txt")] if mode == "network" else []))
        done += 1
        for v in cpp_variants:
            ex, extra, title = CPP_VARIANTS[v]
            for t in threads:
                JOB.step = f"{title}, {t} нишки ({done + 1}/{total})"
                tl = ["--timeline", os.path.join(out_dir, f"timeline_cpp_{v}.csv")] if t == timeline_p else []
                env = {"OMP_MAX_TASK_PRIORITY": "1000000"} if "--priority" in extra else None
                run_command([CPP] + common + ["--executor", ex, "--threads", str(t)] + extra + tl, env)
                done += 1
    if java_variants:
        JOB.step = f"Java последователно ({done + 1}/{total})"
        run_command(java_cmd(mode) + common + ["--executor", "seq"] +
                    (["--report", os.path.join(out_dir, "report_java.txt")] if mode == "network" else []))
        done += 1
        for v in java_variants:
            ex, extra, title = JAVA_VARIANTS[v]
            for t in threads:
                JOB.step = f"{title}, {t} нишки ({done + 1}/{total})"
                tl = ["--timeline", os.path.join(out_dir, f"timeline_java_{v}.csv")] if t == timeline_p else []
                run_command(java_cmd(mode) + common + ["--executor", ex, "--threads", str(t)] + extra + tl, allowed=(0, 4))
                done += 1
    if not os.path.exists(os.path.join(out_dir, "metrics.json")):
        with open(os.path.join(out_dir, "metrics.json"), "w", encoding="utf-8") as f:
            json.dump(python_metrics(graph), f, indent=2)
    JOB.step = "графики"
    summary = build_run_figures(out_dir)
    return {"status": "ok", "run_id": run_id, "summary": summary}


def python_metrics(graph_csv):
    with open(graph_csv) as f:
        rows = list(csv.DictReader(f))
    n = len(rows)
    weight = {int(r["id"]): int(r["weight"]) for r in rows}
    deps = {int(r["id"]): sorted(int(x) for x in r["deps"].split(";") if x) for r in rows}
    names = {int(r["id"]): r["name"] for r in rows}
    finish, best, level = {}, {}, {}
    remaining = {i: list(deps[i]) for i in deps}
    order = []
    ready = sorted(i for i in deps if not deps[i])
    succ = defaultdict(list)
    for i, ds in deps.items():
        for d in ds:
            succ[d].append(i)
    count = {i: len(deps[i]) for i in deps}
    while ready:
        u = ready.pop(0)
        order.append(u)
        for v in sorted(succ[u]):
            count[v] -= 1
            if count[v] == 0:
                ready.append(v)
    for u in order:
        start, best[u], level[u] = 0, -1, 0
        for d in deps[u]:
            if finish[d] > start:
                start, best[u] = finish[d], d
            level[u] = max(level[u], level[d] + 1)
        finish[u] = start + weight[u]
    end = max(sorted(finish), key=lambda i: finish[i])
    path = []
    x = end
    while x >= 0:
        path.append(names[x])
        x = best[x]
    widths = [0] * (max(level.values()) + 1)
    for u in level:
        widths[level[u]] += 1
    t1 = sum(weight.values())
    return {"nodes": n, "edges": sum(len(d) for d in deps.values()), "T1": t1, "Tinf": finish[end],
            "average_parallelism": t1 / finish[end], "max_width": max(widths), "level_width": widths,
            "critical_path": list(reversed(path))}


def load_metrics(out_dir):
    path = os.path.join(out_dir, "metrics.json")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def variant_title(lang, executor, priority):
    return VARIANT_TITLES.get((lang, executor, priority), f"{lang} {executor}")


def build_run_figures(out_dir):
    plt = plot.plt
    rows = plot.load(os.path.join(out_dir, "raw.csv"))
    stats = plot.summarize(rows)
    m = load_metrics(out_dir)
    seq = {k[0]: v for k, v in stats.items() if k[3] == "seq"}
    variants = defaultdict(dict)
    for k, v in stats.items():
        if k[3] != "seq":
            variants[(k[0], k[3], k[5])][k[4]] = v
    table = []
    for lang in ["cpp", "java"]:
        if lang in seq:
            s = seq[lang]
            table.append({"variant": variant_title(lang, "seq", "0"), "lang": lang, "threads": 1, "median": s["median"],
                          "std": s["std"], "min": s["min"], "n": s["n"], "speedup": 1.0, "efficiency": 1.0,
                          "bound": 1.0 if m else None})
    for (lang, ex, pr), by_p in sorted(variants.items()):
        for p_, v in sorted(by_p.items()):
            sp = seq[lang]["median"] / v["median"] if lang in seq else None
            table.append({"variant": variant_title(lang, ex, pr), "lang": lang, "threads": p_, "median": v["median"],
                          "std": v["std"], "min": v["min"], "n": v["n"], "speedup": sp, "efficiency": sp / p_ if sp else None,
                          "bound": plot.bound(m, p_) if m else None})
    threads = sorted({p_ for by_p in variants.values() for p_ in by_p})
    figures = []
    if threads:
        styles = {}
        counters = defaultdict(int)
        for key in sorted(variants):
            styles[key] = LINE_STYLES[counters[key[0]] % len(LINE_STYLES)]
            counters[key[0]] += 1
        fig, axes = plt.subplots(1, 3, figsize=(13, 3.8))
        for key, by_p in sorted(variants.items()):
            ps = sorted(by_p)
            color = plot.COLORS[key[0]]
            label = variant_title(*key)
            axes[0].errorbar(ps, [by_p[q]["median"] for q in ps], yerr=[by_p[q]["std"] for q in ps], marker="o",
                             color=color, ls=styles[key], capsize=3, label=label)
            if key[0] in seq:
                sp = [seq[key[0]]["median"] / by_p[q]["median"] for q in ps]
                axes[1].plot(ps, sp, marker="o", color=color, ls=styles[key], label=label)
                axes[2].plot(ps, [a / q for a, q in zip(sp, ps)], marker="o", color=color, ls=styles[key], label=label)
        for lang in seq:
            axes[0].axhline(seq[lang]["median"], color=plot.COLORS[lang], ls=":", lw=1)
        axes[1].plot(threads, threads, color=plot.COLORS["ideal"], ls="--", lw=1, label="идеално")
        if m:
            axes[1].plot(threads, [plot.bound(m, q) for q in threads], color=plot.COLORS["bound"], ls="-.", lw=1.2,
                         label="T1/max(T1/p, T∞)")
        axes[0].set_ylabel("време, ms (медиана ± σ)")
        axes[1].set_ylabel("ускорение S(p)")
        axes[2].set_ylabel("ефективност E(p)")
        axes[2].set_ylim(0, 1.1)
        for ax in axes:
            ax.set_xlabel("брой нишки p")
            ax.set_xticks(threads)
        axes[1].legend(fontsize=7)
        fig.tight_layout()
        fig.savefig(os.path.join(out_dir, "speedup.png"))
        plt.close(fig)
        figures.append({"file": "speedup.png", "title": "Време, ускорение и ефективност"})
    critical = set(m["critical_path"]) if m else set()
    for path in sorted(glob.glob(os.path.join(out_dir, "timeline_*.csv"))):
        base = os.path.splitext(os.path.basename(path))[0]
        _, lang, v = base.split("_", 2)
        with open(path) as f:
            first = next(csv.DictReader(f), None)
        if not first:
            continue
        title = (CPP_VARIANTS if lang == "cpp" else JAVA_VARIANTS)[v][2] + f", {first['threads']} нишки (червена рамка = критичен път)"
        plot.gantt(path, os.path.join(out_dir, base + ".png"), title, critical)
        if os.path.exists(os.path.join(out_dir, base + ".png")):
            figures.append({"file": base + ".png", "title": "Времева линия: " + title})
    with open(os.path.join(out_dir, "settings.json"), encoding="utf-8") as f:
        settings = json.load(f)
    if m and graph_image(settings["graph"], m, os.path.join(out_dir, "graph")):
        figures.append({"file": "graph.png", "title": "Графът (червено = критичен път)"})
    if m:
        fig, ax = plt.subplots(figsize=(6, 2.6))
        ax.bar(range(len(m["level_width"])), m["level_width"], color="#4c78a8")
        ax.set_xlabel("ниво (дълбочина)")
        ax.set_ylabel("задачи на нивото")
        fig.tight_layout()
        fig.savefig(os.path.join(out_dir, "levels.png"))
        plt.close(fig)
        figures.append({"file": "levels.png", "title": "Ширина по нива"})
    reports = {}
    for lang in ["cpp", "java"]:
        path = os.path.join(out_dir, f"report_{lang}.txt")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                reports[lang] = f.read()
    checks = {"rows": len(rows), "incorrect": sum(1 for r in rows if r["correct"] != "1"),
              "checksums": sorted({r["checksum"] for r in rows if r["checksum"] != "timeout"}),
              "timeouts": count_timeouts(os.path.join(out_dir, "raw.csv")),
              "reports_identical": (reports.get("cpp") == reports.get("java")) if len(reports) == 2 else None}
    summary = {"table": table, "figures": figures, "metrics": m and {k: m[k] for k in
                                                                   ["nodes", "edges", "T1", "Tinf", "average_parallelism",
                                                                    "max_width", "critical_path"]},
               "checks": checks, "settings": settings, "report": reports.get("cpp") or reports.get("java")}
    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    return summary


def count_timeouts(path):
    if not os.path.exists(path):
        return 0
    with open(path) as f:
        return sum(1 for r in csv.DictReader(f) if r["checksum"] == "timeout")


def graph_image(graph_csv, m, out_base):
    if not shutil.which("dot"):
        return False
    critical = m["critical_path"]
    crit_set = set(critical)
    crit_edges = set(zip(critical, critical[1:]))
    with open(graph_csv) as f:
        nodes = list(csv.DictReader(f))
    if len(nodes) > 150:
        return False
    names = {r["id"]: r["name"] for r in nodes}
    direction = "LR" if len(m.get("level_width", [])) > 14 else "TB"
    lines = ["digraph G {", f"  rankdir={direction}; nodesep=0.12; ranksep=0.35;",
             '  node [shape=box, style="rounded,filled", fillcolor="#eef3fa", fontname="DejaVu Sans", fontsize=9, height=0.3];',
             '  edge [color="#9aa7b8", arrowsize=0.5];']
    for r in nodes:
        attrs = f'label="{r["name"]}\\nw={r["weight"]}"'
        if r["name"] in crit_set:
            attrs += ', fillcolor="#f6c6c0", color="#c0392b", penwidth=1.6'
        lines.append(f'  n{r["id"]} [{attrs}];')
    for r in nodes:
        for d in filter(None, r["deps"].split(";")):
            style = ' [color="#c0392b", penwidth=1.8]' if (names[d], r["name"]) in crit_edges else ""
            lines.append(f"  n{d} -> n{r['id']}{style};")
    lines.append("}")
    with open(out_base + ".dot", "w") as f:
        f.write("\n".join(lines) + "\n")
    subprocess.run(["dot", "-Tpng", "-Gdpi=100", out_base + ".dot", "-o", out_base + ".png"], check=False)
    return os.path.exists(out_base + ".png")


def tests_job(_):
    suites = []
    JOB.step = "C++ тестове"
    if os.path.exists(CPP_TESTS):
        try:
            _, out = run_command([CPP_TESTS], allowed=(0, 1))
            match = re.search(r"(\d+)/(\d+) checks passed", out)
            passed, total = (int(match.group(1)), int(match.group(2))) if match else (0, 0)
            failures = [l[6:] for l in out.splitlines() if l.startswith("FAIL: ")]
            suites.append({"name": "C++ модулни тестове", "passed": passed, "total": total, "ok": total > 0 and passed == total,
                           "details": failures[:20] or [f"{passed} проверки: анализатор, невалидни графове, "
                                                       "еквивалентност на изпълнителите при 1/2/4/8 нишки, общ контролен резултат, мрежови операции"]})
        except RuntimeError as e:
            suites.append({"name": "C++ модулни тестове", "ok": False, "passed": 0, "total": 0, "details": [str(e)]})
    else:
        suites.append({"name": "C++ модулни тестове", "ok": False, "passed": 0, "total": 0, "details": ["не е изградено"]})
    JOB.step = "невалидни графове"
    if os.path.exists(CPP):
        details, good = [], 0
        invalid = sorted(glob.glob("data/graphs/test/invalid_*.csv"))
        for g in invalid:
            code, out = run_command([CPP, "--graph", g, "--repeats", "1", "--warmup", "0"], allowed=(0, 1, 2, 3))
            ok = code == 3
            good += ok
            details.append(f"{'✓' if ok else '✗'} {os.path.basename(g)}: {out.strip().splitlines()[-1] if out.strip() else ''}")
        suites.append({"name": "Невалидни графове се отхвърлят", "passed": good, "total": len(invalid), "ok": good == len(invalid),
                       "details": details})
    JOB.step = "C++ ↔ Java"
    if os.path.exists(CPP) and os.path.exists(JAR):
        details, good, total = [], 0, 0
        for g in ["data/graphs/test/diamond.csv", "data/graphs/test/layers.csv", "data/graphs/abstract_A.csv",
                  "data/graphs/abstract_B.csv"]:
            _, c_out = run_command([CPP, "--graph", g, "--executor", "omp", "--threads", "2", "--repeats", "2", "--warmup", "0"])
            _, j_out = run_command(java_cmd("abstract") + ["--graph", g, "--executor", "future", "--threads", "2", "--repeats", "2",
                                                           "--warmup", "0"])
            c_sum = re.search(r"checksum=(\w+)", c_out)
            j_sum = re.search(r"checksum=(\w+)", j_out)
            ok = bool(c_sum and j_sum and c_sum.group(1) == j_sum.group(1))
            good += ok
            total += 1
            details.append(f"{'✓' if ok else '✗'} {os.path.basename(g)}: C++ {c_sum and c_sum.group(1)} / Java {j_sum and j_sum.group(1)}")
        suites.append({"name": "Еднакъв резултат в C++ и Java", "passed": good, "total": total, "ok": good == total,
                       "details": details})
    JOB.step = "Java тестове"
    if shutil.which("mvn"):
        try:
            code, out = run_command(["mvn", "-B", "-f", "java/pom.xml", "test"], allowed=(0, 1))
            runs = re.findall(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)\s*$", out, re.M)
            if runs:
                total, failures, errors, _ = map(int, runs[-1])
                suites.append({"name": "Java JUnit тестове", "passed": total - failures - errors, "total": total,
                               "ok": code == 0 and failures + errors == 0,
                               "details": ["изпълнители (future, ForkJoin, блокиращ, собствен FIFO/приоритет) при 1/2/4/8 нишки, "
                                           "анализатор, невалидни графове, общ контролен резултат, политики при повреда, мрежови операции"]})
            elif re.search(r"Could not resolve|PluginResolutionException|UnknownHost|Could not transfer", out):
                suites.append({"name": "Java JUnit тестове", "ok": None, "passed": 0, "total": 0,
                               "details": ["Maven няма достъп до Maven Central, за да изтегли JUnit. При първото пускане е нужен интернет."]})
            else:
                suites.append({"name": "Java JUnit тестове", "ok": False, "passed": 0, "total": 0,
                               "details": ["Maven не успя: " + (out.strip().splitlines()[-1] if out.strip() else "")]})
        except RuntimeError as e:
            suites.append({"name": "Java JUnit тестове", "ok": False, "passed": 0, "total": 0, "details": [str(e)]})
    else:
        suites.append({"name": "Java JUnit тестове", "ok": None, "passed": 0, "total": 0,
                       "details": ["Maven не е инсталиран, тестовете на Java са пропуснати"]})
    return {"status": "ok", "suites": suites}


def build_java_without_maven():
    classes = os.path.join("java", "target", "classes")
    sources = glob.glob("java/src/main/java/**/*.java", recursive=True)
    run_command(["javac", "-encoding", "UTF-8", "--release", "17", "-d", classes] + sources)
    run_command(["jar", "--create", "--file", JAR, "--main-class", "bg.tu.dag.cli.Main", "-C", classes, "."])


def build_java():
    if shutil.which("mvn"):
        run_command(["mvn", "-B", "-q", "-f", "java/pom.xml", "-DskipTests", "package"])
    elif shutil.which("javac"):
        JOB.write("Maven не е намерен: изграждам Java директно с javac")
        build_java_without_maven()
    else:
        JOB.write("Нито Maven, нито javac са намерени: Java не е изградена")


def build_job(_):
    # Java first: it needs nothing from C++, so a broken C++ toolchain still leaves something to demo
    JOB.step = "Java"
    build_java()
    JOB.step = "C++ (CMake)"
    if shutil.which("cmake"):
        run_command(["cmake", "-S", "cpp", "-B", os.path.join("cpp", "build"), "-DCMAKE_BUILD_TYPE=Release"])
        run_command(["cmake", "--build", os.path.join("cpp", "build"), "-j"])
    else:
        JOB.write("CMake не е намерен: C++ не е изградена")
    return {"status": "ok", "tools": tool_status()}


def traffic_job(p):
    JOB.step = "генериране на 5G трафик"
    run_command([sys.executable, "tools/gen_traffic.py", "--records", str(int(p.get("records", 4000000)))])
    return {"status": "ok", "tools": tool_status()}


def full_job(p):
    threads = ",".join(str(int(t)) for t in p["threads"])
    JOB.step = "пълно изследване (run_experiments.py)"
    run_command([sys.executable, "scripts/run_experiments.py", "--threads", threads])
    JOB.step = "графики (plot.py)"
    run_command([sys.executable, "scripts/plot.py"])
    return {"status": "ok", "full": True}


def list_runs():
    runs = []
    for d in sorted(glob.glob(os.path.join(GUI_RUNS, "*")), reverse=True):
        summary_path = os.path.join(d, "summary.json")
        if not os.path.exists(summary_path):
            continue
        with open(summary_path, encoding="utf-8") as f:
            s = json.load(f)
        best = max((r["speedup"] for r in s["table"] if r.get("speedup")), default=None)
        runs.append({"id": os.path.basename(d), "graph": s["settings"]["name"], "threads": s["settings"]["threads"],
                     "started": s["settings"]["started"], "best_speedup": best, "ok": s["checks"]["incorrect"] == 0})
    return runs


def full_results():
    figures = [{"file": os.path.relpath(f, ROOT).replace("\\", "/"), "title": os.path.basename(f)}
               for f in sorted(glob.glob("results/figures/*.png")) + sorted(glob.glob("docs/graphs/*.png"))]
    tables = {}
    for f in sorted(glob.glob("results/tables/*.md")):
        with open(f, encoding="utf-8") as h:
            tables[os.path.basename(f)] = h.read()
    meta = None
    if os.path.exists("results/raw/metadata.json"):
        with open("results/raw/metadata.json", encoding="utf-8") as h:
            meta = json.load(h)
    return {"figures": figures, "tables": tables, "metadata": meta}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path):
        types = {".png": "image/png", ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "application/javascript",
                 ".txt": "text/plain; charset=utf-8", ".csv": "text/csv; charset=utf-8", ".json": "application/json",
                 ".svg": "image/svg+xml", ".pdf": "application/pdf"}
        with open(path, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", types.get(os.path.splitext(path)[1], "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        if url.path in ("/", "/index.html"):
            return self.send_file(os.path.join(STATIC, "index.html"))
        if url.path == "/api/options":
            return self.send_json({"graphs": list_graphs(), "tools": tool_status(), "cpp_variants":
                                   {k: v[2] for k, v in CPP_VARIANTS.items()},
                                   "java_variants": {k: v[2] for k, v in JAVA_VARIANTS.items()}})
        if url.path == "/api/status":
            return self.send_json(JOB.snapshot(int(q.get("since", ["0"])[0])))
        if url.path == "/api/runs":
            return self.send_json(list_runs())
        if url.path.startswith("/api/run/"):
            run_id = os.path.basename(unquote(url.path[len("/api/run/"):]))
            path = os.path.join(GUI_RUNS, run_id, "summary.json")
            if not os.path.exists(path):
                return self.send_json({"error": "няма такова пускане"}, 404)
            with open(path, encoding="utf-8") as f:
                return self.send_json(json.load(f))
        if url.path == "/api/full":
            return self.send_json(full_results())
        if url.path.startswith("/files/"):
            rel = unquote(url.path[len("/files/"):])
            full = os.path.realpath(os.path.join(ROOT, rel))
            allowed = [os.path.realpath(os.path.join(ROOT, d)) for d in ("results", "docs")]
            if any(full.startswith(a + os.sep) for a in allowed) and os.path.isfile(full):
                return self.send_file(full)
            return self.send_json({"error": "няма такъв файл"}, 404)
        self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        url = urlparse(self.path)
        # other sites cannot send this header without a CORS preflight, which this server never answers
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self.send_json({"error": "очаква се application/json"}, 415)
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")
        jobs = {"/api/experiment": ("experiment", "Експеримент", experiment_job),
                "/api/tests": ("tests", "Тестове", tests_job),
                "/api/build": ("build", "Изграждане", build_job),
                "/api/traffic": ("traffic", "Генериране на трафик", traffic_job),
                "/api/full": ("full", "Пълно изследване", full_job)}
        if url.path == "/api/stop":
            stop_job()
            return self.send_json({"ok": True})
        if url.path in jobs:
            kind, title, target = jobs[url.path]
            if kind in ("experiment", "full") and not payload.get("threads"):
                return self.send_json({"ok": False, "error": "избери поне един брой нишки"}, 400)
            if kind == "experiment" and not payload.get("cpp") and not payload.get("java"):
                return self.send_json({"ok": False, "error": "избери поне един изпълнител"}, 400)
            started = start_job(kind, title, target, payload)
            return self.send_json({"ok": started, "error": None if started else "вече се изпълнява друга задача"},
                                  200 if started else 409)
        self.send_json({"error": "not found"}, 404)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--build-java", action="store_true", help="build java/target/graph-exec.jar and exit (used by start.bat)")
    a = ap.parse_args()
    if a.build_java:
        try:
            build_java()
        finally:
            print("\n".join(JOB.log))
        return
    os.makedirs(GUI_RUNS, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    url = f"http://127.0.0.1:{a.port}/"
    print(f"Интерфейсът работи на {url}  (Ctrl+C за изход)")
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        stop_job()
        print("Изход.")


if __name__ == "__main__":
    main()
