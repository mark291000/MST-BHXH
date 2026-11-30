import io
import re
import threading
from collections import Counter

_lock = threading.Lock()
_ocrs = None


def _get_ocrs():
    global _ocrs
    if _ocrs is None:
        with _lock:
            if _ocrs is None:
                import ddddocr
                ocrs = [ddddocr.DdddOcr(show_ad=False)]
                try:
                    ocrs.append(ddddocr.DdddOcr(show_ad=False, old=True))
                except Exception:
                    pass
                _ocrs = ocrs
    return _ocrs


def warmup():
    try:
        _get_ocrs()
    except Exception:
        pass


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
