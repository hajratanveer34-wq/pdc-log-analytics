# Design note: Access Log Analytics with multiprocessing

**Hardware for all numbers below:** 11th Gen Intel Core i5 1135G7 @ 2.40 GHz (4 cores, 8 logical processors, 8 MB L3 cache), 8 GB RAM, log file on a hard disk (HDD), Windows 11, Python 3.11.9. Power mode Best performance, energy saver off, charger connected. Every time is the median of 5 runs after one warm up run.

## Parallel design I chose

1. **Split by byte ranges, aligned to line starts.** The main process divides the file size into chunks, then moves each boundary forward to the next line start (`seek(target − 1)` then `readline()`). Rule: a line belongs to the chunk holding its first byte. No line can be cut in half, lost or counted twice. Cost: about 1 ms.
2. **Workers read their own range.** Each worker gets only `(path, start, end)`, opens the file itself and reads its range in one call. The file contents are never sent through a pipe.
3. **Workers return summaries, not lines.** Counters per page, client, status and hour, plus first and last timestamp per client. With 4 workers that is 5.4 MB of summaries instead of 59.3 MB of raw lines (11 times less).
4. **Order independent merge.** Every merge is an integer sum or a min/max, and response times are integer milliseconds. So the merged result is identical in any completion order, which makes `imap_unordered` safe. Means are computed once at the end.

**Correctness:** `verify.py` compares the complete merged state (not just the top 10) for 6 worker counts, 5 chunk sizes and 4 modes on 11 files: empty, single line without a newline, only malformed, CRLF, blank lines, a 20 KB line, chunks of 64 bytes, a prime number of lines, and the 1M log. All 12 checks pass. A self test plugs in a naive byte split and the checker catches it.

## Alternatives I rejected

| Alternative | Why rejected |
|---|---|
| Split by line count | Needs a full serial pass just to count lines before any parallel work |
| Main process reads and sends lines to workers | 11 times more data pickled through pipes; the main process becomes the bottleneck |
| Threads | The GIL lets one thread run Python at a time: 1 to 16 threads all took 3.0 to 3.3 s (S = 0.94 to 1.04), no gain at all |
| Exact 95th percentile response time | Needs every value, cannot be merged from small summaries; I report the mean (from sum and count) instead |
| Preserving line order for first/last request | Not needed: min and max timestamps give the same answer in any order |

## The bottleneck I found

The profile (median of 5) shows the serial run (3.04 s) is **95.5% parsing and counting**; reading the file is only 0.9%, even though the log is on a hard disk, because after the warm up run it is served from the OS file cache. So the job is CPU bound and worth parallelising. With 4 workers (1.33 s) parsing drops to 0.97 s, or 72.7% of the time. The costs I add are **pool start up (10.4%)**, **scheduling and idle time (10.3%)**, merging (2.5%) and pickling the summaries (1.3%). Pool start up is large because Windows starts each worker as a fresh Python process (spawn); on Linux the same step took 0.5%. The idle time comes from the last chunks: some workers finish early and wait for the slowest one.

Speed up peaks at the physical core count. For 1M lines: S = 1.81 at 2 workers (E = 0.91), **2.19 at 4**, 1.91 at 8 and 1.62 at 16. For 2M lines: 1.88, **2.28**, 2.16, 1.94. Reasons: (1) only 4 physical cores; the 8 logical cores are hyperthreads that share execution units, so 8 workers are slower than 4; (2) 16 workers oversubscribe the CPU and add start up and switching cost; (3) laptop turbo frequency drops when several cores are busy, so each core runs slower in the parallel run; (4) the serial parts above. The Karp Flatt serial fraction for 1M lines grows from 0.10 at 2 workers to 0.28 at 4 and 0.46 at 8. Small files scale worse (250k lines: S = 1.78 at best, and 0.95 at 16 workers) because fixed costs such as pool start up are a bigger share of a short run.

## Tradeoffs I accepted

* **Chunk size (1M lines, 4 workers):** 0.05 MB chunks (over 1,000 tasks) gave S = 1.41 because of per task overhead. One 64 MB chunk gave S = 0.91, slower than serial: one worker does everything and I still pay pool start up. 4 MB was best (S = 2.38). 16 MB gave 2.29 with 4 workers but only 1.85 with 8, because a 57 MB file makes only 4 chunks of 16 MB, so half of 8 workers sit idle. My default, file size / (4 × workers), keeps several chunks per worker on any file size.
* **Memory vs speed:** peak memory is about workers × chunk size, not the whole file, so chunk size is also a memory limit.
* **map vs imap_unordered vs map_async (4 workers):** S = 2.40, **2.67** and 2.53. `imap_unordered` is best because it merges each summary as soon as it arrives, while the others wait for every result first.
* **Power settings matter:** my first run had Windows energy saver on. The serial time was 4.07 s instead of 2.90 s and varied by 20% between experiments, so I reran everything in Best performance mode. Speed ups are only compared within the same run.
* **Disk:** my log is on a hard disk (HDD). With a cold cache the read share would grow and extra processes would help less. My numbers are for a warm cache, measured the same way for both versions.

mbers are for a warm cache, measured the same way for both versions.

## Recommendation to the web team

Use the multiprocessing version with **workers = number of physical cores (4 here)**, `imap_unordered`, and the default chunk size. On this laptop that cuts the 1M line report from 2.90 s to 1.32 s, and the 2M line report from 5.87 s to 2.57 s, with an identical report. Do not use more workers than physical cores, and do not use threads.
