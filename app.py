import csv
import datetime as dt
import difflib
import io
import os
import queue
import random
import re
import ssl
import threading
import time
import unicodedata
from collections import Counter, OrderedDict, deque
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urljoin

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components
import urllib3
from bs4 import BeautifulSoup
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from requests.adapters import HTTPAdapter

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

APP_NAME = "TraCuuMST_BHXH"
APP_VERSION = "V1.0"
APP_RELEASE_DATE = dt.date(2026, 11, 17)

MST_URL = "https://tracuunnt.gdt.gov.vn/tcnnt/mstcn.jsp"
BHXH_PAGE = "https://baohiemxahoi.gov.vn/tracuu/Pages/tra-cuu-ho-gia-dinh.aspx"
BHXH_POST = ("https://baohiemxahoi.gov.vn/UserControls/BHXH/BaoHiemYTe/"
             "HienThiHoGiaDinh/pListKoOTP.aspx")
BHXH_CAPTCHA = "https://baohiemxahoi.gov.vn/UserControls/CaptchaImageHandler.ashx?t={}"

SHEET_ID = "1NLZOHBH_je0wYEbrn1I7ma8rywOBCggkAfQYRLWJUpg"
USER_SHEET_NAME = "User"
VERSION_SHEET_NAME = "App version"
USAGE_URL = ("https://script.google.com/macros/s/AKfycbxu6O9--14t-VhTAqdh5b1MPsWdS7aNENot_"
             "C2QkfXzKXq0Q5olzK1MkcvbbWT7l5YL/exec")
USAGE_KEY = ""

MAX_CAPTCHA_RETRY = 8
DELAY = 0.8
MAX_DELAY = 6.0
MAX_429 = 4
CONN_RETRY = 3
N_WORKERS = 3
TIMEOUT = (10, 30)
NET_ABORT = 3
GRID_H = 560
DEFAULT_ROWS = 30

ADMIN_NAME = "Đặng Hữu Hoàng"
ADMIN_PHONE = "0979.272.661"
APP_DENIED = ("Bạn chưa có quyền truy cập app.\n"
              "Vui lòng liên hệ Admin để được cấp quyền.\n\n"
              f"Admin: {ADMIN_NAME}\nSố điện thoại: {ADMIN_PHONE}")

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}

ST_OK = "Thành công"
ST_NONE = "Không có MST"
ST_CAPTCHA = "Không giải được captcha"

_PROXY = {"url": ""}


class Stopped(Exception):
    pass


class RateLimited(Exception):
    pass


class RowStopped(Exception):
    pass


class Blocked(Exception):
    pass


def _norm(s):
    return unicodedata.normalize("NFC", str(s or "")).strip().lower()


def strip_accents(s):
    s = unicodedata.normalize("NFD", str(s or ""))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


def nfc(s):
    return unicodedata.normalize("NFC", str(s or "")).replace("\xa0", " ")


def proper(s, keep_abbr=False):
    s = " ".join(nfc(s).split())
    if not s:
        return s
    all_upper = s == s.upper()
    out = []
    for w in s.split(" "):
        letters = [c for c in w if c.isalpha()]
        if not letters or (keep_abbr and not all_upper and 2 <= len(letters) <= 4 and w == w.upper()):
            out.append(w)
            continue
        out.append(re.sub(r"(^|[(\-/.])(\w)", lambda m: m.group(1) + m.group(2).upper(), w.lower()))
    return " ".join(out)


def clean_addr(s):
    return " ".join(re.sub(r"[*/,]", " ", nfc(s)).split())


def fmt_date(d):
    return d.strftime("%d/%m/%Y")


def _secret(name, default=""):
    try:
        v = st.secrets.get(name, default)
        return str(v).strip() if v is not None else default
    except Exception:
        return os.environ.get(name, default)


def sheet_csv_url(sheet_name):
    return (f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq"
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
    return rows, r


VN_TZ = dt.timezone(dt.timedelta(hours=7))


def _today(resp=None):
    try:
        d = parsedate_to_datetime(resp.headers["Date"])
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(VN_TZ).date()
    except Exception:
        return dt.datetime.now(VN_TZ).date()


def parse_date(s):
    s = nfc(s).strip()
    if not s:
        return None
    s = s.split(" ")[0]
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", s)
        if not m:
            return False
        d, mo, y = map(int, m.groups())
        if y < 100:
            y += 2000
        if mo > 12 and d <= 12:
            d, mo = mo, d
    try:
        return dt.date(y, mo, d)
    except ValueError:
        return False


def check_access(email):
    none = {"mst": False, "bhxh": False}
    email = (email or "").strip()
    if not email:
        return "error", none, "Không xác định được email Google đã xác minh."
    try:
        rows, r = read_sheet_rows(USER_SHEET_NAME)
    except requests.RequestException:
        return "error", none, "Không kết nối được máy chủ kiểm tra quyền.\nVui lòng kiểm tra mạng."
    except ValueError as exc:
        return "error", none, str(exc)
    head = [re.sub(r"\s+", " ", _norm(h)) for h in rows[0]]
    i_acc = next((i for i, h in enumerate(head) if "tài khoản" in h or "mail" in h), None)
    i_mst = next((i for i, h in enumerate(head) if h == "mst" or "mã số thuế" in h), None)
    i_bh = next((i for i, h in enumerate(head) if h == "bhxh" or "bảo hiểm" in h), None)
    i_end = next((i for i, h in enumerate(head) if "hiệu lực" in h and "hết" in h), None)
    i_start = next((i for i, h in enumerate(head) if "hiệu lực" in h and "hết" not in h), None)
    if i_acc is None or (i_mst is None and i_bh is None):
        return "error", none, "Danh sách cấp quyền thiếu cột Tài khoản / MST / BHXH."
    cell = lambda row, i: row[i] if i is not None and i < len(row) else ""
    active = lambda row, i: _norm(cell(row, i)) == "hoạt động"
    contact = f"\n\nAdmin: {ADMIN_NAME}\nSố điện thoại: {ADMIN_PHONE}"
    me = _norm(email)
    for row in rows[1:]:
        if _norm(cell(row, i_acc)) != me:
            continue
        start, end = parse_date(cell(row, i_start)), parse_date(cell(row, i_end))
        if start is False or end is False:
            return "denied", none, ("Ngày hiệu lực của tài khoản chưa đúng định dạng.\n"
                                    "Vui lòng liên hệ Admin để kiểm tra." + contact)
        today = _today(r)
        if start and today < start:
            return "denied", none, ("Tài khoản chưa đến ngày hiệu lực.\n"
                                    f"Có hiệu lực từ ngày {fmt_date(start)}." + contact)
        if end and today >= end:
            last = end - dt.timedelta(days=1)
            return "denied", none, ("Tài khoản đã hết hạn sử dụng.\n"
                                    f"Ngày sử dụng cuối cùng: {fmt_date(last)}.\n"
                                    "Vui lòng liên hệ Admin để gia hạn." + contact)
        return "ok", {"mst": active(row, i_mst), "bhxh": active(row, i_bh)}, ""
    return "denied", none, ""


def _version_key(s):
    return re.sub(r"\s+", "", nfc(s)).upper()


def _yes_no(s):
    v = strip_accents(_norm(s))
    if v in ("yes", "y", "co", "active", "hoat dong", "1", "true"):
        return True
    if v in ("no", "n", "khong", "inactive", "ngung hoat dong", "0", "false"):
        return False
    return None


def _release_date_text(value):
    raw = nfc(value).strip()
    d = parse_date(raw)
    if d not in (None, False):
        return fmt_date(d)
    m = re.fullmatch(r"Date\((\d{4}),(\d{1,2}),(\d{1,2})\)", raw)
    if m:
        try:
            return fmt_date(dt.date(int(m.group(1)), int(m.group(2)) + 1, int(m.group(3))))
        except ValueError:
            pass
    return raw or "(không có thông tin)"


def check_app_version():
    try:
        rows, _ = read_sheet_rows(VERSION_SHEET_NAME)
    except requests.RequestException:
        return "error", {}, "Không kết nối được máy chủ kiểm tra phiên bản."
    except ValueError as exc:
        return "error", {}, str(exc)
    head = [re.sub(r"\s+", " ", _norm(h)) for h in rows[0]]
    col = lambda *names: next((i for i, h in enumerate(head) if h in names), None)
    i_ver = col("version", "phiên bản", "phien ban")
    i_date = col("released date", "release date", "ngày xuất bản", "ngay xuat ban")
    i_link = col("link update", "update link", "link cập nhật", "link cap nhat")
    i_active = col("active", "kích hoạt", "kich hoat")
    if i_ver is None:
        return "error", {}, "Sheet App version thiếu cột Version."
    cell = lambda row, i: row[i] if i is not None and i < len(row) else ""
    data = [row for row in rows[1:] if nfc(cell(row, i_ver)).strip()]
    if not data:
        return "ok", {"has_update": False}, ""
    latest = data[-1]
    current = next((row for row in reversed(data)
                    if _version_key(cell(row, i_ver)) == _version_key(APP_VERSION)), None)
    current_active = _yes_no(cell(current, i_active)) if current is not None else None
    latest_version = nfc(cell(latest, i_ver)).strip()
    return "ok", {
        "has_update": _version_key(latest_version) != _version_key(APP_VERSION),
        "latest_version": latest_version,
        "released_date": _release_date_text(cell(latest, i_date)),
        "link_update": nfc(cell(latest, i_link)).strip(),
        "mandatory": current_active is False,
    }, ""


class OcrEngine:
    def __init__(self):
        from PIL import Image
        if not hasattr(Image, "ANTIALIAS"):
            Image.ANTIALIAS = Image.LANCZOS
        import ddddocr
        self.models, self.errors = [], []
        for opts in ({}, {"beta": True}, {"old": True}):
            try:
                try:
                    m = ddddocr.DdddOcr(show_ad=False, **opts)
                except TypeError:
                    m = ddddocr.DdddOcr(**opts)
                self.models.append(m)
            except Exception as exc:
                self.errors.append(f"{opts or 'default'}: {exc}")
        if not self.models:
            raise RuntimeError("; ".join(self.errors) or "Không tải được model ddddocr")
        self.lock = threading.Lock()


@st.cache_resource(show_spinner="Đang tải bộ giải captcha...")
def load_ocr():
    return OcrEngine()


def _is_image(b):
    return (b[:8].startswith(b"\x89PNG") or b[:3] == b"\xff\xd8\xff" or b[:4] == b"GIF8"
            or b[:2] == b"BM" or (b[:4] == b"RIFF" and b[8:12] == b"WEBP"))


def _captcha_bytes(resp, site):
    b = resp.content or b""
    if resp.status_code != 200 or not _is_image(b):
        raise Blocked(f"{site}: máy chủ trả HTTP {resp.status_code}, không phải ảnh captcha "
                      "(IP có thể bị chặn)")
    return b


def _check_page(resp, site):
    if resp.status_code >= 400:
        raise Blocked(f"{site}: HTTP {resp.status_code} (IP có thể bị chặn hoặc máy chủ lỗi)")


def _variants(img_bytes):
    out = [img_bytes]
    try:
        from PIL import Image, ImageOps
        im = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
        bg = Image.new("RGBA", im.size, "white")
        bg.alpha_composite(im)
        g = ImageOps.autocontrast(bg.convert("L"))
        g = g.resize((g.width * 3, g.height * 3), Image.LANCZOS)
        buf = io.BytesIO()
        ImageOps.expand(g, border=16, fill=255).save(buf, "PNG")
        out.append(buf.getvalue())
        for thr in (130, 170):
            bw = g.point(lambda p, t=thr: 255 if p > t else 0)
            bw = ImageOps.expand(bw, border=24, fill=255)
            buf = io.BytesIO()
            bw.save(buf, "PNG")
            out.append(buf.getvalue())
    except Exception:
        pass
    return out


def _ocr_one(ocr, img):
    try:
        t = ocr.classification(img)
    except Exception:
        return ""
    t = re.sub(r"[^A-Za-z0-9]", "", str(t or "")).lower()
    return t if 4 <= len(t) <= 6 else ""


def solve_captcha(engine, img_bytes):
    variants = _variants(img_bytes)
    votes = Counter()
    with engine.lock:
        first = _ocr_one(engine.models[0], variants[0])
        if first and len(variants) > 1 and _ocr_one(engine.models[0], variants[1]) == first:
            return first
        if first:
            votes[first] += 1
        for i, m in enumerate(engine.models):
            for j, v in enumerate(variants):
                if i == 0 and j <= 1:
                    continue
                t = _ocr_one(m, v)
                if t:
                    votes[t] += 1
    return votes.most_common(1)[0][0] if votes else ""


class Ctx:
    def __init__(self, q, stop_evt, hold=None, ocr=None):
        self.q, self.stop_evt = q, stop_evt
        self.hold = hold if hold is not None else set()
        self.ocr = ocr
        self.key = None
        self.ready = False
        self.mst_page = None

    def check(self):
        if self.stop_evt.is_set():
            raise Stopped()
        if self.key is not None and self.key in self.hold:
            raise RowStopped()

    def sleep(self, secs):
        end = time.time() + secs
        while True:
            self.check()
            if time.time() >= end:
                return
            time.sleep(0.1)


_pace_lock = threading.Lock()
_delay = [DELAY]


def _pace():
    return _delay[0] + random.uniform(0, 0.4)


def _slow_down():
    with _pace_lock:
        _delay[0] = min(max(_delay[0] * 2, DELAY), MAX_DELAY)


def _speed_up():
    with _pace_lock:
        _delay[0] = max(DELAY, _delay[0] * 0.9)


def _legacy_ctx():
    c = ssl.create_default_context()
    c.check_hostname = False
    c.verify_mode = ssl.CERT_NONE
    c.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
    for ciphers in ("DEFAULT:@SECLEVEL=0", "DEFAULT:@SECLEVEL=1"):
        try:
            c.set_ciphers(ciphers)
            break
        except ssl.SSLError:
            continue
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
    if _PROXY["url"]:
        sess.proxies.update({"http": _PROXY["url"], "https": _PROXY["url"]})
    return sess


def describe_exc(e):
    t = str(e)
    low = t.lower()
    if isinstance(e, requests.exceptions.ProxyError):
        why = "lỗi proxy"
    elif isinstance(e, requests.exceptions.SSLError):
        why = "lỗi SSL"
    elif isinstance(e, requests.exceptions.Timeout):
        why = "hết thời gian chờ - IP có thể bị chặn"
    elif "10054" in t or "reset" in low or "forcibly closed" in low:
        why = "máy chủ ngắt kết nối"
    elif "getaddrinfo" in low or "name resolution" in low or "11001" in t:
        why = "không phân giải được tên miền"
    elif "refused" in low or "10061" in t:
        why = "máy chủ từ chối kết nối"
    else:
        why = type(e).__name__
    return f"Lỗi kết nối ({why})"


def req(sess, ctx, method, url, **kw):
    waits = 0
    conn_fails = 0
    kw.setdefault("timeout", TIMEOUT)
    while True:
        ctx.sleep(_pace())
        try:
            r = sess.request(method, url, verify=False, **kw)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
            conn_fails += 1
            if conn_fails >= CONN_RETRY:
                raise
            ctx.sleep(2 * conn_fails)
            continue
        ctx.check()
        if r.status_code != 429:
            _speed_up()
            return r
        _slow_down()
        waits += 1
        if waits > MAX_429:
            raise RateLimited()
        ra = r.headers.get("Retry-After", "")
        wait = int(ra) if ra.isdigit() else min(30 * 2 ** (waits - 1), 300)
        ctx.q.put(("wait", wait))
        ctx.sleep(wait)


def _own_rows(table):
    return [tr for tr in table.find_all("tr") if tr.find_parent("table") is table]


def find_form(soup):
    forms = soup.find_all("form")
    for f in forms:
        if "mstcn" in (f.get("action") or "") and f.find("input", {"name": "mst"}):
            return f
    cands = [f for f in forms if f.find("input", {"name": "mst"})]
    if cands:
        return cands[-1]
    for f in reversed(forms):
        names = [(i.get("name") or "").lower() for i in f.find_all("input")]
        if any("captcha" in n for n in names) or any("mst" in n for n in names):
            return f
    return None


def find_captcha_src(soup):
    for img in soup.find_all("img"):
        if "captcha" in (img.get("src") or "").lower():
            return img["src"]
    return "/tcnnt/captcha.png"


MST_KEYS = [
    ("tt", ("trạng thái",)),
    ("mst", ("mã số thuế", "mst")),
    ("ten", ("tên người nộp thuế", "họ và tên", "họ tên", "tên")),
    ("cqt", ("cơ quan thuế",)),
]


def parse_mst(soup):
    rows = []
    out_keys = ["mst", "ten", "cqt", "tt"]
    for table in soup.find_all("table"):
        trs = _own_rows(table)
        colmap, hdr_idx = {}, None
        for i, tr in enumerate(trs):
            cells = [c.get_text(" ", strip=True).lower()
                     for c in tr.find_all(["th", "td"], recursive=False)]
            if (len(cells) >= 3
                    and any(c in ("mst", "mã số thuế") or "mã số thuế" in c for c in cells)
                    and any("tên" in c for c in cells)):
                for idx, c in enumerate(cells):
                    for key, kws in MST_KEYS:
                        if key not in colmap and any(k in c for k in kws):
                            colmap[key] = idx
                            break
                hdr_idx = i
                break
        if hdr_idx is None or "mst" not in colmap:
            continue
        for tr in trs[hdr_idx + 1:]:
            cells = [c.get_text(" ", strip=True) for c in tr.find_all("td", recursive=False)]
            if len(cells) < max(colmap.values()) + 1:
                continue
            if not re.search(r"\d{8,}", cells[colmap["mst"]]):
                continue
            rows.append([cells[colmap[k]] if k in colmap else "" for k in out_keys])
    return rows


def mst_lookup_one(sess, ctx, code):
    page = ctx.mst_page
    ctx.mst_page = None
    digits = lambda x: re.sub(r"\D", "", x or "")
    for _ in range(MAX_CAPTCHA_RETRY):
        if page is None:
            page = req(sess, ctx, "GET", MST_URL)
            _check_page(page, "Trang MST")
            page.encoding = page.apparent_encoding or "utf-8"
        soup = BeautifulSoup(page.text, "html.parser")
        form = find_form(soup)
        if form is None:
            raise Blocked("Trang MST: không thấy form tra cứu (trang bị chặn hoặc đã đổi giao diện)")
        cap = req(sess, ctx, "GET", urljoin(MST_URL, find_captcha_src(soup)),
                  headers={"Referer": MST_URL})
        guess = solve_captcha(ctx.ocr, _captcha_bytes(cap, "Captcha MST"))
        if not guess:
            page = None
            continue
        data = {}
        for inp in form.find_all("input"):
            name = inp.get("name")
            if name and inp.get("type") not in ("submit", "button", "reset", "image"):
                data[name] = inp.get("value", "")
        data["mst"] = code
        data["captcha"] = guess
        data.setdefault("action", "action")
        resp = req(sess, ctx, "POST", urljoin(MST_URL, form.get("action") or MST_URL),
                   data=data, headers={"Referer": MST_URL})
        _check_page(resp, "Trang MST")
        resp.encoding = resp.apparent_encoding or "utf-8"
        rs = BeautifulSoup(resp.text, "html.parser")
        has_form = find_form(rs) is not None
        rows = parse_mst(rs)
        if rows:
            ctx.mst_page = resp if has_form else None
            matched = any(digits(code) == digits(r[0]) for r in rows)
            note = ST_OK if matched else f"{ST_OK} - MST khác mã nhập ({code})"
            return rows, "ok", note
        body = rs.get_text(" ", strip=True).lower()
        if re.search(r"không tìm thấy|không có dữ liệu|không tồn tại", body):
            ctx.mst_page = resp if has_form else None
            return [], "none", ST_NONE
        page = resp if has_form else None
    return [], "captcha", ST_CAPTCHA


def mst_lookup(sess, ctx, item):
    rows, kind, note = mst_lookup_one(sess, ctx, item["code"])
    return [[r[0], r[1], r[2], r[3]] for r in rows], kind, note


OLD_PROVINCES = {
    "01": "Thành phố Hà Nội", "02": "Tỉnh Hà Giang", "04": "Tỉnh Cao Bằng",
    "06": "Tỉnh Bắc Kạn", "08": "Tỉnh Tuyên Quang", "10": "Tỉnh Lào Cai",
    "11": "Tỉnh Điện Biên", "12": "Tỉnh Lai Châu", "14": "Tỉnh Sơn La",
    "15": "Tỉnh Yên Bái", "17": "Tỉnh Hòa Bình", "19": "Tỉnh Thái Nguyên",
    "20": "Tỉnh Lạng Sơn", "22": "Tỉnh Quảng Ninh", "24": "Tỉnh Bắc Giang",
    "25": "Tỉnh Phú Thọ", "26": "Tỉnh Vĩnh Phúc", "27": "Tỉnh Bắc Ninh",
    "30": "Tỉnh Hải Dương", "31": "Thành phố Hải Phòng", "33": "Tỉnh Hưng Yên",
    "34": "Tỉnh Thái Bình", "35": "Tỉnh Hà Nam", "36": "Tỉnh Nam Định",
    "37": "Tỉnh Ninh Bình", "38": "Tỉnh Thanh Hóa", "40": "Tỉnh Nghệ An",
    "42": "Tỉnh Hà Tĩnh", "44": "Tỉnh Quảng Bình", "45": "Tỉnh Quảng Trị",
    "46": "Thành phố Huế", "48": "Thành phố Đà Nẵng", "49": "Tỉnh Quảng Nam",
    "51": "Tỉnh Quảng Ngãi", "52": "Tỉnh Bình Định", "54": "Tỉnh Phú Yên",
    "56": "Tỉnh Khánh Hòa", "58": "Tỉnh Ninh Thuận", "60": "Tỉnh Bình Thuận",
    "62": "Tỉnh Kon Tum", "64": "Tỉnh Gia Lai", "66": "Tỉnh Đắk Lắk",
    "67": "Tỉnh Đắk Nông", "68": "Tỉnh Lâm Đồng", "70": "Tỉnh Bình Phước",
    "72": "Tỉnh Tây Ninh", "74": "Tỉnh Bình Dương", "75": "Tỉnh Đồng Nai",
    "77": "Tỉnh Bà Rịa - Vũng Tàu", "79": "Thành phố Hồ Chí Minh",
    "80": "Tỉnh Long An", "82": "Tỉnh Tiền Giang", "83": "Tỉnh Bến Tre",
    "84": "Tỉnh Trà Vinh", "86": "Tỉnh Vĩnh Long", "87": "Tỉnh Đồng Tháp",
    "89": "Tỉnh An Giang", "91": "Tỉnh Kiên Giang", "92": "Thành phố Cần Thơ",
    "93": "Tỉnh Hậu Giang", "94": "Tỉnh Sóc Trăng", "95": "Tỉnh Bạc Liêu",
    "96": "Tỉnh Cà Mau",
}
FALLBACK_PROVINCES = [(f"{k}TTT", v) for k, v in OLD_PROVINCES.items()]

WEB_PROVINCES = [
    "Tỉnh An Giang", "Tỉnh Lạng Sơn", "Thành phố Cần Thơ", "Tỉnh Kon Tum", "Tỉnh Ninh Thuận",
    "Tỉnh Bình Dương", "Tỉnh Bạc Liêu", "Tỉnh Thái Bình", "Tỉnh Quảng Trị", "Tỉnh Tuyên Quang",
    "Tỉnh Sơn La", "Thành phố Hải Phòng", "Tỉnh Ninh Bình", "Thành phố Huế", "Tỉnh Gia Lai",
    "Tỉnh Đồng Tháp", "Tỉnh Nam Định", "Tỉnh Bến Tre", "Tỉnh Phú Yên", "Tỉnh Hậu Giang",
    "Tỉnh Hòa Bình", "Tỉnh Lào Cai", "Tỉnh Thái Nguyên", "Tỉnh Phú Thọ", "Tỉnh Hà Tĩnh",
    "Tỉnh Đắk Lắk", "Tỉnh Sóc Trăng", "Tỉnh Vĩnh Phúc", "Tỉnh Bình Thuận",
    "Tỉnh Bà Rịa - Vũng Tàu", "Tỉnh Hà Giang", "Tỉnh Quảng Ngãi", "Thành phố Hồ Chí Minh",
    "Tỉnh Tây Ninh", "Tỉnh Hà Nam", "Tỉnh Bình Phước", "Tỉnh Quảng Nam", "Tỉnh Trà Vinh",
    "Tỉnh Điện Biên", "Tỉnh Thanh Hóa", "Thành phố Đà Nẵng", "Tỉnh Lâm Đồng", "Tỉnh Bắc Ninh",
    "Tỉnh Hải Dương", "Tỉnh Đắk Nông", "Tỉnh Hưng Yên", "Tỉnh Cà Mau", "Tỉnh Cao Bằng",
    "Tỉnh Lai Châu", "Thành phố Quảng Ninh", "Tỉnh Nghệ An", "Tỉnh Khánh Hòa",
    "Thành phố Đồng Nai", "Tỉnh Vĩnh Long", "Tỉnh Bắc Kạn", "Thành phố Hà Nội",
    "Thành phố Bắc Ninh",
]

MERGE_GROUPS = [
    ["Tuyên Quang", "Hà Giang"], ["Lào Cai", "Yên Bái"], ["Thái Nguyên", "Bắc Kạn"],
    ["Phú Thọ", "Vĩnh Phúc", "Hòa Bình"], ["Bắc Ninh", "Bắc Giang"],
    ["Hưng Yên", "Thái Bình"], ["Hải Phòng", "Hải Dương"],
    ["Ninh Bình", "Hà Nam", "Nam Định"], ["Quảng Trị", "Quảng Bình"],
    ["Đà Nẵng", "Quảng Nam"], ["Quảng Ngãi", "Kon Tum"], ["Gia Lai", "Bình Định"],
    ["Khánh Hòa", "Ninh Thuận"], ["Lâm Đồng", "Đắk Nông", "Bình Thuận"],
    ["Đắk Lắk", "Phú Yên"], ["Hồ Chí Minh", "Bình Dương", "Bà Rịa - Vũng Tàu"],
    ["Đồng Nai", "Bình Phước"], ["Tây Ninh", "Long An"],
    ["Cần Thơ", "Sóc Trăng", "Hậu Giang"], ["Vĩnh Long", "Bến Tre", "Trà Vinh"],
    ["Đồng Tháp", "Tiền Giang"], ["Cà Mau", "Bạc Liêu"], ["An Giang", "Kiên Giang"],
]

PROV_ALIASES = {
    "hcm": "hochiminh", "tphcm": "hochiminh", "saigon": "hochiminh", "sg": "hochiminh",
    "thuathienhue": "hue", "brvt": "bariavungtau", "vungtau": "bariavungtau",
    "daclac": "daklak", "daclak": "daklak", "daklac": "daklak", "dacnong": "daknong",
    "baccan": "backan", "hn": "hanoi", "hp": "haiphong", "dn": "danang",
}

_prov_lock = threading.Lock()
_prov_list = None

BHXH_HDR = {
    "Accept-Encoding": "gzip, deflate",
    "sec-ch-ua": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "Sec-Fetch-Site": "same-origin",
}
BHXH_PAGE_HDR = {
    **BHXH_HDR, "Sec-Fetch-Site": "none", "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Dest": "document", "Upgrade-Insecure-Requests": "1",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
}
BHXH_CAP_HDR = {**BHXH_HDR, "Referer": BHXH_PAGE,
                "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                "Sec-Fetch-Dest": "image", "Sec-Fetch-Mode": "no-cors"}


def prov_key(name):
    s = re.sub(r"[^a-z0-9]", "", strip_accents(name).lower())
    for p in ("thanhpho", "tinh", "tp"):
        if s.startswith(p) and len(s) > len(p) + 1:
            s = s[len(p):]
            break
    return PROV_ALIASES.get(s, s)


def parse_provinces(text):
    soup = BeautifulSoup(text, "html.parser")
    best = []
    for sel in soup.find_all("select"):
        cand = []
        for o in sel.find_all("option"):
            v = (o.get("value") or "").strip()
            t = o.get_text(" ", strip=True)
            if v and re.match(r"^(tinh|thanh pho)\b", strip_accents(t).lower()):
                cand.append((v, t))
        if len(cand) > len(best):
            best = cand
    return best if len(best) >= 30 else []


BHXH_KEYS = [
    ("bhxh", ("mã số bhxh", "mã bhxh", "số bhxh", "bhxh")),
    ("maho", ("mã hộ",)),
    ("ten", ("họ tên", "họ và tên", "tên")),
    ("gt", ("giới tính",)),
    ("ns", ("ngày sinh",)),
    ("dc", ("địa chỉ", "nơi", "quê")),
]


def parse_bhxh(soup):
    rows = []
    for table in soup.find_all("table"):
        trs = _own_rows(table)
        colmap, hdr_idx, ncol = {}, None, 0
        for i, tr in enumerate(trs):
            cells = [c.get_text(" ", strip=True).lower()
                     for c in tr.find_all(["th", "td"], recursive=False)]
            if any("bhxh" in c for c in cells) and any("tên" in c for c in cells):
                for idx, c in enumerate(cells):
                    for key, kws in BHXH_KEYS:
                        if key not in colmap and any(k in c for k in kws):
                            colmap[key] = idx
                            break
                hdr_idx, ncol = i, len(cells)
                break
        if hdr_idx is None or "bhxh" not in colmap:
            continue
        if "dc" not in colmap and ncol - 1 not in colmap.values() and ncol > 1:
            colmap["dc"] = ncol - 1
        for tr in trs[hdr_idx + 1:]:
            cells = [c.get_text(" ", strip=True) for c in tr.find_all("td", recursive=False)]
            if len(cells) <= colmap["bhxh"]:
                continue
            if not re.search(r"\d{6,}", cells[colmap["bhxh"]]):
                continue
            rows.append({k: (cells[i] if i < len(cells) else "") for k, i in colmap.items()})
    return rows


def _bhxh_open(sess, ctx):
    global _prov_list
    r = req(sess, ctx, "GET", BHXH_PAGE, headers=BHXH_PAGE_HDR)
    _check_page(r, "Trang BHXH")
    r.encoding = "utf-8"
    with _prov_lock:
        if _prov_list is None or _prov_list is FALLBACK_PROVINCES:
            provs = parse_provinces(r.text)
            if provs:
                _prov_list = provs
            elif _prov_list is None:
                _prov_list = FALLBACK_PROVINCES
    ctx.ready = True
    return _prov_list


BHXH_NOT_FOUND = re.compile(
    r"không có kết quả cần tìm|không có kết quả|không tìm thấy|không có dữ liệu|không tồn tại"
    r"|không có thông tin|chưa có thông tin|không có bản ghi|số kết quả\s*\(\s*0\s*\)")
BHXH_CAPTCHA_BAD = (re.compile(r"mã xác nhận|captcha|mã kiểm tra|mã bảo mật"),
                    re.compile(r"sai|không đúng|không chính xác|hết hạn|không hợp lệ"))


def _bhxh_try(sess, ctx, code, cccd, ten, typetext, tries=MAX_CAPTCHA_RETRY):
    unknown = 0
    for _ in range(tries):
        cap = req(sess, ctx, "GET", BHXH_CAPTCHA.format(int(time.time() * 1000)),
                  headers=BHXH_CAP_HDR)
        guess = solve_captcha(ctx.ocr, _captcha_bytes(cap, "Captcha BHXH")).upper()
        ctx.check()
        if not guess:
            continue
        data = {"matinh": code, "mahuyen": "", "maxa": "", "mathon": "", "macd": "",
                "tennhankhau": ten, "cmnd": cccd, "ngaysinh": "", "namsinh": "",
                "tokenRecaptch": guess, "sdt": "", "typetext": typetext}
        r = req(sess, ctx, "POST", BHXH_POST, data=data,
                headers={**BHXH_HDR, "Referer": BHXH_PAGE,
                         "Origin": "https://baohiemxahoi.gov.vn",
                         "Accept": "*/*", "Sec-Fetch-Dest": "empty", "Sec-Fetch-Mode": "cors",
                         "X-Requested-With": "XMLHttpRequest"})
        _check_page(r, "Trang BHXH")
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        rows = parse_bhxh(soup)
        if rows:
            return rows, "ok"
        text = " ".join(nfc(soup.get_text(" ", strip=True)).lower().split())
        if BHXH_NOT_FOUND.search(text) or len(text) < 3:
            return [], "none"
        if BHXH_CAPTCHA_BAD[0].search(text) and BHXH_CAPTCHA_BAD[1].search(text):
            continue
        if "bhxh" in text and "tên" in text and soup.find("table") is not None:
            return [], "none"
        unknown += 1
        if unknown >= 2:
            return [], "unknown"
    return None, "captcha"


CANON = {prov_key(v): v for v in OLD_PROVINCES.values()}
_web_cnt = Counter(prov_key(v) for v in WEB_PROVINCES)
for _v in WEB_PROVINCES:
    if _web_cnt[prov_key(_v)] == 1 or prov_key(_v) not in CANON:
        CANON[prov_key(_v)] = _v
KNOWN_PROV = set(CANON)
NEW_OF = {}
for _g in MERGE_GROUPS:
    for _x in _g:
        NEW_OF[prov_key(_x)] = prov_key(_g[0])
NEW_NAME = {k: v for k, v in CANON.items() if NEW_OF.get(k, k) == k}


def resolve_province(tinh):
    k = prov_key(tinh)
    if not k:
        return None
    if k in KNOWN_PROV:
        return k
    m = difflib.get_close_matches(k, list(KNOWN_PROV), n=1, cutoff=0.85)
    return m[0] if m else None


def canon_province(tinh):
    k = resolve_province(tinh)
    return CANON[k] if k else None


def to_new_province(tinh):
    k = resolve_province(tinh)
    if k is None:
        return None
    return NEW_OF.get(k, k)


def birth_year(ns):
    m = re.search(r"(?<!\d)(?:19|20)\d{2}(?!\d)", ns or "")
    return m.group(0) if m else ""


AUTO_PROV_RETRY = 3

AUTO_NEARBY = {
    "01": ["Bắc Ninh", "Hưng Yên", "Vĩnh Phúc", "Hà Nam"],
    "02": ["Tuyên Quang", "Lào Cai", "Thái Nguyên", "Bắc Ninh"],
    "04": ["Lạng Sơn", "Thái Nguyên", "Bắc Ninh", "Hà Nội"],
    "06": ["Thái Nguyên", "Cao Bằng", "Bắc Ninh", "Hà Nội"],
    "08": ["Thái Nguyên", "Phú Thọ", "Vĩnh Phúc", "Hà Nội"],
    "10": ["Yên Bái", "Phú Thọ", "Vĩnh Phúc", "Hà Nội"],
    "11": ["Sơn La", "Lai Châu", "Hà Nội", "Bắc Ninh"],
    "12": ["Lào Cai", "Điện Biên", "Sơn La", "Hà Nội"],
    "14": ["Hòa Bình", "Điện Biên", "Hà Nội", "Bắc Ninh"],
    "15": ["Lào Cai", "Phú Thọ", "Vĩnh Phúc", "Hà Nội"],
    "17": ["Hà Nội", "Phú Thọ", "Sơn La", "Bắc Ninh"],
    "19": ["Bắc Ninh", "Bắc Giang", "Hà Nội", "Vĩnh Phúc"],
    "20": ["Bắc Giang", "Bắc Ninh", "Thái Nguyên", "Hà Nội"],
    "22": ["Hải Phòng", "Hải Dương", "Bắc Giang", "Bắc Ninh"],
    "24": ["Bắc Ninh", "Thái Nguyên", "Hà Nội", "Hải Dương"],
    "25": ["Vĩnh Phúc", "Hà Nội", "Tuyên Quang", "Bắc Ninh"],
    "26": ["Hà Nội", "Phú Thọ", "Bắc Ninh", "Thái Nguyên"],
    "27": ["Bắc Giang", "Hà Nội", "Hưng Yên", "Hải Dương"],
    "30": ["Hải Phòng", "Bắc Ninh", "Hưng Yên", "Hà Nội"],
    "31": ["Hải Dương", "Quảng Ninh", "Thái Bình", "Bắc Ninh"],
    "33": ["Hà Nội", "Hải Dương", "Bắc Ninh", "Thái Bình"],
    "34": ["Hải Phòng", "Nam Định", "Hưng Yên", "Hà Nội"],
    "35": ["Hà Nội", "Nam Định", "Ninh Bình", "Bắc Ninh"],
    "36": ["Hà Nam", "Ninh Bình", "Thái Bình", "Hà Nội"],
    "37": ["Nam Định", "Hà Nam", "Thanh Hóa", "Hà Nội"],
    "38": ["Ninh Bình", "Nghệ An", "Hà Nội", "Bắc Ninh"],
    "40": ["Hà Tĩnh", "Thanh Hóa", "Hà Nội", "Bình Dương"],
    "42": ["Nghệ An", "Quảng Bình", "Hà Nội", "Bình Dương"],
    "44": ["Quảng Trị", "Hà Tĩnh", "Huế", "Bình Dương"],
    "45": ["Quảng Bình", "Huế", "Đà Nẵng", "Bình Dương"],
    "46": ["Quảng Trị", "Đà Nẵng", "Quảng Nam", "Bình Dương"],
    "48": ["Quảng Nam", "Huế", "Quảng Ngãi", "Hồ Chí Minh"],
    "49": ["Đà Nẵng", "Quảng Ngãi", "Bình Dương", "Hồ Chí Minh"],
    "51": ["Quảng Nam", "Đà Nẵng", "Bình Định", "Bình Dương"],
    "52": ["Quảng Ngãi", "Gia Lai", "Bình Dương", "Hồ Chí Minh"],
    "54": ["Khánh Hòa", "Bình Định", "Đắk Lắk", "Bình Dương"],
    "56": ["Phú Yên", "Ninh Thuận", "Hồ Chí Minh", "Bình Dương"],
    "58": ["Khánh Hòa", "Bình Thuận", "Hồ Chí Minh", "Bình Dương"],
    "60": ["Đồng Nai", "Hồ Chí Minh", "Bình Dương", "Lâm Đồng"],
    "62": ["Gia Lai", "Quảng Ngãi", "Bình Dương", "Hồ Chí Minh"],
    "64": ["Kon Tum", "Đắk Lắk", "Bình Dương", "Hồ Chí Minh"],
    "66": ["Đắk Nông", "Gia Lai", "Bình Dương", "Hồ Chí Minh"],
    "67": ["Đắk Lắk", "Bình Phước", "Bình Dương", "Hồ Chí Minh"],
    "68": ["Đồng Nai", "Bình Dương", "Hồ Chí Minh", "Bình Thuận"],
    "70": ["Bình Dương", "Đồng Nai", "Hồ Chí Minh", "Tây Ninh"],
    "72": ["Bình Dương", "Hồ Chí Minh", "Long An", "Bình Phước"],
    "74": ["Hồ Chí Minh", "Đồng Nai", "Bình Phước", "Tây Ninh"],
    "75": ["Bình Dương", "Hồ Chí Minh", "Bà Rịa - Vũng Tàu", "Bình Phước"],
    "77": ["Đồng Nai", "Hồ Chí Minh", "Bình Dương", "Bình Thuận"],
    "79": ["Bình Dương", "Đồng Nai", "Long An", "Bà Rịa - Vũng Tàu"],
    "80": ["Hồ Chí Minh", "Bình Dương", "Tiền Giang", "Tây Ninh"],
    "82": ["Long An", "Hồ Chí Minh", "Bến Tre", "Bình Dương"],
    "83": ["Tiền Giang", "Vĩnh Long", "Hồ Chí Minh", "Bình Dương"],
    "84": ["Vĩnh Long", "Bến Tre", "Hồ Chí Minh", "Bình Dương"],
    "86": ["Cần Thơ", "Đồng Tháp", "Hồ Chí Minh", "Bình Dương"],
    "87": ["An Giang", "Tiền Giang", "Hồ Chí Minh", "Bình Dương"],
    "89": ["Cần Thơ", "Kiên Giang", "Hồ Chí Minh", "Bình Dương"],
    "91": ["An Giang", "Cần Thơ", "Hồ Chí Minh", "Bình Dương"],
    "92": ["Hậu Giang", "Vĩnh Long", "Hồ Chí Minh", "Bình Dương"],
    "93": ["Cần Thơ", "Sóc Trăng", "Hồ Chí Minh", "Bình Dương"],
    "94": ["Cần Thơ", "Bạc Liêu", "Hồ Chí Minh", "Bình Dương"],
    "95": ["Cà Mau", "Sóc Trăng", "Hồ Chí Minh", "Bình Dương"],
    "96": ["Bạc Liêu", "Kiên Giang", "Hồ Chí Minh", "Bình Dương"],
}


def cccd_province_code(cccd):
    d = re.sub(r"\D", "", cccd or "")
    if len(d) == 12 and d[0] == "0" and d[1:3] in OLD_PROVINCES:
        return d[1:3]
    return None


def _hubs_for(pc):
    n = int(pc) if pc else 74
    if n <= 37:
        return ["Hà Nội", "Bắc Ninh", "Hải Phòng", "Hưng Yên", "Thái Nguyên"]
    if n <= 58 or n in (62, 64, 66):
        return ["Đà Nẵng", "Hồ Chí Minh", "Đồng Nai"]
    return ["Hồ Chí Minh", "Đồng Nai", "Tây Ninh", "Cần Thơ", "Lâm Đồng"]


def _region(n):
    if n <= 37:
        return 0
    if n <= 58:
        return 1
    if n <= 68:
        return 2
    return 3


REGION_ORDER = {0: [0, 1, 2, 3], 1: [1, 2, 3, 0], 2: [2, 1, 3, 0], 3: [3, 2, 1, 0]}

NEW_CODE = {}
for _c, _n in OLD_PROVINCES.items():
    _k = prov_key(_n)
    if NEW_OF.get(_k, _k) == _k:
        NEW_CODE[_k] = int(_c)
ALL_NEW = sorted(NEW_CODE, key=lambda k: NEW_CODE[k])


def new_prov_name(nk):
    return NEW_NAME.get(nk) or CANON.get(nk) or nk


def auto_province_plan(cccd):
    pc = cccd_province_code(cccd)
    names = ([OLD_PROVINCES[pc]] + AUTO_NEARBY.get(pc, [])) if pc else []
    names += _hubs_for(pc)
    plan = []
    for nm in names:
        k = resolve_province(nm)
        if k is None:
            continue
        nk = NEW_OF.get(k, k)
        if nk in NEW_CODE and nk not in plan:
            plan.append(nk)
    base = int(pc) if pc else 74
    order = REGION_ORDER[_region(base)]
    rest = [k for k in ALL_NEW if k not in plan]
    rest.sort(key=lambda k: (order.index(_region(NEW_CODE[k])), abs(NEW_CODE[k] - base)))
    return plan + rest


def prov_code(provs, nk):
    c = next((c for c, n in provs if prov_key(n) == nk), None)
    if c is None:
        c = next((c for c, n in provs if NEW_OF.get(prov_key(n), prov_key(n)) == nk), None)
    return c


def _bhxh_rows(rows):
    return [[r.get("bhxh", ""), r.get("gt", ""), birth_year(r.get("ns", "")),
             r.get("maho", ""), clean_addr(r.get("dc", ""))] for r in rows]


def bhxh_try_province(sess, ctx, item, nk):
    cccd, ten = item["cccd"], item["ten"]
    typetext = "KhongDau" if strip_accents(ten) == ten else "CoDau"
    for _ in range(AUTO_PROV_RETRY):
        try:
            provs = _bhxh_open(sess, ctx) if (not ctx.ready or _prov_list is None) else _prov_list
            code = prov_code(provs, nk)
            if code is None:
                return None, "err", sess
            rows, kind = _bhxh_try(sess, ctx, code, cccd, ten, typetext, tries=1)
            if kind in ("ok", "none"):
                return rows, kind, sess
        except (requests.RequestException, Blocked) as e:
            ctx.q.put(("net", str(e) if isinstance(e, Blocked) else describe_exc(e)))
            sess.close()
            sess = new_session()
            ctx.ready = False
    return None, "err", sess


def bhxh_lookup(sess, ctx, item):
    tinh, cccd, ten = item["tinh"], item["cccd"], item["ten"]
    if not (tinh or "").strip():
        return [], "err", "Lỗi: thiếu Tỉnh/TP"
    ok = resolve_province(tinh)
    if ok is None:
        return [], "err", "Lỗi: không nhận diện được Tỉnh/TP"
    nk = NEW_OF.get(ok, ok)
    provs = _bhxh_open(sess, ctx) if (not ctx.ready or _prov_list is None) else _prov_list
    codes = [(c, n) for c, n in provs if prov_key(n) == ok]
    codes += [(c, n) for c, n in provs if prov_key(n) == nk and (c, n) not in codes]
    if not codes:
        return [], "err", f"Lỗi: không có {NEW_NAME.get(nk, tinh)} trên trang BHXH"
    typetext = "KhongDau" if strip_accents(ten) == ten else "CoDau"
    captcha_fail = unknown = False
    for code, _ in codes:
        rows, kind = _bhxh_try(sess, ctx, code, cccd, ten, typetext)
        if kind == "ok":
            return _bhxh_rows(rows), "ok", ST_OK
        if kind == "captcha":
            captcha_fail = True
        elif kind == "unknown":
            unknown = True
    if captcha_fail:
        return [], "captcha", ST_CAPTCHA
    if unknown:
        return [], "err", "Lỗi: phản hồi không xác định từ trang BHXH"
    return [], "none", "Không có kết quả"


class Scheduler:
    def __init__(self, q):
        self.lock = threading.Lock()
        self.q = q
        self.full = deque()
        self.full_run = 0
        self.full_running = {}
        self.auto = OrderedDict()
        self.hold = set()
        self.held = {}

    def add_full(self, item):
        with self.lock:
            self.full.append(item)

    def add_auto(self, item, plan):
        with self.lock:
            self.auto[item["key"]] = {"item": item, "plan": list(plan),
                                      "ps": ["todo"] * len(plan), "run": 0, "over": False}

    @staticmethod
    def _todo(st_):
        try:
            return st_["ps"].index("todo")
        except ValueError:
            return None

    def _give(self, st_, i):
        st_["ps"][i] = "run"
        st_["run"] += 1
        self.q.put(("pstat", st_["item"]["key"], i, "run"))
        return ("auto", st_["item"], i, st_["plan"][i])

    def _finalize(self, st_):
        st_["over"] = True
        ps = st_["ps"]
        key = st_["item"]["key"]
        errs = ps.count("err")
        if errs == len(ps):
            self.q.put(("result", key, [], "err", "Lỗi: không tra cứu được Tỉnh/TP nào"))
        elif errs:
            self.q.put(("result", key, [], "none", f"Không có kết quả ({errs} Tỉnh/TP lỗi)"))
        else:
            self.q.put(("result", key, [], "none", "Không có kết quả"))

    def _live(self):
        out = []
        for key, st_ in self.auto.items():
            if st_["over"]:
                continue
            if st_["run"] == 0 and self._todo(st_) is None:
                self._finalize(st_)
                continue
            if key in self.hold:
                continue
            out.append(st_)
        return out

    def next_task(self):
        with self.lock:
            autos = self._live()
            if self.full or self.full_run:
                if autos and sum(s["run"] for s in autos) == 0:
                    i = self._todo(autos[0])
                    if i is not None:
                        return self._give(autos[0], i)
                if self.full:
                    self.full_run += 1
                    item = self.full.popleft()
                    self.full_running[item["key"]] = item
                    return ("full", item)
                return "wait"
            if not autos:
                return None
            if len(autos) == 1:
                s = autos[0]
                if s["ps"] and s["ps"][0] in ("todo", "run") and s["run"] > 0:
                    return "wait"
                i = self._todo(s)
                if i is not None and s["run"] < N_WORKERS:
                    return self._give(s, i)
                return "wait"
            active = sum(1 for s in autos if s["run"] > 0)
            for s in autos:
                if s["run"] > 0:
                    continue
                if active >= N_WORKERS:
                    break
                i = self._todo(s)
                if i is not None:
                    return self._give(s, i)
            return "wait"

    def full_done(self, item):
        with self.lock:
            self.full_run = max(0, self.full_run - 1)
            self.full_running.pop(item["key"], None)

    def auto_done(self, task, rows, kind):
        _, item, i, nk = task
        key = item["key"]
        with self.lock:
            s = self.auto.get(key)
            if s is None:
                return
            s["run"] = max(0, s["run"] - 1)
            if s["over"]:
                s["ps"][i] = "done"
                return
            if kind == "ok":
                s["ps"][i] = "found"
                s["over"] = True
                self.q.put(("prov_found", key, new_prov_name(nk)))
                self.q.put(("result", key, _bhxh_rows(rows or []), "ok", ST_OK))
                return
            s["ps"][i] = "done" if kind == "none" else "err"
            if s["run"] == 0 and self._todo(s) is None:
                self._finalize(s)

    def abort(self, task):
        with self.lock:
            if task[0] == "full":
                item = task[1]
                self.full_run = max(0, self.full_run - 1)
                self.full_running.pop(item["key"], None)
                self.full.appendleft(item)
                return
            s = self.auto.get(task[1]["key"])
            if s is None:
                return
            s["run"] = max(0, s["run"] - 1)
            if s["ps"][task[2]] == "run":
                s["ps"][task[2]] = "todo"


def run_worker(cfg, sched, q, stop_evt, idx, engine):
    ctx = Ctx(q, stop_evt, sched.hold, engine)
    sess = new_session()
    reason = "done"
    try:
        ctx.sleep(idx * 0.5)
        while True:
            ctx.key = None
            if stop_evt.is_set():
                raise Stopped()
            task = sched.next_task()
            if task is None:
                break
            if task == "wait":
                ctx.sleep(0.25)
                continue
            ctx.key = task[1]["key"]
            if task[0] == "auto":
                try:
                    rows, kind, sess = bhxh_try_province(sess, ctx, task[1], task[3])
                except (Stopped, RateLimited, RowStopped):
                    sched.abort(task)
                    raise Stopped()
                except Exception:
                    rows, kind = None, "err"
                if kind in ("ok", "none"):
                    q.put(("net_ok",))
                sched.auto_done(task, rows, kind)
                continue
            item = task[1]
            key = item["key"]
            q.put(("status", key, "run"))
            net = ""
            try:
                rows, kind, note = cfg["lookup"](sess, ctx, item)
            except (Stopped, RateLimited, RowStopped) as e:
                sched.abort(task)
                q.put(("status", key, "queue"))
                if isinstance(e, RateLimited):
                    raise
                raise Stopped()
            except Blocked as e:
                rows, kind, note = [], "err", f"Lỗi kết nối: {e}"
                net = str(e)
            except requests.RequestException as e:
                rows, kind, note = [], "err", describe_exc(e)
                net = note
            except Exception as e:
                rows, kind, note = [], "err", f"Lỗi: {e}"
            if net:
                sess.close()
                sess = new_session()
                ctx.ready = False
                ctx.mst_page = None
                q.put(("net", net))
            elif kind in ("ok", "none"):
                q.put(("net_ok",))
            sched.full_done(item)
            q.put(("result", key, rows, kind, note))
    except Stopped:
        reason = "stopped"
    except RateLimited:
        reason = "ratelimit"
        stop_evt.set()
    except Exception as e:
        reason = f"Lỗi: {e}"
    finally:
        sess.close()
    q.put(("done", reason))


def mst_norm(key, v):
    return re.sub(r"\s", "", nfc(v)).upper()


def mst_validate(vals):
    return "" if vals[0] else "Thiếu dữ liệu"


def mst_make_item(row):
    return {"key": row["id"], "code": row["vals"][0]}


def bhxh_norm(key, v):
    if key == "cccd":
        return re.sub(r"\s", "", nfc(v))
    if key == "tinh":
        return canon_province(v) or proper(v)
    return proper(v)


def bhxh_validate(vals):
    tinh, cccd, ten = vals
    if not (cccd and ten):
        return "Thiếu dữ liệu"
    if tinh and to_new_province(tinh) is None:
        return "Sai Tỉnh/TP"
    if not re.search(r"\d{6,}", cccd):
        return "Sai CCCD"
    return ""


def bhxh_make_item(row):
    tinh, cccd, ten = row["vals"]
    return {"key": row["id"], "tinh": tinh, "cccd": cccd, "ten": ten, "auto": not tinh}


CFG = {
    "mst": {"label": "Tra cứu MST", "prefix": "KetQua_TraCuu_MST", "lookup": mst_lookup,
            "make_item": mst_make_item, "validate": mst_validate,
            "inputs": ["Mã số thuế / CCCD"],
            "outputs": ["Mã số thuế", "Tên người nộp thuế", "Cơ quan thuế quản lý", "Trạng thái MST"],
            "widths": [170, 130, 240, 230, 170, 150, 280]},
    "bhxh": {"label": "Tra cứu BHXH", "prefix": "KetQua_TraCuu_BHXH", "lookup": bhxh_lookup,
             "make_item": bhxh_make_item, "validate": bhxh_validate,
             "inputs": ["Tỉnh/TP", "CCCD", "Họ tên"],
             "outputs": ["Mã số BHXH", "Giới tính", "Năm sinh", "Mã hộ", "Địa chỉ"],
             "widths": [160, 125, 190, 120, 85, 85, 120, 280, 160, 240]},
}
TEXT_COLS = {"Mã số thuế / CCCD", "Mã số thuế", "CCCD", "Mã số BHXH", "Mã hộ"}

STATUS_LABELS = {
    "pending": "", "queue": "Chờ tra cứu", "run": "Đang tra cứu", "ok": "Thành công",
    "none": "Không có dữ liệu", "captcha": "Không giải được captcha", "err": "Lỗi",
    "stop": "Đã dừng",
}

st.set_page_config(page_title="Tra cứu MST & BHXH", page_icon="🔎", layout="wide",
                   initial_sidebar_state="collapsed")

_COMP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "excel_grid_comp")
_grid = components.declare_component("excel_grid", path=_COMP_DIR)

CSS = """
<style>
#MainMenu, footer, [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
[data-testid="collapsedControl"], [data-testid="stToolbar"], [data-testid="stDecoration"] {display:none !important;}
header[data-testid="stHeader"] {height:0; min-height:0; background:transparent;}
.stApp {background:#ffffff;}
.block-container {padding:.5rem .9rem .4rem .9rem !important; max-width:100% !important;}
div[data-testid="stVerticalBlock"] {gap:.35rem;}
div[data-testid="stHorizontalBlock"] {gap:.3rem; align-items:center;}
.stButton > button, .stDownloadButton > button, div[data-testid="stPopover"] > div > button,
div[data-testid="stPopover"] button {
  width:100%; min-height:30px; height:30px; padding:0 8px; border-radius:2px; font-size:13px;
  border:1px solid #c8c8c8; background:#fff; color:#1f1f1f; box-shadow:none; white-space:nowrap;}
.stButton > button:hover, .stDownloadButton > button:hover, div[data-testid="stPopover"] button:hover {
  border-color:#217346; color:#217346; background:#f1f8f4;}
.stButton > button[kind="primary"], button[data-testid="stBaseButton-primary"] {
  background:#217346 !important; border-color:#217346 !important; color:#fff !important;}
.stButton > button[kind="primary"]:hover, button[data-testid="stBaseButton-primary"]:hover {
  background:#185c37 !important;}
.xl-title {background:#217346; color:#fff; height:32px; display:flex; align-items:center; margin-bottom:10px;
  padding:0 12px; font-size:14px; font-weight:600; border-radius:2px; gap:10px;}
.xl-title small {font-weight:400; opacity:.8; font-size:12px;}
.xl-user {font-size:12px; color:#444; text-align:right; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}
.xl-status {font-size:12px; color:#444; text-align:right; white-space:nowrap;}
.xl-status b {color:#1f1f1f;}
div[data-testid="stButtonGroup"] button {border-radius:0 !important; min-height:28px; height:28px; font-size:13px;
  border-color:#c8c8c8 !important; border-top:none !important; background:#f3f3f3; color:#444;}
div[data-testid="stButtonGroup"] button[kind*="Active"], div[data-testid="stButtonGroup"] button[aria-checked="true"] {
  background:#fff !important; color:#217346 !important; font-weight:600; border-bottom:2px solid #217346 !important;}
div[data-testid="stAlert"] {padding:.35rem .7rem;}
div[data-testid="stProgress"] p {font-size:12px;}
</style>
"""


def _claim(user, key, default=None):
    try:
        return user.get(key, default)
    except Exception:
        return getattr(user, key, default)


def _google_identity():
    try:
        user = st.user
        if not getattr(user, "is_logged_in", False):
            return "", ""
        email = str(_claim(user, "email", "") or "").strip().lower()
        verified = _claim(user, "email_verified", False)
        issuer = str(_claim(user, "iss", "") or "")
        if str(verified).lower() not in ("true", "1"):
            return "", "Google chưa xác nhận email này đã được xác minh."
        if issuer and issuer not in ("https://accounts.google.com", "accounts.google.com"):
            return "", "Chỉ chấp nhận tài khoản Google."
        if not email or "@" not in email:
            return "", "Google không trả về email hợp lệ."
        return email, ""
    except Exception:
        return "", "Chưa đăng nhập Google."


def _ensure_login():
    email, err = _google_identity()
    if email:
        return email
    st.markdown('<div class="xl-title">Tra cứu MST &amp; BHXH</div>', unsafe_allow_html=True)
    st.info("Vui lòng đăng nhập bằng tài khoản Google đã được Admin cấp quyền.")
    if err:
        st.warning(err)
    if st.button("Đăng nhập Google", type="primary"):
        try:
            st.login()
        except Exception as exc:
            st.error("Không khởi tạo được đăng nhập Google. Kiểm tra mục [auth] trong Secrets. " + str(exc))
    st.stop()


@st.cache_data(ttl=300, show_spinner=False)
def _cached_access(email):
    return check_access(email)


def _check_user_access(email):
    status, perms, message = _cached_access(email)
    if status == "error":
        _cached_access.clear()
        st.error(message or "Không kiểm tra được quyền truy cập.")
        st.stop()
    if status != "ok" or not any(perms.values()):
        st.error(message or (APP_DENIED + f"\n\nTài khoản: {email}"))
        if st.button("Đăng xuất"):
            st.logout()
        st.stop()
    return perms


def _blank(kind):
    return {"input": [""] * len(CFG[kind]["inputs"]), "output": [""] * len(CFG[kind]["outputs"]),
            "status": "", "statusCode": "pending", "note": "", "sig": ""}


def _ensure_rows(rows, kind, min_rows=DEFAULT_ROWS):
    nin, nout = len(CFG[kind]["inputs"]), len(CFG[kind]["outputs"])
    out = []
    for r in rows or []:
        inp = [str(x or "") for x in (r.get("input") or [])[:nin]]
        oup = [str(x or "") for x in (r.get("output") or [])[:nout]]
        out.append({"input": inp + [""] * (nin - len(inp)), "output": oup + [""] * (nout - len(oup)),
                    "status": str(r.get("status") or ""),
                    "statusCode": str(r.get("statusCode") or "pending"),
                    "note": str(r.get("note") or ""), "sig": str(r.get("sig") or "")})
    while len(out) < min_rows:
        out.append(_blank(kind))
    return out


def _normalize_inputs(rows, kind):
    for r in rows:
        v = r["input"]
        if kind == "mst":
            r["input"] = [mst_norm("code", v[0])]
        else:
            r["input"] = [bhxh_norm("tinh", v[0]), bhxh_norm("cccd", v[1]), bhxh_norm("ten", v[2])]
    return rows


def _load_upload(uploaded, kind):
    name = uploaded.name.lower()
    try:
        if name.endswith(".csv"):
            try:
                df = pd.read_csv(uploaded, dtype=str, keep_default_na=False, encoding="utf-8-sig")
            except UnicodeDecodeError:
                uploaded.seek(0)
                df = pd.read_csv(uploaded, dtype=str, keep_default_na=False, encoding="cp1258")
        else:
            df = pd.read_excel(uploaded, dtype=str).fillna("")
    except Exception as exc:
        st.session_state["flash"] = ("error", f"Không đọc được file: {exc}")
        return None
    normalized = {re.sub(r"[^a-z0-9]", "", strip_accents(str(c)).lower()): c for c in df.columns}
    aliases = {
        "mst": [("masothuecccd", "masothue", "mst", "cccd")],
        "bhxh": [("tinhtp", "tinh", "thanhpho", "province"),
                 ("cccd", "socccd", "cmnd", "sohochieu"),
                 ("hoten", "hovaten", "ten", "fullname")],
    }
    cols = []
    for idx, opts in enumerate(aliases[kind]):
        found = next((normalized[o] for o in opts if o in normalized), None)
        if found is not None:
            cols.append([str(x or "") for x in df[found].tolist()])
        elif idx < len(df.columns):
            cols.append([str(x or "") for x in df.iloc[:, idx].tolist()])
        else:
            cols.append([""] * len(df))
    rows = []
    for i in range(len(df)):
        r = _blank(kind)
        r["input"] = [c[i] for c in cols]
        if any(v.strip() for v in r["input"]):
            rows.append(r)
    return _normalize_inputs(_ensure_rows(rows, kind), kind)


def _rows_to_df(rows, kind):
    c = CFG[kind]
    headers = ["STT"] + c["inputs"] + c["outputs"] + ["Kết quả tra cứu", "Ghi chú"]
    data, n = [], 0
    for r in rows:
        if not any(x.strip() for x in r["input"]) and not any(r["output"]) and not r["status"]:
            continue
        n += 1
        data.append([n] + r["input"] + r["output"] + [r["status"], r["note"]])
    return pd.DataFrame(data, columns=headers)


def _excel_bytes(df):
    wb = Workbook()
    ws = wb.active
    ws.title = "Kết quả"
    ws.append(list(df.columns))
    for row in df.itertuples(index=False, name=None):
        ws.append([("" if pd.isna(v) else v) for v in row])
    side = Side(style="thin", color="D4D4D4")
    border = Border(left=side, right=side, top=side, bottom=side)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF", name="Calibri", size=11)
        cell.fill = PatternFill("solid", fgColor="217346")
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border
    text_idx = {i + 1 for i, h in enumerate(df.columns) if h in TEXT_COLS}
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(vertical="center")
            if cell.column in text_idx:
                cell.number_format = "@"
            elif isinstance(cell.value, str) and re.fullmatch(r"(19|20)\d{2}", cell.value):
                cell.value = int(cell.value)
    for col in ws.columns:
        w = max(len(str(c.value or "")) for c in col) + 3
        ws.column_dimensions[col[0].column_letter].width = min(max(8, w), 60)
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def _report_usage(count, email):
    url = _secret("TRA_CUU_USAGE_URL", USAGE_URL)
    key = _secret("TRA_CUU_USAGE_KEY", USAGE_KEY)
    if not url or not key or count <= 0:
        return
    try:
        requests.post(url, timeout=15, json={"key": key, "email": email, "count": int(count),
                                             "app": APP_NAME, "version": APP_VERSION})
    except Exception:
        pass


def _counts(rows):
    filled = [r for r in rows if any(x.strip() for x in r["input"]) or r["status"]]
    c = Counter(r["statusCode"] for r in filled)
    return {"total": len(filled), "ok": c["ok"], "none": c["none"],
            "err": c["err"] + c["captcha"], "wait": c["queue"] + c["run"] + c["stop"]}


def _probe(sess, url, **kw):
    t = time.time()
    try:
        r = sess.get(url, timeout=(8, 20), verify=False, **kw)
        return r, None, time.time() - t
    except Exception as e:
        return None, e, time.time() - t


@st.dialog("Kiểm tra kết nối & captcha", width="large")
def diag_dialog():
    out, imgs = [], []
    with st.spinner("Đang kiểm tra..."):
        engine, ocr_err = None, ""
        try:
            engine = load_ocr()
            out.append(("Bộ giải captcha (ddddocr)", "OK", f"{len(engine.models)} model sẵn sàng"
                        + (f" · bỏ qua: {'; '.join(engine.errors)}" if engine.errors else "")))
        except Exception as e:
            ocr_err = str(e)
            out.append(("Bộ giải captcha (ddddocr)", "Lỗi", ocr_err[:200]))
        sess = new_session()
        country = ""
        ip_row = ("IP đi ra của app", "?", "Không xác định được")
        for url, kc, ki, ko in (("https://ipinfo.io/json", "country", "ip", "org"),
                                ("https://ipapi.co/json/", "country_code", "ip", "org"),
                                ("http://ip-api.com/json/", "countryCode", "query", "isp")):
            r, e, _ = _probe(sess, url)
            if r is None or not r.ok:
                continue
            try:
                j = r.json()
                country = str(j.get(kc, "") or "")
                ip_row = ("IP đi ra của app", "OK" if country == "VN" else "Cảnh báo",
                          f"{j.get(ki, '')} · {country} · {j.get(ko, '')}")
                break
            except Exception:
                continue
        out.append(ip_row)
        out.append(("Proxy", "-", _PROXY["url"].split("@")[-1] if _PROXY["url"] else "Không dùng"))

        r, e, t = _probe(sess, MST_URL)
        if r is None:
            out.append(("Trang MST", "Lỗi", f"{describe_exc(e)} · {t:.1f}s"))
        else:
            out.append(("Trang MST", "OK" if r.ok else "Lỗi", f"HTTP {r.status_code} · {t:.1f}s"))
            if r.ok:
                soup = BeautifulSoup(r.text, "html.parser")
                rc, e2, _ = _probe(sess, urljoin(MST_URL, find_captcha_src(soup)),
                                   headers={"Referer": MST_URL})
                if rc is not None and rc.status_code == 200 and _is_image(rc.content):
                    g = solve_captcha(engine, rc.content) if engine else ""
                    out.append(("Captcha MST", "OK", f"Đọc được: {g or '(trống)'}"))
                    imgs.append(("Captcha MST", rc.content, g))
                else:
                    out.append(("Captcha MST", "Lỗi", describe_exc(e2) if e2 else
                                f"HTTP {rc.status_code} - không phải ảnh"))

        r, e, t = _probe(sess, BHXH_PAGE, headers=BHXH_PAGE_HDR)
        if r is None:
            out.append(("Trang BHXH", "Lỗi", f"{describe_exc(e)} · {t:.1f}s"))
        else:
            out.append(("Trang BHXH", "OK" if r.ok else "Lỗi", f"HTTP {r.status_code} · {t:.1f}s"))
            if r.ok:
                rc, e2, _ = _probe(sess, BHXH_CAPTCHA.format(int(time.time() * 1000)),
                                   headers=BHXH_CAP_HDR)
                if rc is not None and rc.status_code == 200 and _is_image(rc.content):
                    g = solve_captcha(engine, rc.content).upper() if engine else ""
                    out.append(("Captcha BHXH", "OK", f"Đọc được: {g or '(trống)'}"))
                    imgs.append(("Captcha BHXH", rc.content, g))
                else:
                    out.append(("Captcha BHXH", "Lỗi", describe_exc(e2) if e2 else
                                f"HTTP {rc.status_code} - không phải ảnh"))
        sess.close()
    st.dataframe(pd.DataFrame(out, columns=["Hạng mục", "", "Chi tiết"]), hide_index=True,
                 width="stretch")
    if imgs:
        cols = st.columns(len(imgs))
        for col, (name, b, g) in zip(cols, imgs):
            col.image(b, caption=f"{name} → {g or '(không đọc được)'}")
    failed = any(s == "Lỗi" for n, s, _ in out if n.startswith("Trang") or n.startswith("Captcha"))
    if failed:
        where = f"IP hiện tại ở {country}. " if country and country != "VN" else ""
        st.warning(where + "Trang .gov.vn đang từ chối kết nối (thường do chặn IP nước ngoài như máy chủ "
                   "Streamlit Cloud). Cách xử lý: thêm PROXY_URL (proxy đặt tại Việt Nam) vào Secrets, "
                   "hoặc chạy app trên máy tính/VPS ở Việt Nam.")
    if ocr_err:
        st.error("Cài lại thư viện: ddddocr, onnxruntime, opencv-python-headless (xem requirements.txt) "
                 "và chọn Python 3.11/3.12 khi deploy.")


def run_lookup(kind, retry_all, grid_slot, status_slot, email):
    cfg = CFG[kind]
    rows = st.session_state[f"{kind}_rows"]
    _normalize_inputs(rows, kind)
    nout = len(cfg["outputs"])
    cands, invalid = [], 0
    for i, r in enumerate(rows):
        vals = r["input"]
        if not any(v.strip() for v in vals):
            continue
        err = cfg["validate"](vals)
        if err:
            r.update(output=[""] * nout, status=err, statusCode="err", note=err, sig="")
            invalid += 1
            continue
        if not retry_all and r["sig"] == "|".join(vals) and r["statusCode"] in ("ok", "none"):
            continue
        cands.append({"id": i + 1, "vals": list(vals)})
    if not cands:
        st.session_state[f"{kind}_ver"] += 1
        st.session_state["flash"] = ("info", "Không có dòng mới hoặc dòng lỗi cần tra cứu."
                                     + (f" {invalid} dòng chưa hợp lệ." if invalid else ""))
        st.rerun()
    try:
        engine = load_ocr()
    except Exception as exc:
        st.session_state[f"{kind}_ver"] += 1
        st.session_state["flash"] = ("error", f"Không khởi tạo được bộ giải captcha (ddddocr): {exc}")
        st.rerun()

    for c in cands:
        rows[c["id"] - 1].update(output=[""] * nout, status=STATUS_LABELS["queue"],
                                 statusCode="queue", note="", sig="")
    q = queue.Queue()
    stop_evt = threading.Event()
    sched = Scheduler(q)
    plans = {}
    for c in cands:
        item = cfg["make_item"](c)
        if kind == "bhxh" and item.get("auto"):
            plans[item["key"]] = auto_province_plan(item["cccd"])
            sched.add_auto(item, plans[item["key"]])
        else:
            sched.add_full(item)
    workers = [threading.Thread(target=run_worker, args=(cfg, sched, q, stop_evt, i, engine), daemon=True)
               for i in range(min(N_WORKERS, len(cands)))]

    with status_slot.container():
        prog = st.progress(0.0, text=f"Đang tra cứu 0/{len(cands)} dòng...")
        info = st.empty()
        st.button("■ Dừng tra cứu", key=f"{kind}_stop")

    done, reasons = set(), []
    ok_seen, net_fail, net_msg, aborted = 0, 0, "", False
    done_workers, last_draw, t0 = 0, 0.0, time.time()
    try:
        for w in workers:
            w.start()
        while done_workers < len(workers):
            try:
                msg = q.get(timeout=0.3)
            except queue.Empty:
                msg = None
            if msg:
                ev = msg[0]
                if ev == "net":
                    net_fail += 1
                    net_msg = msg[1]
                    if net_fail >= NET_ABORT and ok_seen == 0 and not aborted:
                        aborted = True
                        stop_evt.set()
                elif ev == "net_ok":
                    net_fail = 0
                    ok_seen += 1
                elif ev == "wait":
                    info.caption(f"Máy chủ yêu cầu chờ {msg[1]} giây (giới hạn tốc độ)...")
                elif ev == "status":
                    _, rid, code = msg
                    if rid not in done:
                        rows[rid - 1].update(status=STATUS_LABELS[code], statusCode=code)
                elif ev == "pstat":
                    _, rid, i, state = msg
                    if rid not in done and state == "run":
                        rows[rid - 1].update(status=STATUS_LABELS["run"], statusCode="run",
                                             note=f"Đang dò: {new_prov_name(plans[rid][i])}")
                elif ev == "prov_found":
                    rows[msg[1] - 1]["input"][0] = msg[2]
                elif ev == "result":
                    _, rid, res, code, note = msg
                    fmt = [[proper(x, kind == "mst" and j in (2, 3)) for j, x in enumerate(rr)]
                           for rr in (res or [])]
                    first = fmt[0] if fmt else []
                    if len(fmt) > 1:
                        extra = " | ".join(" / ".join(x for x in rr if x) for rr in fmt[1:])
                        note = f"{note} (+{len(fmt) - 1} kết quả khác: {extra})"
                    r = rows[rid - 1]
                    r.update(output=[str(first[j]) if j < len(first) else "" for j in range(nout)],
                             status=STATUS_LABELS.get(code, code), statusCode=code, note=note or "")
                    if code in ("ok", "none"):
                        r["sig"] = "|".join(r["input"])
                    done.add(rid)
                elif ev == "done":
                    done_workers += 1
                    reasons.append(msg[1])
            now = time.time()
            if now - last_draw > 0.7 or done_workers >= len(workers):
                last_draw = now
                prog.progress(len(done) / len(cands),
                              text=f"Đang tra cứu {len(done)}/{len(cands)} dòng · {now - t0:.0f}s")
                grid_slot.dataframe(_rows_to_df(rows, kind), hide_index=True, height=GRID_H,
                                    width="stretch")
        for w in workers:
            w.join(timeout=1)
    finally:
        stop_evt.set()
        for r in rows:
            if r["statusCode"] in ("queue", "run"):
                r.update(status=STATUS_LABELS["stop"], statusCode="stop", note=r["note"] if aborted else "")
        st.session_state[f"{kind}_ver"] += 1

    _report_usage(len(done), email)
    cnt = Counter(rows[i - 1]["statusCode"] for i in done)
    summary = (f"{len(done)}/{len(cands)} dòng · Thành công {cnt['ok']} · Không có {cnt['none']}"
               f" · Lỗi {cnt['err'] + cnt['captcha']}")
    if aborted:
        st.session_state["flash"] = ("error", f"Đã dừng vì không kết nối được máy chủ tra cứu: {net_msg}. "
                                     "Bấm 'Kiểm tra kết nối' để xem nguyên nhân.")
    elif "ratelimit" in reasons:
        st.session_state["flash"] = ("warning", f"Máy chủ giới hạn tốc độ (HTTP 429). {summary}. "
                                     "Đợi vài phút rồi bấm Tra cứu để chạy tiếp các dòng còn lại.")
    else:
        st.session_state["flash"] = ("success", f"Hoàn tất: {summary}.")
    st.rerun()


def main():
    _PROXY["url"] = _secret("PROXY_URL", "")
    st.markdown(CSS, unsafe_allow_html=True)
    email = _ensure_login()
    perms = _check_user_access(email)

    if "version_check" not in st.session_state:
        try:
            st.session_state["version_check"] = check_app_version()
        except Exception as exc:
            st.session_state["version_check"] = ("error", {}, str(exc))
    v_status, v_info, _ = st.session_state["version_check"]

    kinds = [k for k in ("mst", "bhxh") if perms.get(k)]
    if st.session_state.get("sheet") not in kinds:
        last = st.session_state.get("last_sheet")
        st.session_state["sheet"] = last if last in kinds else kinds[0]
    kind = st.session_state["sheet"]
    st.session_state["last_sheet"] = kind
    cfg = CFG[kind]
    rows_key, ver_key, ts_key = f"{kind}_rows", f"{kind}_ver", f"{kind}_ts"
    if rows_key not in st.session_state:
        st.session_state[rows_key] = _ensure_rows([], kind)
        st.session_state[ver_key] = 1

    t1, t2, t3 = st.columns([7, 2.4, 1])
    t1.markdown(f'<div class="xl-title">Tra cứu MST &amp; BHXH<small>{APP_VERSION} · '
                f'{fmt_date(APP_RELEASE_DATE)}</small></div>', unsafe_allow_html=True)
    t2.markdown(f'<div class="xl-user">{email}</div>', unsafe_allow_html=True)
    if t3.button("Đăng xuất", key="logout", width="stretch"):
        st.logout()

    if v_status == "ok" and v_info.get("has_update"):
        txt = (f"Đã có phiên bản mới **{v_info.get('latest_version', '')}** "
               f"(ngày {v_info.get('released_date', 'không rõ')}).")
        if v_info.get("mandatory"):
            st.error(txt + " Phiên bản hiện tại đã hết hiệu lực.")
            link = (v_info.get("link_update") or "").strip()
            if link.lower().startswith(("https://", "http://")):
                st.link_button("Mở liên kết cập nhật", link)
            st.stop()
        st.caption("ℹ️ " + txt)

    b = st.columns([1, 1, 1, 1.45, 0.8, 1.1, 1.45, 4.2])
    with b[0].popover("Mở file", width="stretch"):
        up = st.file_uploader("Chọn file Excel / CSV", type=["xlsx", "xlsm", "csv"], key=f"{kind}_upload")
        st.caption("Cột cần có: " + ", ".join(cfg["inputs"]))
        if up is not None:
            fid = getattr(up, "file_id", None) or f"{up.name}-{up.size}"
            if st.session_state.get(f"{kind}_fid") != fid:
                st.session_state[f"{kind}_fid"] = fid
                loaded = _load_upload(up, kind)
                if loaded is not None:
                    st.session_state[rows_key] = loaded
                    st.session_state[ver_key] += 1
                    n = sum(1 for r in loaded if any(v for v in r["input"]))
                    st.session_state["flash"] = ("success", f"Đã nạp {n} dòng từ {up.name}.")
                st.rerun()
    b[1].download_button("File mẫu", width="stretch", data=_excel_bytes(pd.DataFrame(columns=cfg["inputs"])),
                         file_name=f"Mau_Nhap_{kind.upper()}.xlsx", key=f"{kind}_tpl",
                         mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    start = b[2].button("▶ Tra cứu", type="primary", key=f"{kind}_start", width="stretch")
    retry_all = b[3].button("↻ Tra cứu lại tất cả", key=f"{kind}_retry", width="stretch")
    clear = b[4].button("Xóa", key=f"{kind}_clear", width="stretch")
    export_slot = b[5].empty()
    diag = b[6].button("Kiểm tra kết nối", key="diag", width="stretch")

    grid_slot = st.empty()
    with grid_slot.container():
        val = _grid(inputHeaders=cfg["inputs"], outputHeaders=cfg["outputs"],
                    rows=st.session_state[rows_key], colWidths=cfg["widths"],
                    version=st.session_state[ver_key], minRows=DEFAULT_ROWS, gridHeight=GRID_H,
                    key=f"{kind}_grid", default=None)
    if isinstance(val, dict) and isinstance(val.get("rows"), list) and val.get("ts") != st.session_state.get(ts_key):
        st.session_state[ts_key] = val.get("ts")
        if val.get("ver") == st.session_state[ver_key]:
            st.session_state[rows_key] = _ensure_rows(val["rows"], kind)
    rows = st.session_state[rows_key]

    status_slot = st.empty()
    flash = st.session_state.pop("flash", None)
    if flash:
        getattr(status_slot, flash[0])(flash[1])

    f1, f2 = st.columns([3, 5])
    with f1:
        st.segmented_control("Sheet", kinds, key="sheet", format_func=lambda k: CFG[k]["label"],
                             label_visibility="collapsed")
    c = _counts(rows)
    f2.markdown(f'<div class="xl-status">Tổng: <b>{c["total"]}</b> &nbsp;·&nbsp; Thành công: <b>{c["ok"]}</b>'
                f' &nbsp;·&nbsp; Không có: <b>{c["none"]}</b> &nbsp;·&nbsp; Lỗi: <b>{c["err"]}</b>'
                f' &nbsp;·&nbsp; Chưa xong: <b>{c["wait"]}</b></div>', unsafe_allow_html=True)

    df = _rows_to_df(rows, kind)
    export_slot.download_button("Xuất Excel", width="stretch", data=_excel_bytes(df) if not df.empty else b"",
                                file_name=f"{cfg['prefix']}_{dt.datetime.now(VN_TZ):%Y%m%d_%H%M}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                disabled=df.empty, key=f"{kind}_export")

    if clear:
        st.session_state[rows_key] = _ensure_rows([], kind)
        st.session_state[ver_key] += 1
        st.rerun()
    if diag:
        diag_dialog()
    if start or retry_all:
        run_lookup(kind, retry_all, grid_slot, status_slot, email)


main()
