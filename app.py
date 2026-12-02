import csv
import datetime as dt
import difflib
import html
import io
import os
import queue
import random
import re
import ssl
import subprocess
import sys
import threading
import time
import unicodedata
import webbrowser
from collections import Counter, OrderedDict, deque
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urljoin

APP_NAME = "TraCuuMST_BHXH"
ICON_FILE = "rabbit.ico"
GOOGLE_LOGO_FILE = "google_logo.png"
GOOGLE_LOGO_URL = ("https://static.vecteezy.com/system/resources/previews/054/650/806/non_2x/"
                   "google-logo-rounded-google-logo-google-gradient-logo-free-png.png")
APP_VERSION = "V1.0"
APP_RELEASE_DATE = dt.date(2026, 11, 17)

import requests
import urllib3
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

MST_URL = "https://tracuunnt.gdt.gov.vn/tcnnt/mstcn.jsp"
BHXH_PAGE = "https://baohiemxahoi.gov.vn/tracuu/Pages/tra-cuu-ho-gia-dinh.aspx"
BHXH_POST = ("https://baohiemxahoi.gov.vn/UserControls/BHXH/BaoHiemYTe/"
             "HienThiHoGiaDinh/pListKoOTP.aspx")
BHXH_CAPTCHA = "https://baohiemxahoi.gov.vn/UserControls/CaptchaImageHandler.ashx?t={}"
SHEET_ID = "1NLZOHBH_je0wYEbrn1I7ma8rywOBCggkAfQYRLWJUpg"
USER_SHEET_NAME = "User"
VERSION_SHEET_NAME = "App version"
# Web App (Google Apps Script) ghi "Lần sử dụng cuối" + "Tổng lượt tra cứu" vào sheet User
USAGE_URL = "https://script.google.com/macros/s/AKfycbxu6O9--14t-VhTAqdh5b1MPsWdS7aNENot_C2QkfXzKXq0Q5olzK1MkcvbbWT7l5YL/exec"
USAGE_KEY = ""  # Set TRA_CUU_USAGE_KEY in Streamlit secrets if usage reporting is enabled          # phải giống USAGE_KEY trong Apps Script
USAGE_FLUSH_SECS = 20                    # gom lượt tra rồi gửi mỗi 20 giây / khi xong lượt
# Google OAuth (loại "Desktop app" trên Google Cloud Console)
# Google OIDC credentials are configured only in Streamlit Cloud Secrets.
MAX_CAPTCHA_RETRY = 10
DELAY = 1.0
MAX_429 = 4
CONN_RETRY = 3
N_WORKERS = 3


MAX_DELAY = 6.0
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
RETRY_KINDS = ("captcha", "err")

C_PRIMARY = "#1F4E79"
C_ACCENT = "#2E75B6"
C_BG = "#F1F4F9"
C_CARD = "#FFFFFF"
C_BORDER = "#DCE3EC"
C_TEXT = "#1F2937"
C_MUTED = "#6B7280"
C_STRIPE = "#F7F9FC"
C_HEAD = "#E9EFF7"
C_SEL = "#DCEBFA"
C_GRID = "#D0D7DE"
KIND_COLOR = {"pending": "#6B7280", "run": "#1D4ED8", "ok": "#15803D",
              "none": "#B45309", "captcha": "#B91C1C", "err": "#B91C1C",
              "paused": "#D97706", "wait": "#0E7490"}
FONT = "Segoe UI"



class Stopped(Exception):
    pass


class RateLimited(Exception):
    pass


class RowStopped(Exception):
    """Dòng đang tra bị tạm dừng riêng (các dòng khác vẫn chạy)."""
    pass


def resource_path(name):
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, name)


def _norm(s):
    return unicodedata.normalize("NFC", str(s or "")).strip().lower()


def strip_accents(s):
    s = unicodedata.normalize("NFD", str(s or ""))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


def nfc(s):
    """Chuẩn hóa Unicode dựng sẵn (NFC) -> tránh lỗi hiển thị kiểu 'THị NGọC'."""
    return unicodedata.normalize("NFC", str(s or "")).replace("\xa0", " ")


def proper(s, keep_abbr=False):
    """Viết hoa chữ cái đầu mỗi từ, còn lại viết thường (kể cả dữ liệu nguồn bị lẫn hoa/thường
    như 'LƯƠNG THị NGọC THúY'). keep_abbr=True: giữ từ viết tắt ngắn (≤4 chữ, VD: GCN, ĐKT, NNT)
    khi chuỗi gốc không viết hoa toàn bộ - chỉ dùng cho cột trạng thái / cơ quan thuế."""
    s = " ".join(nfc(s).split())
    if not s:
        return s
    all_upper = s == s.upper()
    out = []
    for w in s.split(" "):
        letters = [c for c in w if c.isalpha()]
        if not letters or (keep_abbr and not all_upper and 2 <= len(letters) <= 4
                           and w == w.upper()):
            out.append(w)
            continue
        out.append(re.sub(r"(^|[(\-/.])(\w)", lambda m: m.group(1) + m.group(2).upper(),
                          w.lower()))
    return " ".join(out)


def clean_addr(s):
    """Địa chỉ BHXH bị che: bỏ * / , rồi trim khoảng trắng thừa."""
    return " ".join(re.sub(r"[*/,]", " ", nfc(s)).split())


def sheet_csv_url(sheet_name):
    """URL CSV của đúng sheet theo tên, không phụ thuộc sheet nào đang đứng đầu file."""
    return (f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq"
            f"?tqx=out:csv&sheet={quote(sheet_name)}")


def read_sheet_rows(sheet_name, timeout=20):
    """Đọc một sheet thành danh sách dòng CSV. Trả về (rows, response)."""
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
    """Ngày hiện tại theo giờ máy chủ (header Date) -> không bị qua mặt bằng cách đổi giờ máy."""
    try:
        d = parsedate_to_datetime(resp.headers["Date"])
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(VN_TZ).date()
    except Exception:
        return dt.datetime.now(VN_TZ).date()


def parse_date(s):
    """Đọc ngày từ Google Sheet: dd/mm/yyyy, d-m-yyyy, yyyy-mm-dd, dd.mm.yyyy (có thể kèm giờ).
    Trả về date, None nếu trống, False nếu sai định dạng."""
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
        if mo > 12 and d <= 12:          # sheet định dạng kiểu Mỹ mm/dd/yyyy
            d, mo = mo, d
    try:
        return dt.date(y, mo, d)
    except ValueError:
        return False


def fmt_date(d):
    return d.strftime("%d/%m/%Y")


def check_access(email):
    """Trả về (trạng thái, quyền theo trang, thông báo).
    'ok' = được dùng, 'denied' = không được dùng, 'error' = không kiểm tra được."""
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


# Usage reporting is performed per Streamlit session in _report_usage().


def _version_key(s):
    """Chuẩn hóa để V1.0 và v1.0 được xem là cùng một phiên bản."""
    return re.sub(r"\s+", "", nfc(s)).upper()


def _yes_no(s):
    """Trả về True/False cho Yes/No (kèm một số cách nhập tiếng Việt), None nếu để trống."""
    v = strip_accents(_norm(s))
    if v in ("yes", "y", "co", "active", "hoat dong", "1", "true"):
        return True
    if v in ("no", "n", "khong", "inactive", "ngung hoat dong", "0", "false"):
        return False
    return None


def _release_date_text(value):
    """Hiển thị Released date theo dd/mm/yyyy nếu nhận dạng được."""
    raw = nfc(value).strip()
    d = parse_date(raw)
    if d not in (None, False):
        return fmt_date(d)
    # Một số kiểu xuất Google Visualization có dạng Date(2026,10,17), tháng bắt đầu từ 0.
    m = re.fullmatch(r"Date\((\d{4}),(\d{1,2}),(\d{1,2})\)", raw)
    if m:
        try:
            return fmt_date(dt.date(int(m.group(1)), int(m.group(2)) + 1, int(m.group(3))))
        except ValueError:
            pass
    return raw or "(không có thông tin)"


def check_app_version():
    """Đọc dòng Version cuối cùng và trạng thái Active của phiên bản app đang chạy.

    Trả về (status, info, message). Lỗi kiểm tra phiên bản không khóa app vì việc phân quyền
    đã được kiểm tra độc lập từ sheet User.
    """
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

    latest = data[-1]  # Theo yêu cầu: dòng Version cuối cùng là bản mới nhất.
    current = next((row for row in reversed(data)
                    if _version_key(cell(row, i_ver)) == _version_key(APP_VERSION)), None)
    current_active = _yes_no(cell(current, i_active)) if current is not None else None
    latest_version = nfc(cell(latest, i_ver)).strip()
    return "ok", {
        "has_update": _version_key(latest_version) != _version_key(APP_VERSION),
        "latest_version": latest_version,
        "released_date": _release_date_text(cell(latest, i_date)),
        "link_update": nfc(cell(latest, i_link)).strip(),
        # Chỉ No mới bắt buộc cập nhật. Trống/giá trị lạ không tự khóa nhầm người dùng.
        "mandatory": current_active is False,
        "current_version_found": current is not None,
    }, ""


# ---------------- OCR captcha ----------------
# Mỗi luồng có bộ OCR riêng -> 3 luồng giải captcha song song
_ocr_tls = threading.local()
_ocr_init_lock = threading.Lock()


def _get_ocrs():
    ocrs = getattr(_ocr_tls, "ocrs", None)
    if ocrs is None:
        with _ocr_init_lock:
            import ddddocr
            ocrs = [ddddocr.DdddOcr(show_ad=False)]
            try:
                ocrs.append(ddddocr.DdddOcr(show_ad=False, old=True))
            except Exception:
                pass
        _ocr_tls.ocrs = ocrs
    return ocrs


def _variants(img_bytes):
    out = [img_bytes]
    try:
        from PIL import Image, ImageOps
        im = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
        bg = Image.new("RGBA", im.size, "white")
        bg.alpha_composite(im)
        g = ImageOps.autocontrast(bg.convert("L"))
        g = g.resize((g.width * 3, g.height * 3), Image.LANCZOS)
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
    t = re.sub(r"[^A-Za-z0-9]", "", t).lower()
    return t if 4 <= len(t) <= 6 else ""


def solve_captcha(img_bytes):
    """Đường nhanh: 2 lần đọc khớp nhau thì dùng luôn; nếu không mới bỏ phiếu đầy đủ."""
    ocrs = _get_ocrs()
    variants = _variants(img_bytes)
    done = {}
    a = done[(0, 0)] = _ocr_one(ocrs[0], variants[0])
    if a and len(variants) > 1:
        b = done[(0, 1)] = _ocr_one(ocrs[0], variants[1])
        if a == b:
            return a
    votes = Counter()
    for i, ocr in enumerate(ocrs):
        for j, v in enumerate(variants):
            t = done[(i, j)] if (i, j) in done else _ocr_one(ocr, v)
            if t:
                votes[t] += 1
    return votes.most_common(1)[0][0] if votes else ""


# ---------------- HTTP ----------------
class Ctx:
    def __init__(self, q, stop_evt, hold=None):
        self.q, self.stop_evt = q, stop_evt
        self.hold = hold if hold is not None else set()
        self.key = None             # dòng đang tra -> dùng cho tạm dừng riêng từng dòng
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


# Giãn cách request tự điều chỉnh: bình thường DELAY, bị chặn (429) thì tăng dần, ổn lại thì giảm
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
    """Cho phép kết nối máy chủ dùng cấu hình SSL/TLS cũ (thường gặp ở trang .gov.vn)."""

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
        why = "lỗi proxy mạng công ty"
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


def req(sess, ctx, method, url, **kw):
    waits = 0
    conn_fails = 0
    kw.setdefault("timeout", 30)
    while True:
        ctx.sleep(_pace())
        try:
            r = sess.request(method, url, verify=False, **kw)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
            conn_fails += 1
            if conn_fails >= CONN_RETRY:
                raise
            ctx.sleep(5 * conn_fails)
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
        wait = int(ra) if ra.isdigit() else min(60 * 2 ** (waits - 1), 600)
        ctx.q.put(("wait", wait))
        ctx.sleep(wait)


def _own_rows(table):
    return [tr for tr in table.find_all("tr") if tr.find_parent("table") is table]


# ---------------- Tra cứu MST ----------------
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
    page = ctx.mst_page          # dùng lại trang kết quả lần trước -> bớt 1 request/mã
    ctx.mst_page = None
    digits = lambda x: re.sub(r"\D", "", x or "")
    for _ in range(MAX_CAPTCHA_RETRY):
        if page is None:
            page = req(sess, ctx, "GET", MST_URL)
            page.encoding = page.apparent_encoding or "utf-8"
        soup = BeautifulSoup(page.text, "html.parser")
        form = find_form(soup)
        if form is None:
            return [], "err", "Lỗi: không tìm thấy form tra cứu"
        cap = req(sess, ctx, "GET", urljoin(MST_URL, find_captcha_src(soup)))
        try:
            guess = solve_captcha(cap.content)
        except Exception:
            guess = ""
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
        resp.encoding = resp.apparent_encoding or "utf-8"
        rs = BeautifulSoup(resp.text, "html.parser")
        ctx.mst_page = resp if find_form(rs) is not None else None
        rows = parse_mst(rs)
        if rows:
            matched = any(digits(code) == digits(r[0]) for r in rows)
            note = ST_OK if matched else f"{ST_OK} - MST khác mã nhập ({code})"
            return rows, "ok", note
        body = rs.get_text(" ", strip=True).lower()
        if re.search(r"không tìm thấy|không có dữ liệu|không tồn tại", body):
            return [], "none", ST_NONE
        page = resp if find_form(rs) is not None else None
    return [], "captcha", ST_CAPTCHA


def mst_lookup(sess, ctx, item):
    rows, kind, note = mst_lookup_one(sess, ctx, item["code"])
    return [[r[0], r[1], r[2], r[3]] for r in rows], kind, note


# ---------------- Tra cứu BHXH ----------------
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

# Danh sách Tỉnh/TP đang có trên trang BHXH (dùng để nhận diện tên nhập vào)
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
    "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
               "image/avif,image/webp,*/*;q=0.8"),
}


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
    """Mở trang tra cứu để nhận cookie; lần đầu thì đọc luôn danh sách tỉnh."""
    global _prov_list
    r = req(sess, ctx, "GET", BHXH_PAGE, headers=BHXH_PAGE_HDR)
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
    """Trả về (rows, kind): ok = có dữ liệu, none = không có kết quả,
    captcha = không giải được captcha, unknown = phản hồi không xác định."""
    unknown = 0
    for _ in range(tries):
        cap = req(sess, ctx, "GET", BHXH_CAPTCHA.format(int(time.time() * 1000)),
                  headers={**BHXH_HDR, "Referer": BHXH_PAGE,
                           "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                           "Sec-Fetch-Dest": "image", "Sec-Fetch-Mode": "no-cors"})
        try:
            guess = solve_captcha(cap.content).upper()
        except Exception:
            guess = ""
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
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        rows = parse_bhxh(soup)
        if rows:
            return rows, "ok"
        text = " ".join(nfc(soup.get_text(" ", strip=True)).lower().split())
        # Trang BHXH hiển thị "Không có kết quả cần tìm" khi không có dữ liệu
        if BHXH_NOT_FOUND.search(text) or len(text) < 3:
            return [], "none"
        if BHXH_CAPTCHA_BAD[0].search(text) and BHXH_CAPTCHA_BAD[1].search(text):
            continue
        # Có bảng tiêu đề nhưng không có dòng dữ liệu -> không có kết quả
        if "bhxh" in text and "tên" in text and soup.find("table") is not None:
            return [], "none"
        unknown += 1
        if unknown >= 2:
            return [], "unknown"
    return None, "captcha"


# Chuyển tỉnh/TP cũ -> tỉnh/TP mới (sau sáp nhập): tỉnh đứng đầu mỗi nhóm là tên mới
# Tên chuẩn: ưu tiên tên đang hiển thị trên trang BHXH (nếu 1 tỉnh có 2 tên thì dùng tên gốc)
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
    """Nhận diện Tỉnh/TP: không phân biệt hoa/thường, có/không dấu, ghi nhầm Tỉnh <-> Thành phố,
    không ghi tiền tố, viết tắt (TP., HCM, BRVT...), sai chính tả nhẹ. Trả về key hoặc None."""
    k = prov_key(tinh)
    if not k:
        return None
    if k in KNOWN_PROV:
        return k
    m = difflib.get_close_matches(k, list(KNOWN_PROV), n=1, cutoff=0.85)
    return m[0] if m else None


def canon_province(tinh):
    """Tên chuẩn để hiển thị trong ô nhập (VD: 'thành phố bình dương' -> 'Tỉnh Bình Dương')."""
    k = resolve_province(tinh)
    return CANON[k] if k else None


def to_new_province(tinh):
    """Trả về key tỉnh/TP mới hoặc None nếu không nhận diện được."""
    k = resolve_province(tinh)
    if k is None:
        return None
    return NEW_OF.get(k, k)


def birth_year(ns):
    """Ngày sinh bị che dạng **/**/yyyy -> chỉ lấy năm."""
    m = re.search(r"(?<!\d)(?:19|20)\d{2}(?!\d)", ns or "")
    return m.group(0) if m else ""


# ----- Tự dò Tỉnh/TP khi để trống -----
AUTO_PROV_RETRY = 3        # captcha sai / lỗi mạng: thử lại 1 Tỉnh/TP tối đa 3 lần
# Mã tỉnh (2 số cuối của 3 số đầu CCCD) -> Tỉnh/TP giáp ranh / có KCN lớn gần đó (ưu tiên theo thứ tự)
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
    """CCCD 12 số: 3 số đầu là mã tỉnh nơi đăng ký khai sinh (0XX). Trả về 'XX' hoặc None."""
    d = re.sub(r"\D", "", cccd or "")
    if len(d) == 12 and d[0] == "0" and d[1:3] in OLD_PROVINCES:
        return d[1:3]
    return None


def _hubs_for(pc):
    """Tỉnh/TP có KCN lớn theo vùng của mã tỉnh trên CCCD (bổ sung khi lân cận chưa đủ)."""
    n = int(pc) if pc else 74
    if n <= 37:                                   # miền Bắc
        return ["Hà Nội", "Bắc Ninh", "Hải Phòng", "Hưng Yên", "Thái Nguyên"]
    if n <= 58 or n in (62, 64, 66):              # miền Trung, Tây Nguyên
        return ["Đà Nẵng", "Hồ Chí Minh", "Đồng Nai"]
    return ["Hồ Chí Minh", "Đồng Nai", "Tây Ninh", "Cần Thơ", "Lâm Đồng"]


# Vùng theo mã tỉnh cũ: 0 Bắc, 1 Trung, 2 Tây Nguyên, 3 Nam  -> thứ tự vùng gần -> xa
def _region(n):
    if n <= 37:
        return 0
    if n <= 58:
        return 1
    if n <= 68:
        return 2
    return 3


REGION_ORDER = {0: [0, 1, 2, 3], 1: [1, 2, 3, 0], 2: [2, 1, 3, 0], 3: [3, 2, 1, 0]}
# Mã (cũ) của từng Tỉnh/TP mới -> dùng xếp thứ tự theo vùng & khoảng cách
NEW_CODE = {}
for _c, _n in OLD_PROVINCES.items():
    _k = prov_key(_n)
    if NEW_OF.get(_k, _k) == _k:
        NEW_CODE[_k] = int(_c)
ALL_NEW = sorted(NEW_CODE, key=lambda k: NEW_CODE[k])


def new_prov_name(nk):
    return NEW_NAME.get(nk) or CANON.get(nk) or nk


def auto_province_plan(cccd):
    """Toàn bộ Tỉnh/TP MỚI (sau sáp nhập) theo thứ tự ưu tiên, mỗi nơi 1 lần:
    tỉnh theo CCCD -> lân cận / giáp ranh -> TP/KCN lớn trong vùng -> còn lại cùng miền
    -> miền gần -> miền xa. Trả về list key tỉnh mới."""
    pc = cccd_province_code(cccd)
    names = ([OLD_PROVINCES[pc]] + AUTO_NEARBY.get(pc, [])) if pc else []
    names += _hubs_for(pc)
    plan = []
    for nm in names:
        k = resolve_province(nm)
        if k is None:
            continue
        nk = NEW_OF.get(k, k)                     # tỉnh cũ -> tỉnh mới
        if nk in NEW_CODE and nk not in plan:
            plan.append(nk)
    base = int(pc) if pc else 74
    order = REGION_ORDER[_region(base)]
    rest = [k for k in ALL_NEW if k not in plan]
    rest.sort(key=lambda k: (order.index(_region(NEW_CODE[k])), abs(NEW_CODE[k] - base)))
    return plan + rest


def prov_code(provs, nk):
    """Mã Tỉnh/TP trên trang BHXH cho key tỉnh mới (trang còn tên cũ thì lấy tỉnh gốc)."""
    c = next((c for c, n in provs if prov_key(n) == nk), None)
    if c is None:
        c = next((c for c, n in provs if NEW_OF.get(prov_key(n), prov_key(n)) == nk), None)
    return c


def _prov_words(name):
    """'Tỉnh Bà Rịa - Vũng Tàu' -> ['ba', 'ria', 'vung', 'tau'] (bỏ tiền tố Tỉnh/Thành phố)."""
    s = strip_accents(nfc(name)).lower()
    s = re.sub(r"^\s*(tinh|thanh pho|tp\.?)\s+", "", s)
    return [w for w in re.split(r"[^a-z0-9]+", s) if w]


def _search_key(s):
    return re.sub(r"[^a-z0-9]", "", strip_accents(nfc(s)).lower())


# Chỉ mục tìm kiếm Tỉnh/TP mới: tên mới + tên các tỉnh cũ đã sáp nhập + viết tắt
# VD: "hcm", "ho chi minh", "binh duong", "bd" -> Thành phố Hồ Chí Minh
PROV_SEARCH = {}
for _nk in ALL_NEW:
    _names = [new_prov_name(_nk)]
    _names += [v for v in OLD_PROVINCES.values()
               if NEW_OF.get(prov_key(v), prov_key(v)) == _nk and v not in _names]
    _ent = []
    for _nm in _names:
        _w = _prov_words(_nm)
        _ent.append(("".join(_w), "".join(x[0] for x in _w), _nm))
    for _a, _t in PROV_ALIASES.items():
        if NEW_OF.get(_t, _t) == _nk:
            _ent.append((_a, _a, _names[0]))
    PROV_SEARCH[_nk] = _ent


def prov_search(nk, q):
    """Trả về (khớp?, tên tỉnh cũ khớp - nếu khớp qua tên cũ đã sáp nhập)."""
    q = _search_key(q)
    if not q:
        return True, ""
    main = new_prov_name(nk)
    for full, init, nm in PROV_SEARCH.get(nk, []):
        if q in full or init.startswith(q) or full.startswith(q):
            return True, ("" if nm == main else nm)
    return False, ""


def _bhxh_rows(rows):
    return [[r.get("bhxh", ""), r.get("gt", ""), birth_year(r.get("ns", "")),
             r.get("maho", ""), clean_addr(r.get("dc", ""))] for r in rows]


def bhxh_try_province(sess, ctx, item, nk):
    """Tra 1 Tỉnh/TP cho dòng tự dò. Captcha sai / lỗi mạng: thử lại tối đa 3 lần.
    Trả về (rows, kind, sess): kind = ok | none | err."""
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
        except requests.RequestException:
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
    if not ctx.ready or _prov_list is None:
        provs = _bhxh_open(sess, ctx)
    else:
        provs = _prov_list
    # Tra Tỉnh/TP cũ trước, rồi Tỉnh/TP mới; bên nào có kết quả thì dừng
    codes = [(c, n) for c, n in provs if prov_key(n) == ok]
    codes += [(c, n) for c, n in provs if prov_key(n) == nk and (c, n) not in codes]
    if not codes:
        return [], "err", f"Lỗi: không có {NEW_NAME.get(nk, tinh)} trên trang BHXH"
    typetext = "KhongDau" if strip_accents(ten) == ten else "CoDau"
    captcha_fail = unknown = False
    for code, pname in codes:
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


# ---------------- Bộ điều phối request ----------------
class Scheduler:
    """Điều phối tối đa N_WORKERS request đồng thời:
    - Ưu tiên dòng đủ thông tin; trong lúc đó chỉ 1 request cho 1 dòng tự dò Tỉnh/TP.
    - Hết dòng đủ thông tin: tối đa 3 dòng tự dò cùng lúc, mỗi dòng tra lần lượt từng nơi.
    - Chỉ còn 1 dòng tự dò: tra Tỉnh/TP ưu tiên số 1 trước, không có mới tra 3 nơi cùng lúc.
    - Tạm dừng từng dòng: dòng bị giữ lại (hold), các dòng khác vẫn chạy đủ 3 request.
      Tiếp tục dòng: đưa lên đầu hàng đợi, chờ lượt (không vượt quá 3 request)."""

    def __init__(self, q):
        self.lock = threading.Lock()
        self.q = q
        self.full = deque()
        self.full_run = 0
        self.full_running = {}          # key -> item đang tra
        self.auto = OrderedDict()       # key -> trạng thái dò
        self.hold = set()               # key các dòng đang tạm dừng riêng
        self.held = {}                  # key -> item (dòng đủ thông tin bị tạm dừng)

    def add_full(self, item, front=False):
        with self.lock:
            self.hold.discard(item["key"])
            if front:
                self.full.appendleft(item)
            else:
                self.full.append(item)

    def add_auto(self, item, plan, pstate, front=False):
        with self.lock:
            key = item["key"]
            self.hold.discard(key)
            self.auto[key] = {"item": item, "plan": list(plan), "ps": list(pstate),
                              "run": 0, "over": False}
            if front:
                self.auto.move_to_end(key, last=False)

    @staticmethod
    def _todo(st):
        try:
            return st["ps"].index("todo")
        except ValueError:
            return None

    def _give(self, st, i):
        st["ps"][i] = "run"
        st["run"] += 1
        key = st["item"]["key"]
        self.q.put(("pstat", key, i, "run"))
        return ("auto", st["item"], i, st["plan"][i])

    def _finalize(self, st):
        st["over"] = True
        ps = st["ps"]
        key = st["item"]["key"]
        self.hold.discard(key)
        errs = ps.count("err")
        if errs == len(ps):
            self.q.put(("result", key, [], "err", "Lỗi: không tra cứu được Tỉnh/TP nào"))
        elif errs:
            self.q.put(("result", key, [], "none", f"Không có kết quả ({errs} Tỉnh/TP lỗi)"))
        else:
            self.q.put(("result", key, [], "none", "Không có kết quả"))

    def _live(self):
        out = []
        for key, st in self.auto.items():
            if st["over"]:
                continue
            if st["run"] == 0 and self._todo(st) is None:
                self._finalize(st)
                continue
            if key in self.hold:
                continue
            out.append(st)
        return out

    def next_task(self):
        """Trả về task, "wait" (chờ request khác xong) hoặc None (hết việc)."""
        with self.lock:
            autos = self._live()
            if self.full or self.full_run:
                # còn dòng đủ thông tin: chỉ 1 request tự dò, dòng tự dò đầu tiên
                if autos and sum(st["run"] for st in autos) == 0:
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
                st = autos[0]
                # Tỉnh/TP ưu tiên số 1 phải tra xong (không có / lỗi) mới tra 3 nơi cùng lúc
                if st["ps"] and st["ps"][0] in ("todo", "run") and st["run"] > 0:
                    return "wait"
                i = self._todo(st)
                if i is not None and st["run"] < N_WORKERS:
                    return self._give(st, i)
                return "wait"
            active = sum(1 for st in autos if st["run"] > 0)
            for st in autos:
                if st["run"] > 0:
                    continue
                if active >= N_WORKERS:
                    break
                i = self._todo(st)
                if i is not None:
                    return self._give(st, i)
            return "wait"

    def full_done(self, item):
        with self.lock:
            self.full_run = max(0, self.full_run - 1)
            self.full_running.pop(item["key"], None)
            self.hold.discard(item["key"])      # đã có kết quả -> nhận kết quả

    def auto_done(self, task, rows, kind):
        _, item, i, nk = task
        key = item["key"]
        with self.lock:
            st = self.auto.get(key)
            if st is None:
                return
            st["run"] = max(0, st["run"] - 1)
            if st["over"]:                      # đã tìm thấy ở nơi khác
                st["ps"][i] = "done"
                self.q.put(("pstat", key, i, "done"))
                return
            if kind == "ok":
                st["ps"][i] = "found"
                st["over"] = True
                self.hold.discard(key)
                self.q.put(("pstat", key, i, "found"))
                self.q.put(("prov_found", key, new_prov_name(nk)))
                self.q.put(("result", key, _bhxh_rows(rows or []), "ok", ST_OK))
                return
            st["ps"][i] = "done" if kind == "none" else "err"
            self.q.put(("pstat", key, i, st["ps"][i]))
            if st["run"] == 0 and self._todo(st) is None:
                self._finalize(st)

    def _back_todo(self, task):
        _, item, i, _ = task
        st = self.auto.get(item["key"])
        if st is None:
            return
        st["run"] = max(0, st["run"] - 1)
        if st["ps"][i] == "run":
            st["ps"][i] = "todo"
            self.q.put(("pstat", item["key"], i, "todo"))

    def abort(self, task):
        """Request bị dừng (Tạm dừng / giới hạn tốc độ) -> trả lại hàng đợi."""
        with self.lock:
            if task[0] == "full":
                item = task[1]
                self.full_run = max(0, self.full_run - 1)
                self.full_running.pop(item["key"], None)
                if item["key"] in self.hold:
                    self.held[item["key"]] = item
                else:
                    self.full.appendleft(item)
                return
            self._back_todo(task)

    def row_stopped(self, task):
        """Dòng bị tạm dừng riêng khi đang tra -> giữ lại, worker lấy việc khác."""
        with self.lock:
            if task[0] == "full":
                item = task[1]
                key = item["key"]
                self.full_run = max(0, self.full_run - 1)
                self.full_running.pop(key, None)
                if key in self.hold:
                    self.held[key] = item
                else:                           # đã bấm Tiếp tục ngay sau đó
                    self.full.appendleft(item)
                return
            self._back_todo(task)

    def pause(self, key):
        """Tạm dừng 1 dòng. Trả về False nếu dòng không còn trong hàng đợi."""
        with self.lock:
            st = self.auto.get(key)
            if st is not None and not st["over"]:
                self.hold.add(key)
                return True
            for it in list(self.full):
                if it["key"] == key:
                    self.full.remove(it)
                    self.held[key] = it
                    self.hold.add(key)
                    return True
            if key in self.full_running:
                self.hold.add(key)              # worker sẽ tự dừng ở lần kiểm tra kế tiếp
                return True
            return False

    def resume(self, key):
        """Tiếp tục 1 dòng: đưa lên đầu hàng đợi (chờ lượt). False nếu không còn trong lịch."""
        with self.lock:
            if key not in self.hold:
                return False
            self.hold.discard(key)
            item = self.held.pop(key, None)
            if item is not None:
                self.full.appendleft(item)
                return True
            st = self.auto.get(key)
            if st is not None and not st["over"]:
                self.auto.move_to_end(key, last=False)
                return True
            return key in self.full_running

    def has_work(self):
        with self.lock:
            return bool(self.full) or any(
                not st["over"] and k not in self.hold and self._todo(st) is not None
                for k, st in self.auto.items())

    def remaining_ids(self):
        with self.lock:
            ids = [it["key"] for it in self.full]
            ids += [k for k, st in self.auto.items() if not st["over"] and k not in self.hold]
            return ids


# ---------------- Worker ----------------
def run_worker(cfg, sched, q, stop_evt, idx):
    ctx = Ctx(q, stop_evt, sched.hold)
    sess = new_session()
    reason = "done"
    try:
        _get_ocrs()
        ctx.sleep(idx * 0.7)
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
                except RowStopped:
                    sched.row_stopped(task)
                    sess.close()
                    sess = new_session()
                    ctx.ready = False
                    continue
                except (Stopped, RateLimited):
                    sched.abort(task)
                    raise
                except Exception:
                    rows, kind = None, "err"
                sched.auto_done(task, rows, kind)
                continue
            item = task[1]
            key = item["key"]
            q.put(("status", key, "run"))
            try:
                rows, kind, note = cfg["lookup"](sess, ctx, item)
            except RowStopped:
                sched.row_stopped(task)
                sess.close()
                sess = new_session()
                ctx.ready = False
                ctx.mst_page = None
                continue
            except (Stopped, RateLimited):
                sched.abort(task)
                q.put(("status", key, "pending"))
                raise
            except requests.RequestException as e:
                rows, kind, note = [], "err", describe_exc(e)
                sess.close()
                sess = new_session()
                ctx.ready = False
                ctx.mst_page = None
            except Exception as e:
                rows, kind, note = [], "err", f"Lỗi: {e}"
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


# ---------------- Clipboard ----------------
def _cf_html(fragment):
    head = ("Version:0.9\r\nStartHTML:{0:010d}\r\nEndHTML:{1:010d}\r\n"
            "StartFragment:{2:010d}\r\nEndFragment:{3:010d}\r\n")
    pre = '<html><head><meta charset="utf-8"></head><body><!--StartFragment-->'
    post = "<!--EndFragment--></body></html>"
    sh = len(head.format(0, 0, 0, 0).encode("utf-8"))
    sf = sh + len(pre.encode("utf-8"))
    ef = sf + len(fragment.encode("utf-8"))
    eh = ef + len(post.encode("utf-8"))
    return (head.format(sh, eh, sf, ef) + pre + fragment + post).encode("utf-8") + b"\0"


def _win_clipboard(text, fragment):
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32.OpenClipboard.argtypes = [wintypes.HWND]
    u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    u32.SetClipboardData.restype = wintypes.HANDLE
    u32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    u32.RegisterClipboardFormatW.restype = wintypes.UINT
    k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    k32.GlobalAlloc.restype = wintypes.HGLOBAL
    k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]

    def put(fmt, data):
        h = k32.GlobalAlloc(0x0002, len(data))
        p = k32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        k32.GlobalUnlock(h)
        u32.SetClipboardData(fmt, h)

    for _ in range(10):
        if u32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise OSError("Clipboard đang bận")
    try:
        u32.EmptyClipboard()
        put(13, (text + "\0").encode("utf-16-le"))
        put(u32.RegisterClipboardFormatW("HTML Format"), _cf_html(fragment))
    finally:
        u32.CloseClipboard()


def set_clipboard(widget, data, styles=None, num=()):
    """Copy bảng (list các dòng, mỗi dòng list ô) để dán vào Excel không bị dòng trống.
    Windows: ghi trực tiếp CF_UNICODETEXT (\r\n) + HTML Format.
    Lưu ý: Tk clipboard_append tự đổi \n -> \r\n trên Windows, nên nếu truyền \r\n
    sẽ thành \r\r\n -> Excel hiểu là có dòng trống chen giữa. Vì vậy fallback dùng \n."""
    def td(v, st, is_num=False):
        # Cột số (VD Năm sinh): định dạng số; còn lại Text để giữ số 0 đầu (CCCD/MST)
        fmt = "0" if (is_num and v.strip().isdigit()) else "\\@"
        css = f"mso-number-format:\"{fmt}\";border:.5pt solid " + C_GRID + ";"
        if st:
            fg, bg, bold, align = st
            css += f"color:{fg};background-color:{bg};text-align:{align};"
            if bold:
                css += "font-weight:bold;"
        return f"<td style='{css}'>{html.escape(v) if v else ''}</td>"
    # Mọi dòng phải đủ số cột (zip không được cắt bớt cột)
    ncol = max((len(r) for r in data), default=0)
    data = [list(r) + [""] * (ncol - len(r)) for r in data]
    styles = styles or []
    styles = [(list(styles[i]) if i < len(styles) else []) for i in range(len(data))]
    styles = [sr + [None] * (ncol - len(sr)) for sr in styles]
    frag = (f"<table style=\"border-collapse:collapse;font-family:'{FONT}';font-size:10pt\">"
            + "".join("<tr>" + "".join(td(x, st, j in num)
                                       for j, (x, st) in enumerate(zip(r, sr))) + "</tr>"
                      for r, sr in zip(data, styles)) + "</table>")
    try:
        if sys.platform != "win32":
            raise OSError
        _win_clipboard("\r\n".join("\t".join(r) for r in data), frag)
    except Exception:
        widget.clipboard_clear()
        widget.clipboard_append("\n".join("\t".join(r) for r in data))
        widget.update_idletasks()


# ---------------- Cấu hình 2 tab ----------------
def mst_norm(key, v):
    return re.sub(r"\s", "", nfc(v)).upper()


def mst_validate(vals):
    return "" if vals[0] else "Thiếu dữ liệu"


def mst_make_item(row):
    code = row["vals"][0]
    return {"key": row["id"], "code": code, "sig": code.upper()}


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
    return {"key": row["id"], "tinh": tinh, "cccd": cccd, "ten": ten, "auto": not tinh,
            "sig": (to_new_province(tinh) if tinh else "auto", cccd, ten.lower())}


# cols: (key, tiêu đề, độ giãn, rộng tối thiểu, căn lề)
# out : (tiêu đề, độ giãn, rộng tối thiểu, căn lề)   căn lề: "w" trái, "c" giữa
MST_CFG = {
    "id": "mst", "tab": "Tra cứu MST", "prefix": "KetQua_TraCuu_MST",
    "labels": {"pending": "Chưa xử lý", "run": "Đang tra cứu", "ok": "Thành công",
               "none": "Không có MST", "captcha": "Không giải được captcha", "err": "Lỗi",
               "paused": "Tạm dừng", "wait": "Chờ lượt"},
    "cols": [("code", "Mã số thuế / CCCD", 2, 130, "w")],
    "out": [("Mã số thuế", 2, 100, "w"), ("Tên người nộp thuế", 3, 140, "w"),
            ("Cơ quan thuế quản lý", 4, 150, "w"), ("Trạng thái MST", 3, 130, "w")],
    "norm": mst_norm, "validate": mst_validate, "make_item": mst_make_item,
    "text_cols": ("Mã số thuế / CCCD", "Mã số thuế"),
    "keep_abbr": (2, 3),   # Cơ quan thuế, Trạng thái MST: giữ từ viết tắt
    "lookup": mst_lookup,
}

BHXH_CFG = {
    "id": "bhxh", "tab": "Tra cứu BHXH", "prefix": "KetQua_TraCuu_BHXH",
    "labels": {"pending": "Chưa xử lý", "run": "Đang tra cứu", "ok": "Thành công",
               "none": "Không có kết quả", "captcha": "Không giải được captcha", "err": "Lỗi",
               "paused": "Tạm dừng", "wait": "Chờ lượt"},
    "cols": [("tinh", "Tỉnh/TP", 2, 90, "w"), ("cccd", "CCCD", 2, 100, "w"),
             ("ten", "Họ tên", 3, 120, "w")],
    "out": [("Mã số BHXH", 2, 100, "w"), ("Giới tính", 1, 60, "c"), ("Năm sinh", 1, 60, "c"),
            ("Mã hộ", 2, 90, "w"), ("Địa chỉ", 5, 150, "w")],
    "norm": bhxh_norm, "validate": bhxh_validate, "make_item": bhxh_make_item,
    "text_cols": ("CCCD", "Mã số BHXH", "Mã hộ"),
    "num_cols": ("Năm sinh",),
    "keep_abbr": (),
    "lookup": bhxh_lookup,
}


# ============================ STREAMLIT UI ============================
import streamlit as st
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

st.set_page_config(
    page_title="Tra cứu MST & BHXH",
    page_icon="🔎",
    layout="wide",
    initial_sidebar_state="expanded",
)

STATUS_LABELS = {
    "pending": "Chưa xử lý",
    "run": "Đang tra cứu",
    "ok": "Thành công",
    "none": "Không có dữ liệu",
    "captcha": "Không giải được captcha",
    "err": "Lỗi",
}
OUTPUT_HEADERS = {
    "mst": ["Mã số thuế", "Tên người nộp thuế", "Cơ quan thuế quản lý", "Trạng thái MST"],
    "bhxh": ["Mã số BHXH", "Giới tính", "Năm sinh", "Mã hộ", "Địa chỉ"],
}
INPUT_HEADERS = {
    "mst": ["Mã số thuế / CCCD"],
    "bhxh": ["Tỉnh/TP", "CCCD", "Họ tên"],
}
DEFAULT_ROWS = 25


def _empty_row(kind):
    return {
        "input": [""] * len(INPUT_HEADERS[kind]),
        "output": [""] * len(OUTPUT_HEADERS[kind]),
        "status": "",
        "statusCode": "pending",
        "note": "",
    }


def _ensure_rows(rows, kind, min_rows=DEFAULT_ROWS):
    in_len = len(INPUT_HEADERS[kind])
    out_len = len(OUTPUT_HEADERS[kind])
    out = []
    for r in (rows or []):
        inp = [str(x or "") for x in (r.get("input") or [])[:in_len]]
        inp += [""] * max(0, in_len - len(inp))
        oup = [str(x or "") for x in (r.get("output") or [])[:out_len]]
        oup += [""] * max(0, out_len - len(oup))
        st_code = str(r.get("statusCode") or "pending")
        st_txt = str(r.get("status") or "")
        note_txt = str(r.get("note") or "")
        out.append({
            "input": inp,
            "output": oup,
            "status": st_txt,
            "statusCode": st_code,
            "note": note_txt,
        })
    while len(out) < min_rows:
        out.append(_empty_row(kind))
    return out


def _normalize_row_inputs(rows, kind):
    cols = INPUT_HEADERS[kind]
    for r in rows:
        vals = list(r.get("input") or [""] * len(cols))
        vals += [""] * max(0, len(cols) - len(vals))
        if kind == "mst":
            r["input"] = [mst_norm("code", vals[0])]
        else:
            r["input"] = [
                bhxh_norm("tinh", vals[0]),
                bhxh_norm("cccd", vals[1]),
                bhxh_norm("ten", vals[2]),
            ]
    return rows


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
            return "", "Nhà cung cấp đăng nhập không hợp lệ. Chỉ chấp nhận tài khoản Google."
        if not email or "@" not in email:
            return "", "Google không trả về email hợp lệ."
        return email, ""
    except Exception:
        return "", "Chưa đăng nhập Google."


def _ensure_login():
    email, identity_error = _google_identity()
    if email:
        st.session_state["user_email"] = email
        return email

    st.title("🔎 Tra cứu MST & BHXH")
    st.info("Vui lòng đăng nhập bằng tài khoản Google đã được Admin cấp quyền.")
    if identity_error:
        st.warning(identity_error)
    if st.button("Đăng nhập Google", type="primary", width="stretch"):
        try:
            st.login()
        except Exception as exc:
            st.error("Không thể khởi tạo đăng nhập Google. Kiểm tra cấu hình Secrets trên Streamlit Cloud. " + str(exc))
    st.caption("Chỉ xác thực email Google; không đọc hoặc xác thực tài khoản Windows.")
    st.stop()


def _check_user_access(email=None):
    target_email = email or st.session_state.get("user_email") or _google_identity()[0]
    status, perms, message = check_access(target_email)
    if status == "error":
        st.error(message or "Không kiểm tra được quyền truy cập.")
        st.stop()
    if status != "ok" or not any(perms.values()):
        st.error(message or (APP_DENIED + f"\n\nTài khoản: {target_email}"))
        st.stop()
    return perms


def _parse_pasted_tsv(raw_text, kind):
    if not raw_text or not raw_text.strip():
        return []
    in_cols = INPUT_HEADERS[kind]
    lines = [ln for ln in raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n") if ln.strip() != ""]
    parsed = []
    for ln in lines:
        parts = [p.strip() for p in ln.split("\t")]
        if len(parts) == 1 and len(in_cols) > 1 and "," in parts[0]:
            parts = [p.strip() for p in parts[0].split(",")]
        vals = [parts[i] if i < len(parts) else "" for i in range(len(in_cols))]
        parsed.append(vals)
    return parsed


def _load_upload(uploaded_file, kind):
    if uploaded_file is None:
        return _ensure_rows([], kind)
    name = uploaded_file.name.lower()
    try:
        if name.endswith(".csv"):
            try:
                df = pd.read_csv(uploaded_file, dtype=str, keep_default_na=False, encoding="utf-8-sig")
            except UnicodeDecodeError:
                uploaded_file.seek(0)
                df = pd.read_csv(uploaded_file, dtype=str, keep_default_na=False, encoding="cp1258")
        else:
            df = pd.read_excel(uploaded_file, dtype=str).fillna("")
    except Exception as exc:
        st.error(f"Không đọc được file: {exc}")
        return _ensure_rows([], kind)

    expected = INPUT_HEADERS[kind]
    normalized = {strip_accents(str(c)).lower().replace(" ", "").replace("/", ""): c for c in df.columns}
    aliases = {
        "mst": [("masothuecccd", "masothue", "mst", "cccd")],
        "bhxh": [
            ("tinhtp", "tinh", "thanhpho", "province"),
            ("cccd", "socccd", "cmnd", "sohochieu"),
            ("hoten", "hovaten", "ten", "fullname"),
        ],
    }
    mapped_cols = []
    for idx, options in enumerate(aliases[kind]):
        found = next((normalized[o] for o in options if o in normalized), None)
        if found is not None:
            mapped_cols.append([str(x or "") for x in df[found].tolist()])
        elif idx < len(df.columns):
            mapped_cols.append([str(x or "") for x in df.iloc[:, idx].tolist()])
        else:
            mapped_cols.append([""] * len(df))

    n_rows = max((len(col) for col in mapped_cols), default=0)
    out_len = len(OUTPUT_HEADERS[kind])
    rows = []
    for r_i in range(n_rows):
        inp = [mapped_cols[c_i][r_i] if r_i < len(mapped_cols[c_i]) else "" for c_i in range(len(expected))]
        rows.append({
            "input": inp,
            "output": [""] * out_len,
            "status": "",
            "statusCode": "pending",
            "note": "",
        })
    return _normalize_row_inputs(_ensure_rows(rows, kind), kind)


def _validate_row_vals(vals, kind):
    if kind == "mst":
        return mst_validate([vals[0] if len(vals) > 0 else ""])
    return bhxh_validate([
        vals[0] if len(vals) > 0 else "",
        vals[1] if len(vals) > 1 else "",
        vals[2] if len(vals) > 2 else "",
    ])


def _report_usage(count, email):
    try:
        usage_url = st.secrets.get("TRA_CUU_USAGE_URL", USAGE_URL)
        usage_key = st.secrets.get("TRA_CUU_USAGE_KEY", USAGE_KEY)
    except Exception:
        usage_url, usage_key = USAGE_URL, USAGE_KEY
    if not usage_url or not usage_key or count <= 0:
        return
    try:
        requests.post(
            usage_url,
            timeout=15,
            json={
                "key": usage_key,
                "email": email,
                "count": int(count),
                "app": APP_NAME,
                "version": APP_VERSION,
            },
        )
    except Exception:
        pass


def _rows_to_dataframe(rows, kind):
    in_cols = INPUT_HEADERS[kind]
    out_cols = OUTPUT_HEADERS[kind]
    headers = ["STT"] + in_cols + out_cols + ["Kết quả tra cứu", "Ghi chú"]
    data = []
    stt = 0
    for r in rows:
        inp = r.get("input") or []
        oup = r.get("output") or []
        st_txt = r.get("status") or ""
        if not any(str(x).strip() for x in inp) and not any(str(x).strip() for x in oup) and not st_txt.strip():
            continue
        stt += 1
        data.append(
            [stt]
            + [str(inp[i] if i < len(inp) else "") for i in range(len(in_cols))]
            + [str(oup[j] if j < len(oup) else "") for j in range(len(out_cols))]
            + [str(st_txt), str(r.get("note") or "")]
        )
    return pd.DataFrame(data, columns=headers)


def _rows_to_editor_df(rows, kind):
    in_cols = INPUT_HEADERS[kind]
    out_cols = OUTPUT_HEADERS[kind]
    records = []
    for r in rows:
        inp = r.get("input") or []
        oup = r.get("output") or []
        rec = {}
        for i, col in enumerate(in_cols):
            rec[col] = str(inp[i] if i < len(inp) else "")
        for j, col in enumerate(out_cols):
            rec[col] = str(oup[j] if j < len(oup) else "")
        rec["Kết quả tra cứu"] = str(r.get("status") or "")
        rec["Ghi chú"] = str(r.get("note") or "")
        records.append(rec)
    cols = in_cols + out_cols + ["Kết quả tra cứu", "Ghi chú"]
    df = pd.DataFrame(records, columns=cols)
    df.index = pd.RangeIndex(start=1, stop=len(df) + 1, step=1)
    return df


def _apply_editor_df(edited_df, prev_rows, kind):
    in_cols = INPUT_HEADERS[kind]
    out_cols = OUTPUT_HEADERS[kind]
    updated = []
    for idx, row in edited_df.iterrows():
        prev = prev_rows[idx - 1] if isinstance(idx, int) and 1 <= idx <= len(prev_rows) else _empty_row(kind)
        inp = [str(row.get(c, "") or "") for c in in_cols]
        oup = list(prev.get("output") or [""] * len(out_cols))
        st_txt = str(prev.get("status") or "")
        st_code = str(prev.get("statusCode") or "pending")
        note_txt = str(prev.get("note") or "")
        if inp != list(prev.get("input") or []):
            oup = [""] * len(out_cols)
            st_txt = ""
            st_code = "pending"
            note_txt = ""
        updated.append({
            "input": inp,
            "output": oup,
            "status": st_txt,
            "statusCode": st_code,
            "note": note_txt,
        })
    return _ensure_rows(updated, kind, DEFAULT_ROWS)


def _excel_bytes(df, kind):
    wb = Workbook()
    ws = wb.active
    ws.title = "Kết quả"
    ws.append(list(df.columns))
    for row in df.itertuples(index=False, name=None):
        ws.append([("" if pd.isna(v) else str(v)) for v in row])
    side = Side(style="thin", color="BFC9D6")
    border = Border(left=side, right=side, top=side, bottom=side)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E79")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    ws.row_dimensions[1].height = 30
    stripe = PatternFill("solid", fgColor="F7F9FC")
    for ridx, row in enumerate(ws.iter_rows(min_row=2), 2):
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            if ridx % 2 == 1:
                cell.fill = stripe
    for col_cells in ws.columns:
        letter = col_cells[0].column_letter
        width = max(len(str(c.value or "")) for c in col_cells) + 3
        ws.column_dimensions[letter].width = min(max(10, width), 55)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return bio.getvalue()


def _init_state():
    for kind in ("mst", "bhxh"):
        if f"{kind}_sheet_rows" not in st.session_state:
            st.session_state[f"{kind}_sheet_rows"] = _ensure_rows([], kind, DEFAULT_ROWS)
        if f"{kind}_sheet_ver" not in st.session_state:
            st.session_state[f"{kind}_sheet_ver"] = 1
        if f"{kind}_last_source_sig" not in st.session_state:
            st.session_state[f"{kind}_last_source_sig"] = {}


def _render_lookup(kind, permitted, email):
    cfg = MST_CFG if kind == "mst" else BHXH_CFG
    rows_key = f"{kind}_sheet_rows"
    ver_key = f"{kind}_sheet_ver"
    sig_key = f"{kind}_last_source_sig"

    st.subheader(cfg["tab"])
    if not permitted:
        st.warning("Tài khoản chưa được cấp quyền sử dụng chức năng này.")
        return

    with st.container(border=True):
        c_up, c_load, c_tpl, c_start, c_retry, c_clear = st.columns([2.2, 1.0, 1.0, 1.35, 1.25, 1.0])
        with c_up:
            uploaded = st.file_uploader(
                "Tải file Excel / CSV",
                type=["xlsx", "xlsm", "xls", "csv"],
                key=f"{kind}_upload",
                label_visibility="collapsed",
            )
        with c_load:
            do_load = st.button("Nạp file", key=f"{kind}_load", width="stretch")
        with c_tpl:
            template_df = pd.DataFrame(columns=INPUT_HEADERS[kind])
            st.download_button(
                "File mẫu",
                data=_excel_bytes(template_df, kind),
                file_name=f"Mau_Nhap_{kind.upper()}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"{kind}_template",
                width="stretch",
            )
        with c_start:
            start = st.button("▶ Bắt đầu tra cứu", type="primary", key=f"{kind}_start", width="stretch")
        with c_retry:
            retry_all = st.button("↻ Tra cứu lại hết", key=f"{kind}_retry_all", width="stretch")
        with c_clear:
            clear = st.button("Xóa trắng", key=f"{kind}_clear", width="stretch")

        if do_load:
            if uploaded is None:
                st.warning("Vui lòng chọn file Excel hoặc CSV trước khi bấm Nạp file.")
            else:
                st.session_state[rows_key] = _load_upload(uploaded, kind)
                st.session_state[sig_key] = {}
                st.session_state[ver_key] += 1
                st.rerun()

        if clear:
            st.session_state[rows_key] = _ensure_rows([], kind, DEFAULT_ROWS)
            st.session_state[sig_key] = {}
            st.session_state[ver_key] += 1
            st.rerun()

        t1, t2, t3 = st.columns([1.2, 1.2, 3.6])
        with t1:
            if st.button("+ Thêm 20 dòng", key=f"{kind}_add20", width="stretch"):
                cur = _ensure_rows(st.session_state[rows_key], kind, DEFAULT_ROWS)
                st.session_state[rows_key] = cur + [_empty_row(kind) for _ in range(20)]
                st.session_state[ver_key] += 1
                st.rerun()
        with t2:
            toggle_paste = st.button("📋 Dán nhanh từ Excel", key=f"{kind}_toggle_paste", width="stretch")
        with t3:
            st.caption("Nhập trực tiếp vào các ô/cột bên dưới như Excel, hoặc bấm **Dán nhanh từ Excel** để dán nhiều dòng/cột.")

        if toggle_paste:
            st.session_state[f"{kind}_show_paste"] = not st.session_state.get(f"{kind}_show_paste", False)

        if st.session_state.get(f"{kind}_show_paste", False):
            paste_placeholder = (
                "Dán cột Mã số thuế / CCCD (mỗi dòng 1 mã)..."
                if kind == "mst"
                else "Dán các cột phân tách bằng Tab (từ Excel): Tỉnh/TP<Tab>CCCD<Tab>Họ tên..."
            )
            pasted_txt = st.text_area(
                "Dữ liệu dán từ Excel",
                height=110,
                placeholder=paste_placeholder,
                key=f"{kind}_paste_area",
            )
            p_apply, p_cancel = st.columns([1.2, 5.8])
            with p_apply:
                if st.button("Áp dụng dữ liệu dán", type="primary", key=f"{kind}_apply_paste"):
                    parsed_rows = _parse_pasted_tsv(pasted_txt, kind)
                    if parsed_rows:
                        cur = _ensure_rows(st.session_state[rows_key], kind, DEFAULT_ROWS)
                        start_idx = next(
                            (i for i, r in enumerate(cur) if not any(str(x).strip() for x in (r.get("input") or []))),
                            len(cur),
                        )
                        needed = start_idx + len(parsed_rows)
                        while len(cur) < needed:
                            cur.append(_empty_row(kind))
                        out_len = len(OUTPUT_HEADERS[kind])
                        for offset, vals in enumerate(parsed_rows):
                            cur[start_idx + offset] = {
                                "input": vals,
                                "output": [""] * out_len,
                                "status": "",
                                "statusCode": "pending",
                                "note": "",
                            }
                        st.session_state[rows_key] = _ensure_rows(cur, kind, DEFAULT_ROWS)
                        st.session_state[f"{kind}_show_paste"] = False
                        st.session_state[ver_key] += 1
                        st.rerun()
                    else:
                        st.warning("Chưa có dữ liệu hợp lệ để áp dụng.")
            with p_cancel:
                if st.button("Đóng", key=f"{kind}_cancel_paste"):
                    st.session_state[f"{kind}_show_paste"] = False
                    st.rerun()

        editor_df = _rows_to_editor_df(
            _ensure_rows(st.session_state[rows_key], kind, DEFAULT_ROWS),
            kind,
        )
        locked_cols = OUTPUT_HEADERS[kind] + ["Kết quả tra cứu", "Ghi chú"]
        col_cfg = {c: st.column_config.TextColumn(c, disabled=True) for c in locked_cols}
        for c in INPUT_HEADERS[kind]:
            col_cfg[c] = st.column_config.TextColumn(c, disabled=False)

        edited_df = st.data_editor(
            editor_df,
            key=f"{kind}_data_editor_{st.session_state[ver_key]}",
            num_rows="dynamic",
            width="stretch",
            height=460,
            hide_index=False,
            column_config=col_cfg,
        )
        st.session_state[rows_key] = _apply_editor_df(edited_df, st.session_state[rows_key], kind)

    current_rows = _ensure_rows(st.session_state[rows_key], kind, DEFAULT_ROWS)

    if start or retry_all:
        _normalize_row_inputs(current_rows, kind)
        st.session_state[rows_key] = current_rows

        candidate_rows = []
        invalid_msgs = []
        last_sigs = st.session_state.get(sig_key, {})
        new_sigs = dict(last_sigs)

        for idx, r_obj in enumerate(current_rows):
            row_id = idx + 1
            vals = list(r_obj.get("input") or [])
            if not any(str(v).strip() for v in vals):
                continue
            err = _validate_row_vals(vals, kind)
            if err:
                r_obj["status"] = err
                r_obj["statusCode"] = "err"
                r_obj["note"] = err
                invalid_msgs.append(f"Dòng {row_id}: {err}")
                continue

            sig_tuple = tuple(vals)
            prev_sig = last_sigs.get(str(row_id))
            prev_code = r_obj.get("statusCode")
            if not retry_all and prev_sig == sig_tuple and prev_code in ("ok", "none"):
                continue

            candidate_rows.append({
                "id": row_id,
                "vals": vals,
            })

        if invalid_msgs:
            st.warning("Một số dòng chưa hợp lệ được đánh dấu trên bảng: " + " | ".join(invalid_msgs[:8]))

        if not candidate_rows:
            st.session_state[rows_key] = current_rows
            st.session_state[ver_key] += 1
            st.info("Không có dòng mới/lỗi nào cần tra cứu (hoặc chưa có dữ liệu hợp lệ).")
            st.rerun()

        for c_row in candidate_rows:
            r_idx = c_row["id"] - 1
            current_rows[r_idx]["status"] = STATUS_LABELS["pending"]
            current_rows[r_idx]["statusCode"] = "pending"
            current_rows[r_idx]["note"] = ""

        q = queue.Queue()
        stop_evt = threading.Event()
        sched = Scheduler(q)

        for r in candidate_rows:
            item = cfg["make_item"](r)
            if kind == "bhxh" and item.get("auto"):
                plan = auto_province_plan(item["cccd"])
                sched.add_auto(item, plan, ["todo"] * len(plan))
            else:
                sched.add_full(item)

        worker_count = min(N_WORKERS, len(candidate_rows))
        workers = [
            threading.Thread(
                target=run_worker,
                args=(cfg, sched, q, stop_evt, i),
                daemon=True,
            )
            for i in range(worker_count)
        ]

        prog = st.progress(0, text="Đang khởi tạo OCR & kết nối máy chủ...")
        status_msg = st.empty()
        done_workers = 0
        completed_ids = set()
        reasons = []
        processed_count = 0

        for w in workers:
            w.start()

        while done_workers < worker_count:
            try:
                msg = q.get(timeout=0.25)
            except queue.Empty:
                continue

            ev = msg[0]
            if ev == "prov_found":
                _, rid, prov_name = msg
                r_idx = rid - 1
                if 0 <= r_idx < len(current_rows):
                    current_rows[r_idx]["input"][0] = prov_name
            elif ev == "status":
                _, rid, st_code = msg
                r_idx = rid - 1
                if 0 <= r_idx < len(current_rows) and rid not in completed_ids:
                    current_rows[r_idx]["status"] = STATUS_LABELS.get(st_code, st_code)
                    current_rows[r_idx]["statusCode"] = st_code
            elif ev == "result":
                _, rid, result_rows, st_code, note = msg
                r_idx = rid - 1
                formatted_rows = [
                    [proper(x, j in (2, 3) if kind == "mst" else False) for j, x in enumerate(res)]
                    for res in (result_rows or [])
                ]
                if 0 <= r_idx < len(current_rows):
                    first_out = formatted_rows[0] if formatted_rows else []
                    out_len = len(OUTPUT_HEADERS[kind])
                    padded_out = [str(first_out[j] if j < len(first_out) else "") for j in range(out_len)]
                    if len(formatted_rows) > 1:
                        extra_txt = " | ".join(
                            " / ".join(str(cell) for cell in r_extra if str(cell).strip())
                            for r_extra in formatted_rows[1:]
                        )
                        note = f"{note} (+{len(formatted_rows) - 1} kết quả khác: {extra_txt})".strip()
                    current_rows[r_idx]["output"] = padded_out
                    current_rows[r_idx]["status"] = STATUS_LABELS.get(st_code, st_code)
                    current_rows[r_idx]["statusCode"] = st_code
                    current_rows[r_idx]["note"] = note or ""
                    if st_code in ("ok", "none"):
                        new_sigs[str(rid)] = tuple(current_rows[r_idx]["input"])
                completed_ids.add(rid)
                processed_count += 1
                prog.progress(
                    len(completed_ids) / max(1, len(candidate_rows)),
                    text=f"Đã xử lý {len(completed_ids)}/{len(candidate_rows)} dòng",
                )
                status_msg.info(f"Dòng {rid}: {STATUS_LABELS.get(st_code, st_code)}")
            elif ev == "done":
                done_workers += 1
                reasons.append(msg[1])

        for w in workers:
            w.join(timeout=1)

        st.session_state[rows_key] = current_rows
        st.session_state[sig_key] = new_sigs
        st.session_state[ver_key] += 1

        if processed_count > 0:
            _report_usage(processed_count, email)

        if any(r == "ratelimit" for r in reasons):
            status_msg.warning("Máy chủ giới hạn tốc độ (HTTP 429). Các dòng chưa hoàn tất có thể bấm tra cứu tiếp.")
        else:
            status_msg.success(f"Hoàn tất: đã xử lý {processed_count}/{len(candidate_rows)} dòng.")
        st.rerun()

    export_df = _rows_to_dataframe(current_rows, kind)
    if not export_df.empty:
        ok_cnt = sum(1 for r in current_rows if r.get("statusCode") == "ok")
        none_cnt = sum(1 for r in current_rows if r.get("statusCode") == "none")
        err_cnt = sum(1 for r in current_rows if r.get("statusCode") in ("err", "captcha"))
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Tổng dòng có dữ liệu", len(export_df))
        m2.metric("Thành công", ok_cnt)
        m3.metric("Không có dữ liệu", none_cnt)
        m4.metric("Lỗi / CAPTCHA", err_cnt)

        fname = (
            f"{MST_CFG['prefix'] if kind == 'mst' else BHXH_CFG['prefix']}_"
            f"{dt.datetime.now():%Y%m%d_%H%M}.xlsx"
        )
        st.download_button(
            "⬇ Xuất kết quả XLSX (định dạng Excel)",
            data=_excel_bytes(export_df, kind),
            file_name=fname,
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key=f"{kind}_export_xlsx",
            type="primary",
        )


def main():
    email = _ensure_login()
    perms = _check_user_access(email)
    _init_state()

    st.markdown("""
    <style>
    .stApp { background: #F1F4F9; color: #1F2937; }
    [data-testid="stHeader"] { background: rgba(255,255,255,0.92); }
    .block-container { padding-top: 0.9rem; max-width: 1650px; padding-bottom: 2rem; }
    .app-banner {
        background: #1F4E79; color: white; padding: 12px 20px;
        border-radius: 8px; margin-bottom: 12px;
        display:flex; justify-content:space-between; align-items:center;
    }
    .app-banner-title { font-size: 1.3rem; font-weight: 700; }
    .app-banner-meta { color:#DCE7F3; font-size:.82rem; }
    div[data-testid="stMetric"] {
        background: white; border: 1px solid #DCE3EC; padding: 10px 14px;
        border-radius: 8px;
    }
    div.stButton > button[kind="primary"] {
        background:#16A34A; border-color:#16A34A; color:white; font-weight:600;
    }
    div.stButton > button { border-radius:6px; }
    section[data-testid="stSidebar"] { background:#FFFFFF; }
    </style>
    """, unsafe_allow_html=True)

    st.markdown(
        f'<div class="app-banner"><div class="app-banner-title">Tra cứu MST &amp; BHXH</div>'
        f'<div class="app-banner-meta">Phiên bản {APP_VERSION} · {fmt_date(APP_RELEASE_DATE)}</div></div>',
        unsafe_allow_html=True,
    )

    if "version_check_result" not in st.session_state:
        try:
            st.session_state["version_check_result"] = check_app_version()
        except Exception as exc:
            st.session_state["version_check_result"] = ("error", {}, str(exc))

    v_status, v_info, _ = st.session_state["version_check_result"]
    if v_status == "ok" and v_info.get("has_update"):
        mandatory = bool(v_info.get("mandatory"))
        update_text = (
            f"Đã có phiên bản mới **{v_info.get('latest_version', '')}** "
            f"(ngày {v_info.get('released_date', 'không rõ')})."
        )
        if mandatory:
            st.error(update_text + " Phiên bản hiện tại đã hết hiệu lực. Vui lòng cập nhật.")
            link = (v_info.get("link_update") or "").strip()
            if link.lower().startswith(("https://", "http://")):
                st.link_button("Mở liên kết cập nhật", link)
            st.stop()
        else:
            st.info(update_text)

    with st.sidebar:
        st.markdown("### Tài khoản")
        st.write(email)
        st.markdown("### Quyền truy cập")
        st.write("MST: " + ("Được phép" if perms.get("mst") else "Chưa cấp quyền"))
        st.write("BHXH: " + ("Được phép" if perms.get("bhxh") else "Chưa cấp quyền"))
        if st.button("Đăng xuất", width="stretch"):
            try:
                st.logout()
            except Exception:
                st.session_state.clear()
                st.rerun()
        st.divider()
        st.markdown("**Liên hệ Admin**")
        st.write(ADMIN_NAME)
        st.write(ADMIN_PHONE)
        st.divider()
        st.caption("Tra cứu MST & BHXH · " + APP_VERSION)

    tab_mst, tab_bhxh = st.tabs(["  🧾 Tra cứu MST  ", "  🛡️ Tra cứu BHXH  "])
    with tab_mst:
        _render_lookup("mst", bool(perms.get("mst")), email)
    with tab_bhxh:
        _render_lookup("bhxh", bool(perms.get("bhxh")), email)


if __name__ == "__main__":
    main()
