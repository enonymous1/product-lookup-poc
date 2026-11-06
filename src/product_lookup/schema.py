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

#: Canonical property names for the dynamic layer. ``additionalProperty``
#: without this discipline becomes a junk drawer — "Storage Capacity"
#: vs "Storage" vs "storage_capacity" are three different properties
#: to a query engine. Known aliases collapse to one canonical name;
#: anything unknown is Title Cased, never silently renamed.
#: This list grows slowly and deliberately, one category at a time.
PROPERTY_ALIASES: dict[str, str] = {
    "storage": "Storage Capacity",
    "storage capacity": "Storage Capacity",
    "storage_capacity": "Storage Capacity",
    "screen size": "Screen Size",
    "display size": "Screen Size",
    "colour": "Color",
    "color": "Color",
    "flavour": "Flavor",
    "flavor": "Flavor",
    "net weight": "Net Weight",
    "weight": "Weight",
    "volume": "Volume",
    "size": "Size",
    "shoe size": "Shoe Size",
    "voltage": "Voltage",
}


def canonical_property_name(name: str) -> str:
    """One canonical name per property, via the alias table."""
    cleaned = " ".join(str(name).strip().split())
    if not cleaned:
        return ""
    key = cleaned.lower().replace("-", " ").replace("_", " ")
    key = " ".join(key.split())
    return PROPERTY_ALIASES.get(key, cleaned.title())


#: UN/CEFACT Recommendation 20 unit codes for the units this POC
#: knows. Storage units (GB/MB/KB/TB) have no code in this map, so
#: they stay as ``unitText`` only — a missing code is honest, an
#: invented one is a wrong answer.
UNIT_CODES: dict[str, str] = {
    "inch": "INH",
    "inches": "INH",
    "cm": "CMT",
    "centimetre": "CMT",
    "centimeter": "CMT",
    "mm": "MMT",
    "millimetre": "MMT",
    "millimeter": "MMT",
    "kg": "KGM",
    "kilogram": "KGM",
    "g": "GRM",
    "gram": "GRM",
    "ml": "MLT",
    "millilitre": "MLT",
    "milliliter": "MLT",
    "l": "LTR",
    "litre": "LTR",
    "liter": "LTR",
    "w": "WTT",
    "watt": "WTT",
    "v": "VLT",
    "volt": "VLT",
}

_LINK_TYPE = re.compile(r"^[a-z][a-z0-9]*:[a-zA-Z][a-zA-Z0-9]*$")


@dataclass(frozen=True)
class PropertyValue:
    """One dynamic attribute: Schema.org ``additionalProperty`` entry.

    ``name`` is canonicalized on construction (see
    :func:`canonical_property_name`); ``value`` is always stored as
    text so a numeric-looking value never silently becomes a float.
    """

    name: str
    value: str
    unit_text: str = ""
    unit_code: str = ""

    def __post_init__(self) -> None:
        name = canonical_property_name(self.name)
        value = str(self.value).strip()
        if not name or not value:
            raise ValueError("PropertyValue needs a name and a value")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "value", value)
        unit_text = str(self.unit_text or "").strip()
        object.__setattr__(self, "unit_text", unit_text)
        code = str(self.unit_code or "").strip().upper()
        if not code and unit_text:
            code = UNIT_CODES.get(unit_text.lower(), "")
        if code and not re.fullmatch(r"[A-Z0-9]{2,3}", code):
            raise ValueError(f"unit_code must be 2-3 uppercase alphanumerics: {code!r}")
        object.__setattr__(self, "unit_code", code)

    def to_dict(self) -> dict[str, str]:
        out: dict[str, str] = {"name": self.name, "value": self.value}
        if self.unit_text:
            out["unit_text"] = self.unit_text
        if self.unit_code:
            out["unit_code"] = self.unit_code
        return out

    def to_jsonld(self) -> dict[str, str]:
        out: dict[str, str] = {
            "@type": "PropertyValue",
            "name": self.name,
            "value": self.value,
        }
        if self.unit_text:
            out["unitText"] = self.unit_text
        if self.unit_code:
            out["unitCode"] = self.unit_code
        return out


@dataclass(frozen=True)
class Link:
    """One external link: a GS1 Digital Link ``linkType`` + URL.

    ``link_type`` must be prefixed (``gs1:instructions``,
    ``gs1:pip``, …) — an unprefixed type is ambiguous about whose
    vocabulary it belongs to. Terms are *not* validated against the
    GS1 Web Vocabulary here; verify a new term at gs1.org/voc
    before adopting it.
    """

    link_type: str
    url: str

    def __post_init__(self) -> None:
        link_type = str(self.link_type).strip()
        url = clean_url(self.url)
        if not _LINK_TYPE.match(link_type):
            raise ValueError(f"link_type must be prefixed, e.g. gs1:pip: {link_type!r}")
        if not url:
            raise ValueError("Link needs an http(s) url")
        object.__setattr__(self, "link_type", link_type)
        object.__setattr__(self, "url", url)

    def to_dict(self) -> dict[str, str]:
        return {"link_type": self.link_type, "url": self.url}

    def to_jsonld(self) -> dict[str, str]:
        return {
            "@type": "gs1:Link",
            "gs1:linkType": self.link_type,
            "url": self.url,
        }


def _parse_properties(raw: dict[str, Any]) -> tuple[PropertyValue, ...]:
    items = raw.get("additionalProperty") or raw.get("properties") or []
    if isinstance(items, dict):
        items = [items]
    parsed: list[PropertyValue] = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            parsed.append(
                PropertyValue(
                    name=item.get("name", ""),
                    value=item.get("value", ""),
                    unit_text=item.get("unitText") or item.get("unit_text", ""),
                    unit_code=item.get("unitCode") or item.get("unit_code", ""),
                )
            )
        except ValueError:
            continue  # nameless / valueless entries are dropped, not kept
    return tuple(parsed)


def _parse_links(raw: dict[str, Any]) -> tuple[Link, ...]:
    items = raw.get("gs1:hasLink") or raw.get("links") or []
    if isinstance(items, dict):
        items = [items]
    parsed: list[Link] = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        link_type = item.get("gs1:linkType") or item.get("linkType") or item.get("link_type", "")
        url = item.get("url", "")
        try:
            parsed.append(Link(link_type=link_type, url=url))
        except ValueError:
            continue
    return tuple(parsed)


def normalize_barcode(raw: str) -> str:
    """Digits only, leading zeros stripped (``0123`` == ``123``).

    Returns ``""`` when the input has no digits at all. The 208-scan
    matcher joins on integer equality for the same reason; keeping
    both spellings would double every match row for one product.
    """
    digits = _DIGITS.sub("", str(raw).strip())
    return digits.lstrip("0") or ("0" if digits else "")


def clean_text(value: Any) -> str:
    """Nullable-field filter: None / blank / non-string -> ``""``.

    Public on purpose: the source adapters share this boundary
    (it used to be a private ``_clean_text`` imported across
    modules, which is how a helper ends up with two spellings).
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def clean_url(value: Any) -> str:
    """A URL is kept only when it is http(s); anything else is dropped."""
    text = clean_text(value)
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
    # --- Schema v2.1: dynamic layer (Schema.org + GS1 Web Vocabulary) ---
    # Core columns stay rigid and indexed; category-specific data lives
    # in ``properties`` (additionalProperty) and ``links`` (gs1:hasLink).
    # ``sku`` is seller-specific and never a key; ``mpn`` is
    # manufacturer-scoped. See to_jsonld() for the export shape.
    category: str = ""
    sku: str = ""
    mpn: str = ""
    properties: tuple[PropertyValue, ...] = ()
    links: tuple[Link, ...] = ()
    fetched_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = ""
    confidence: float = 0.0  # 0..1; 1.0 = exact barcode hit from a dataset/API
    degraded: bool = False  # True when collection was throttled (429/backoff)

    def __post_init__(self) -> None:
        if not self.barcode_normalized:
            raise ValueError("Product needs a barcode with at least one digit")
        if not self.fetched_at:
            object.__setattr__(self, "fetched_at", datetime.now(timezone.utc).isoformat())
        if not self.updated_at:
            object.__setattr__(self, "updated_at", self.fetched_at)
        # Normalize the dynamic layer: callers may hand in dicts (from
        # to_dict() / a SQLite JSON column); store canonical objects.
        props: list[PropertyValue] = []
        for prop_item in self.properties or ():
            if isinstance(prop_item, PropertyValue):
                props.append(prop_item)
            elif isinstance(prop_item, dict):
                try:
                    props.append(
                        PropertyValue(
                            name=prop_item.get("name", ""),
                            value=prop_item.get("value", ""),
                            unit_text=prop_item.get("unitText") or prop_item.get("unit_text", ""),
                            unit_code=prop_item.get("unitCode") or prop_item.get("unit_code", ""),
                        )
                    )
                except ValueError:
                    continue
        object.__setattr__(self, "properties", tuple(props))
        links: list[Link] = []
        for link_item in self.links or ():
            if isinstance(link_item, Link):
                links.append(link_item)
            elif isinstance(link_item, dict):
                try:
                    links.append(
                        Link(
                            link_type=link_item.get("gs1:linkType")
                            or link_item.get("linkType")
                            or link_item.get("link_type", ""),
                            url=link_item.get("url", ""),
                        )
                    )
                except ValueError:
                    continue
        object.__setattr__(self, "links", tuple(links))
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"confidence out of range 0..1: {self.confidence!r}")
        if self.image_url and not self.image_url.startswith(("http://", "https://")):
            raise ValueError(f"image_url must be http(s): {self.image_url!r}")
        if self.source_url and not self.source_url.startswith(("http://", "https://")):
            raise ValueError(f"source_url must be http(s): {self.source_url!r}")
        # --- Derive the GS1 identity layer (frozen dataclass: setattr) ---
        # Derive from the as-supplied barcode, NOT barcode_normalized:
        # normalization strips leading zeros, so a real EAN-13 like
        # "0000101209159" normalizes to 9 digits and to_gtin14 cannot
        # make a GTIN from it (caught live on the OFF JSONL dump).
        # The as-supplied spelling keeps the full length.
        digits = _DIGITS.sub("", self.barcode)
        barcode_gtin14 = gs1.to_gtin14(self.barcode)
        if self.gtin14 and barcode_gtin14 and self.gtin14 != barcode_gtin14:
            raise ValueError(f"gtin14 {self.gtin14!r} does not match barcode {self.barcode!r}")
        derived_gtin14 = self.gtin14 or barcode_gtin14
        if derived_gtin14:
            object.__setattr__(self, "gtin14", derived_gtin14)
        if not self.gtin_format:
            fmt = gs1.gtin_format(self.barcode)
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
            "category": self.category,
            "sku": self.sku,
            "mpn": self.mpn,
            "properties": [p.to_dict() for p in self.properties],
            "links": [link.to_dict() for link in self.links],
            "fetched_at": self.fetched_at,
            "updated_at": self.updated_at,
            "confidence": self.confidence,
            "degraded": self.degraded,
        }

    def to_jsonld(self) -> dict[str, Any]:
        """Export as Schema.org Product + GS1 Web Vocabulary JSON-LD.

        This is an *export view* of the flat record, not a second
        source of truth: ``to_dict()`` stays canonical. Empty fields
        are omitted, so a legacy JSON parser reading ``gtin14`` and
        ``name`` never has to care about ``@context``.
        """
        out: dict[str, Any] = {
            "@context": ["https://schema.org/", {"gs1": "https://gs1.org/voc/"}],
            "@type": ["Product", "gs1:Product"],
        }
        if self.gtin14:
            out["gtin14"] = self.gtin14
        if self.sku:
            out["sku"] = self.sku
        if self.mpn:
            out["mpn"] = self.mpn
        if self.name:
            out["name"] = self.name
        if self.description:
            out["description"] = self.description
        if self.brand:
            out["brand"] = {"@type": "Brand", "name": self.brand}
        if self.image_url:
            out["image"] = self.image_url
        if self.category:
            out["category"] = self.category
        if self.properties:
            out["additionalProperty"] = [p.to_jsonld() for p in self.properties]
        if self.links:
            out["gs1:hasLink"] = [link.to_jsonld() for link in self.links]
        out["metadata"] = {
            "created_at": self.fetched_at,
            "updated_at": self.updated_at,
            "data_source": self.source,
        }
        return out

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
            name=clean_text(raw.get("name") or raw.get("product_name")),
            brand=clean_text(raw.get("brand") or raw.get("brands")),
            description=clean_text(raw.get("description")),
            image_url=clean_url(raw.get("image_url") or raw.get("image_front_url")),
            image_local_path=clean_text(raw.get("image_local_path")),
            source_url=clean_url(raw.get("source_url") or raw.get("url")),
            gtin14=clean_text(raw.get("gtin14")),
            digital_link_uri=clean_url(raw.get("digital_link_uri") or raw.get("digital_link")),
            resolver_domain=clean_text(raw.get("resolver_domain")),
            batch_lot=clean_text(raw.get("batch_lot")),
            serial_number=clean_text(raw.get("serial_number") or raw.get("serial")),
            expiry_date=clean_text(raw.get("expiry_date") or raw.get("expiry")),
            category=clean_text(raw.get("category")),
            sku=clean_text(raw.get("sku")),
            mpn=clean_text(raw.get("mpn")),
            properties=_parse_properties(raw),
            links=_parse_links(raw),
            fetched_at=clean_text(raw.get("fetched_at")),
            updated_at=clean_text(raw.get("updated_at")),
            source=source,
            confidence=float(raw.get("confidence", 1.0)),
            degraded=bool(raw.get("degraded", False)),
        )
