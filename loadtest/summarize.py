"""Summarise locust CSV stats: per step aggregated rps/latency/failures, plus per-endpoint p95 at each step."""
import csv, sys, glob, os, re
base = sys.argv[1]
steps = sorted(glob.glob(os.path.join(base, "u*_stats.csv")), key=lambda p: int(re.search(r"u(\d+)_", p).group(1)))
print("users | reqs | fails | RPS | median ms | p95 ms | p99 ms | max ms")
per = {}
for p in steps:
    u = int(re.search(r"u(\d+)_", p).group(1))
    for row in csv.DictReader(open(p, encoding="utf-8")):
        if row["Name"] == "Aggregated":
            print(f"{u} | {row['Request Count']} | {row['Failure Count']} | {float(row['Requests/s']):.1f} | {row['50%']} | {row['95%']} | {row['99%']} | {float(row['Max Response Time']):.0f}")
        else:
            per.setdefault(row["Name"], {})[u] = (row["50%"], row["95%"], row["Request Count"], row["Failure Count"])
us = [int(re.search(r"u(\d+)_", p).group(1)) for p in steps]
print("\nendpoint | " + " | ".join(f"u{u} med/p95" for u in us))
for name, d in sorted(per.items()):
    print(name + " | " + " | ".join(f"{d[u][0]}/{d[u][1]}" + (f" F{d[u][3]}" if d.get(u) and d[u][3] != "0" else "") if u in d else "-" for u in us))
