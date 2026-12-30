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


_MM = re.compile(r'(?<!" \()(?<!", )(?<![A-Za-z0-9_.-])(-?\d+(?:\.\d+)?) ?mm\b(?!\s*\(\d*\.?\d+")(?![23])')
_RANGE = re.compile(r'(?<!" \()(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?) ?mm\b(?!\s*\(\d*\.?\d+")(?![23])')
_BRACKETED = re.compile(r'\((\d+(?:\.\d+)?) ?mm\)')


def localize(text, units):
    """In an inch job, put the inch size first for every length still written in mm:
    '49.9 mm' -> '1.965" (49.9 mm)'. Areas and volumes (mm2, mm3) are left alone, and so is a length already
    written both ways."""
    if units != "inch" or not text or "mm" not in text:
        return text
    text = _BRACKETED.sub(lambda m: m.group(0) if _after_inch(text, m.start()) else
                          '(%.3f", %s mm)' % (float(m.group(1)) / IN, m.group(1)), text)
    text = _RANGE.sub(lambda m: '%.3f-%.3f" (%s-%s mm)' % (float(m.group(1)) / IN, float(m.group(2)) / IN,
                                                           m.group(1), m.group(2)), text)
    # a leading minus is a negative length ("move -2 mm"); one after a letter or digit is a name or range ("M6-1")
    return _MM.sub(lambda m: '%.3f" (%s mm)' % (float(m.group(1)) / IN, m.group(1)), text)


def _after_inch(text, i):
    """'4.12" (104.6 mm)': the bracket already follows the inch size."""
    return text[max(0, i - 2):i] == '" '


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
