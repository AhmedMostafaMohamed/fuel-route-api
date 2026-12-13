from __future__ import annotations

import contextvars
from collections import Counter
from contextlib import contextmanager

import requests
from django.conf import settings

_session: requests.Session | None = None
_calls: contextvars.ContextVar[Counter | None] = contextvars.ContextVar("upstream_calls", default=None)


def session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers["User-Agent"] = settings.ROUTING["USER_AGENT"]
    return _session


def record_call(service: str) -> None:
    counter = _calls.get()
    if counter is not None:
        counter[service] += 1


@contextmanager
def count_calls():
    counter: Counter = Counter()
    token = _calls.set(counter)
    try:
        yield counter
    finally:
        _calls.reset(token)
