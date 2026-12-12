import csv
import glob
import json
import os
import statistics
import subprocess
from collections import defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

RAW = "results/raw"
FIG = "results/figures"
TAB = "results/tables"
GRAPHS = ["abstract_A", "abstract_B", "network_A", "network_B"]
COLORS = {"cpp": "#1f5fa8", "java": "#d9822b", "bound": "#5b8c3a", "ideal": "#888888"}
TITLES = {"abstract_A": "абстрактен граф A (широк)", "abstract_B": "абстрактен граф Б (дълъг)",
          "network_A": "мрежов граф A (8 блока)", "network_B": "мрежов граф Б (2 блока)"}

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.grid": True, "grid.alpha": 0.3,
                     "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 150})


def load(path):
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return [r for r in csv.DictReader(f) if r["warmup"] == "0" and r["time_ns"] not in ("-1", "")]


def summarize(rows):
    groups = defaultdict(list)
    for r in rows:
        key = (r["lang"], r["mode"], r["graph"], r["executor"], int(r["threads"]), r["priority"], r["label"])
        groups[key].append(int(r["time_ns"]) / 1e6)
    out = {}
    for key, v in groups.items():
        out[key] = {"n": len(v), "mean": statistics.mean(v), "median": statistics.median(v),
                    "std": statistics.stdev(v) if len(v) > 1 else 0.0, "min": min(v), "max": max(v)}
    return out


def metrics(name):
    path = f"{TAB}/metrics_{name}.json"
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def bound(m, p):
    return m["T1"] / max(m["T1"] / p, m["Tinf"])


def write_table(path, header, rows):
    with open(path + ".csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    with open(path + ".md", "w") as f:
        f.write("| " + " | ".join(header) + " |\n|" + "|".join("---" for _ in header) + "|\n")
        for r in rows:
            f.write("| " + " | ".join(str(x) for x in r) + " |\n")


def main_tables_and_plots():
    s = summarize(load(f"{RAW}/main.csv"))
    if not s:
        return
    threads = sorted({k[4] for k in s if k[3] != "seq"})
    rows = []
    for g in GRAPHS:
        m = metrics(g)
        for lang, ex in [("cpp", "omp"), ("java", "future")]:
            seq = s.get((lang, g.split("_")[0], g, "seq", 1, "0", ""))
            if not seq:
                continue
            rows.append([g, lang, "seq", 1, f"{seq['median']:.1f}", f"{seq['mean']:.1f}", f"{seq['std']:.1f}",
                         f"{seq['min']:.1f}", "1.00", "1.00", "-"])
            for p in threads:
                par = s.get((lang, g.split("_")[0], g, ex, p, "0", ""))
                if not par:
                    continue
                sp = seq["median"] / par["median"]
                rows.append([g, lang, ex, p, f"{par['median']:.1f}", f"{par['mean']:.1f}", f"{par['std']:.1f}",
                             f"{par['min']:.1f}", f"{sp:.2f}", f"{sp / p:.2f}", f"{bound(m, p):.2f}" if m else "-"])
    write_table(f"{TAB}/main_results", ["граф", "език", "изпълнител", "нишки", "медиана ms", "средно ms", "ст. откл. ms",
                                         "мин ms", "ускорение", "ефективност", "теор. граница"], rows)
    fig, axes = plt.subplots(2, 4, figsize=(13, 6))
    for col, g in enumerate(GRAPHS):
        m = metrics(g)
        for lang, ex in [("cpp", "omp"), ("java", "future")]:
            seq = s.get((lang, g.split("_")[0], g, "seq", 1, "0", ""))
            pts = [(p, s[(lang, g.split("_")[0], g, ex, p, "0", "")]) for p in threads
                   if (lang, g.split("_")[0], g, ex, p, "0", "") in s]
            if not seq or not pts:
                continue
            xs = [p for p, _ in pts]
            axes[0][col].errorbar(xs, [v["median"] for _, v in pts], yerr=[v["std"] for _, v in pts], marker="o",
                                  color=COLORS[lang], label=f"{'C++ OpenMP' if lang == 'cpp' else 'Java CompletableFuture'}",
                                  capsize=3)
            axes[0][col].axhline(seq["median"], color=COLORS[lang], ls=":", lw=1)
            axes[1][col].plot(xs, [seq["median"] / v["median"] for _, v in pts], marker="o", color=COLORS[lang],
                              label="C++" if lang == "cpp" else "Java")
        axes[1][col].plot(threads, threads, color=COLORS["ideal"], ls="--", lw=1, label="идеално")
        if m:
            axes[1][col].plot(threads, [bound(m, p) for p in threads], color=COLORS["bound"], ls="-.", lw=1.2,
                              label="T1/max(T1/p, T∞)")
        axes[0][col].set_title(TITLES[g], fontsize=9)
        axes[0][col].set_xticks(threads)
        axes[1][col].set_xticks(threads)
        axes[1][col].set_xlabel("брой нишки p")
    axes[0][0].set_ylabel("време, ms (медиана ± σ)")
    axes[1][0].set_ylabel("ускорение S(p)")
    axes[0][0].legend(fontsize=7)
    axes[1][0].legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(f"{FIG}/main_time_speedup.png")
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(6.5, 3.4))
    for g, ls in zip(GRAPHS, ["-", "--", "-", "--"]):
        for lang, ex in [("cpp", "omp"), ("java", "future")]:
            seq = s.get((lang, g.split("_")[0], g, "seq", 1, "0", ""))
            pts = [(p, s[(lang, g.split("_")[0], g, ex, p, "0", "")]) for p in threads
                   if (lang, g.split("_")[0], g, ex, p, "0", "") in s]
            if seq and pts:
                ax.plot([p for p, _ in pts], [seq["median"] / v["median"] / p for p, v in pts], ls=ls, marker="o" if "A" in g else "s",
                        color=COLORS[lang], alpha=1 if g.startswith("network") else 0.55, label=f"{lang} {g}")
    ax.set_xlabel("брой нишки p")
    ax.set_ylabel("ефективност E(p) = S(p)/p")
    ax.set_xticks(threads)
    ax.set_ylim(0, 1.1)
    ax.legend(fontsize=6, ncol=2)
    fig.tight_layout()
    fig.savefig(f"{FIG}/efficiency.png")
    plt.close(fig)


def scheduler_plots():
    rows = load(f"{RAW}/schedulers.csv") + load(f"{RAW}/main.csv")
    s = summarize(rows)
    if not s:
        return
    seq = {(k[0], k[2]): v["median"] for k, v in s.items() if k[3] == "seq" and k[6] == ""}
    variants = [("cpp", "omp", "0", "OpenMP depend(iterator)"), ("cpp", "omp-join", "0", "OpenMP join-задачи"),
                ("cpp", "omp", "1", "OpenMP + priority"), ("java", "future", "0", "CF + FixedThreadPool"),
                ("java", "future-fj", "0", "CF + ForkJoinPool"), ("java", "future-blocking", "0", "CF блокиращ join()"),
                ("java", "custom-fifo", "0", "собствен FIFO"), ("java", "custom-priority", "1", "собствен приоритет")]
    threads = sorted({k[4] for k in s if k[3] != "seq"})
    cores = json.load(open(f"{RAW}/metadata.json")).get("logical_cpus", max(threads)) if os.path.exists(f"{RAW}/metadata.json") else max(threads)
    p = max([t for t in threads if t <= cores] or threads)
    table = []
    fig, axes = plt.subplots(1, 4, figsize=(13, 3.6), sharey=False)
    for col, g in enumerate(GRAPHS):
        names, values, colors = [], [], []
        for lang, ex, pr, title in variants:
            v = s.get((lang, g.split("_")[0], g, ex, p, pr, ""))
            if not v or (lang, g) not in seq:
                continue
            sp = seq[(lang, g)] / v["median"]
            names.append(title)
            values.append(sp)
            colors.append(COLORS[lang])
            table.append([g, title, p, f"{v['median']:.1f}", f"{v['std']:.1f}", f"{sp:.2f}"])
        axes[col].barh(range(len(values)), values, color=colors)
        axes[col].set_yticks(range(len(values)))
        axes[col].set_yticklabels(names if col == 0 else [""] * len(names), fontsize=7)
        axes[col].invert_yaxis()
        axes[col].set_title(TITLES[g], fontsize=9)
        axes[col].set_xlabel(f"ускорение при p={p}")
        m = metrics(g)
        if m:
            axes[col].axvline(bound(m, p), color=COLORS["bound"], ls="-.", lw=1)
    fig.tight_layout()
    fig.savefig(f"{FIG}/schedulers.png")
    plt.close(fig)
    write_table(f"{TAB}/schedulers", ["граф", "вариант", "нишки", "медиана ms", "ст. откл. ms", "ускорение"], table)
    t2 = []
    for g in GRAPHS:
        for lang, ex, pr, title in variants:
            for q in threads:
                v = s.get((lang, g.split("_")[0], g, ex, q, pr, ""))
                if v and (lang, g) in seq:
                    t2.append([g, title, q, f"{v['median']:.1f}", f"{seq[(lang, g)] / v['median']:.2f}"])
    write_table(f"{TAB}/schedulers_all_threads", ["граф", "вариант", "нишки", "медиана ms", "ускорение"], t2)


def blocks_plot():
    s = summarize(load(f"{RAW}/blocks.csv"))
    if not s:
        return
    table = []
    fig, ax = plt.subplots(figsize=(6, 3.2))
    for lang, ex in [("cpp", "omp"), ("java", "future")]:
        xs, ys, bs = [], [], []
        for k in [1, 2, 4, 8, 16]:
            label = f"blocks={k}"
            seq = s.get((lang, "network", f"network_blocks_{k}", "seq", 1, "0", label))
            par = [v for key, v in s.items() if key[0] == lang and key[3] == ex and key[6] == label]
            if seq and par:
                p = [key[4] for key in s if key[0] == lang and key[3] == ex and key[6] == label][0]
                g = f"data/graphs/blocks/network_blocks_{k}.csv"
                xs.append(k)
                ys.append(seq["median"] / par[0]["median"])
                table.append([k, lang, p, f"{seq['median']:.1f}", f"{par[0]['median']:.1f}", f"{ys[-1]:.2f}"])
        ax.plot(xs, ys, marker="o", color=COLORS[lang], label="C++" if lang == "cpp" else "Java")
    ax.set_xscale("log", base=2)
    ax.set_xticks([1, 2, 4, 8, 16])
    ax.set_xticklabels(["1", "2", "4", "8", "16"])
    ax.set_xlabel("брой блокове на входа")
    ax.set_ylabel("ускорение спрямо seq")
    ax.legend()
    fig.tight_layout()
    fig.savefig(f"{FIG}/blocks.png")
    plt.close(fig)
    write_table(f"{TAB}/blocks", ["блокове", "език", "нишки", "seq медиана ms", "par медиана ms", "ускорение"], table)


def granularity_plot():
    s = summarize(load(f"{RAW}/granularity.csv"))
    if not s:
        return
    table = []
    fig, ax = plt.subplots(figsize=(6, 3.2))
    for g, ls in [("abstract_A", "-"), ("abstract_B", "--")]:
        for lang, ex in [("cpp", "omp"), ("java", "future")]:
            pts = []
            for key, par in s.items():
                if key[0] != lang or key[2] != g or key[3] != ex:
                    continue
                seq = s.get((lang, "abstract", g, "seq", 1, "0", key[6]))
                if not seq:
                    continue
                k = int(key[6].split("=")[1])
                n = 74
                avg_task_us = seq["median"] * 1000 / n
                pts.append((avg_task_us, seq["median"] / par["median"] / key[4]))
                table.append([g, lang, k, f"{avg_task_us:.1f}", f"{seq['median']:.3f}", f"{par['median']:.3f}",
                              f"{seq['median'] / par['median']:.2f}"])
            pts.sort()
            if pts:
                ax.plot([x for x, _ in pts], [y for _, y in pts], ls=ls, marker="o", color=COLORS[lang],
                        label=f"{'C++' if lang == 'cpp' else 'Java'} {g[-1]}")
    ax.set_xscale("log")
    ax.set_xlabel("средна продължителност на задача, µs")
    ax.set_ylabel("ефективност")
    ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(f"{FIG}/granularity.png")
    plt.close(fig)
    table.sort(key=lambda r: (r[0], r[1], r[2]))
    write_table(f"{TAB}/granularity", ["граф", "език", "K", "ср. задача µs", "seq ms", "par ms", "ускорение"], table)


def kind_of(name):
    for k in ["READ", "PREPROC", "PROTO", "VOL", "GTPU", "SESSION", "FLOW"]:
        if name.startswith(k):
            return k + ("_ALL" if name.endswith("_ALL") else "")
    return "OTHER"


KIND_COLORS = {"READ": "#4c78a8", "PREPROC": "#72b7b2", "PROTO": "#54a24b", "VOL": "#eeca3b", "GTPU": "#b279a2",
               "SESSION": "#ff9da6", "FLOW": "#f58518", "OTHER": "#9d755d"}


def gantt(path, out, title, critical):
    with open(path) as f:
        rows = [r for r in csv.DictReader(f) if r["status"] == "1"]
    if not rows:
        return
    fig, ax = plt.subplots(figsize=(9, 2.2 + 0.25 * len({r["thread"] for r in rows})))
    for r in rows:
        start, end = int(r["start_ns"]) / 1e6, int(r["end_ns"]) / 1e6
        k = kind_of(r["name"])
        color = KIND_COLORS.get(k.replace("_ALL", ""), KIND_COLORS["OTHER"]) if r["graph"].startswith("network") else "#4c78a8"
        ax.barh(int(r["thread"]), end - start, left=start, color=color, alpha=0.6 if k.endswith("_ALL") else 0.95,
                edgecolor="#c0392b" if r["name"] in critical else "white", linewidth=1.6 if r["name"] in critical else 0.4)
    ax.set_xlabel("време от началото на изпълнението, ms")
    ax.set_ylabel("нишка")
    ax.set_yticks(sorted({int(r["thread"]) for r in rows}))
    ax.set_title(title, fontsize=9)
    ax.invert_yaxis()
    if rows[0]["graph"].startswith("network"):
        handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in KIND_COLORS.values()]
        ax.legend(handles, KIND_COLORS.keys(), fontsize=6, ncol=8, loc="upper center", bbox_to_anchor=(0.5, -0.35))
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)


def timelines():
    for g in GRAPHS:
        m = metrics(g)
        critical = set(m["critical_path"]) if m else set()
        for lang in ["cpp", "java"]:
            path = f"{RAW}/timeline_{lang}_{g}.csv"
            if os.path.exists(path):
                gantt(path, f"{FIG}/timeline_{lang}_{g}.png",
                      f"{'C++ OpenMP' if lang == 'cpp' else 'Java CompletableFuture'}: {TITLES[g]} (червена рамка = критичен път)",
                      critical)
    for policy in ["fail-fast", "continue"]:
        for lang in ["cpp", "java"]:
            path = f"{RAW}/failure_timeline_{lang}_{policy}.csv"
            if os.path.exists(path):
                with open(path) as f:
                    rows = list(csv.DictReader(f))
                counts = defaultdict(int)
                for r in rows:
                    counts[r["status"]] += 1
                with open(f"{TAB}/failure_{lang}_{policy}.txt", "w") as f:
                    f.write(f"done={counts['1']} failed={counts['2']} cancelled={counts['3']}\n")


def levels_plot():
    fig, axes = plt.subplots(1, 4, figsize=(13, 2.8))
    rows = []
    for col, g in enumerate(GRAPHS):
        m = metrics(g)
        if not m:
            continue
        axes[col].bar(range(len(m["level_width"])), m["level_width"], color="#4c78a8")
        axes[col].set_title(TITLES[g], fontsize=9)
        axes[col].set_xlabel("ниво (дълбочина)")
        rows.append([g, m["nodes"], m["edges"], m["max_in_degree"], m["max_out_degree"], m["T1"], m["Tinf"],
                     f"{m['average_parallelism']:.2f}", m["max_width"], len(m["level_width"]),
                     " → ".join(m["critical_path"]) if len(m["critical_path"]) <= 12 else
                     " → ".join(m["critical_path"][:5]) + " → … → " + " → ".join(m["critical_path"][-4:])])
    axes[0].set_ylabel("брой задачи на нивото")
    fig.tight_layout()
    fig.savefig(f"{FIG}/level_profile.png")
    plt.close(fig)
    write_table(f"{TAB}/graph_metrics", ["граф", "възли", "ребра", "макс. вх. степен", "макс. изх. степен", "T1", "T∞",
                                          "T1/T∞", "макс. ширина", "нива", "критичен път"], rows)
    bounds = []
    for g in GRAPHS:
        m = metrics(g)
        if m:
            bounds.append([g] + [f"{float(m['bound_by_threads'][str(p)]['speedup_upper']):.2f}" for p in [1, 2, 4, 8, 16]])
    write_table(f"{TAB}/theoretical_bounds", ["граф", "p=1", "p=2", "p=4", "p=8", "p=16"], bounds)


def dot_images():
    os.makedirs("docs/graphs", exist_ok=True)
    for g in GRAPHS:
        m = metrics(g)
        if not m:
            continue
        critical = m["critical_path"]
        crit_set = set(critical)
        crit_edges = set(zip(critical, critical[1:]))
        with open(f"data/graphs/{g}.csv") as f:
            nodes = list(csv.DictReader(f))
        names = {r["id"]: r["name"] for r in nodes}
        lines = ["digraph G {", f"  rankdir={'LR' if g == 'abstract_B' else 'TB'}; nodesep=0.12; ranksep=0.35;",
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
        dot = f"docs/graphs/{g}.dot"
        with open(dot, "w") as f:
            f.write("\n".join(lines) + "\n")
        subprocess.run(["dot", "-Tpng", "-Gdpi=110", dot, "-o", f"docs/graphs/{g}.png"], check=False)
        subprocess.run(["dot", "-Tsvg", dot, "-o", f"docs/graphs/{g}.svg"], check=False)


def read_graph(name):
    with open(f"data/graphs/{name}.csv") as f:
        rows = list(csv.DictReader(f))
    w = [int(r["weight"]) for r in rows]
    deps = [[int(x) for x in r["deps"].split(";") if x] for r in rows]
    return w, deps


def simulate(w, deps, p, priority=None):
    import heapq
    n = len(w)
    succ = [[] for _ in range(n)]
    for i, ds in enumerate(deps):
        for d in ds:
            succ[d].append(i)
    remaining = [len(ds) for ds in deps]
    order = 0
    ready = []

    def push(i):
        nonlocal order
        key = (-priority[i], i) if priority else (order, i)
        order += 1
        heapq.heappush(ready, (key, i))

    for i in range(n):
        if remaining[i] == 0:
            push(i)
    running = []
    t = 0
    free = p
    done = 0
    while done < n:
        while free > 0 and ready:
            _, i = heapq.heappop(ready)
            heapq.heappush(running, (t + w[i], i))
            free -= 1
        t, i = heapq.heappop(running)
        free += 1
        done += 1
        for s2 in succ[i]:
            remaining[s2] -= 1
            if remaining[s2] == 0:
                push(s2)
    return t


def simulation_plot():
    ps = [1, 2, 3, 4, 6, 8, 12, 16]
    s = summarize(load(f"{RAW}/main.csv"))
    table = []
    fig, axes = plt.subplots(1, 4, figsize=(13, 3.2))
    for col, g in enumerate(GRAPHS):
        w, deps = read_graph(g)
        m = metrics(g)
        bottom = [0] * len(w)
        succ = [[] for _ in w]
        for i, ds in enumerate(deps):
            for d in ds:
                succ[d].append(i)
        for i in reversed(range(len(w))):
            bottom[i] = w[i] + max((bottom[x] for x in succ[i]), default=0)
        t1 = sum(w)
        fifo = [t1 / simulate(w, deps, p) for p in ps]
        prio = [t1 / simulate(w, deps, p, bottom) for p in ps]
        table.append([g] + [f"{a:.2f} / {b:.2f}" for a, b in zip(fifo, prio)])
        axes[col].plot(ps, ps, color=COLORS["ideal"], ls="--", lw=1, label="идеално")
        if m:
            axes[col].plot(ps, [bound(m, p) for p in ps], color=COLORS["bound"], ls="-.", lw=1.2, label="T1/max(T1/p, T∞)")
        axes[col].plot(ps, fifo, marker=".", color="#555555", label="симулация FIFO")
        axes[col].plot(ps, prio, marker=".", color="#9b59b6", ls=":", label="симулация приоритет")
        for lang, ex in [("cpp", "omp"), ("java", "future")]:
            seq = s.get((lang, g.split("_")[0], g, "seq", 1, "0", ""))
            pts = [(q, v) for (l2, _, g2, e2, q, pr, lb), v in s.items() if l2 == lang and g2 == g and e2 == ex and lb == ""]
            if seq and pts:
                pts.sort()
                axes[col].scatter([q for q, _ in pts], [seq["median"] / v["median"] for _, v in pts], color=COLORS[lang], zorder=5,
                                  s=18, label=f"измерено {'C++' if lang == 'cpp' else 'Java'}")
        axes[col].set_title(TITLES[g], fontsize=9)
        axes[col].set_xlabel("брой нишки p")
        axes[col].set_ylim(0, 9)
    axes[0].set_ylabel("ускорение")
    axes[0].legend(fontsize=6)
    fig.tight_layout()
    fig.savefig(f"{FIG}/simulation.png")
    plt.close(fig)
    write_table(f"{TAB}/simulation", ["граф"] + [f"p={p} FIFO / приор." for p in ps], table)


def main():
    os.makedirs(FIG, exist_ok=True)
    os.makedirs(TAB, exist_ok=True)
    levels_plot()
    dot_images()
    main_tables_and_plots()
    scheduler_plots()
    blocks_plot()
    granularity_plot()
    simulation_plot()
    timelines()
    print("figures:", len(glob.glob(f"{FIG}/*.png")), "tables:", len(glob.glob(f"{TAB}/*.md")))


if __name__ == "__main__":
    main()
