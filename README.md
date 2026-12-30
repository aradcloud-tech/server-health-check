# AradCloud Server Health Check

[Visit the project website](https://aradcloud-tech.github.io/server-health-check/) for sample output, copyable commands and the CLI reference.

A read-only Linux snapshot for the moment someone asks, “Is the server running out of resources?” Check CPU, RAM, swap, one filesystem, load, uptime and optional systemd services in one command. Runs as an ordinary user with Python 3.9+ and a mounted `/proc`. No package installation, telemetry or network probes.

## Quick start

From the repository directory on Linux, run:

```sh
python3 healthcheck.py
python3 healthcheck.py --path /var --service nginx.service --service ssh.service
python3 healthcheck.py --warning 75 --critical 90 --json --redact > report.json
```

Choose services that should be active on **your** host. Unit names vary between distributions. Without `--service`, the tool never calls systemctl. Each optional check has a four-second timeout.

### Example output with simulated readings

```text
AradCloud Server Health Check | 2026-01-01T10:00:00+00:00 | WARN
OK       cpu                    20.00%
OK       ram                    40.00%
OK       swap                   disabled
WARN     disk                   86.00%
OK       load                   0.12 / 0.4 / 1.21 (1/5/15 min)
OK       uptime                 1d 1h 1m
OK       nginx.service          active
```

### How to interpret a reading

| Check | Meaning | Next question |
| --- | --- | --- |
| CPU | One-second change in aggregate CPU counters. Excludes idle and I/O wait, includes steal. | Does a second sample show the same pressure? |
| RAM | 100 × (MemTotal − MemAvailable) / MemTotal | Is available memory falling over time? |
| Swap | Used fraction of configured swap. Disabled swap is OK with a null JSON value. | Is there current paging activity? Occupancy alone cannot tell you. |
| Disk | Used / (used + available) for the filesystem containing `--path` | Is the affected data on this mount? Inodes are separate. |
| Load | Linux load averages over 1, 5 and 15 minutes | Compare with available CPUs and check for blocked I/O. |
| Uptime | Time since boot in seconds in JSON | Did a recent restart change the baseline? |
| Service | Local `systemctl is-active` state | Does the application itself respond? |

Use this on a host or VM. Containers may expose host counters rather than container limits. Point `--path` at a local mount. A snapshot cannot establish a trend or diagnose an outage by itself.

## Exit codes and automation

| Code | Status | Condition |
| --- | --- | --- |
| 0 | OK | All checks passed |
| 1 | WARN | Usage at or above 80% by default, or a service starting or reloading |
| 2 | CRIT | Usage at or above 95% by default, or a service failed, inactive or stopping |
| 3 | UNKNOWN | A measurement could not be collected or the platform is unsupported |

CRIT takes precedence over UNKNOWN, then WARN, then OK. Thresholds apply to percentages only. Invalid arguments produce a usage error on stderr with code 2 and no JSON. Check for a valid report before interpreting the status.

Reports omit the hostname, IP addresses, paths and logs. `--redact` also replaces service labels with numbers in input order. Review timestamps and resource figures before sharing.

## Tests

```sh
python3 -B -m unittest -v test_healthcheck
```

Tests use temporary proc fixtures and simulated systemd responses. They do not start or stop services.

## راهنمای فارسی

برای اجرا در لینوکس، دستور `python3 healthcheck.py` را در پوشه ابزار اجرا کنید. برای بررسی دیسکی که داده‌های برنامه روی آن قرار دارد، مسیر را با `--path` مشخص کنید. برای گرفتن گزارش قابل اشتراک از `--json --redact` استفاده کنید و قبل از ارسال، محتوای گزارش را بازبینی کنید.

- برای بررسی یک هشدار تکراری، [راهنمای مانیتورینگ سرور آرادکلاد](https://aradcloud.com/blog/learning/server-monitoring-guide/) را بخوانید.
- اگر فضای دیسک کم است، [راهنمای بررسی پر شدن دیسک لینوکس](https://aradcloud.com/blog/learning/linux-disk-full/) به پیدا کردن علت کمک می‌کند.

## English reading notes

The two Persian guides above cover server monitoring and Linux disk usage. If you are comparing VM sizes, use sustained measurements from several workload cycles before choosing a [Linux VPS configuration](https://aradcloud.com/products/virtual-private-server/linux/).
