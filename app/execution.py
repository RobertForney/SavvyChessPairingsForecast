"""Request-local execution deadlines shared by scenario calculations and engines."""
from contextlib import contextmanager
from contextvars import ContextVar
import time

_deadline = ContextVar("pairing_execution_deadline", default=None)


def deadline():
    return _deadline.get()


def remaining_timeout(default):
    limit = deadline()
    return default if limit is None else max(.001, min(default, limit - time.perf_counter()))


@contextmanager
def execution_budget(seconds):
    parent = deadline()
    limit = time.perf_counter() + seconds
    token = _deadline.set(min(parent, limit) if parent is not None else limit)
    try:
        yield
    finally:
        _deadline.reset(token)
