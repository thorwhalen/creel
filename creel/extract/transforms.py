"""Shared, reusable transforms for extractors: slugging, casting, id templating.

These are used by more than one extractor strategy (pattern, query, …), so they
live here without an underscore prefix (cross-module reusable helpers) rather than
being duplicated privately in each strategy module.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Mapping

_NUMERIC = ("int", "float", "number")
# a single run of leading sign + digits + at most one decimal point (post-cleaning)
_NUMBER_RE = re.compile(r"^-?\d+(?:\.\d+)?$|^-?\.\d+$")
# ISO 4217 codes, some that the euro or another code replaced, and two in common use
# (CNH, RMB). Only in capitals, since many are also words or names ("mad", "Ron"); without
# ALL and TOP, which are words in capitals too ("TOP 10").
_CURRENCY_CODES = """
AED AFN AMD AOA ARS AUD AWG AZN BAM BBD BDT BHD BIF BMD BND BOB BRL BSD BTN BWP BYN BZD
CAD CDF CHF CLF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP
GEL GHS GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS
KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR
MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD
RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TRY
TTD TWD TZS UAH UGX USD UYU UZS VED VES VND VUV WST XAF XCD XCG XDR XOF XPF YER ZAR ZMW
ZWG ANG ATS BEF BGN DEM EEK ESP FIM FRF GRD HRK IEP ITL LTL LVL NLG PTE SIT SKK CNH RMB
""".split()
_CURRENCY_MARKS = "|".join(
    [
        *_CURRENCY_CODES,
        "(?i:usd|eur|gbp|chf|cad|aud|jpy)",
        r"(?i:rs|kr)\.?|zł|Kč|Ft|лв\.?|円|元|원",
        r"(?:US|CA|AU|NZ|HK|MX|NT|[ACRS])\s?(?=\$)",  # the country of a dollar
    ]
)
# one mark, as a word of its own, before or after everything else but signs and brackets
_CURRENCY_MARK_RE = re.compile(
    rf"^(?P<before>[^\w.]*)(?:{_CURRENCY_MARKS})(?![^\W\d_])"
    rf"|(?<![^\W\d_])(?:{_CURRENCY_MARKS})(?=[^\w.]*$)"
)


def slug(value: Any) -> str:
    """Casefold, keep Unicode alphanumerics, collapse the rest to single dashes.

    Unicode-aware so distinct non-Latin names (e.g. ``"日本"`` vs ``"中国"``) get
    distinct ids instead of all collapsing to the ASCII fallback — silent node
    merges were a real data-loss risk for international corpora. ASCII inputs slug
    exactly as before (e.g. ``"Foundation Alpha" -> "foundation-alpha"``).
    """
    normalized = unicodedata.normalize("NFKC", str(value)).strip().casefold()
    out: list[str] = []
    prev_dash = False
    for ch in normalized:
        if ch.isalnum():
            out.append(ch)
            prev_dash = False
        elif not prev_dash:
            out.append("-")
            prev_dash = True
    return "".join(out).strip("-") or "x"


def cast_value(value: Any, to: str | None) -> Any:
    """Cast ``value`` to ``to`` (``int``/``float``/``number``); else return unchanged.

    Numeric casts tolerate thousands separators and a currency symbol or code at either
    end, and accept already-numeric inputs. **Non-scalar** values are handled structurally
    (lists/tuples cast element-wise; mappings returned unchanged) and **any string
    that doesn't denote a single number** (dates like ``"2020-01-01"``, codes like
    ``"12-34"``, and anything with other letters in it, like ``"3 million"``) is returned
    unchanged rather than crashing.

    >>> cast_value("USD 1,000", "int"), cast_value("3 million", "int")
    (1000, '3 million')
    """
    if to not in _NUMERIC:
        return value
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, (list, tuple)):
        return type(value)(cast_value(v, to) for v in value)
    elif isinstance(value, Mapping):
        return value
    else:
        text = _CURRENCY_MARK_RE.sub(r"\g<before>", str(value), count=1)
        if any(ch.isalpha() for ch in text):
            return value
        cleaned = re.sub(r"[^0-9.\-]", "", text)
        if not _NUMBER_RE.match(cleaned):
            return value
        number = float(cleaned)
    if to == "int" or (to == "number" and number.is_integer()):
        return int(number)
    return number


def apply_casts(attrs: Mapping[str, Any], casts: Mapping[str, str]) -> dict[str, Any]:
    """Return ``attrs`` with each key listed in ``casts`` cast to its target type."""
    return {k: (cast_value(v, casts[k]) if k in casts else v) for k, v in attrs.items()}


def fill_template(template: str, record: Mapping[str, Any]) -> str:
    """Format ``template`` with **slugged** values of ``record`` (e.g. ``"donor:{name}"``).

    Raises an informative :class:`KeyError` (naming the missing field and the
    available ones) instead of a bare ``KeyError`` when ``template`` references a
    field absent from ``record``.
    """
    slugged = {k: slug(v) for k, v in record.items()}
    try:
        return template.format(**slugged)
    except KeyError as exc:
        missing = exc.args[0]
        raise KeyError(
            f"template {template!r} references field {missing!r}, "
            f"not found in record; available fields: {sorted(record)}"
        ) from None
