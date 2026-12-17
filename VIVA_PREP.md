# Viva preparation

Likely viva questions with answers. All numbers come from my own runs in `results/` (Intel Core i5 1135G7, 4 cores, Windows 11, Best performance mode).

## Design

**Why did you split the file by byte ranges and not by lines?**
Splitting by lines means someone has to read the whole file first just to count lines, which is serial work done before any parallel work starts. Byte ranges are free to compute from the file size. The main process only does a few `seek` calls to find the boundaries; each worker opens the file and reads its own range.

**How do you handle a line that straddles two chunks?**
Rule: a line belongs to the chunk in which its first byte lies. In `find_boundaries` the main process seeks to `target − 1` and calls `readline()`, which moves to the start of the next line. So every chunk starts at the first byte of a line and ends just after a newline. If the byte at `target − 1` is already a newline, `readline()` only consumes that newline and we land exactly on `target`, which is already a line start. A line can never be cut, lost or counted twice.

**How do you know that is true and not just lucky?**
`verify.py` tests chunks of 64 bytes (smaller than one line), a 20,000 byte line much longer than the chunk, files without a final newline, empty files, CRLF endings and blank lines. It also counts newline bytes independently of both programs. And it has a self test: a naive split at raw byte offsets is plugged in and the checker must detect the difference (it does: 200,114 lines instead of 200,000 on the 200k log).

**What does each worker return, and why not the raw lines?**
A small summary: counters per page, per client, per status, per hour, plus first and last timestamp per client. Returning raw lines would pickle the whole file through a pipe to the main process, which then does all the parsing itself (the serial part we wanted to remove). Our profile shows the summaries are 5.4 MB against 59.3 MB of raw lines, 11 times smaller.

**Why is the parallel report EXACTLY equal to the serial one, even with imap_unordered?**
Every merge operation is an integer sum or a min/max. These are associative and commutative, so the order in which chunks finish does not matter. Response times are stored as integer milliseconds, so there is no floating point rounding that changes with summation order. Means are only computed once, at the very end, from the integer totals.

**How do you get "first and last request time of each client" without preserving order?**
We store the minimum and maximum timestamp per client. Min and max do not depend on order, so we did not have to pay for ordered processing. This is how we avoided the order vs throughput tradeoff.

**What counts as a malformed line?**
Anything that is not exactly 7 fields with a valid date, time (hour 0 to 23), dotted ASCII client, known method, page starting with `/`, three digit status 100 to 599 and a non negative integer response time. Blank lines count as malformed. The rule lives in one function (`parse_line` in `common.py`) used by both versions.

## Performance

**What limits your speed up? Why does it stop growing?**
1. Cores: parsing is CPU bound, so beyond the number of physical cores extra processes just take turns on the same cores and add switching cost.
2. The serial parts: pool start up, merging partial results in the main process, building the report.
3. Load imbalance at the end: with few large chunks some workers finish early and sit idle (the "scheduling + idle" bar in the time breakdown).
4. Pickling the summaries back to the main process.
The Karp Flatt serial fraction in `benchmark_summary.md` puts a number on this.

**Is the disk the bottleneck?**
Not in our measurements. Our log is on a hard disk, but after the warm up run it comes from the OS file cache: reading 57 MB takes 0.027 s while parsing takes 2.9 s (95.5% of serial time). So the job is CPU bound and parallelising the parse is worth it. With a cold cache on a slow hard disk the read share would grow, and extra processes would then add cost and no benefit.

**Why multiprocessing and not threads?**
Python has a Global Interpreter Lock: only one thread runs Python bytecode at a time. Parsing is pure Python, so threads give no speed up (our threads mode gave S = 0.85 to 0.94, slightly slower than serial because of the extra switching). Processes each have their own interpreter and their own GIL, so they run truly in parallel.

**What happens with more workers than cores?**
Run time stays flat or gets slightly worse. The CPU cannot run more than its core count at once, so the extra processes only add start up, memory and context switching cost.

**How did you choose the chunk size?**
From the chunk size x workers table. Very small chunks (0.05 MB, over 1,000 tasks) are slower because each task costs a pickle, a pipe message and a merge. Very large chunks (64 MB, one task for the whole file) leave all workers but one idle. The default of file size / (4 x workers) gives a few chunks per worker: good balance, little overhead.

**map vs imap_unordered vs map_async?**
`map` and `map_async` wait for ALL results before the main process can start merging, and keep them all in memory. `imap_unordered` hands each summary to the main process as soon as any worker finishes it, so merging overlaps with the remaining work. Because our merge is order independent, unordered results are safe. The difference is small here because merging is cheap.

## Tradeoffs

**Which requirement did you give up, and why?**
Exact percentiles (like the 95th percentile response time per page). Exact percentiles need every value, which cannot be merged from small summaries. We report the mean instead, which merges exactly from sum and count. A mergeable histogram would be the next step if percentiles were needed.

**Memory vs speed?**
Each worker reads only its own chunk, so peak memory is roughly workers x chunk size, not the whole file. The chunk size is therefore also a memory knob.

**What would you recommend to the web team?**
Use multiprocessing with as many workers as physical cores (not more), imap_unordered, and the default chunk size of about 4 chunks per worker. State your actual best numbers from `benchmark_summary.md`.
