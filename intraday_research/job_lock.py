"""One lock file shared by the hourly dashboard job, the paper ledger's `run` and the dashboard
server's Refresh, so they never write the same books or page at once. Standard library only.

The server takes the lock for its whole refresh and sets `HELD` in the environment of the
steps it runs, so those steps do not wait for a lock their parent already holds.
"""

import fcntl
import os
import time
from contextlib import contextmanager
from pathlib import Path

PATH = Path("runs/dashboard/jobs.lock")
HELD = "INTRADAY_JOB_LOCK_HELD"


class Busy(Exception):
    pass


@contextmanager
def hold(wait=900.0, path=PATH):
    """Hold the lock, waiting up to `wait` seconds for it (0: fail at once with Busy)."""
    if os.environ.get(HELD) == "1":
        yield
        return
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        deadline = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise Busy(f"{path} is held by another job") from None
                time.sleep(1)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
