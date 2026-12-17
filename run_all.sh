#!/usr/bin/env bash
# Runs the whole project from scratch: generate, report, verify, profile, benchmark.
# Usage:  bash run_all.sh          (full)
#         bash run_all.sh --quick  (fast check that everything works)
set -e
cd "$(dirname "$0")"
QUICK="$1"

echo "== 1. generate the 1 million line log (seed 42)"
python3 generate_logs.py --lines 1000000 --out data/access_1M.log --seed 42

echo "== 2. serial and parallel reports"
python3 serial_report.py data/access_1M.log --out results/serial_report.json
python3 parallel_report.py data/access_1M.log --out results/parallel_report.json
cmp results/serial_report.json results/parallel_report.json && echo "report files are byte for byte identical"

echo "== 3. verification (awkward inputs, all modes, many chunk sizes)"
if [ "$QUICK" = "--quick" ]; then
  python3 verify.py
else
  python3 verify.py --main data/access_1M.log
fi

echo "== 4. time breakdown"
python3 profile_stages.py data/access_1M.log

echo "== 5. benchmarks"
python3 benchmark.py $QUICK

echo "done: see results/"
