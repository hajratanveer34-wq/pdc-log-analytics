"""
benchmark.py
All timing experiments. Every number is the MEDIAN of --repeats runs (default 5),
timed end to end (open file, analyse, build report) in BOTH versions, after one
warm up run so the OS file cache is in the same state for every run.

Experiments
  1. scaling : speed up and efficiency vs workers, for several file sizes
  2. chunks  : chunk size x number of workers (including more workers than cores)
  3. modes   : Pool.map vs imap_unordered vs map_async vs threads

Outputs in results/: CSV files, benchmark_summary.md (tables ready to paste)
and PNG charts.

    python benchmark.py                   # full run
    python benchmark.py --quick           # smaller, faster run for testing
"""
import argparse
import csv
import os

from bench_utils import median_time, hardware_text, hardware_info
from common import build_report
from generate_logs import generate
from parallel_report import run_parallel, MODES
from serial_report import run_serial


def ensure_log(lines, seed=42):
    path = f"data/access_{lines}.log"
    if not os.path.exists(path):
        print(f"  generating {path} ...")
        tmp = path + ".partial"
        generate(lines, tmp, seed=seed)
        os.replace(tmp, path)   # only a COMPLETE file ever gets the final name
    return path


def t_serial(path, repeats):
    f = lambda: build_report(run_serial(path))
    f()  # warm up
    return median_time(f, repeats)[0]


def t_parallel(path, workers, repeats, chunk_bytes=None, mode="imap_unordered"):
    f = lambda: build_report(run_parallel(path, workers, chunk_bytes, mode))
    f()  # warm up
    return median_time(f, repeats)[0]


def karp_flatt(speedup, p):
    """Experimentally determined serial fraction (Karp and Flatt). For p = 1 undefined."""
    if p == 1 or speedup <= 0:
        return None
    return (1 / speedup - 1 / p) / (1 - 1 / p)


def write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


# ------------------------------------------------------------ experiments
def exp_scaling(sizes, workers_list, repeats):
    rows = []
    for n in sizes:
        path = ensure_log(n)
        ts = t_serial(path, repeats)
        print(f"  size {n:>9,}: serial {ts:.3f} s")
        rows.append({"lines": n, "workers": 0, "version": "serial", "time_s": round(ts, 4),
                     "speedup": 1.0, "efficiency": "", "serial_fraction": ""})
        for p in workers_list:
            tp = t_parallel(path, p, repeats)
            s = ts / tp
            kf = karp_flatt(s, p)
            print(f"      {p:>2} workers: {tp:.3f} s  S={s:.2f}  E={s / p:.2f}")
            rows.append({"lines": n, "workers": p, "version": "parallel", "time_s": round(tp, 4),
                         "speedup": round(s, 3), "efficiency": round(s / p, 3),
                         "serial_fraction": "" if kf is None else round(kf, 3)})
    return rows


def exp_chunks(path, chunk_mb_list, workers_list, repeats):
    rows = []
    ts = t_serial(path, repeats)
    for mb in chunk_mb_list:
        for p in workers_list:
            tp = t_parallel(path, p, repeats, chunk_bytes=int(mb * 1_000_000))
            print(f"  chunk {mb:>6} MB, {p:>2} workers: {tp:.3f} s  S={ts / tp:.2f}")
            rows.append({"chunk_mb": mb, "workers": p, "time_s": round(tp, 4), "speedup": round(ts / tp, 3)})
    return rows, ts


def exp_modes(path, workers_list, repeats):
    rows = []
    ts = t_serial(path, repeats)
    for mode in MODES:
        for p in workers_list:
            tp = t_parallel(path, p, repeats, mode=mode)
            print(f"  {mode:<15} {p:>2} workers: {tp:.3f} s  S={ts / tp:.2f}")
            rows.append({"mode": mode, "workers": p, "time_s": round(tp, 4), "speedup": round(ts / tp, 3)})
    return rows, ts


# ------------------------------------------------------------ charts
def make_charts(scaling, chunks, modes, outdir, cores):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    par = [r for r in scaling if r["version"] == "parallel"]
    sizes = sorted({r["lines"] for r in par})
    workers = sorted({r["workers"] for r in par})

    # speed up and efficiency vs workers
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for n in sizes:
        rs = sorted([r for r in par if r["lines"] == n], key=lambda r: r["workers"])
        axes[0].plot([r["workers"] for r in rs], [r["speedup"] for r in rs], marker="o", label=f"{n:,} lines")
        axes[1].plot([r["workers"] for r in rs], [r["efficiency"] for r in rs], marker="o", label=f"{n:,} lines")
    axes[0].plot(workers, workers, "k--", lw=1, label="ideal")
    for ax in axes:
        ax.axvline(cores, color="grey", ls=":", lw=1)
        ax.set_xlabel("worker processes")
        ax.set_xscale("log", base=2)
        ax.set_xticks(workers)
        ax.set_xticklabels([str(w) for w in workers])
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("speed up S = T_serial / T_parallel")
    axes[0].set_title("Speed up vs workers")
    axes[1].set_ylabel("efficiency E = S / p")
    axes[1].set_title("Efficiency vs workers")
    axes[1].set_ylim(0, 1.1)
    axes[0].legend(fontsize=8)
    axes[0].text(cores, axes[0].get_ylim()[1] * 0.95, f" {cores} physical cores", fontsize=8, color="grey", va="top")
    fig.tight_layout()
    fig.savefig(os.path.join(outdir, "speedup_efficiency_vs_workers.png"), dpi=140)
    plt.close(fig)

    # speed up vs problem size
    fig, ax = plt.subplots(figsize=(6.5, 4.2))
    for p in workers:
        rs = sorted([r for r in par if r["workers"] == p], key=lambda r: r["lines"])
        ax.plot([r["lines"] for r in rs], [r["speedup"] for r in rs], marker="o", label=f"{p} workers")
    ax.set_xscale("log")
    ax.set_xlabel("log size (lines)")
    ax.set_ylabel("speed up")
    ax.set_title("Speed up vs problem size")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(outdir, "speedup_vs_size.png"), dpi=140)
    plt.close(fig)

    # chunk size x workers heat map
    if chunks:
        mbs = sorted({r["chunk_mb"] for r in chunks})
        ws = sorted({r["workers"] for r in chunks})
        grid = [[next(r["time_s"] for r in chunks if r["chunk_mb"] == mb and r["workers"] == w) for w in ws] for mb in mbs]
        fig, ax = plt.subplots(figsize=(7, 4.5))
        im = ax.imshow(grid, cmap="viridis_r", aspect="auto")
        ax.set_xticks(range(len(ws)))
        ax.set_xticklabels([str(w) for w in ws])
        ax.set_yticks(range(len(mbs)))
        ax.set_yticklabels([f"{m} MB" for m in mbs])
        ax.set_xlabel("worker processes")
        ax.set_ylabel("chunk size")
        ax.set_title("Run time (s): chunk size x workers (lower is better)")
        for i in range(len(mbs)):
            for j in range(len(ws)):
                ax.text(j, i, f"{grid[i][j]:.2f}", ha="center", va="center", fontsize=8, color="white")
        fig.colorbar(im, ax=ax, label="seconds")
        fig.tight_layout()
        fig.savefig(os.path.join(outdir, "chunk_size_vs_workers.png"), dpi=140)
        plt.close(fig)

    # modes
    if modes:
        ws = sorted({r["workers"] for r in modes})
        fig, ax = plt.subplots(figsize=(8, 4.2))
        width = 0.8 / len(MODES)
        for i, m in enumerate(MODES):
            ys = [next(r["speedup"] for r in modes if r["mode"] == m and r["workers"] == w) for w in ws]
            ax.bar([j + i * width for j in range(len(ws))], ys, width, label=m)
        ax.set_xticks([j + width * (len(MODES) - 1) / 2 for j in range(len(ws))])
        ax.set_xticklabels([f"{w} workers" for w in ws])
        ax.axhline(1, color="k", lw=0.8)
        ax.set_ylabel("speed up vs serial")
        ax.set_title("Pool.map vs imap_unordered vs map_async vs threads")
        ax.legend(fontsize=8)
        ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        fig.savefig(os.path.join(outdir, "modes_and_threads.png"), dpi=140)
        plt.close(fig)


def md_table(rows, cols):
    head = "| " + " | ".join(cols) + " |\n|" + "|".join("---" for _ in cols) + "|\n"
    return head + "".join("| " + " | ".join(str(r[c]) for c in cols) + " |\n" for r in rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", type=int, nargs="+", default=[250_000, 1_000_000, 2_000_000])
    ap.add_argument("--workers", type=int, nargs="+", default=None,
                    help="default: 1 2 4 8 plus the core count and twice the core count")
    ap.add_argument("--chunk-mb", type=float, nargs="+", default=[0.05, 0.25, 1, 4, 16, 64])
    ap.add_argument("--main-lines", type=int, default=1_000_000, help="file used for chunk and mode experiments")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--outdir", default="results")
    a = ap.parse_args()

    cores = os.cpu_count() or 2
    if a.workers is None:
        a.workers = sorted({1, 2, 4, 8, cores, cores * 2})
    if a.quick:
        a.sizes, a.repeats = [100_000, 500_000], 3
        a.chunk_mb = [0.05, 1, 16]
        a.main_lines = 500_000
    os.makedirs(a.outdir, exist_ok=True)
    print(hardware_text())

    print("\n[1] scaling")
    scaling = exp_scaling(a.sizes, a.workers, a.repeats)
    main_path = ensure_log(a.main_lines)
    print("\n[2] chunk size x workers")
    chunks, _ = exp_chunks(main_path, a.chunk_mb, a.workers, a.repeats)
    print("\n[3] map / imap_unordered / map_async / threads")
    modes, ts_main = exp_modes(main_path, a.workers, a.repeats)

    write_csv(os.path.join(a.outdir, "scaling.csv"), scaling)
    write_csv(os.path.join(a.outdir, "chunks.csv"), chunks)
    write_csv(os.path.join(a.outdir, "modes.csv"), modes)
    from bench_utils import physical_cores
    make_charts(scaling, chunks, modes, a.outdir, physical_cores() or cores)

    hw = hardware_info()
    with open(os.path.join(a.outdir, "benchmark_summary.md"), "w") as f:
        f.write("# Benchmark results\n\n")
        f.write(f"Hardware: {hardware_text()}\n\n")
        f.write(f"Every time is the median of {a.repeats} runs after one warm up run (warm OS file cache).\n\n")
        f.write("## 1. Scaling (imap_unordered, default chunk = file size / (4 x workers))\n\n")
        f.write(md_table(scaling, ["lines", "version", "workers", "time_s", "speedup", "efficiency", "serial_fraction"]))
        f.write("\nserial_fraction is the Karp Flatt estimate f = (1/S - 1/p) / (1 - 1/p).\n\n")
        f.write(f"## 2. Chunk size x workers ({a.main_lines:,} lines, serial = {ts_main:.3f} s)\n\n")
        f.write(md_table(chunks, ["chunk_mb", "workers", "time_s", "speedup"]))
        f.write(f"\n## 3. Modes and threads vs processes ({a.main_lines:,} lines)\n\n")
        f.write(md_table(modes, ["mode", "workers", "time_s", "speedup"]))
        f.write(f"\nMachine has {hw['logical_cores']} logical cores; worker counts above that are oversubscribed.\n")
    print(f"\nsaved CSV files, charts and benchmark_summary.md in {a.outdir}/")


if __name__ == "__main__":
    main()
