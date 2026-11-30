import json
import logging
import re

import requests
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import config
from .access import check_access
from .bhxh import bhxh_lookup, bhxh_try_province
from .captcha import warmup
from .mst import mst_lookup
from .net import LIMIT, RateLimited, describe_exc
from .provinces import NEW_CODE
from .security import make_session, read_session, verify_google_credential
from .usage import USAGE

log = logging.getLogger("tracuu")

app = FastAPI(title="Tra cứu MST & BHXH API", version=config.APP_VERSION,
              docs_url=None, redoc_url=None, openapi_url=None)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS or ["*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    max_age=86400,
)


@app.on_event("startup")
def _startup():
    if config.SESSION_SECRET_IS_RANDOM:
        log.warning("SESSION_SECRET chưa được cấu hình - phiên đăng nhập sẽ mất khi khởi động lại.")
    if not config.ALLOWED_ORIGINS:
        log.warning("ALLOWED_ORIGINS chưa được cấu hình - đang cho phép mọi origin.")
    warmup()


@app.on_event("shutdown")
def _shutdown():
    USAGE.close()


def _err(status, code, message, **extra):
    raise HTTPException(status_code=status, detail={"code": code, "message": message, **extra})


def current_email(authorization: str = Header(default="")):
    token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
    email = read_session(token)
    if not email:
        _err(401, "auth", "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại bằng Google.")
    return email


def _perms_or_fail(email, force=False):
    status, perms, msg = check_access(email, force=force)
    if status == "error":
        _err(503, "perm_error", msg)
    if status == "denied":
        _err(403, "denied", msg, email=email)
    return perms


def require(page):
    def dep(email: str = Depends(current_email)):
        perms = _perms_or_fail(email)
        if not perms.get(page):
            _err(403, "noperm", f"Bạn chưa được cấp quyền sử dụng trang {page.upper()}.",
                 perms=perms)
        return email
    return dep


class GoogleLogin(BaseModel):
    credential: str = Field(min_length=20, max_length=5000)


class MstIn(BaseModel):
    code: str = Field(min_length=1, max_length=30)


class BhxhIn(BaseModel):
    tinh: str = Field(default="", max_length=80)
    cccd: str = Field(min_length=6, max_length=20)
    ten: str = Field(min_length=1, max_length=120)


class BhxhProvIn(BaseModel):
    cccd: str = Field(min_length=6, max_length=20)
    ten: str = Field(min_length=1, max_length=120)
    province: str = Field(min_length=2, max_length=40)


def _clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _run(fn, *args):
    with LIMIT:
        try:
            return fn(*args)
        except RateLimited:
            _err(429, "ratelimit", "Máy chủ tra cứu đang giới hạn tốc độ. Vui lòng chờ 15–30 phút "
                                   "rồi bấm Tiếp tục.")
        except requests.RequestException as e:
            return None, describe_exc(e)
        except HTTPException:
            raise
        except Exception as e:
            log.exception("lookup failed")
            return None, f"Lỗi: {e}"


@app.get("/api/health")
def health():
    return {"ok": True, "version": config.APP_VERSION}


@app.post("/api/auth/google")
def auth_google(body: GoogleLogin):
    try:
        info = verify_google_credential(body.credential)
    except ValueError as e:
        _err(401, "google", str(e) or "Đăng nhập Google không hợp lệ.")
    except Exception:
        _err(401, "google", "Không xác thực được tài khoản Google. Vui lòng thử lại.")
    perms = _perms_or_fail(info["email"], force=True)
    token, exp = make_session(info["email"])
    return {"token": token, "exp": exp, "email": info["email"], "name": info["name"],
            "picture": info["picture"], "perms": perms, "version": config.APP_VERSION}


@app.get("/api/me")
def me(email: str = Depends(current_email)):
    perms = _perms_or_fail(email, force=True)
    return {"email": email, "perms": perms, "version": config.APP_VERSION}


@app.post("/api/lookup/mst")
def lookup_mst(body: MstIn, email: str = Depends(require("mst"))):
    code = re.sub(r"\s", "", body.code).upper()
    res = _run(mst_lookup, code)
    if len(res) == 2:
        return {"rows": [], "kind": "err", "note": res[1]}
    rows, kind, note = res
    return {"rows": rows, "kind": kind, "note": note}


@app.post("/api/lookup/bhxh")
def lookup_bhxh(body: BhxhIn, email: str = Depends(require("bhxh"))):
    res = _run(bhxh_lookup, _clean(body.tinh), re.sub(r"\s", "", body.cccd), _clean(body.ten))
    if len(res) == 2:
        return {"rows": [], "kind": "err", "note": res[1]}
    rows, kind, note = res
    return {"rows": rows, "kind": kind, "note": note}


@app.post("/api/lookup/bhxh-province")
def lookup_bhxh_province(body: BhxhProvIn, email: str = Depends(require("bhxh"))):
    if body.province not in NEW_CODE:
        _err(400, "province", "Tỉnh/TP không hợp lệ.")
    res = _run(bhxh_try_province, re.sub(r"\s", "", body.cccd), _clean(body.ten), body.province)
    rows, kind = res
    if rows is None:
        return {"rows": [], "kind": "err", "note": kind}
    return {"rows": rows, "kind": kind}


@app.post("/api/usage")
async def usage(request: Request, authorization: str = Header(default="")):
    try:
        data = json.loads((await request.body()) or b"{}")
    except ValueError:
        data = {}
    token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
    email = read_session(token or str(data.get("token") or ""))
    if not email:
        _err(401, "auth", "Phiên đăng nhập đã hết hạn.")
    try:
        n = int(data.get("count") or 0)
    except (TypeError, ValueError):
        n = 0
    n = max(0, min(n, 5000))
    USAGE.add(email, n)
    if n:
        USAGE.flush_soon()
    return {"ok": True}
