"""Lengths for people: mm inside, mm or inches on the sheet and in messages."""
import re

IN = 25.4
UNITS = ("mm", "inch")


def length(mm, units="mm", nd=None):
    """'6.35 mm' or '0.250"'."""
    if units == "inch":
        return '%.*f"' % (3 if nd is None else nd, mm / IN)
    return "%.*f mm" % (2 if nd is None else nd, mm)


def number(mm, units="mm", nd=None):
    """The bare number in the job's units (tables with the unit in the header)."""
    if units == "inch":
        return "%.*f" % (4 if nd is None else nd, mm / IN)
    return "%.*f" % (2 if nd is None else nd, mm)


def diameter(mm, units="mm"):
    return "Ø" + length(mm, units)


def frac_in(mm):
    """Nearest common fraction of an inch ('1/4', '1-1/2') or a decimal when none is close."""
    from math import gcd
    x = mm / IN
    for den in (1, 2, 4, 8, 16, 32, 64):
        n = round(x * den)
        if abs(n / den - x) < 0.004:
            whole, f = divmod(int(n), den)
            if f == 0:
                return "%d" % whole
            g = gcd(f, den)
            return ("%d-%d/%d" % (whole, f // g, den // g)) if whole else "%d/%d" % (f // g, den // g)
    return "%.3f" % x


_MM = re.compile(r'(?<!" \()(?<![\w.])(\d+(?:\.\d+)?) ?mm\b(?!\s*\()(?![23])')


def localize(text, units):
    """In an inch job, put the inch size next to every length still written in mm:
    '49.9 mm' -> '49.9 mm (1.965")'. Areas and volumes (mm2, mm3) are left alone."""
    if units != "inch" or not text or "mm" not in text:
        return text
    return _MM.sub(lambda m: '%s mm (%.3f")' % (m.group(1), float(m.group(1)) / IN), text)


def capital(text):
    return text[:1].upper() + text[1:] if text else text


_ESC = None


def readable_name(text):
    """Labels from STEP / 3MF files keep non-English names as '\\X\\C7\\X\\B9...' (ISO 10303 escapes):
    turn them back into the name (UTF-8, else the Chinese / Japanese / Korean code pages, else Latin-1)."""
    import re
    global _ESC
    if _ESC is None:
        _ESC = re.compile(r"(?:\\X\\[0-9A-Fa-f]{2})+")
    if "\\X\\" not in (text or ""):
        return text

    def fix(m):
        raw = bytes(int(h, 16) for h in re.findall(r"\\X\\([0-9A-Fa-f]{2})", m.group(0)))
        for enc in ("utf-8", "gbk", "shift_jis", "euc-kr", "latin-1"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return m.group(0)
    return _ESC.sub(fix, text)
