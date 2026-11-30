import datetime as dt
import re
import unicodedata


def norm(s):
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
        if not letters or (keep_abbr and not all_upper and 2 <= len(letters) <= 4
                           and w == w.upper()):
            out.append(w)
            continue
        out.append(re.sub(r"(^|[(\-/.])(\w)", lambda m: m.group(1) + m.group(2).upper(),
                          w.lower()))
    return " ".join(out)


def clean_addr(s):
    return " ".join(re.sub(r"[*/,]", " ", nfc(s)).split())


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


def fmt_date(d):
    return d.strftime("%d/%m/%Y")
