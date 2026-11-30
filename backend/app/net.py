import queue
import random
import re
import ssl
import threading
import time
from contextlib import contextmanager

import requests
import urllib3
from requests.adapters import HTTPAdapter

from . import config

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}


class RateLimited(Exception):
    pass


_pace_lock = threading.Lock()
_delay = [config.DELAY]


def _pace():
    return _delay[0] + random.uniform(0, 0.4)


def _slow_down():
    with _pace_lock:
        _delay[0] = min(max(_delay[0] * 2, config.DELAY), config.MAX_DELAY)


def _speed_up():
    with _pace_lock:
        _delay[0] = max(config.DELAY, _delay[0] * 0.9)


def _legacy_ctx():
    c = ssl.create_default_context()
    c.check_hostname = False
    c.verify_mode = ssl.CERT_NONE
    c.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
    try:
        c.set_ciphers("DEFAULT:@SECLEVEL=0")
    except ssl.SSLError:
        try:
            c.set_ciphers("DEFAULT:@SECLEVEL=1")
        except ssl.SSLError:
            pass
    try:
        c.minimum_version = ssl.TLSVersion.TLSv1
    except (ValueError, AttributeError):
        pass
    return c


class LegacySSLAdapter(HTTPAdapter):
    def init_poolmanager(self, *a, **kw):
        kw["ssl_context"] = _legacy_ctx()
        return super().init_poolmanager(*a, **kw)

    def proxy_manager_for(self, proxy, **kw):
        kw["ssl_context"] = _legacy_ctx()
        return super().proxy_manager_for(proxy, **kw)


def new_session():
    sess = requests.Session()
    sess.headers.update(HEADERS)
    sess.mount("https://", LegacySSLAdapter(max_retries=0))
    return sess


def describe_exc(e):
    t = str(e)
    low = t.lower()
    if isinstance(e, requests.exceptions.ProxyError):
        why = "lỗi proxy"
    elif isinstance(e, requests.exceptions.SSLError):
        why = "lỗi SSL"
    elif isinstance(e, requests.exceptions.Timeout):
        why = "hết thời gian chờ"
    elif "10054" in t or "reset" in low or "forcibly closed" in low:
        why = "máy chủ ngắt kết nối"
    elif "getaddrinfo" in low or "name resolution" in low or "11001" in t:
        why = "không phân giải được tên miền"
    elif "refused" in low or "10061" in t:
        why = "máy chủ từ chối kết nối"
    else:
        why = type(e).__name__
    m = re.search(r"\(Caused by (.+?)\)?$", t)
    detail = (m.group(1) if m else t)[:160]
    return f"Lỗi kết nối máy chủ ({why}): {detail}"


def req(sess, method, url, **kw):
    waits = 0
    conn_fails = 0
    kw.setdefault("timeout", 30)
    while True:
        time.sleep(_pace())
        try:
            r = sess.request(method, url, verify=False, **kw)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
            conn_fails += 1
            if conn_fails >= config.CONN_RETRY:
                raise
            time.sleep(5 * conn_fails)
            continue
        if r.status_code != 429:
            _speed_up()
            return r
        _slow_down()
        waits += 1
        if waits > 1:
            raise RateLimited()
        ra = r.headers.get("Retry-After", "")
        time.sleep(min(int(ra) if ra.isdigit() else 20, 30))


class Slot:
    def __init__(self):
        self.sess = new_session()
        self.ready = False
        self.mst_page = None
        self.used = time.time()

    def reset(self):
        try:
            self.sess.close()
        except Exception:
            pass
        self.sess = new_session()
        self.ready = False
        self.mst_page = None

    def close(self):
        try:
            self.sess.close()
        except Exception:
            pass


class SlotPool:
    def __init__(self, maxsize=8):
        self.q = queue.LifoQueue()
        self.maxsize = maxsize

    @contextmanager
    def take(self):
        try:
            s = self.q.get_nowait()
            if time.time() - s.used > config.SESSION_IDLE_RESET:
                s.reset()
        except queue.Empty:
            s = Slot()
        healthy = True
        try:
            yield s
        except Exception:
            healthy = False
            raise
        finally:
            s.used = time.time()
            if healthy and self.q.qsize() < self.maxsize:
                self.q.put(s)
            else:
                s.close()


LIMIT = threading.BoundedSemaphore(max(1, config.MAX_PARALLEL))
