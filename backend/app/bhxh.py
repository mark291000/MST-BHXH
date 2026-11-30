import re
import threading
import time

import requests
from bs4 import BeautifulSoup

from . import config
from .captcha import solve_captcha
from .net import SlotPool, req
from .provinces import (FALLBACK_PROVINCES, NEW_NAME, NEW_OF, parse_provinces, prov_code,
                        prov_key, resolve_province)
from .textutil import clean_addr, nfc, proper, strip_accents

BHXH_PAGE = "https://baohiemxahoi.gov.vn/tracuu/Pages/tra-cuu-ho-gia-dinh.aspx"
BHXH_POST = ("https://baohiemxahoi.gov.vn/UserControls/BHXH/BaoHiemYTe/"
             "HienThiHoGiaDinh/pListKoOTP.aspx")
BHXH_CAPTCHA = "https://baohiemxahoi.gov.vn/UserControls/CaptchaImageHandler.ashx?t={}"
ST_OK = "Thành công"
ST_CAPTCHA = "Không giải được captcha"
AUTO_PROV_RETRY = 3

POOL = SlotPool()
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

BHXH_KEYS = [
    ("bhxh", ("mã số bhxh", "mã bhxh", "số bhxh", "bhxh")),
    ("maho", ("mã hộ",)),
    ("ten", ("họ tên", "họ và tên", "tên")),
    ("gt", ("giới tính",)),
    ("ns", ("ngày sinh",)),
    ("dc", ("địa chỉ", "nơi", "quê")),
]

BHXH_NOT_FOUND = re.compile(
    r"không có kết quả cần tìm|không có kết quả|không tìm thấy|không có dữ liệu|không tồn tại"
    r"|không có thông tin|chưa có thông tin|không có bản ghi|số kết quả\s*\(\s*0\s*\)")
BHXH_CAPTCHA_BAD = (re.compile(r"mã xác nhận|captcha|mã kiểm tra|mã bảo mật"),
                    re.compile(r"sai|không đúng|không chính xác|hết hạn|không hợp lệ"))


def _own_rows(table):
    return [tr for tr in table.find_all("tr") if tr.find_parent("table") is table]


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


def _bhxh_open(slot):
    global _prov_list
    r = req(slot.sess, "GET", BHXH_PAGE, headers=BHXH_PAGE_HDR)
    r.encoding = "utf-8"
    with _prov_lock:
        if _prov_list is None or _prov_list is FALLBACK_PROVINCES:
            provs = parse_provinces(r.text)
            if provs:
                _prov_list = provs
            elif _prov_list is None:
                _prov_list = FALLBACK_PROVINCES
    slot.ready = True
    return _prov_list


def _bhxh_try(slot, code, cccd, ten, typetext, tries=None):
    tries = tries or config.MAX_CAPTCHA_RETRY
    sess = slot.sess
    unknown = 0
    for _ in range(tries):
        cap = req(sess, "GET", BHXH_CAPTCHA.format(int(time.time() * 1000)),
                  headers={**BHXH_HDR, "Referer": BHXH_PAGE,
                           "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                           "Sec-Fetch-Dest": "image", "Sec-Fetch-Mode": "no-cors"})
        try:
            guess = solve_captcha(cap.content).upper()
        except Exception:
            guess = ""
        if not guess:
            continue
        data = {"matinh": code, "mahuyen": "", "maxa": "", "mathon": "", "macd": "",
                "tennhankhau": ten, "cmnd": cccd, "ngaysinh": "", "namsinh": "",
                "tokenRecaptch": guess, "sdt": "", "typetext": typetext}
        r = req(sess, "POST", BHXH_POST, data=data,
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


def birth_year(ns):
    m = re.search(r"(?<!\d)(?:19|20)\d{2}(?!\d)", ns or "")
    return m.group(0) if m else ""


def _rows_out(rows):
    out = [[r.get("bhxh", ""), r.get("gt", ""), birth_year(r.get("ns", "")),
            r.get("maho", ""), clean_addr(r.get("dc", ""))] for r in rows or []]
    return [[proper(x) for x in r] for r in out]


def _typetext(ten):
    return "KhongDau" if strip_accents(ten) == ten else "CoDau"


def bhxh_lookup(tinh, cccd, ten):
    if not (tinh or "").strip():
        return [], "err", "Lỗi: thiếu Tỉnh/TP"
    ok = resolve_province(tinh)
    if ok is None:
        return [], "err", "Lỗi: không nhận diện được Tỉnh/TP"
    nk = NEW_OF.get(ok, ok)
    with POOL.take() as slot:
        provs = _bhxh_open(slot) if (not slot.ready or _prov_list is None) else _prov_list
        codes = [(c, n) for c, n in provs if prov_key(n) == ok]
        codes += [(c, n) for c, n in provs if prov_key(n) == nk and (c, n) not in codes]
        if not codes:
            return [], "err", f"Lỗi: không có {NEW_NAME.get(nk, tinh)} trên trang BHXH"
        typetext = _typetext(ten)
        captcha_fail = unknown = False
        for code, _pname in codes:
            rows, kind = _bhxh_try(slot, code, cccd, ten, typetext)
            if kind == "ok":
                return _rows_out(rows), "ok", ST_OK
            if kind == "captcha":
                captcha_fail = True
            elif kind == "unknown":
                unknown = True
    if captcha_fail:
        return [], "captcha", ST_CAPTCHA
    if unknown:
        return [], "err", "Lỗi: phản hồi không xác định từ trang BHXH"
    return [], "none", "Không có kết quả"


def bhxh_try_province(cccd, ten, nk):
    typetext = _typetext(ten)
    with POOL.take() as slot:
        for _ in range(AUTO_PROV_RETRY):
            try:
                provs = _bhxh_open(slot) if (not slot.ready or _prov_list is None) else _prov_list
                code = prov_code(provs, nk)
                if code is None:
                    return [], "err"
                rows, kind = _bhxh_try(slot, code, cccd, ten, typetext, tries=1)
                if kind == "ok":
                    return _rows_out(rows), "ok"
                if kind == "none":
                    return [], "none"
            except requests.RequestException:
                slot.reset()
    return [], "err"
