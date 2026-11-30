import base64
import hashlib
import hmac
import json
import time

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from . import config

_google_req = google_requests.Request()


def _b64e(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def verify_google_credential(credential):
    if not config.GOOGLE_CLIENT_ID:
        raise ValueError("Máy chủ chưa cấu hình GOOGLE_CLIENT_ID.")
    info = google_id_token.verify_oauth2_token(credential, _google_req, config.GOOGLE_CLIENT_ID,
                                               clock_skew_in_seconds=10)
    if info.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise ValueError("Token Google không hợp lệ.")
    email = (info.get("email") or "").strip()
    if not email or not info.get("email_verified"):
        raise ValueError("Tài khoản Google chưa xác minh email.")
    return {"email": email, "name": info.get("name") or "", "picture": info.get("picture") or ""}


def make_session(email):
    exp = int(time.time() + config.SESSION_HOURS * 3600)
    body = _b64e(json.dumps({"e": email, "x": exp}, separators=(",", ":")).encode())
    sig = _b64e(hmac.new(config.SESSION_SECRET.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}", exp


def read_session(token):
    try:
        body, sig = (token or "").split(".", 1)
        good = _b64e(hmac.new(config.SESSION_SECRET.encode(), body.encode(),
                              hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            return None
        data = json.loads(_b64d(body))
        if int(data.get("x", 0)) < time.time():
            return None
        return data.get("e") or None
    except Exception:
        return None
