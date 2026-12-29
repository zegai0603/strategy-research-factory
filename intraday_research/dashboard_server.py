"""Local dashboard server with a Refresh button; it never trades.

Serves `runs/dashboard/index.html` at http://127.0.0.1:8777/ (bound to 127.0.0.1 only). POST
/refresh runs a fixed sequence, with nothing taken from the request: the paper ledger's
catch-up (`paper_ledger run --catch-up`, which never plans), the X3 watch book, then the
dashboard build, each as a subprocess under the shared job lock (`job_lock`), and returns each
step's result as JSON. Standard library only: it never imports `paper_mix`, and none of its
steps can send an order.

Requests are refused unless their Host is 127.0.0.1 or localhost on this port; a refresh also
needs a same-host Origin and the random token this process embeds in the page it serves, so
another website cannot trigger one. One refresh runs at a time.
"""

import json
import os
import secrets
import subprocess
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from intraday_research import job_lock

HOST, PORT = "127.0.0.1", 8777
PAGE = Path("runs/dashboard/index.html")
STEPS = (("ledger catch-up", "intraday_research.paper_ledger", ("run", "--catch-up")),
         ("X3 watch book", "intraday_research.noise_band_watch", ("run",)),
         ("dashboard build", "intraday_research.dashboard", ()))  # fmt: skip
STEP_TIMEOUT = 240
EMPTY_TOKEN = '<meta name="refresh-token" content="">'


def tail(text, lines=12):
    return "\n".join(text.strip().splitlines()[-lines:])


class Server(ThreadingHTTPServer):
    def __init__(self, address=(HOST, PORT), page=PAGE, runner=subprocess.run, lock=job_lock.PATH):
        super().__init__(address, Handler)
        self.page, self.runner, self.lock_path = Path(page), runner, lock
        self.token = secrets.token_urlsafe(32)
        self.running = threading.Lock()

    def hosts(self):
        port = self.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def refresh(self):
        """(status, body): run every step in order, once, unless a refresh or job is running."""
        if not self.running.acquire(blocking=False):
            return 409, {"running": True, "message": "A refresh is already running."}
        try:
            with job_lock.hold(wait=0, path=self.lock_path):
                env = {**os.environ, job_lock.HELD: "1"}
                steps = []
                for name, module, args in STEPS:
                    cmd = [sys.executable, "-W", "ignore", "-m", module, *args]
                    try:
                        p = self.runner(cmd, capture_output=True, text=True, env=env,
                                        timeout=STEP_TIMEOUT)  # fmt: skip
                        steps.append({"step": name, "ok": p.returncode == 0,
                                      "output": tail(p.stdout + p.stderr)})  # fmt: skip
                    except subprocess.TimeoutExpired:
                        steps.append({"step": name, "ok": False,
                                      "output": f"stopped after {STEP_TIMEOUT} s"})  # fmt: skip
            return 200, {"ok": all(s["ok"] for s in steps), "steps": steps,
                         "finished": datetime.now().astimezone().isoformat(timespec="seconds")}  # fmt: skip
        except job_lock.Busy:
            return 409, {"running": True, "message": "The hourly dashboard job or the ledger is "
                                                     "running; try again in a minute."}  # fmt: skip
        finally:
            self.running.release()


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, kind="application/json"):
        data = (json.dumps(body) if kind == "application/json" else body).encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def same_host(self, need_origin=False):
        hosts = self.server.hosts()
        origin = self.headers.get("Origin")
        if self.headers.get("Host") not in hosts:
            return False
        if origin is None:
            return not need_origin
        return origin in {f"http://{h}" for h in hosts}

    def do_GET(self):
        if not self.same_host():
            return self.send(403, {"error": "local requests only"})
        if self.path != "/":
            return self.send(404, {"error": "not found"})
        if not self.server.page.exists():
            return self.send(503, "No dashboard yet: run `uv run python -m "
                                  "intraday_research.dashboard` once.", "text/plain")  # fmt: skip
        page = self.server.page.read_text().replace(
            EMPTY_TOKEN, f'<meta name="refresh-token" content="{self.server.token}">'
        )
        return self.send(200, page, "text/html")

    def do_POST(self):
        if self.path != "/refresh":
            return self.send(404, {"error": "not found"})
        if not self.same_host(need_origin=True):
            return self.send(403, {"error": "local requests only"})
        if not secrets.compare_digest(self.headers.get("X-Refresh-Token", ""), self.server.token):
            return self.send(403, {"error": "bad token"})
        return self.send(*self.server.refresh())


def main():
    server = Server()
    print(f"{datetime.now().astimezone().isoformat(timespec='seconds')} serving "
          f"http://{HOST}:{PORT}/", flush=True)  # fmt: skip
    server.serve_forever()


if __name__ == "__main__":
    main()
