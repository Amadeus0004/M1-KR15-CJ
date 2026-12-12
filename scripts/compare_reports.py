import csv
import filecmp
import glob
import sys

ok = True
for cpp in sorted(glob.glob("results/raw/report_cpp_*.txt")):
    java = cpp.replace("report_cpp_", "report_java_")
    same = filecmp.cmp(cpp, java, shallow=False)
    ok &= same
    print(f"{cpp} vs {java}: {'identical' if same else 'DIFFERENT'}")

checksums = {}
for path in glob.glob("results/raw/*.csv"):
    if "timeline" in path:
        continue
    with open(path) as f:
        for row in csv.DictReader(f):
            if "checksum" not in row or row.get("failed", "0") != "0" or row["checksum"] == "timeout":
                continue
            key = (row["mode"], row["graph"], row["label"])
            checksums.setdefault(key, set()).add(row["checksum"])
            if row["correct"] != "1":
                ok = False
                print("incorrect run:", path, row)
for key, values in sorted(checksums.items()):
    if True:
        status = "one checksum" if len(values) == 1 else f"{len(values)} DIFFERENT checksums"
        if len(values) != 1:
            ok = False
        print(key, status, sorted(values)[0])
sys.exit(0 if ok else 1)
