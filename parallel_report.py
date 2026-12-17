"""
parallel_report.py
Parallel version using multiprocessing.

Design (see DESIGN_NOTE.md):
  1. The MAIN process splits the file into byte ranges, then moves every
     boundary forward to the start of the next line. So every chunk starts at
     the first byte of a line and ends just after a newline (or at end of file).
     A line can never be cut in half, lost, or counted twice.
  2. Each WORKER receives only (path, start, end), opens the file itself,
     reads its own range, and returns a small SUMMARY (counters), never raw
     lines. This keeps the data passed between processes tiny.
  3. The main process merges the summaries. All merge operations are integer
     sums or min/max, so the result is identical in any completion order.

    python parallel_report.py data/access_1M.log --workers 4 --chunk-mb 4 --mode imap_unordered
"""
import argparse
import json
import math
import os
import pickle
import time
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool

from common import new_partial, process_lines, merge, build_report

MODES = ("map", "imap_unordered", "map_async", "threads")


# ---------------------------------------------------------------- splitting
def find_boundaries(path, chunk_bytes):
    """Return a list of (start, end) byte ranges aligned to line starts.

    Rule: a line belongs to the chunk in which its FIRST byte lies.
    For each target offset we seek to offset-1 and call readline(), which
    moves to the start of the next line. If the byte at offset-1 is already
    a newline, readline() returns just that newline and we land exactly on
    offset, which is already a line start. So the rule holds in every case.
    """
    size = os.path.getsize(path)
    if size == 0:
        return []
    chunk_bytes = max(1, int(chunk_bytes))
    bounds = [0]
    with open(path, "rb") as f:
        target = chunk_bytes
        while target < size:
            f.seek(target - 1)
            f.readline()
            b = f.tell()
            if b >= size:
                break
            if b > bounds[-1]:          # a very long line can swallow a target
                bounds.append(b)
            target = b + chunk_bytes
    bounds.append(size)
    return [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]


def default_chunk_bytes(path, workers):
    """Default: 4 chunks per worker, a balance between load balance and overhead."""
    size = max(1, os.path.getsize(path))
    return math.ceil(size / (workers * 4))


def read_chunk_lines(path, start, end):
    with open(path, "rb") as f:
        f.seek(start)
        data = f.read(end - start)
    lines = data.split(b"\n")
    # The chunk ends just after a newline, so split() leaves one empty piece
    # at the end. Drop it. (If the file has no final newline the last piece
    # is a real line and is kept.)
    if lines and lines[-1] == b"":
        lines.pop()
    return lines


# ---------------------------------------------------------------- workers
def worker(task):
    """Process one chunk and return its summary."""
    path, start, end = task
    part = new_partial()
    process_lines(read_chunk_lines(path, start, end), part)
    return part


def worker_timed(task):
    """Same as worker() but also measures where the time goes (used by profiling)."""
    path, start, end = task
    t0 = time.perf_counter()
    lines = read_chunk_lines(path, start, end)
    t1 = time.perf_counter()
    part = new_partial()
    process_lines(lines, part)
    t2 = time.perf_counter()
    blob = pickle.dumps(part, protocol=pickle.HIGHEST_PROTOCOL)   # what the Pool will send back
    pickle.loads(blob)
    t3 = time.perf_counter()
    raw_size = len(pickle.dumps(lines, protocol=pickle.HIGHEST_PROTOCOL))  # if we had sent raw lines instead
    timing = {"read": t1 - t0, "parse": t2 - t1, "serialize": t3 - t2,
              "summary_bytes": len(blob), "raw_lines_bytes": raw_size,
              "lines": len(lines), "pid": os.getpid()}
    return part, timing


# ---------------------------------------------------------------- driver
def run_parallel(path, workers=4, chunk_bytes=None, mode="imap_unordered"):
    """Run the whole parallel analysis and return the merged partial result."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if chunk_bytes is None:
        chunk_bytes = default_chunk_bytes(path, workers)
    tasks = [(path, s, e) for s, e in find_boundaries(path, chunk_bytes)]
    total = new_partial()
    if not tasks:
        return total

    if mode == "threads":
        # Same job with threads: shows the effect of the GIL on CPU bound parsing
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for part in ex.map(worker, tasks):
                merge(total, part)
        return total

    with Pool(processes=workers) as pool:
        if mode == "map":
            for part in pool.map(worker, tasks, chunksize=1):
                merge(total, part)
        elif mode == "map_async":
            for part in pool.map_async(worker, tasks, chunksize=1).get():
                merge(total, part)
        else:  # imap_unordered: merge each result as soon as it arrives
            for part in pool.imap_unordered(worker, tasks, chunksize=1):
                merge(total, part)
    return total


def main():
    ap = argparse.ArgumentParser(description="Parallel access log report (multiprocessing)")
    ap.add_argument("logfile")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--chunk-mb", type=float, default=None,
                    help="chunk size in MB (default: file size / (4 x workers))")
    ap.add_argument("--mode", choices=MODES, default="imap_unordered")
    ap.add_argument("--out", default="results/parallel_report.json")
    a = ap.parse_args()

    cb = int(a.chunk_mb * 1_000_000) if a.chunk_mb else None
    t0 = time.perf_counter()
    part = run_parallel(a.logfile, a.workers, cb, a.mode)
    report = build_report(part)
    t1 = time.perf_counter()

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump(report, f, indent=2, sort_keys=True)
    s = report["summary"]
    print(f"parallel ({a.mode}, {a.workers} workers): {s['total_lines']:,} lines "
          f"({s['malformed_lines']:,} malformed) in {t1 - t0:.3f} s -> {a.out}")


if __name__ == "__main__":   # required for multiprocessing on Windows and macOS
    main()
