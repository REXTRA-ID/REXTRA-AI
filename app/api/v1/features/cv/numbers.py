"""Number checker for CV drafts (spec R8).

The AI may only use numbers the user wrote. Both texts are reduced to a set of
(value, is_percent) pairs so that "1.000", "1,000", "seribu" and "1 ribu" are
the same number, and "20 orang" never justifies "20%".
"""
import re
from decimal import Decimal, InvalidOperation

_MULTIPLIERS = {
    "ribu": 1_000, "rb": 1_000, "k": 1_000, "thousand": 1_000,
    "juta": 1_000_000, "jt": 1_000_000, "million": 1_000_000,
    "miliar": 1_000_000_000, "milyar": 1_000_000_000, "billion": 1_000_000_000,
}
_PERCENT = r"(?:%|\s*persen\b|\s*percent\b)"
_DIGITS = re.compile(
    r"(?<!\d)(\d+(?:[.,]\d+)*)"
    r"(?:\s*(" + "|".join(_MULTIPLIERS) + r")\b)?"
    r"(" + _PERCENT + r")?",
    re.IGNORECASE,
)

_UNITS = {
    "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5,
    "enam": 6, "tujuh": 7, "delapan": 8, "sembilan": 9,
}
_EN = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_SE = {"sepuluh": 10, "sebelas": 11, "seratus": 100, "seribu": 1000}
# Ordinals count only in the user's text: "juara ketiga" supports "3rd place".
_ORDINALS = {
    "pertama": 1, "kesatu": 1, "kedua": 2, "ketiga": 3, "keempat": 4, "kelima": 5,
    "keenam": 6, "ketujuh": 7, "kedelapan": 8, "kesembilan": 9, "kesepuluh": 10,
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
}
# Phrases where a number word is not a quantity.
_IDIOMS = re.compile(r"\b(?:salah satu|satu-satunya|satu per satu|one of|one-on-one)\b", re.IGNORECASE)


def _normalize(digits: str, multiplier: str | None) -> str | None:
    groups = re.split(r"[.,]", digits)
    seps = re.findall(r"[.,]", digits)
    if not seps:
        text = digits
    elif len(set(seps)) == 2:
        decimal_sep = seps[-1]
        thousands = "," if decimal_sep == "." else "."
        text = digits.replace(thousands, "").replace(decimal_sep, ".")
    elif all(len(g) == 3 for g in groups[1:]):
        text = "".join(groups)
    elif len(seps) == 1:
        text = groups[0] + "." + groups[1]
    else:
        text = "".join(groups)
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    if multiplier:
        value *= _MULTIPLIERS[multiplier.lower()]
    if value == value.to_integral_value():
        return str(int(value))
    return format(value.normalize(), "f")


def _word_numbers(text: str, with_ordinals: bool) -> set[tuple[str, bool]]:
    words = re.findall(r"[a-z]+(?:-[a-z]+)?|%", _IDIOMS.sub(" ", text.lower()))
    found: set[tuple[str, bool]] = set()
    i = 0
    while i < len(words):
        w = words[i]
        value, used = None, 1
        if w in _UNITS:
            value = _UNITS[w]
            nxt = words[i + 1] if i + 1 < len(words) else ""
            if nxt == "belas":
                value, used = 10 + value, 2
            elif nxt in ("puluh", "ratus", "ribu", "juta"):
                value *= {"puluh": 10, "ratus": 100, "ribu": 1000, "juta": 1_000_000}[nxt]
                used = 2
                after = words[i + 2] if i + 2 < len(words) else ""
                if nxt == "puluh" and after in _UNITS:
                    value, used = value + _UNITS[after], 3
        elif w in _SE:
            value = _SE[w]
        elif w in _EN:
            value = _EN[w]
        elif with_ordinals and w in _ORDINALS:
            value = _ORDINALS[w]
        if value is not None:
            nxt = words[i + used] if i + used < len(words) else ""
            percent = nxt in ("persen", "percent", "%")
            found.add((str(value), percent))
        i += used
    return found


def _collect(text: str, with_ordinals: bool) -> list[tuple[str, bool]]:
    out: list[tuple[str, bool]] = []
    for m in _DIGITS.finditer(text):
        value = _normalize(m.group(1), m.group(2))
        if value is not None:
            out.append((value, bool(m.group(3))))
    out.extend(sorted(_word_numbers(text, with_ordinals)))
    return out


def numbers_in(text: str, with_ordinals: bool = True) -> set[tuple[str, bool]]:
    """Every number in `text` as (value, is_percent)."""
    return set(_collect(text, with_ordinals))


def unsupported_numbers(output: str, source: str) -> list[str]:
    """Numbers in `output` that `source` does not contain, as "500" or "20%"."""
    allowed = numbers_in(source)
    missing: list[str] = []
    for value, percent in _collect(output, with_ordinals=False):
        label = value + ("%" if percent else "")
        if (value, percent) not in allowed and label not in missing:
            missing.append(label)
    return missing
