import threading
from collections import Counter

import requests

from . import config


class UsageReporter:
    def __init__(self):
        self.lock = threading.Lock()
        self.pending = Counter()
        self.wake = threading.Event()
        self.closed = False
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    @staticmethod
    def enabled():
        return bool(config.USAGE_URL) and bool(config.USAGE_KEY)

    def add(self, email, n=1):
        if n <= 0 or not email or not self.enabled():
            return
        with self.lock:
            self.pending[email] += int(n)

    def flush_soon(self):
        self.wake.set()

    def _send_one(self, email, n):
        try:
            r = requests.post(config.USAGE_URL, timeout=20, json={
                "key": config.USAGE_KEY, "email": email, "count": n,
                "app": config.APP_NAME, "version": config.APP_VERSION})
            return r.status_code == 200 and '"ok":true' in r.text.replace(" ", "")
        except Exception:
            return False

    def flush(self):
        with self.lock:
            batch, self.pending = dict(self.pending), Counter()
        failed = {}
        for email, n in batch.items():
            if not self._send_one(email, n):
                failed[email] = n
        if failed:
            with self.lock:
                for email, n in failed.items():
                    self.pending[email] += n

    def _loop(self):
        while not self.closed:
            self.wake.wait(config.USAGE_FLUSH_SECS)
            self.wake.clear()
            self.flush()

    def close(self):
        self.closed = True
        self.wake.set()
        self.flush()


USAGE = UsageReporter()
