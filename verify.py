"""
verify.py
Proves that the parallel report equals the serial report EXACTLY.

It compares the complete merged state (every page, every client, every
hourly count, first/last timestamps), not only the top 10 tables, and it does
so for many worker counts, chunk sizes and all four execution modes,
including awkward inputs:

  empty file, a single line with no final newline, only malformed lines,
  Windows (CRLF) line endings, blank lines, a line longer than the chunk size,
  chunks smaller than one line, a prime number of lines with 7 workers,
  more workers than lines, and the main 1 million line log.

An independent line count (number of newline bytes) checks that no line was
lost or counted twice, without trusting either program.

    python verify.py                 # all awkward cases + a 200k line log
    python verify.py --main data/access_1M.log
"""
import argparse
import json
import os
import sys

from common import canonical, build_report
from generate_logs import generate
from parallel_report import run_parallel, MODES
from serial_report import run_serial

CASE_DIR = "data/verify_cases"


def independent_line_count(path):
    with open(path, "rb") as f:
        data = f.read()
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


def write(path, data):
    with open(path, "wb") as f:
        f.write(data)
    return path


def make_cases():
    os.makedirs(CASE_DIR, exist_ok=True)
    good = b"2026-12-01 08:15:32 10.0.3.12 GET /library/search 200 87"
    bad = b"garbage ### line"
    cases = {}
    cases["empty"] = write(f"{CASE_DIR}/empty.log", b"")
    cases["one_line_no_newline"] = write(f"{CASE_DIR}/one_line.log", good)
    cases["only_malformed"] = write(f"{CASE_DIR}/only_malformed.log", (bad + b"\n") * 50)
    cases["crlf_endings"] = write(f"{CASE_DIR}/crlf.log", (good + b"\r\n") * 300)
    cases["blank_lines"] = write(f"{CASE_DIR}/blank.log", b"\n\n" + (good + b"\n\n") * 100 + b"\n")
    long_line = b"X" * 20_000
    cases["very_long_line"] = write(f"{CASE_DIR}/long_line.log",
                                    (good + b"\n") * 200 + long_line + b"\n" + (good + b"\n") * 200)
    cases["no_final_newline"] = generate(997, f"{CASE_DIR}/prime_997.log", seed=7)
    with open(cases["no_final_newline"], "rb+") as f:      # strip the final newline
        f.truncate(os.path.getsize(cases["no_final_newline"]) - 1)
    cases["prime_997_lines"] = generate(997, f"{CASE_DIR}/prime_997_nl.log", seed=7)
    cases["tiny_3_lines"] = generate(3, f"{CASE_DIR}/tiny3.log", seed=3)
    cases["log_200k"] = generate(200_000, f"{CASE_DIR}/log_200k.log", seed=11, malformed_rate=0.02)
    return cases


def configs_for(path):
    """Worker counts x chunk sizes x modes to try for a file."""
    size = max(1, os.path.getsize(path))
    chunks = [
        ("64B (smaller than a line)", 64),
        ("1KB", 1000),
        ("size/7", max(1, size // 7)),
        ("default", None),
        ("whole file", size + 10),
    ]
    if size > 5_000_000:        # big file: skip the 64 byte case (millions of tasks)
        chunks = [c for c in chunks if c[1] is None or c[1] >= 100_000] + [("256KB", 256_000)]
    out = []
    workers = (1, 2, 3, 4, 7, 8) if size <= 20_000_000 else (1, 2, 4, 8)
    for w in workers:
        for name, cb in chunks:
            for mode in MODES:
                out.append((w, name, cb, mode))
    return out


def check_file(label, path, verbose=False):
    expected_lines = independent_line_count(path)
    serial = run_serial(path)
    s_canon = canonical(serial)
    s_report = json.dumps(build_report(serial), sort_keys=True)

    ok_all = serial["lines"] == expected_lines
    if not ok_all:
        print(f"  SERIAL line count {serial['lines']} != independent count {expected_lines}")
    n = fails = 0
    for w, cname, cb, mode in configs_for(path):
        par = run_parallel(path, workers=w, chunk_bytes=cb, mode=mode)
        n += 1
        same_state = canonical(par) == s_canon
        same_report = json.dumps(build_report(par), sort_keys=True) == s_report
        if not (same_state and same_report and par["lines"] == expected_lines):
            fails += 1
            print(f"  FAIL {label}: workers={w} chunk={cname} mode={mode} lines={par['lines']} expected={expected_lines}")
        elif verbose:
            print(f"  ok   workers={w} chunk={cname} mode={mode}")
    status = "PASS" if ok_all and fails == 0 else "FAIL"
    print(f"{status}  {label:<24} lines={expected_lines:>9,} malformed={serial['malformed']:>7,} "
          f"configs tested={n}")
    return status == "PASS"


def self_test_of_checker(path):
    """Shows the checker is not trivially passing: a NAIVE split that cuts at
    raw byte offsets (no line alignment) must be detected as wrong."""
    import parallel_report as pr

    def naive_boundaries(p, cb):
        size = os.path.getsize(p)
        b = list(range(0, size, cb)) + [size]
        return [(b[i], b[i + 1]) for i in range(len(b) - 1)]

    real = pr.find_boundaries
    pr.find_boundaries = naive_boundaries
    try:
        par = pr.run_parallel(path, workers=2, chunk_bytes=100_000, mode="threads")
    finally:
        pr.find_boundaries = real
    serial = run_serial(path)
    caught = canonical(par) != canonical(serial)
    print(f"{'PASS' if caught else 'FAIL'}  checker self test: naive byte split gave {par['lines']:,} lines "
          f"({par['malformed']:,} malformed) vs correct {serial['lines']:,} ({serial['malformed']:,}); "
          f"difference {'detected' if caught else 'NOT detected'}")
    return caught


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--main", help="also verify this (large) log file, e.g. data/access_1M.log")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    results = []
    cases = make_cases()
    for label, path in cases.items():
        results.append(check_file(label, path, a.verbose))
    results.append(self_test_of_checker(cases["log_200k"]))
    if a.main:
        results.append(check_file(os.path.basename(a.main), a.main, a.verbose))

    print()
    if all(results):
        print(f"ALL {len(results)} CHECKS PASS: parallel report == serial report in every configuration")
        sys.exit(0)
    print("SOME CHECKS FAILED")
    sys.exit(1)


if __name__ == "__main__":
    main()
