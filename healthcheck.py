"""AradCloud Server Health Check. Read-only Linux snapshot, Python 3.9+."""
import argparse
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

PROC = Path("/proc")
CODES = {"OK": 0, "WARN": 1, "CRIT": 2, "UNKNOWN": 3}


def cpu_ticks():
    fields = (PROC / "stat").read_text().splitlines()[0].split()
    if fields[0] != "cpu" or len(fields) < 5:
        raise ValueError
    # guest and guest_nice are already counted in user and nice.
    return tuple(map(int, fields[1:9]))


def cpu_percent():
    first = cpu_ticks()
    time.sleep(1)
    last = cpu_ticks()
    if len(first) != len(last):
        raise ValueError
    delta = [b - a for a, b in zip(first, last)]
    if min(delta) < 0:
        raise ValueError
    idle = sum(delta[3:5])  # idle and iowait
    return percent(sum(delta) - idle, sum(delta))


def percent(used, total):
    if not 0 <= used <= total or total <= 0:
        raise ValueError
    return 100 * used / total


def memory(swap=False):
    data = {}
    for line in (PROC / "meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}:
            data[key] = int(value.split()[0])
    total, free = ("SwapTotal", "SwapFree") if swap else ("MemTotal", "MemAvailable")
    if swap and data[total] == 0:
        return None
    return percent(data[total] - data[free], data[total])


def disk(path):
    usage = shutil.disk_usage(path)
    return percent(usage.used, usage.used + usage.free)


def load():
    values = list(map(float, (PROC / "loadavg").read_text().split()[:3]))
    if len(values) != 3 or not all(math.isfinite(x) and x >= 0 for x in values):
        raise ValueError
    return values


def uptime():
    return int(float((PROC / "uptime").read_text().split()[0]))


def service(unit):
    result = subprocess.run(
        ["systemctl", "is-active", "--", unit], capture_output=True,
        text=True, timeout=4, check=False,
    )
    state = result.stdout.strip()
    if state == "active" and result.returncode == 0:
        return "OK", state
    if state in ("inactive", "failed", "deactivating"):
        return "CRIT", state
    if state in ("activating", "reloading"):
        return "WARN", state
    raise ValueError


def snapshot(args):
    rows = []

    def check(name, read, kind="percent"):
        status = "OK"
        try:
            value = read()
            if kind == "percent" and value is not None:
                value = round(value, 2)
                if value >= args.critical:
                    status = "CRIT"
                elif value >= args.warning:
                    status = "WARN"
            elif kind == "state":
                status, value = value
            elif kind == "seconds" and value < 0:
                raise ValueError
        except (OSError, ValueError, KeyError, IndexError, OverflowError,
                subprocess.TimeoutExpired):
            status, value = "UNKNOWN", None
        rows.append(dict(check=name, status=status, value=value, unit=kind))

    check("cpu", cpu_percent)
    check("ram", memory)
    check("swap", lambda: memory(True))
    check("disk", lambda: disk(args.path))
    check("load", load, "1/5/15 min")
    check("uptime", uptime, "seconds")
    for number, unit in enumerate(args.service, 1):
        label = f"service-{number}" if args.redact else unit
        check(label, lambda: service(unit), "state")
    # Keep known critical failures visible even when another check is missing.
    statuses = {row["status"] for row in rows}
    overall = next(s for s in ("CRIT", "UNKNOWN", "WARN", "OK") if s in statuses)
    return dict(timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                status=overall, warning=args.warning, critical=args.critical, checks=rows)


def render(report):
    print(f"AradCloud Server Health Check | {report['timestamp']} | {report['status']}")
    for row in report["checks"]:
        value, unit = row["value"], row["unit"]
        if value is None:
            output = "disabled" if row["status"] == "OK" else "unavailable"
        elif unit == "seconds":
            output = f"{value // 86400}d {value // 3600 % 24}h {value // 60 % 60}m"
        elif unit == "percent":
            output = f"{value:.2f}%"
        elif isinstance(value, list):
            output = " / ".join(map(str, value)) + " (1/5/15 min)"
        else:
            output = value
        print(f"{row['status']:<8} {row['check']:<22} {output}")


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print a JSON report")
    parser.add_argument("--path", default="/", help="local filesystem path (default /)")
    parser.add_argument("--service", action="append", default=[], metavar="UNIT",
                        help="systemd service to check, repeat for more")
    parser.add_argument("--redact", action="store_true", help="replace service names with numbers")
    parser.add_argument("--warning", type=int, default=80)
    parser.add_argument("--critical", type=int, default=95)
    args = parser.parse_args(argv)
    if not 0 < args.warning < args.critical <= 100:
        parser.error("expected 0 < warning < critical <= 100")
    for name in args.service:
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@:-]{0,254}", name):
            parser.error("expected a single service name such as nginx.service")
    return args


def main(argv=None):
    args = parse(argv)
    if not sys.platform.startswith("linux"):
        print("Linux with /proc is required.", file=sys.stderr)
        return CODES["UNKNOWN"]
    report = snapshot(args)
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        render(report)
    return CODES[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
