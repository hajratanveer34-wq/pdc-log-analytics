# Benchmark results

Hardware: CPU: Intel64 Family 6 Model 140 Stepping 1, GenuineIntel | logical cores: 8 | physical cores: 4 | RAM: 8.3 GB | OS: Windows-10-10.0.26300-SP0 | Python 3.11.9

Every time is the median of 5 runs after one warm up run (warm OS file cache).

## 1. Scaling (imap_unordered, default chunk = file size / (4 x workers))

| lines | version | workers | time_s | speedup | efficiency | serial_fraction |
|---|---|---|---|---|---|---|
| 250000 | serial | 0 | 0.7502 | 1.0 |  |  |
| 250000 | parallel | 1 | 0.7963 | 0.942 | 0.942 |  |
| 250000 | parallel | 2 | 0.5074 | 1.478 | 0.739 | 0.353 |
| 250000 | parallel | 4 | 0.4219 | 1.778 | 0.445 | 0.417 |
| 250000 | parallel | 8 | 0.4901 | 1.531 | 0.191 | 0.604 |
| 250000 | parallel | 16 | 0.7857 | 0.955 | 0.06 | 1.051 |
| 1000000 | serial | 0 | 2.9001 | 1.0 |  |  |
| 1000000 | parallel | 1 | 2.9564 | 0.981 | 0.981 |  |
| 1000000 | parallel | 2 | 1.5986 | 1.814 | 0.907 | 0.102 |
| 1000000 | parallel | 4 | 1.3219 | 2.194 | 0.548 | 0.274 |
| 1000000 | parallel | 8 | 1.5214 | 1.906 | 0.238 | 0.457 |
| 1000000 | parallel | 16 | 1.7926 | 1.618 | 0.101 | 0.593 |
| 2000000 | serial | 0 | 5.8684 | 1.0 |  |  |
| 2000000 | parallel | 1 | 5.8221 | 1.008 | 1.008 |  |
| 2000000 | parallel | 2 | 3.1256 | 1.878 | 0.939 | 0.065 |
| 2000000 | parallel | 4 | 2.5688 | 2.284 | 0.571 | 0.25 |
| 2000000 | parallel | 8 | 2.7158 | 2.161 | 0.27 | 0.386 |
| 2000000 | parallel | 16 | 3.0233 | 1.941 | 0.121 | 0.483 |

serial_fraction is the Karp Flatt estimate f = (1/S - 1/p) / (1 - 1/p).

## 2. Chunk size x workers (1,000,000 lines, serial = 3.128 s)

| chunk_mb | workers | time_s | speedup |
|---|---|---|---|
| 0.05 | 1 | 3.8667 | 0.766 |
| 0.05 | 2 | 2.124 | 1.395 |
| 0.05 | 4 | 2.1038 | 1.408 |
| 0.05 | 8 | 2.0195 | 1.467 |
| 0.05 | 16 | 2.4127 | 1.228 |
| 0.25 | 1 | 3.594 | 0.824 |
| 0.25 | 2 | 2.3757 | 1.247 |
| 0.25 | 4 | 1.8606 | 1.592 |
| 0.25 | 8 | 1.9013 | 1.558 |
| 0.25 | 16 | 2.1577 | 1.373 |
| 1 | 1 | 3.2691 | 0.906 |
| 1 | 2 | 2.0841 | 1.422 |
| 1 | 4 | 1.5937 | 1.859 |
| 1 | 8 | 1.6534 | 1.792 |
| 1 | 16 | 2.0388 | 1.453 |
| 4 | 1 | 3.7717 | 0.786 |
| 4 | 2 | 1.8358 | 1.614 |
| 4 | 4 | 1.2443 | 2.381 |
| 4 | 8 | 1.4708 | 2.014 |
| 4 | 16 | 1.7874 | 1.658 |
| 16 | 1 | 3.6145 | 0.82 |
| 16 | 2 | 1.9644 | 1.508 |
| 16 | 4 | 1.2911 | 2.295 |
| 16 | 8 | 1.6001 | 1.852 |
| 16 | 16 | 2.2 | 1.347 |
| 64 | 1 | 3.6566 | 0.81 |
| 64 | 2 | 3.5201 | 0.842 |
| 64 | 4 | 3.2656 | 0.907 |
| 64 | 8 | 3.3718 | 0.879 |
| 64 | 16 | 3.7765 | 0.785 |

## 3. Modes and threads vs processes (1,000,000 lines)

| mode | workers | time_s | speedup |
|---|---|---|---|
| map | 1 | 3.211 | 0.974 |
| map | 2 | 1.8732 | 1.67 |
| map | 4 | 1.3047 | 2.397 |
| map | 8 | 1.5601 | 2.005 |
| map | 16 | 1.903 | 1.644 |
| imap_unordered | 1 | 3.2365 | 0.966 |
| imap_unordered | 2 | 1.7791 | 1.758 |
| imap_unordered | 4 | 1.1734 | 2.666 |
| imap_unordered | 8 | 1.5005 | 2.085 |
| imap_unordered | 16 | 1.8017 | 1.736 |
| map_async | 1 | 3.1674 | 0.988 |
| map_async | 2 | 1.7682 | 1.769 |
| map_async | 4 | 1.2351 | 2.533 |
| map_async | 8 | 1.5388 | 2.033 |
| map_async | 16 | 1.8946 | 1.651 |
| threads | 1 | 3.0202 | 1.036 |
| threads | 2 | 3.1396 | 0.996 |
| threads | 4 | 3.1871 | 0.981 |
| threads | 8 | 3.192 | 0.98 |
| threads | 16 | 3.3375 | 0.937 |

Machine has 8 logical cores; worker counts above that are oversubscribed.
