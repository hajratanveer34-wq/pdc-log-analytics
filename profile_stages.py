"""
profile_stages.py
Where does the time really go? Breaks one run into stages:

  serial:   read file | split into lines | parse + count | build report
  parallel: pool start up | find boundaries | read | parse | serialize (transfer)
            | merge | build report | scheduling, waiting and idle time

Worker stage times are summed over all chunks and divided by the number of
workers, so they show each stage's share of the wall clock time.
It also measures how many bytes would cross between processes if workers
sent back raw lines instead of summaries (the design we rejected).

    python profile_stages.py data/access_1M.log --workers 4
"""
import argparse
import json
import os
import statistics
import time
from multiprocessing import Pool

from bench_utils import hardware_info, hardware_text
from common import new_partial, process_lines, merge, build_report
from parallel_report import find_boundaries, default_chunk_bytes, worker_timed


def _noop(x):
    return x


def profile_serial(path):
    t0 = time.perf_counter()
    with open(path, "rb") as f:
        data = f.read()
    t1 = time.perf_counter()
    lines = data.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    t2 = time.perf_counter()
    part = new_partial()
    process_lines(lines, part)
    t3 = time.perf_counter()
    build_report(part)
    t4 = time.perf_counter()
    return {"read": t1 - t0, "split": t2 - t1, "parse": t3 - t2, "report": t4 - t3, "total": t4 - t0}


def profile_parallel(path, workers, chunk_bytes=None):
    if chunk_bytes is None:
        chunk_bytes = default_chunk_bytes(path, workers)
    t0 = time.perf_counter()
    pool = Pool(workers)
    pool.map(_noop, range(workers))          # make sure every worker has really started
    t1 = time.perf_counter()
    tasks = [(path, s, e) for s, e in find_boundaries(path, chunk_bytes)]
    t2 = time.perf_counter()
    results = pool.map(worker_timed, tasks, chunksize=1)
    t3 = time.perf_counter()
    total = new_partial()
    for part, _ in results:
        merge(total, part)
    t4 = time.perf_counter()
    build_report(total)
    t5 = time.perf_counter()
    pool.close()
    pool.join()

    timings = [t for _, t in results]
    read = sum(t["read"] for t in timings) / workers
    parse = sum(t["parse"] for t in timings) / workers
    ser = sum(t["serialize"] for t in timings) / workers
    map_wall = t3 - t2
    return {
        "pool_startup": t1 - t0,
        "boundaries": t2 - t1,
        "read": read,
        "parse": parse,
        "serialize_transfer": ser,
        "scheduling_idle": max(0.0, map_wall - (read + parse + ser)),
        "merge": t4 - t3,
        "report": t5 - t4,
        "total": t5 - t0,
        "chunks": len(tasks),
        "summary_bytes_total": sum(t["summary_bytes"] for t in timings),
        "raw_lines_bytes_total": sum(t["raw_lines_bytes"] for t in timings),
        "chunk_busy_seconds": sorted(round(t["read"] + t["parse"] + t["serialize"], 4) for t in timings),
    }


def median_dict(runs):
    keys = [k for k, v in runs[0].items() if isinstance(v, float)]
    out = {k: statistics.median(r[k] for r in runs) for k in keys}
    for k, v in runs[0].items():
        if k not in out:
            out[k] = v
    return out


def plot(serial, par, workers, out_png):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    s_stages = [("read", "Read file"), ("split", "Split lines"), ("parse", "Parse + count"), ("report", "Build report")]
    p_stages = [("pool_startup", "Pool start up"), ("boundaries", "Find boundaries"), ("read", "Read file"),
                ("parse", "Parse + count"), ("serialize_transfer", "Serialize / transfer"),
                ("scheduling_idle", "Scheduling + idle"), ("merge", "Merge"), ("report", "Build report")]
    colors = {"Read file": "#4C78A8", "Split lines": "#9ECAE9", "Parse + count": "#F58518",
              "Build report": "#54A24B", "Pool start up": "#B279A2", "Find boundaries": "#FF9DA6",
              "Serialize / transfer": "#E45756", "Scheduling + idle": "#BAB0AC", "Merge": "#72B7B2"}
    fig, ax = plt.subplots(figsize=(10, 3.6))
    for row, (label, data, stages) in enumerate([(f"Parallel ({workers} workers)", par, p_stages),
                                                  ("Serial", serial, s_stages)]):
        left = 0
        for key, name in stages:
            w = data[key]
            ax.barh(row, w, left=left, color=colors[name], edgecolor="white",
                    label=name if name not in ax.get_legend_handles_labels()[1] else None)
            left += w
    ax.set_yticks([0, 1])
    ax.set_yticklabels([f"Parallel ({workers} workers)", "Serial"])
    ax.set_xlabel("seconds (median of runs)")
    ax.set_title("Where the time goes")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.25), ncol=5, frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(out_png, dpi=140)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("logfile")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--outdir", default="results")
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)

    profile_serial(a.logfile)  # warm the OS file cache so every run sees the same disk state
    serial = median_dict([profile_serial(a.logfile) for _ in range(a.repeats)])
    par = median_dict([profile_parallel(a.logfile, a.workers) for _ in range(a.repeats)])

    out = {"hardware": hardware_info(), "file": a.logfile, "workers": a.workers,
           "serial": serial, "parallel": par}
    with open(os.path.join(a.outdir, "profile.json"), "w") as f:
        json.dump(out, f, indent=2)
    plot(serial, par, a.workers, os.path.join(a.outdir, "time_breakdown.png"))

    print(hardware_text())
    print(f"\nSERIAL stages (median of {a.repeats}), total {serial['total']:.3f} s")
    for k in ("read", "split", "parse", "report"):
        print(f"  {k:<20}{serial[k]:8.3f} s  {100 * serial[k] / serial['total']:5.1f}%")
    print(f"\nPARALLEL stages with {a.workers} workers, {par['chunks']} chunks, total {par['total']:.3f} s")
    for k in ("pool_startup", "boundaries", "read", "parse", "serialize_transfer", "scheduling_idle", "merge", "report"):
        print(f"  {k:<20}{par[k]:8.3f} s  {100 * par[k] / par['total']:5.1f}%")
    print(f"\nData sent back by workers: {par['summary_bytes_total'] / 1e6:.2f} MB of summaries; "
          f"raw lines would have been {par['raw_lines_bytes_total'] / 1e6:.1f} MB "
          f"({par['raw_lines_bytes_total'] / max(1, par['summary_bytes_total']):.0f}x more)")
    print(f"saved {a.outdir}/profile.json and {a.outdir}/time_breakdown.png")


if __name__ == "__main__":
    main()
