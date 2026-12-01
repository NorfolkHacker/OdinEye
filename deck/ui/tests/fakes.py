"""Test doubles shared by several test files (import as `from fakes import ...`)."""
from concurrent.futures import Future

import requests


class FakeResp:
    def __init__(self, status=200, json_data=None, content=b""):
        self.status_code = status
        self._json = json_data
        self.content = content

    def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json


class FakeHttp:
    """Stands in for the `requests` module: .get/.post routed by (method, url)."""

    def __init__(self):
        self.routes = {}
        self.calls = []

    def on(self, method, url, resp):
        self.routes[(method, url)] = resp
        return self

    def _do(self, method, url, **kw):
        self.calls.append((method, url, kw))
        r = self.routes.get((method, url))
        if r is None:
            raise requests.ConnectionError(f"no route {method} {url}")
        if isinstance(r, Exception):
            raise r
        return r

    def get(self, url, **kw):
        return self._do("GET", url, **kw)

    def post(self, url, **kw):
        return self._do("POST", url, **kw)


class SyncExecutor:
    """Runs submitted work immediately; returns a completed Future."""

    def submit(self, fn, *args):
        f = Future()
        try:
            f.set_result(fn(*args))
        except Exception as e:  # noqa: BLE001
            f.set_exception(e)
        return f

    def shutdown(self, wait=True, cancel_futures=False):
        pass
