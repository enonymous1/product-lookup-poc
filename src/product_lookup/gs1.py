"""GS1 identity layer: GTIN check digits, GTIN-14, GS1 Digital Link.

This is the *identity* layer of schema v2 — how a product is
addressed — not the metadata layer. Name, brand, description, and
image still come from OFF / OPF / USDA; a Digital Link URI tells
you where a product *resolves* on the web, not what it is.

Rules that matter, and why they are what they are:

- The canonical key is ``gtin14``: any valid GTIN-8 / UPC-A /
  EAN-13 / GTIN-14, left-padded with zeros to 14 digits. One key,
  no matter how the code was scanned.
- ``digital_link_uri`` is *derived* from ``gtin14`` + a resolver
  domain. It is never the primary key: if a brand moves resolvers
  (the lock-in risk in the GS1 dossier), the GTIN still works and
  the link is just rebuilt against the new domain.
- Check digits are validated with the GS1 Mod-10 algorithm, never
  assumed. An 11-digit UPC (check digit stripped upstream, as in
  the 208-scan matcher) is reconstructed first, then padded.

Digital Link grammar (GS1 Digital Link URI Syntax 1.7.0, per the
research dossier — verify against the ratified standard before
publishing claims about it):

    https://<domain>/01/<gtin14>[/10/<batch>][/21/<serial>][?17=<YYMMDD>]

``01`` is the primary key (AI 01, GTIN). ``10`` is batch/lot and
``21`` is serial — key qualifiers in the path. ``17`` is expiry
and other data attributes live in the query string. ``linkType``
in the query selects what a resolver returns (e.g.
``gs1:pip`` for the product information page).
"""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass, field
from datetime import date

_DIGITS = re.compile(r"[^0-9]")

#: AI -> (field name, human label) for the AIs this POC understands.
#: Anything else in a link is kept in ``extra_ais`` verbatim, never dropped.
KNOWN_AIS: dict[str, tuple[str, str]] = {
    "01": ("gtin", "GTIN"),
    "10": ("batch_lot", "Batch / lot"),
    "21": ("serial", "Serial number"),
    "17": ("expiry", "Expiry date (YYMMDD)"),
    "15": ("best_before", "Best-before date (YYMMDD)"),
    "11": ("production", "Production date (YYMMDD)"),
}


def gs1_check_digit(payload: str) -> str:
    """GS1 Mod-10 check digit for the payload (digits, no check digit)."""
    if not payload or not payload.isdigit():
        raise ValueError(f"check-digit payload must be digits: {payload!r}")
    total = 0
    # From the right, excluding the check digit: ×3, ×1, ×3, …
    for i, ch in enumerate(reversed(payload)):
        total += int(ch) * (3 if i % 2 == 0 else 1)
    return str((10 - (total % 10)) % 10)


def is_valid_gtin(code: str) -> bool:
    """True when ``code`` is a GTIN-8/12/13/14 with a correct check digit."""
    digits = _DIGITS.sub("", str(code).strip())
    if len(digits) not in (8, 12, 13, 14):
        return False
    return gs1_check_digit(digits[:-1]) == digits[-1]


def gtin_format(code: str) -> str:
    """``EAN-8`` | ``UPC-A`` | ``EAN-13`` | ``GTIN-14`` | ``""``."""
    digits = _DIGITS.sub("", str(code).strip())
    if not is_valid_gtin(digits):
        return ""
    return {8: "EAN-8", 12: "UPC-A", 13: "EAN-13", 14: "GTIN-14"}[len(digits)]


def to_gtin14(code: str) -> str:
    """Canonical GTIN-14 for a barcode, or ``""`` when it cannot be made.

    Valid GTIN-8/12/13/14: left-pad with zeros to 14 digits.
    An 11-digit UPC (check digit stripped upstream): reconstruct the
    check digit first, then pad. Anything else: ``""`` — the caller
    keeps the barcode as supplied, without a canonical key.
    """
    digits = _DIGITS.sub("", str(code).strip())
    if not digits:
        return ""
    if len(digits) == 11:
        digits = digits + gs1_check_digit(digits)
    if not is_valid_gtin(digits):
        return ""
    return digits.zfill(14)


def _yymmdd_to_iso(value: str) -> str:
    """``YYMMDD`` -> ``YYYY-MM-DD``; day ``00`` = last day of the month.

    GS1 dates use 00 for an unspecified day; this POC returns the
    raw value unchanged in that case rather than inventing a day.
    A day that cannot exist (Feb 30, Apr 31) is also returned raw —
    the dump printed it, so the dump's value is what we keep.
    """
    if len(value) != 6 or not value.isdigit():
        return value
    year, month, day = 2000 + int(value[0:2]), int(value[2:4]), int(value[4:6])
    if not 1 <= month <= 12:
        return value
    if day == 0:
        # Last day of the month, without importing calendar math here:
        # keep it explicit so a reader never mistakes it for the 1st.
        return f"{year:04d}-{month:02d} (end of month)"
    try:
        date(year, month, day)
    except ValueError:
        return value
    return f"{year:04d}-{month:02d}-{day:02d}"


@dataclass(frozen=True)
class DigitalLink:
    """A parsed GS1 Digital Link URI."""

    domain: str
    gtin14: str
    batch_lot: str = ""
    serial: str = ""
    expiry: str = ""  # raw YYMMDD as printed, or "" when absent
    best_before: str = ""
    production: str = ""
    link_type: str = ""
    extra_ais: dict[str, str] = field(default_factory=dict)

    @property
    def expiry_iso(self) -> str:
        return _yymmdd_to_iso(self.expiry) if self.expiry else ""

    def to_uri(self) -> str:
        return build_digital_link(
            self.domain,
            self.gtin14,
            batch_lot=self.batch_lot,
            serial=self.serial,
            expiry=self.expiry,
            best_before=self.best_before,
            production=self.production,
            extra_ais=self.extra_ais,
            link_type=self.link_type,
        )


def parse_digital_link(uri: str) -> DigitalLink:
    """Parse a GS1 Digital Link URI; raises ValueError on bad input.

    Accepts the ``/01/<gtin>`` path form and the query-string form
    (``?01=<gtin>``). The GTIN's check digit is validated — a link
    with a bad GTIN is rejected, not silently kept.
    """
    text = str(uri).strip()
    parsed = urllib.parse.urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"not an http(s) Digital Link URI: {uri!r}")

    # Path segments: /01/<gtin>/10/<lot>/21/<serial> …
    segments = [s for s in parsed.path.split("/") if s]
    path_ais: dict[str, str] = {}
    i = 0
    while i + 1 < len(segments):
        ai, value = segments[i], urllib.parse.unquote(segments[i + 1])
        path_ais[ai] = value
        i += 2
    if i != len(segments):
        raise ValueError(f"Digital Link path has an unpaired segment: {uri!r}")

    query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    query_ais = {k: v[0] for k, v in query.items() if v}
    link_type = query_ais.pop("linkType", "")

    ais = {**query_ais, **path_ais}  # path wins on a duplicate AI
    gtin_raw = ais.pop("01", "")
    gtin14 = to_gtin14(gtin_raw)
    if not gtin14:
        raise ValueError(f"Digital Link has no valid GTIN (AI 01): {uri!r}")

    def _take(ai: str) -> str:
        return ais.pop(ai, "")

    # Pop the known AIs first — whatever is left over *is* extra_ais.
    # (Computing extra before popping duplicated them into to_uri().)
    batch_lot = _take("10")
    serial = _take("21")
    expiry = _take("17")
    best_before = _take("15")
    production = _take("11")
    extra = dict(ais)
    return DigitalLink(
        domain=parsed.netloc,
        gtin14=gtin14,
        batch_lot=batch_lot,
        serial=serial,
        expiry=expiry,
        best_before=best_before,
        production=production,
        link_type=link_type,
        extra_ais=extra,
    )


def build_digital_link(
    domain: str,
    gtin14: str,
    *,
    batch_lot: str = "",
    serial: str = "",
    expiry: str = "",
    best_before: str = "",
    production: str = "",
    extra_ais: dict[str, str] | None = None,
    link_type: str = "",
) -> str:
    """Build a GS1 Digital Link URI from its parts."""
    domain = str(domain).strip().strip("/")
    if not domain:
        raise ValueError("Digital Link needs a resolver domain")
    canonical = to_gtin14(gtin14)
    if not canonical:
        raise ValueError(f"cannot build a Digital Link from invalid GTIN: {gtin14!r}")
    parts = [f"/01/{canonical}"]
    for ai, value in (
        ("10", batch_lot),
        ("21", serial),
    ):
        if value:
            parts.append(f"/{ai}/{urllib.parse.quote(str(value), safe='')}")
    query: dict[str, str] = {}
    for ai, value in (
        ("17", expiry),
        ("15", best_before),
        ("11", production),
    ):
        if value:
            query[ai] = str(value)
    for ai, value in (extra_ais or {}).items():
        if value:
            query[ai] = str(value)
    if link_type:
        query["linkType"] = link_type
    uri = f"https://{domain}" + "".join(parts)
    if query:
        uri += "?" + urllib.parse.urlencode(query)
    return uri
