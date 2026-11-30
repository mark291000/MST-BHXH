import difflib
import re
from collections import Counter

from .textutil import strip_accents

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


def prov_key(name):
    s = re.sub(r"[^a-z0-9]", "", strip_accents(name).lower())
    for p in ("thanhpho", "tinh", "tp"):
        if s.startswith(p) and len(s) > len(p) + 1:
            s = s[len(p):]
            break
    return PROV_ALIASES.get(s, s)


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

NEW_CODE = {}
for _c, _n in OLD_PROVINCES.items():
    _k = prov_key(_n)
    if NEW_OF.get(_k, _k) == _k:
        NEW_CODE[_k] = int(_c)


def resolve_province(tinh):
    k = prov_key(tinh)
    if not k:
        return None
    if k in KNOWN_PROV:
        return k
    m = difflib.get_close_matches(k, list(KNOWN_PROV), n=1, cutoff=0.85)
    return m[0] if m else None


def to_new_province(tinh):
    k = resolve_province(tinh)
    if k is None:
        return None
    return NEW_OF.get(k, k)


def new_prov_name(nk):
    return NEW_NAME.get(nk) or CANON.get(nk) or nk


def parse_provinces(text):
    from bs4 import BeautifulSoup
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


def prov_code(provs, nk):
    c = next((c for c, n in provs if prov_key(n) == nk), None)
    if c is None:
        c = next((c for c, n in provs if NEW_OF.get(prov_key(n), prov_key(n)) == nk), None)
    return c
