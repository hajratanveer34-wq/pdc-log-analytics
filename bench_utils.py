"""bench_utils.py: timing helper and hardware description shared by the benchmark scripts."""
import os
import platform
import statistics
import time


def median_time(fn, repeats=5):
    """Run fn() `repeats` times and return (median seconds, all times)."""
    times = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn()
        times.append(time.perf_counter() - t0)
    return statistics.median(times), times


def _cpu_model():
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def _ram_gb():
    try:
        import psutil  # optional
        return round(psutil.virtual_memory().total / 1e9, 1)
    except Exception:
        pass
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal"):
                    return round(int(line.split()[1]) * 1024 / 1e9, 1)
    except OSError:
        pass
    return "unknown"


def physical_cores():
    try:
        import psutil
        n = psutil.cpu_count(logical=False)
        if n:
            return n
    except Exception:
        pass
    return None


def hardware_info():
    return {
        "cpu_model": _cpu_model(),
        "logical_cores": os.cpu_count(),
        "physical_cores": physical_cores() or "unknown (install psutil)",
        "ram_gb": _ram_gb(),
        "os": platform.platform(),
        "python": platform.python_version(),
    }


def hardware_text():
    h = hardware_info()
    return (f"CPU: {h['cpu_model']} | logical cores: {h['logical_cores']} | physical cores: {h['physical_cores']} "
            f"| RAM: {h['ram_gb']} GB | OS: {h['os']} | Python {h['python']}")
