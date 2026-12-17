"""
generate_logs.py
Generates a realistic web access log with a fixed random seed.

    python generate_logs.py --lines 1000000 --out data/access_1M.log --seed 42

About 1% of lines (configurable) are deliberately damaged in several ways so
that the parser's malformed line handling is really exercised.
"""
import argparse
import os
import random

PAGES = [
    "/", "/login", "/logout", "/dashboard", "/courses", "/courses/cs101", "/courses/cs201",
    "/courses/csc334", "/courses/math101", "/library", "/library/search", "/library/catalog",
    "/admissions", "/admissions/apply", "/admissions/fees", "/results", "/results/semester",
    "/timetable", "/timetable/export", "/exams", "/exams/datesheet", "/hostel", "/hostel/rooms",
    "/transport", "/news", "/news/latest", "/events", "/jobs", "/alumni", "/contact",
    "/api/v1/students", "/api/v1/grades", "/api/v1/attendance", "/api/v1/courses",
    "/api/v1/search", "/api/v1/upload", "/api/v1/report", "/portal", "/portal/profile",
    "/portal/fees", "/portal/transcript", "/lms", "/lms/assignments", "/lms/quiz",
    "/lms/submit", "/static/app.js", "/static/style.css", "/static/logo.png",
    "/downloads/handbook.pdf", "/downloads/prospectus.pdf",
]

# Base response time (ms) per page: some endpoints are deliberately slow
SLOW = {"/api/v1/report": 900, "/api/v1/upload": 650, "/library/search": 420,
        "/timetable/export": 380, "/portal/transcript": 520, "/lms/submit": 300,
        "/api/v1/search": 260, "/downloads/handbook.pdf": 240}

METHODS = ["GET", "POST", "PUT", "DELETE", "HEAD"]
METHOD_W = [80, 14, 3, 1, 2]
STATUS = [200, 201, 301, 304, 400, 401, 403, 404, 500, 502, 503]
STATUS_W = [78, 2, 2, 6, 1.5, 1.5, 1, 5, 1.5, 0.7, 0.8]
# More traffic during the working day, little at night
HOUR_W = [2, 1, 1, 1, 1, 2, 4, 8, 14, 18, 20, 20, 17, 18, 19, 18, 15, 12, 10, 9, 8, 6, 4, 3]


def make_clients(rng, n):
    return [f"10.{rng.randint(0, 255)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}" for _ in range(n)]


def damage(rng, line):
    """Return a malformed version of a good line (several kinds of damage)."""
    kind = rng.randrange(9)
    if kind == 0:                      # truncated mid line (e.g. a crashed writer)
        return line[: rng.randint(1, max(1, len(line) - 5))]
    if kind == 1:                      # pure garbage
        return "".join(rng.choice("abcxyz#$%&*!0123") for _ in range(rng.randint(5, 40)))
    if kind == 2:                      # a missing field
        parts = line.split()
        parts.pop(rng.randrange(len(parts)))
        return " ".join(parts)
    if kind == 3:                      # an extra field
        return line + " EXTRA"
    if kind == 4:                      # bad status code
        parts = line.split()
        parts[5] = rng.choice(["2x0", "99", "999", "OK", "-"])
        return " ".join(parts)
    if kind == 5:                      # negative or non numeric response time
        parts = line.split()
        parts[6] = rng.choice(["-12", "12.5ms", "NaN", ""])
        return " ".join(parts)
    if kind == 6:                      # empty line
        return ""
    if kind == 7:                      # bad hour
        parts = line.split()
        parts[1] = "27" + parts[1][2:]
        return " ".join(parts)
    return line.replace("10.", "1\u00f00.", 1)  # non ASCII bytes in the client field


def generate(n_lines, out_path, seed=42, malformed_rate=0.01, n_clients=5000, date="2026-12-01"):
    rng = random.Random(seed)
    clients = make_clients(rng, n_clients)
    # Skewed popularity (roughly Zipf) for clients and pages
    client_w = [1.0 / (i + 1) ** 0.9 for i in range(n_clients)]
    page_w = [1.0 / (i + 1) ** 1.1 for i in range(len(PAGES))]
    rng.shuffle(page_w)

    # Timestamps: pick an hour by weight, then a random second, then sort so
    # the log is in time order like a real server log.
    hours = rng.choices(range(24), weights=HOUR_W, k=n_lines)
    secs = sorted(h * 3600 + rng.randrange(3600) for h in hours)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    batch = 100_000
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        for start in range(0, n_lines, batch):
            k = min(batch, n_lines - start)
            cs = rng.choices(clients, weights=client_w, k=k)
            ps = rng.choices(PAGES, weights=page_w, k=k)
            ms_ = rng.choices(METHODS, weights=METHOD_W, k=k)
            ss = rng.choices(STATUS, weights=STATUS_W, k=k)
            out = []
            for i in range(k):
                s = secs[start + i]
                page = ps[i]
                base = SLOW.get(page, 60)
                resp = max(1, int(rng.lognormvariate(0, 0.5) * base))
                line = f"{date} {s // 3600:02d}:{(s // 60) % 60:02d}:{s % 60:02d} {cs[i]} {ms_[i]} {page} {ss[i]} {resp}"
                if rng.random() < malformed_rate:
                    line = damage(rng, line)
                out.append(line)
            f.write("\n".join(out))
            f.write("\n")
    return out_path


def main():
    ap = argparse.ArgumentParser(description="Generate a synthetic access log")
    ap.add_argument("--lines", type=int, default=1_000_000)
    ap.add_argument("--out", default="data/access_1M.log")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--malformed-rate", type=float, default=0.01)
    a = ap.parse_args()
    generate(a.lines, a.out, a.seed, a.malformed_rate)
    print(f"wrote {a.lines:,} lines to {a.out} ({os.path.getsize(a.out) / 1e6:.1f} MB), seed={a.seed}")


if __name__ == "__main__":
    main()
