"""The local dashboard server: the token and Origin checks, one refresh at a time, the
file:// fallback, and that neither it nor its steps can reach paper_mix's orders."""

import http.client
import inspect
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import UTC, datetime
from pathlib import Path

from intraday_research import dashboard, dashboard_server, job_lock

PAGE = '<html><head><meta name="refresh-token" content=""></head><body>page</body></html>'


class FakeRun:
    def __init__(self, gate=None):
        self.calls, self.gate = [], gate

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw["env"].get(job_lock.HELD)))
        if self.gate:
            self.gate.wait(5)
        return subprocess.CompletedProcess(cmd, 0, "done\n", "")


class Server(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        page = Path(self.tmp.name) / "index.html"
        page.write_text(PAGE)
        self.lock = Path(self.tmp.name) / "jobs.lock"
        self.run = FakeRun()
        self.server = dashboard_server.Server(("127.0.0.1", 0), page, self.run, self.lock)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def ask(self, method, path, host=None, origin="same", token=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": host or f"127.0.0.1:{self.port}"}
        if origin:
            headers["Origin"] = f"http://127.0.0.1:{self.port}" if origin == "same" else origin
        if token is not None:
            headers["X-Refresh-Token"] = token
        c.request(method, path, headers=headers)
        r = c.getresponse()
        body = r.read().decode()
        c.close()
        return r.status, body

    def test_the_page_carries_this_process_token(self):
        status, body = self.ask("GET", "/", origin=None)
        self.assertEqual(status, 200)
        self.assertIn(f'content="{self.server.token}"', body)

    def test_a_refresh_needs_the_token(self):
        self.assertEqual(self.ask("POST", "/refresh")[0], 403)
        self.assertEqual(self.ask("POST", "/refresh", token="wrong")[0], 403)
        self.assertEqual(self.run.calls, [])
        status, body = self.ask("POST", "/refresh", token=self.server.token)
        self.assertEqual(status, 200)
        self.assertEqual([s["step"] for s in json.loads(body)["steps"]],
                         ["ledger catch-up", "X3 watch book", "dashboard build"])  # fmt: skip
        modules = [cmd[cmd.index("-m") + 1 :] for cmd, _ in self.run.calls]
        self.assertEqual(modules, [["intraday_research.paper_ledger", "run", "--catch-up"],
                                   ["intraday_research.noise_band_watch", "run"],
                                   ["intraday_research.dashboard"]])  # fmt: skip
        self.assertEqual({held for _, held in self.run.calls}, {"1"})

    def test_other_sites_are_refused(self):
        t = self.server.token
        self.assertEqual(
            self.ask("POST", "/refresh", origin="https://evil.example", token=t)[0], 403
        )
        self.assertEqual(self.ask("POST", "/refresh", origin=None, token=t)[0], 403)
        self.assertEqual(self.ask("GET", "/", host="evil.example:8777", origin=None)[0], 403)
        self.assertEqual(self.ask("POST", "/refresh", host="evil.example", token=t)[0], 403)
        self.assertEqual(self.run.calls, [])
        ok = self.ask("POST", "/refresh", host=f"localhost:{self.port}",
                      origin=f"http://localhost:{self.port}", token=t)  # fmt: skip
        self.assertEqual(ok[0], 200)

    def test_one_refresh_at_a_time_and_never_alongside_the_hourly_job(self):
        gate = threading.Event()
        self.server.runner = FakeRun(gate)
        first = threading.Thread(target=self.ask, args=("POST", "/refresh"),
                                 kwargs={"token": self.server.token})  # fmt: skip
        first.start()
        while not self.server.runner.calls:
            pass
        status, body = self.ask("POST", "/refresh", token=self.server.token)
        self.assertEqual(status, 409)
        self.assertIn("already running", json.loads(body)["message"])
        gate.set()
        first.join()
        with job_lock.hold(wait=0, path=self.lock):  # the hourly job is running
            status, body = self.ask("POST", "/refresh", token=self.server.token)
        self.assertEqual(status, 409)
        self.assertIn("hourly dashboard job", json.loads(body)["message"])


class Page(unittest.TestCase):
    def test_a_page_opened_as_a_file_explains_how_to_start_the_server(self):
        results = {spec["id"]: {"error": "offline"} for spec in dashboard.ACCOUNTS}
        page = dashboard.render(results, datetime(2026, 10, 29, tzinfo=UTC))
        self.assertIn('<meta name="refresh-token" content="">', page)
        self.assertIn('location.protocol === "file:"', page)
        self.assertIn("Refresh needs the local dashboard server. Open http://127.0.0.1:8777/", page)
        self.assertIn("Last refreshed", page)


class NeverTrades(unittest.TestCase):
    def test_the_server_does_not_import_paper_mix(self):
        code = ("import sys, intraday_research.dashboard_server; "
                "print('intraday_research.paper_mix' in sys.modules)")  # fmt: skip
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                             check=True)  # fmt: skip
        self.assertEqual(out.stdout.strip(), "False")

    def test_no_refresh_step_can_send_an_order(self):
        from intraday_research import noise_band_watch, paper_ledger

        steps = {m for _, m, _ in dashboard_server.STEPS}
        self.assertNotIn("intraday_research.paper_mix", steps)
        for module in [dashboard_server, paper_ledger, noise_band_watch, dashboard]:
            src = inspect.getsource(module)
            for call in [".post(", "paper_mix.submit", "paper_mix.run(", "paper_mix.plan("]:
                self.assertNotIn(call, src, (module.__name__, call))


if __name__ == "__main__":
    unittest.main()
