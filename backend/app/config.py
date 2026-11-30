import os
import secrets


def _env(name, default=""):
    return (os.getenv(name) or default).strip()


APP_NAME = "TraCuuMST_BHXH"
APP_VERSION = _env("APP_VERSION", "W1.0")

GOOGLE_CLIENT_ID = _env("GOOGLE_CLIENT_ID")

SESSION_SECRET = _env("SESSION_SECRET") or secrets.token_urlsafe(48)
SESSION_SECRET_IS_RANDOM = not _env("SESSION_SECRET")
SESSION_HOURS = float(_env("SESSION_HOURS", "8"))

SHEET_ID = _env("SHEET_ID")
USER_SHEET_NAME = _env("USER_SHEET_NAME", "User")
PERM_CACHE_SECS = int(_env("PERM_CACHE_SECS", "60"))
PERM_STALE_SECS = int(_env("PERM_STALE_SECS", "600"))

USAGE_URL = _env("USAGE_URL")
USAGE_KEY = _env("USAGE_KEY")
USAGE_FLUSH_SECS = int(_env("USAGE_FLUSH_SECS", "20"))

ALLOWED_ORIGINS = [o.strip().rstrip("/") for o in _env("ALLOWED_ORIGINS").split(",") if o.strip()]

ADMIN_NAME = _env("ADMIN_NAME", "Đặng Hữu Hoàng")
ADMIN_PHONE = _env("ADMIN_PHONE", "0979.272.661")

MAX_PARALLEL = int(_env("MAX_PARALLEL", "6"))
MAX_CAPTCHA_RETRY = int(_env("MAX_CAPTCHA_RETRY", "10"))
DELAY = float(_env("REQUEST_DELAY", "1.0"))
MAX_DELAY = 6.0
MAX_429 = 4
CONN_RETRY = 3
SESSION_IDLE_RESET = 600
