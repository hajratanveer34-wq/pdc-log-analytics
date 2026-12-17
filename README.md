# Access Log Analytics at Scale with multiprocessing

CSC334 Parallel and Distributed Computing, Final Lab Project 3.

A serial baseline and a parallel (Python `multiprocessing`) version that turn a web access log of millions of lines into a morning report: most requested pages, error rate per hour, busiest clients (with first and last request time) and slowest endpoints. Damaged lines are counted and skipped. The parallel report is proven identical to the serial report.

## Requirements

Python 3.10 or later, and matplotlib for the charts (psutil is optional).

```bash
pip install -r requirements.txt
```

Linux or WSL2 is recommended. On Windows use `python` instead of `python3`; every script has the `if __name__ == "__main__"` guard that multiprocessing needs there.

## Files

| File | What it does |
|---|---|
| `common.py` | Line parser, malformed line rules, partial result, merge, report builder. Shared by both versions. |
| `generate_logs.py` | Log generator with fixed seed and about 1% malformed lines (9 kinds of damage). |
| `serial_report.py` | Serial baseline. Defines the correct report. |
| `verify.py` | Proves parallel == serial on awkward inputs, all modes, many chunk sizes. |
| `parallel_report.py` | Chunking by byte ranges, worker function, merge, four execution modes. |
| `profile_stages.py` | Time breakdown: read, parse, transfer, merge, idle. |
| `benchmark.py` | Scaling, chunk size x workers, map vs imap_unordered vs map_async vs threads. |
| `bench_utils.py` | Median timing and hardware description. |
| `DESIGN_NOTE.md` | One page design note. |
| `VIVA_PREP.md` | Likely viva questions with answers. |
| `CONTRIBUTION_LOG.md` | Contribution log to sign. |

## Run everything

```bash
bash run_all.sh            # full run (verification plus benchmarks takes roughly 10 to 15 minutes)
bash run_all.sh --quick    # fast check
```

## Run step by step

```bash
# 1. generate the main test log (1,000,000 lines, about 57 MB, seed 42)
python3 generate_logs.py --lines 1000000 --out data/access_1M.log --seed 42

# 2. serial baseline
python3 serial_report.py data/access_1M.log --out results/serial_report.json

# 3. parallel version (modes: map, imap_unordered, map_async, threads)
python3 parallel_report.py data/access_1M.log --workers 4 --chunk-mb 4 --mode imap_unordered \
        --out results/parallel_report.json

# 4. the two report files must be identical
cmp results/serial_report.json results/parallel_report.json && echo IDENTICAL

# 5. full correctness check (awkward inputs + the main log)
python3 verify.py --main data/access_1M.log

# 6. time breakdown chart
python3 profile_stages.py data/access_1M.log --workers 4

# 7. all benchmarks, tables and charts
python3 benchmark.py
```

The log is not committed to Git (it is large). Anyone can recreate exactly the same file with the command in step 1, because the seed is fixed.

## Outputs (in `results/`)

| File | Content |
|---|---|
| `serial_report.json`, `parallel_report.json` | The two reports (identical) |
| `benchmark_summary.md` | All benchmark tables with the hardware, ready to paste |
| `scaling.csv`, `chunks.csv`, `modes.csv` | Raw benchmark data |
| `speedup_efficiency_vs_workers.png` | Speed up and efficiency vs workers, for three file sizes |
| `speedup_vs_size.png` | Speed up vs problem size |
| `chunk_size_vs_workers.png` | Run time for every chunk size and worker count |
| `modes_and_threads.png` | Pool.map vs imap_unordered vs map_async vs threads |
| `time_breakdown.png`, `profile.json` | Where the time goes, serial and parallel |

## Benchmark method

Every number is the median of 5 runs, measured after one warm up run so the OS file cache is in the same state each time. Both versions are timed end to end (open file, analyse, build report), so the I/O and setup included are the same. Speed up S = T(serial) / T(parallel), efficiency E = S / p. The serial fraction is estimated with the Karp Flatt formula f = (1/S − 1/p) / (1 − 1/p). Run all benchmarks on the same machine and state its hardware (printed at the top of every benchmark output).
