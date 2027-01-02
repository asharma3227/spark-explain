"""How long spark-explain takes on a large log, and how much memory it needs.

    python benchmarks/large_log.py                 # 1,000,000 lines
    python benchmarks/large_log.py --lines 5000000

Writes a synthetic driver log - routine task and block manager lines, a few
warnings, and an executor OutOfMemoryError near the end - to a temporary
folder, then reads, analyses and explains it twice: with the default line
budget, and with every line kept (--keep-lines 0). Peak memory is measured
with tracemalloc, so it counts Python objects, not the interpreter itself.
"""

from __future__ import annotations

import argparse
import random
import tempfile
import time
import tracemalloc
from pathlib import Path

from spark_explain.analysis import analyze
from spark_explain.catalog import load_catalog
from spark_explain.ingest import KEEP_ALL_LINES, read_inputs
from spark_explain.matcher import explain

ROUTINE = [
    "{ts} INFO TaskSetManager: Finished task {n}.0 in stage {s}.0 (TID {t}) in {ms} ms on 10.0.{h}.{h} (executor {e}) ({n}/2000)",
    "{ts} INFO TaskSetManager: Starting task {n}.0 in stage {s}.0 (TID {t}) (10.0.{h}.{h}, executor {e}, partition {n}, PROCESS_LOCAL, 7851 bytes)",
    "{ts} INFO BlockManagerInfo: Added broadcast_{s}_piece0 in memory on 10.0.{h}.{h}:41231 (size: 38.2 KiB, free: 5.8 GiB)",
    "{ts} INFO ShuffleBlockFetcherIterator: Getting {n} (41.3 MiB) non-empty blocks including 12 (3.1 MiB) local blocks",
    "{ts} INFO MemoryStore: Block rdd_{s}_{n} stored as values in memory (estimated size 2.1 MiB, free 4.2 GiB)",
]
WARNING = "{ts} WARN TaskSetManager: Stage {s} contains a task of very large size (1204 KiB). The maximum recommended task size is 1000 KiB."
FAILURE = """\
{ts} ERROR Executor: Exception in task 88.0 in stage 41.0 (TID 90211)
java.lang.OutOfMemoryError: Java heap space
\tat java.util.Arrays.copyOf(Arrays.java:3236)
\tat org.apache.spark.util.collection.ExternalSorter.insertAll(ExternalSorter.scala:194)
\tat org.apache.spark.shuffle.sort.SortShuffleWriter.write(SortShuffleWriter.scala:63)
"""


def write_log(path: Path, lines: int, seed: int = 7) -> None:
    rng = random.Random(seed)
    fail_at = int(lines * 0.97)
    with path.open("w", encoding="utf-8") as out:
        for i in range(lines):
            ts = f"24/01/15 {10 + i * 8 // lines:02d}:{i // 1000 % 60:02d}:{i // 17 % 60:02d}"
            if i == fail_at:
                out.write(FAILURE.format(ts=ts))
            elif i % 50_000 == 49_999:
                out.write(WARNING.format(ts=ts, s=i // 20_000) + "\n")
            else:
                template = rng.choice(ROUTINE)
                out.write(template.format(
                    ts=ts, n=i % 2000, s=i // 20_000, t=i, ms=rng.randint(80, 4000),
                    h=rng.randint(1, 60), e=rng.randint(1, 80),
                ) + "\n")


def measure(path: Path, keep_all: int) -> tuple[float, float, int, str]:
    catalog = load_catalog()
    tracemalloc.start()
    started = time.perf_counter()
    logs = read_inputs([str(path)], keep_all=keep_all)
    analysis = analyze(logs)
    explained = explain(analysis, catalog)
    seconds = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    best = explained[0].best.entry.id if explained and explained[0].best else "none"
    return seconds, peak / 2**20, len(analysis.lines), best


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lines", type=int, default=1_000_000, help="lines in the synthetic log")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "driver.log"
        write_log(path, args.lines)
        size = path.stat().st_size / 2**20
        print(f"{args.lines:,} lines, {size:,.0f} MiB\n")
        print("| Lines kept | Time | Peak memory | Lines held | Root cause entry |")
        print("| --- | ---: | ---: | ---: | --- |")
        for label, keep_all in ((f"first {KEEP_ALL_LINES:,}, then evidence", KEEP_ALL_LINES), ("all (--keep-lines 0)", 0)):
            seconds, peak, held, best = measure(path, keep_all)
            print(f"| {label} | {seconds:.1f} s | {peak:,.0f} MiB | {held:,} | {best} |")


if __name__ == "__main__":
    main()
