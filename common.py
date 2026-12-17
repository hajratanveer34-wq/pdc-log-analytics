"""
common.py
Shared code used by BOTH the serial baseline and the parallel version.

Keeping parsing, aggregation and merging in one place guarantees that the two
versions apply exactly the same rules, so any difference in their reports can
only come from the way the work was split (which is what we want to test).

Log line format (7 whitespace separated fields):
    2026-12-01 08:15:32 10.0.3.12 GET /library/search 200 87
    date       time     client    method page          status response_ms
"""
from collections import Counter

METHODS = {b"GET", b"POST", b"PUT", b"DELETE", b"HEAD"}
TOP_N = 10


def new_partial():
    """An empty partial result. Every worker builds one of these for its chunk.

    All values are integers, counters, or min/max of strings. That choice is
    deliberate: integer addition and min/max give the same answer in ANY order,
    so the merged parallel result is bit for bit identical to the serial one,
    no matter which worker finishes first.
    """
    return {
        "lines": 0,            # every line seen, valid or not
        "valid": 0,
        "malformed": 0,
        "pages": Counter(),    # page -> request count
        "page_time": Counter(),  # page -> sum of response time in ms (integer)
        "clients": Counter(),  # client -> request count
        "status": Counter(),   # status code -> count
        "hour_total": [0] * 24,
        "hour_errors": [0] * 24,  # status >= 400
        "client_first": {},    # client -> earliest timestamp seen
        "client_last": {},     # client -> latest timestamp seen
    }


def parse_line(line):
    """Parse one raw line (bytes, without the trailing newline).

    Returns (timestamp, hour, client, page, status, ms) or None if malformed.
    Malformed lines are counted and skipped, never allowed to crash the run.
    """
    fields = line.split()
    if len(fields) != 7:
        return None
    date, time, client, method, page, status, ms = fields

    # date: YYYY-MM-DD
    if len(date) != 10 or date[4:5] != b"-" or date[7:8] != b"-" or not date.replace(b"-", b"").isdigit():
        return None
    # time: HH:MM:SS
    if len(time) != 8 or time[2:3] != b":" or time[5:6] != b":" or not time.replace(b":", b"").isdigit():
        return None
    hour = int(time[:2])
    if hour > 23:
        return None
    # client: dotted IPv4 style, ASCII only
    if client.count(b".") != 3 or not client.isascii():
        return None
    if method not in METHODS:
        return None
    if not page.startswith(b"/") or not page.isascii():
        return None
    if len(status) != 3 or not status.isdigit():
        return None
    status = int(status)
    if status < 100 or status > 599:
        return None
    # isdigit() rejects negatives, decimals and junk
    if not ms.isdigit() or len(ms) > 7:
        return None

    ts = (date + b" " + time).decode("ascii")
    return ts, hour, client.decode("ascii"), page.decode("ascii"), status, int(ms)


def process_lines(lines, part):
    """Parse an iterable of raw lines and fold them into the partial result."""
    pages = part["pages"]
    page_time = part["page_time"]
    clients = part["clients"]
    status_c = part["status"]
    hour_total = part["hour_total"]
    hour_errors = part["hour_errors"]
    first = part["client_first"]
    last = part["client_last"]

    n = valid = malformed = 0
    for line in lines:
        n += 1
        rec = parse_line(line)
        if rec is None:
            malformed += 1
            continue
        ts, hour, client, page, status, ms = rec
        valid += 1
        pages[page] += 1
        page_time[page] += ms
        clients[client] += 1
        status_c[status] += 1
        hour_total[hour] += 1
        if status >= 400:
            hour_errors[hour] += 1
        f = first.get(client)
        if f is None or ts < f:
            first[client] = ts
        l = last.get(client)
        if l is None or ts > l:
            last[client] = ts

    part["lines"] += n
    part["valid"] += valid
    part["malformed"] += malformed
    return part


def merge(into, part):
    """Merge partial result `part` into `into`. Order independent by design."""
    into["lines"] += part["lines"]
    into["valid"] += part["valid"]
    into["malformed"] += part["malformed"]
    into["pages"].update(part["pages"])
    into["page_time"].update(part["page_time"])
    into["clients"].update(part["clients"])
    into["status"].update(part["status"])
    for h in range(24):
        into["hour_total"][h] += part["hour_total"][h]
        into["hour_errors"][h] += part["hour_errors"][h]
    first, last = into["client_first"], into["client_last"]
    for c, ts in part["client_first"].items():
        f = first.get(c)
        if f is None or ts < f:
            first[c] = ts
    for c, ts in part["client_last"].items():
        l = last.get(c)
        if l is None or ts > l:
            last[c] = ts
    return into


def build_report(part):
    """Turn the merged partial result into the morning report.

    Ties are broken by name so the ranking is deterministic.
    """
    top_pages = sorted(part["pages"].items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_N]
    top_clients = sorted(part["clients"].items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_N]

    means = {p: part["page_time"][p] / c for p, c in part["pages"].items()}
    slowest = sorted(means.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_N]

    hourly = []
    for h in range(24):
        tot, err = part["hour_total"][h], part["hour_errors"][h]
        hourly.append({
            "hour": h,
            "requests": tot,
            "errors": err,
            "error_rate": round(err / tot, 6) if tot else 0.0,
        })

    return {
        "summary": {
            "total_lines": part["lines"],
            "valid_lines": part["valid"],
            "malformed_lines": part["malformed"],
            "distinct_pages": len(part["pages"]),
            "distinct_clients": len(part["clients"]),
        },
        "top_pages": [{"page": p, "requests": c} for p, c in top_pages],
        "busiest_clients": [
            {"client": c, "requests": n,
             "first_seen": part["client_first"][c], "last_seen": part["client_last"][c]}
            for c, n in top_clients
        ],
        "slowest_endpoints": [
            {"page": p, "mean_ms": round(m, 3), "requests": part["pages"][p]} for p, m in slowest
        ],
        "errors_per_hour": hourly,
        "status_codes": {str(k): v for k, v in sorted(part["status"].items())},
    }


def canonical(part):
    """A fully sorted, comparable form of the WHOLE partial result.

    verify.py compares this, not just the top 10 tables, so a single lost or
    double counted line anywhere would be caught.
    """
    return {
        "lines": part["lines"],
        "valid": part["valid"],
        "malformed": part["malformed"],
        "pages": sorted(part["pages"].items()),
        "page_time": sorted(part["page_time"].items()),
        "clients": sorted(part["clients"].items()),
        "status": sorted(part["status"].items()),
        "hour_total": list(part["hour_total"]),
        "hour_errors": list(part["hour_errors"]),
        "client_first": sorted(part["client_first"].items()),
        "client_last": sorted(part["client_last"].items()),
    }
