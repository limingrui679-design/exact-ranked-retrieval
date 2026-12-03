"""Measure warm retrieval durations and retain the machine and compiler context."""

import argparse
import csv
import gzip
import json
import math
import platform
import shutil
import statistics
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=ROOT / "build/timing")
    parser.add_argument("--out", type=Path, default=ROOT / "build/timing-results")
    parser.add_argument("--compiler", default="c++")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    samples_path = args.out / "latency-by-query.tsv"
    with tempfile.TemporaryDirectory() as path:
        work = Path(path)
        for stem in ("docs", "queries"):
            with (
                gzip.open(ROOT / f"data/{stem}.tsv.gz", "rb") as src,
                (work / f"{stem}.tsv").open("wb") as dst,
            ):
                shutil.copyfileobj(src, dst)
        subprocess.run(
            [
                args.binary.resolve(),
                work / "docs.tsv",
                work / "queries.tsv",
                samples_path,
            ],
            check=True,
        )
    samples = defaultdict(list)
    with samples_path.open() as inp:
        for row in csv.DictReader(inp, delimiter="\t"):
            samples[row["method"]].append(int(row["median_ns"]))
    summary = {}
    for name, values in samples.items():
        values.sort()
        summary[name] = {
            "median_us": round(statistics.median(values) / 1_000, 3),
            "p95_us": round(values[math.ceil(0.95 * len(values)) - 1] / 1_000, 3),
            "queries": len(values),
        }
    meta = {
        "system": platform.system(),
        "system_release": platform.release(),
        "architecture": platform.machine(),
        "compiler": subprocess.check_output(
            [args.compiler, "--version"], text=True
        ).splitlines()[0],
        "repeats_per_query": 12,
        "warmup_passes": 1,
        "k": 10,
        "statistic": "Distribution across queries of median single-query durations; nearest-rank p95.",
        "methods": summary,
    }
    if platform.system() == "Darwin":
        meta["cpu"] = subprocess.check_output(
            ["sysctl", "-n", "machdep.cpu.brand_string"], text=True
        ).strip()
    (args.out / "latency.json").write_text(
        json.dumps(meta, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
