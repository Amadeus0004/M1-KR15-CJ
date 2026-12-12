import csv
import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAB = os.path.join(ROOT, "results", "tables")


def rows(name):
    with open(os.path.join(TAB, name + ".csv"), encoding="utf-8") as f:
        return list(csv.reader(f))


def md(header, body):
    out = "| " + " | ".join(header) + " |\n|" + "|".join("---" for _ in header) + "|\n"
    for r in body:
        out += "| " + " | ".join(r) + " |\n"
    return out


def number(x):
    return x.replace(".", ",") if x.replace(".", "").replace("-", "").isdigit() else x


def select(name, columns, header=None):
    data = rows(name)
    idx = [data[0].index(c) for c in columns]
    body = [[number(r[i]) for i in idx] for r in data[1:]]
    return md(header or columns, body)


def metadata_table():
    with open(os.path.join(ROOT, "results", "raw", "metadata.json"), encoding="utf-8") as f:
        m = json.load(f)
    items = [("Процесор", m["cpu"]), ("Логически ядра / физически ядра", f"{m['logical_cpus']} / {m['physical_cores']}"),
             ("Памет", m["memory"]), ("ОС", m["os"]), ("Компилатор", m["gcc"]), ("OpenMP", m["openmp"].replace("#define ", "")),
             ("Флагове C++", m["cxx_flags"]), ("JDK", m["java"]), ("Флагове JVM", m["jvm_flags"]),
             ("Дата на измерването (UTC)", m["date_utc"])]
    return md(["Параметър", "Стойност"], [[a, b.replace("|", "/")] for a, b in items])


def failure_counts(lang, policy):
    with open(os.path.join(TAB, f"failure_{lang}_{policy}.txt")) as f:
        parts = dict(x.split("=") for x in f.read().split())
    return parts["done"], parts["cancelled"]


def main():
    text = ""
    for part in ["part1.md", "part_graphs.md", "part2.md", "part3.md", "part4.md"]:
        with open(os.path.join(ROOT, "docs", part), encoding="utf-8") as f:
            text += f.read()
    graph_cols = ["граф", "възли", "ребра", "макс. вх. степен", "макс. изх. степен", "T1", "T∞", "T1/T∞", "макс. ширина", "нива"]
    ff_done, ff_cancel = failure_counts("cpp", "fail-fast")
    co_done, co_cancel = failure_counts("cpp", "continue")
    replacements = {
        "METADATA_TABLE": metadata_table(),
        "GRAPH_METRICS_TABLE": select("graph_metrics", graph_cols,
                                      ["граф", "възли", "ребра", "макс. вх.", "макс. изх.", "T1", "T∞", "T1/T∞", "макс. ширина", "нива"]),
        "BOUNDS_TABLE": select("theoretical_bounds", ["граф", "p=1", "p=2", "p=4", "p=8", "p=16"]),
        "MAIN_TABLE": select("main_results", ["граф", "език", "изпълнител", "нишки", "медиана ms", "ст. откл. ms", "мин ms",
                                              "ускорение", "ефективност", "теор. граница"],
                             ["граф", "език", "изпълнител", "p", "медиана ms", "σ ms", "мин ms", "S", "E", "граница"]),
        "SIM_TABLE": select("simulation", rows("simulation")[0]),
        "SCHED_TABLE": select("schedulers", ["граф", "вариант", "медиана ms", "ст. откл. ms", "ускорение"],
                              ["граф", "вариант", "медиана ms", "σ ms", "S"]),
        "GRAN_TABLE": select("granularity", ["граф", "език", "K", "ср. задача µs", "seq ms", "par ms", "ускорение"],
                             ["граф", "език", "K", "задача µs", "seq ms", "par ms", "S"]),
        "BLOCKS_TABLE": select("blocks", ["блокове", "език", "seq медиана ms", "par медиана ms", "ускорение"],
                               ["блокове", "език", "seq ms", "par ms", "S"]),
        "FF_DONE": ff_done, "FF_CANCEL": ff_cancel, "CO_DONE": co_done, "CO_CANCEL": co_cancel,
    }
    for key, value in replacements.items():
        text = text.replace(key, value.strip())
    out_md = os.path.join(ROOT, "docs", "documentation.md")
    with open(out_md, "w", encoding="utf-8") as f:
        f.write(text)
    cmd = ["pandoc", out_md, "-o", os.path.join(ROOT, "docs", "documentation.pdf"), "--pdf-engine=xelatex",
           "--toc", "--toc-depth=2", "--resource-path", ROOT,
           "--no-highlight",  # plain verbatim: fancyvrb 5.0 (MiKTeX, 2026) breaks on LaTeX 2025-11
           "-V", "mainfont=DejaVu Serif", "-V", "sansfont=DejaVu Sans", "-V", "monofont=DejaVu Sans Mono",
           "-V", "fontsize=10pt", "-V", "geometry:margin=2cm", "-V", "lang=bg", "-V", "colorlinks=true",
           "-V", "toc-title=Съдържание", "-H", os.path.join(ROOT, "docs", "header.tex")]
    subprocess.run(cmd, check=True, cwd=ROOT)
    print("docs/documentation.pdf")


if __name__ == "__main__":
    main()
