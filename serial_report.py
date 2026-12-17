"""
serial_report.py
Serial baseline: reads the log one line at a time and builds the report.
This defines what a CORRECT report is; the parallel version must match it.

    python serial_report.py data/access_1M.log --out results/serial_report.json
"""
import argparse
import json
import os
import time

from common import new_partial, process_lines, build_report


BLOCK = 4_000_000  # bytes read per call


def iter_lines(path):
    """Yield every line as bytes without its trailing newline.

    Reads the file in 4 MB blocks and splits on newlines, which is the same
    read method the parallel workers use, so both versions do identical I/O
    and the comparison is fair. Memory stays bounded at about one block.
    The partial line at the end of a block is carried into the next block.
    """
    carry = b""
    with open(path, "rb") as f:
        while True:
            block = f.read(BLOCK)
            if not block:
                break
            lines = (carry + block).split(b"\n")
            carry = lines.pop()            # possibly incomplete last line
            yield from lines
    if carry:                              # file without a final newline
        yield carry


def run_serial(path):
    part = new_partial()
    process_lines(iter_lines(path), part)
    return part


def main():
    ap = argparse.ArgumentParser(description="Serial access log report")
    ap.add_argument("logfile")
    ap.add_argument("--out", default="results/serial_report.json")
    a = ap.parse_args()

    t0 = time.perf_counter()
    part = run_serial(a.logfile)
    report = build_report(part)
    t1 = time.perf_counter()

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump(report, f, indent=2, sort_keys=True)
    s = report["summary"]
    print(f"serial: {s['total_lines']:,} lines ({s['malformed_lines']:,} malformed) in {t1 - t0:.3f} s -> {a.out}")


if __name__ == "__main__":
    main()
