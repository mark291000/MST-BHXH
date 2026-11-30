import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from . import config
from .captcha import solve_captcha
from .net import SlotPool, req
from .textutil import proper

MST_URL = "https://tracuunnt.gdt.gov.vn/tcnnt/mstcn.jsp"
ST_OK = "Thành công"
ST_NONE = "Không có MST"
ST_CAPTCHA = "Không giải được captcha"

POOL = SlotPool()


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


def _lookup(slot, code):
    page = slot.mst_page
    slot.mst_page = None
    digits = lambda x: re.sub(r"\D", "", x or "")
    sess = slot.sess
    for _ in range(config.MAX_CAPTCHA_RETRY):
        if page is None:
            page = req(sess, "GET", MST_URL)
            page.encoding = page.apparent_encoding or "utf-8"
        soup = BeautifulSoup(page.text, "html.parser")
        form = find_form(soup)
        if form is None:
            return [], "err", "Lỗi: không tìm thấy form tra cứu"
        cap = req(sess, "GET", urljoin(MST_URL, find_captcha_src(soup)))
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
        resp = req(sess, "POST", urljoin(MST_URL, form.get("action") or MST_URL),
                   data=data, headers={"Referer": MST_URL})
        resp.encoding = resp.apparent_encoding or "utf-8"
        rs = BeautifulSoup(resp.text, "html.parser")
        slot.mst_page = resp if find_form(rs) is not None else None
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


def mst_lookup(code):
    with POOL.take() as slot:
        rows, kind, note = _lookup(slot, code)
    keep = (2, 3)
    rows = [[proper(x, i in keep) for i, x in enumerate(r[:4])] for r in rows]
    return rows, kind, note
