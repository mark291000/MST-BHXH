import csv
import datetime as dt
import io
import re
import threading
import time
from urllib.parse import quote

import requests

from . import config
from .textutil import fmt_date, norm, parse_date

VN_TZ = dt.timezone(dt.timedelta(hours=7))
NONE = {"mst": False, "bhxh": False}

_lock = threading.Lock()
_cache = {"t": 0.0, "rows": None}


def contact():
    return f"\n\nAdmin: {config.ADMIN_NAME}\nSố điện thoại: {config.ADMIN_PHONE}"


def app_denied():
    return ("Bạn chưa có quyền truy cập app.\nVui lòng liên hệ Admin để được cấp quyền." + contact())


def sheet_csv_url(sheet_name):
    return (f"https://docs.google.com/spreadsheets/d/{config.SHEET_ID}/gviz/tq"
            f"?tqx=out:csv&sheet={quote(sheet_name)}")


def read_sheet_rows(sheet_name, timeout=20):
    r = requests.get(sheet_csv_url(sheet_name), timeout=timeout)
    r.encoding = "utf-8"
    text = r.text.lstrip("\ufeff")
    if r.status_code != 200 or text[:300].lower().lstrip().startswith(("<!doctype", "<html")):
        raise ValueError(f"Không đọc được sheet {sheet_name}.")
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise ValueError(f"Sheet {sheet_name} đang trống.")
    return rows


def _user_rows(force=False):
    now = time.time()
    with _lock:
        rows, t = _cache["rows"], _cache["t"]
    if rows is not None and not force and now - t < config.PERM_CACHE_SECS:
        return rows
    try:
        rows = read_sheet_rows(config.USER_SHEET_NAME)
    except (requests.RequestException, ValueError):
        with _lock:
            old, t = _cache["rows"], _cache["t"]
        if old is not None and now - t < config.PERM_STALE_SECS:
            return old
        raise
    with _lock:
        _cache["rows"], _cache["t"] = rows, now
    return rows


def check_access(email, force=False):
    if not email:
        return "error", dict(NONE), "Không xác định được tài khoản đăng nhập."
    if not config.SHEET_ID:
        return "error", dict(NONE), "Máy chủ chưa cấu hình SHEET_ID."
    try:
        rows = _user_rows(force)
    except requests.RequestException:
        return "error", dict(NONE), "Không kết nối được máy chủ kiểm tra quyền.\nVui lòng thử lại."
    except ValueError as exc:
        return "error", dict(NONE), str(exc)
    head = [re.sub(r"\s+", " ", norm(h)) for h in rows[0]]
    i_acc = next((i for i, h in enumerate(head) if "tài khoản" in h or "mail" in h), None)
    i_mst = next((i for i, h in enumerate(head) if h == "mst" or "mã số thuế" in h), None)
    i_bh = next((i for i, h in enumerate(head) if h == "bhxh" or "bảo hiểm" in h), None)
    i_end = next((i for i, h in enumerate(head) if "hiệu lực" in h and "hết" in h), None)
    i_start = next((i for i, h in enumerate(head) if "hiệu lực" in h and "hết" not in h), None)
    if i_acc is None or (i_mst is None and i_bh is None):
        return "error", dict(NONE), "Danh sách cấp quyền thiếu cột Tài khoản / MST / BHXH."

    def cell(row, i):
        return row[i] if i is not None and i < len(row) else ""

    def active(row, i):
        return norm(cell(row, i)) == "hoạt động"

    me = norm(email)
    for row in rows[1:]:
        if norm(cell(row, i_acc)) != me:
            continue
        start, end = parse_date(cell(row, i_start)), parse_date(cell(row, i_end))
        if start is False or end is False:
            return "denied", dict(NONE), ("Ngày hiệu lực của tài khoản chưa đúng định dạng.\n"
                                          "Vui lòng liên hệ Admin để kiểm tra." + contact())
        today = dt.datetime.now(VN_TZ).date()
        if start and today < start:
            return "denied", dict(NONE), ("Tài khoản chưa đến ngày hiệu lực.\n"
                                          f"Có hiệu lực từ ngày {fmt_date(start)}." + contact())
        if end and today >= end:
            last = end - dt.timedelta(days=1)
            return "denied", dict(NONE), ("Tài khoản đã hết hạn sử dụng.\n"
                                          f"Ngày sử dụng cuối cùng: {fmt_date(last)}.\n"
                                          "Vui lòng liên hệ Admin để gia hạn." + contact())
        perms = {"mst": active(row, i_mst), "bhxh": active(row, i_bh)}
        if not any(perms.values()):
            return "denied", perms, app_denied()
        return "ok", perms, ""
    return "denied", dict(NONE), app_denied()
