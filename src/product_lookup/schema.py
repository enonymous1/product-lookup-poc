"""The one schema every source must produce.

This is the whole point of the POC: barcode in, ``Product`` out, no
matter which source answered. Sources that cannot fill a field leave
it empty — they never invent one, and they never pass a null through
as a value (see ``from_raw``: nulls / blank strings are dropped).

Fail-loud invariants (local-api-shape-discipline): a record that
violates its domain raises instead of being written, so a silently
wrong row can never reach the SQLite / JSONL output.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from product_lookup import gs1

_DIGITS = re.compile(r"[^0-9]")


def normalize_barcode(raw: str) -> str:
    """Digits only, leading zeros stripped (``0123`` == ``123``).

    Returns ``""`` when the input has no digits at all. The 208-scan
    matcher joins on integer equality for the same reason; keeping
    both spellings would double every match row for one product.
    """
    digits = _DIGITS.sub("", str(raw).strip())
    return digits.lstrip("0") or ("0" if digits else "")


def _clean_text(value: Any) -> str:
    """Nullable-field filter: None / blank / non-string -> ``""``."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def _clean_url(value: Any) -> str:
    """A URL is kept only when it is http(s); anything else is dropped."""
    text = _clean_text(value)
    if text.startswith(("http://", "https://")):
        return text
    return ""


@dataclass(frozen=True)
class Product:
    """One schematized product record."""

    barcode: str  # as supplied by the caller
    barcode_normalized: str  # digits only, leading zeros stripped
    name: str = ""
    brand: str = ""
    description: str = ""
    image_url: str = ""
    image_local_path: str = ""
    source: str = ""  # e.g. "openfoodfacts", "opf_dump", "usda", "generic_web"
    source_url: str = ""
    # --- Schema v2: GS1 identity layer (see product_lookup/gs1.py) ---
    # gtin14 is the canonical key (any GTIN zero-padded to 14 digits).
    # digital_link_uri is *derived* from gtin14 + resolver_domain and
    # is never the primary key — a resolver can move, a GTIN cannot.
    gtin14: str = ""
    gtin_format: str = ""  # EAN-8 | UPC-A | EAN-13 | GTIN-14
    digital_link_uri: str = ""
    resolver_domain: str = ""
    batch_lot: str = ""  # AI 10
    serial_number: str = ""  # AI 21
    expiry_date: str = ""  # AI 17, YYMMDD as printed
    fetched_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    confidence: float = 0.0  # 0..1; 1.0 = exact barcode hit from a dataset/API
    degraded: bool = False  # True when collection was throttled (429/backoff)

    def __post_init__(self) -> None:
        if not self.barcode_normalized:
            raise ValueError("Product needs a barcode with at least one digit")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"confidence out of range 0..1: {self.confidence!r}")
        if self.image_url and not self.image_url.startswith(("http://", "https://")):
            raise ValueError(f"image_url must be http(s): {self.image_url!r}")
        if self.source_url and not self.source_url.startswith(("http://", "https://")):
            raise ValueError(f"source_url must be http(s): {self.source_url!r}")
        # --- Derive the GS1 identity layer (frozen dataclass: setattr) ---
        digits = _DIGITS.sub("", self.barcode_normalized)
        barcode_gtin14 = gs1.to_gtin14(self.barcode_normalized)
        if self.gtin14 and barcode_gtin14 and self.gtin14 != barcode_gtin14:
            raise ValueError(f"gtin14 {self.gtin14!r} does not match barcode {self.barcode!r}")
        derived_gtin14 = self.gtin14 or barcode_gtin14
        if derived_gtin14:
            object.__setattr__(self, "gtin14", derived_gtin14)
        if not self.gtin_format:
            fmt = gs1.gtin_format(self.barcode_normalized)
            if not fmt and len(digits) == 11:
                fmt = "UPC-A"  # check digit was stripped upstream
            object.__setattr__(self, "gtin_format", fmt)
        # A supplied Digital Link is parsed and must agree with the GTIN;
        # its qualifiers fill blanks, never overwrite explicit fields.
        if self.digital_link_uri:
            link = gs1.parse_digital_link(self.digital_link_uri)
            if derived_gtin14 and link.gtin14 != derived_gtin14:
                raise ValueError(
                    f"Digital Link GTIN {link.gtin14} does not match barcode {self.barcode!r}"
                )
            object.__setattr__(self, "gtin14", link.gtin14)
            object.__setattr__(self, "resolver_domain", link.domain)
            if not self.batch_lot:
                object.__setattr__(self, "batch_lot", link.batch_lot)
            if not self.serial_number:
                object.__setattr__(self, "serial_number", link.serial)
            if not self.expiry_date:
                object.__setattr__(self, "expiry_date", link.expiry)
        elif self.resolver_domain and derived_gtin14:
            object.__setattr__(
                self,
                "digital_link_uri",
                gs1.build_digital_link(
                    self.resolver_domain,
                    derived_gtin14,
                    batch_lot=self.batch_lot,
                    serial=self.serial_number,
                    expiry=self.expiry_date,
                ),
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "barcode": self.barcode,
            "barcode_normalized": self.barcode_normalized,
            "name": self.name,
            "brand": self.brand,
            "description": self.description,
            "image_url": self.image_url,
            "image_local_path": self.image_local_path,
            "source": self.source,
            "source_url": self.source_url,
            "gtin14": self.gtin14,
            "gtin_format": self.gtin_format,
            "digital_link_uri": self.digital_link_uri,
            "resolver_domain": self.resolver_domain,
            "batch_lot": self.batch_lot,
            "serial_number": self.serial_number,
            "expiry_date": self.expiry_date,
            "fetched_at": self.fetched_at,
            "confidence": self.confidence,
            "degraded": self.degraded,
        }

    @classmethod
    def from_raw(cls, barcode: str, raw: dict[str, Any], *, source: str) -> Product:
        """Build from an untrusted source dict, filtering nulls.

        Rows missing a usable name are rejected by the caller (a
        barcode with no name is not a product record); this constructor
        only guarantees the shape, never the presence of a name.
        """
        return cls(
            barcode=str(barcode).strip(),
            barcode_normalized=normalize_barcode(barcode),
            name=_clean_text(raw.get("name") or raw.get("product_name")),
            brand=_clean_text(raw.get("brand") or raw.get("brands")),
            description=_clean_text(raw.get("description")),
            image_url=_clean_url(raw.get("image_url") or raw.get("image_front_url")),
            source_url=_clean_url(raw.get("source_url") or raw.get("url")),
            gtin14=_clean_text(raw.get("gtin14")),
            digital_link_uri=_clean_url(raw.get("digital_link_uri") or raw.get("digital_link")),
            resolver_domain=_clean_text(raw.get("resolver_domain")),
            batch_lot=_clean_text(raw.get("batch_lot")),
            serial_number=_clean_text(raw.get("serial_number") or raw.get("serial")),
            expiry_date=_clean_text(raw.get("expiry_date") or raw.get("expiry")),
            source=source,
            confidence=float(raw.get("confidence", 1.0)),
            degraded=bool(raw.get("degraded", False)),
        )
