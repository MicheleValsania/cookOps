"""Work done after the request, in small thread pools of the web process.

The phone's reception photos are read here (apps/traccia/reception.py) and the Drive import runs here, so a
request never waits on Drive or the AI (gunicorn stops a request after 120 s). What a restart interrupts is
picked up by cron (`read_reception_documents`). Tests and dry runs set BACKGROUND_INLINE to run it at once.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from django.conf import settings
from django.db import close_old_connections, transaction

logger = logging.getLogger(__name__)

# name -> number of threads. Reading calls the AI: two at a time is enough and stays under its rate limits.
POOLS = {"reading": 2, "drive-import": 1}
_executors: dict[str, ThreadPoolExecutor] = {}
_lock = Lock()


def inline() -> bool:
    return bool(getattr(settings, "BACKGROUND_INLINE", False))


def _executor(name: str) -> ThreadPoolExecutor:
    with _lock:
        if name not in _executors:
            _executors[name] = ThreadPoolExecutor(max_workers=POOLS.get(name, 1), thread_name_prefix=f"bg-{name}")
        return _executors[name]


def _run(fn, args) -> None:
    close_old_connections()
    try:
        fn(*args)
    except Exception:  # logged; what was left is picked up again by cron
        logger.exception("Background job failed: %s", getattr(fn, "__name__", fn))
    finally:
        close_old_connections()


def submit(pool: str, fn, *args) -> None:
    """Run fn(*args) in the pool once the current transaction is saved (at once outside a transaction)."""

    def start():
        if inline():
            fn(*args)
            return
        _executor(pool).submit(_run, fn, args)

    transaction.on_commit(start)
