import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import healthcheck as h


class HealthTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for key, text in {
            "stat": "cpu 10 1 4 20 2 0 0 0 2 0\n",
            "meminfo": "MemTotal: 1000 kB\nMemAvailable: 600 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n",
            "loadavg": "0.12 0.4 1.21 1/100 100\n",
            "uptime": "90061.08 125000.9\n",
        }.items():
            (self.root / key).write_text(text)
        for item in (patch.object(h, "PROC", self.root),
                     patch.object(h.time, "sleep", self.advance),
                     patch.object(h.sys, "platform", "linux"),
                     patch.object(h, "disk", return_value=33)):
            item.start()
            self.addCleanup(item.stop)

    def advance(self, seconds):
        (self.root / "stat").write_text("cpu 30 1 4 90 12 0 0 0 15 0\n")

    def run_cli(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = h.main(args)
        return code, buf.getvalue()

    def test_snapshot(self):
        code, raw = self.run_cli("--json")
        self.assertEqual(code, 0)
        values = [r["value"] for r in json.loads(raw)["checks"]]
        self.assertEqual(values, [20, 40, None, 33, [0.12, 0.4, 1.21], 90061])

    def test_text(self):
        _, text = self.run_cli()
        self.assertIn("1d 1h 1m", text)
        self.assertIn("disabled", text)

    def test_warning(self):
        h.disk.return_value = 80
        self.assertEqual(self.run_cli()[0], 1)

    def test_critical_beats_unknown(self):
        h.disk.return_value = 95
        (self.root / "loadavg").unlink()
        code, text = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("UNKNOWN", text)

    def test_bad_input(self):
        (self.root / "uptime").write_text("invalid")
        h.disk.side_effect = PermissionError()
        code, raw = self.run_cli("--json")
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(raw)["checks"][3]["status"], "UNKNOWN")

    def test_swap(self):
        (self.root / "meminfo").write_text("SwapTotal: 200 kB\nSwapFree: 30 kB\n")
        self.assertEqual(h.memory(True), 85)
        with self.assertRaises(KeyError):
            h.memory()

    def test_stalled_clock(self):
        with patch.object(h.time, "sleep"):
            self.assertEqual(self.run_cli()[0], 3)

    @patch.object(subprocess, "run")
    def test_failed_service_redacted(self, run):
        run.return_value = subprocess.CompletedProcess([], 3, "failed\n")
        code, raw = self.run_cli("--service", "private.service", "--redact", "--json")
        self.assertEqual(code, 2)
        self.assertNotIn("private", raw)
        self.assertIn("service-1", raw)
        self.assertEqual(run.call_args.args[0], ["systemctl", "is-active", "--", "private.service"])

    @patch.object(subprocess, "run")
    def test_states(self, run):
        for state, expected in (("active", "OK"), ("activating", "WARN"), ("inactive", "CRIT")):
            run.return_value = subprocess.CompletedProcess([], 0, state)
            self.assertEqual(h.service("demo")[0], expected)
        run.side_effect = subprocess.TimeoutExpired("systemctl", 4)
        self.assertEqual(self.run_cli("--service", "demo")[0], 3)

    def test_usage(self):
        for args in (["--warning", "96"], ["--critical", "101"], ["--service", "--all"],
                     ["--service", "bad name"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                h.parse(args)

    def test_percent(self):
        self.assertEqual(h.percent(30, 40), 75)
        with self.assertRaises(ValueError):
            h.percent(0, 0)

    @patch.object(h.sys, "platform", "win32")
    def test_other_platform(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.run_cli()[0], 3)


if __name__ == "__main__":
    unittest.main()
